"""Classify failed model calls by walking the exception chain, without exposing secrets."""

import re
import socket
import ssl
from urllib.parse import urlsplit

import httpx
import openai

from workshop_lab.settings import ENTRA_SCOPE, LiveSettings

from .models import ModelInferenceError

_SECRET_PATTERNS = (
    re.compile(r"(?i)bearer\s+[^\s\"',;]+"),
    re.compile(
        r"(?i)((?:api[-_]?key|subscription[-_]?key|access[-_]?token|token|secret|password|"
        r"authorization)[\"']?\s*[:=]\s*[\"']?)[^\s\"',;}]+"
    ),
    re.compile(r"\bsk-[A-Za-z0-9_-]{6,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}(?:\.[A-Za-z0-9_-]+){0,2}"),
    re.compile(r"[A-Za-z0-9+/_=-]{32,}"),
)
_DNS_HINTS = ("getaddrinfo", "name or service not known", "nodename nor servname", "11001")
_TLS_HINTS = ("ssl", "certificate", "tls")


def exception_chain(error: BaseException) -> list[BaseException]:
    """The error and everything reachable through __cause__, __context__ and groups."""
    seen: set[int] = set()
    pending: list[BaseException | None] = [error]
    chain: list[BaseException] = []
    while pending:
        current = pending.pop(0)
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))
        chain.append(current)
        pending.extend([current.__cause__, current.__context__])
        if isinstance(current, BaseExceptionGroup):
            pending.extend(current.exceptions)
    return chain


def redact(text: str, secrets: tuple[str, ...] = ()) -> str:
    for secret in secrets:
        if secret and len(secret) >= 4:
            text = text.replace(secret, "[redacted]")
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub(
            lambda match: (match.group(1) if match.groups() else "") + "[redacted]", text
        )
    return text


def _body_snippet(response: httpx.Response | None, secrets: tuple[str, ...]) -> str:
    if response is None:
        return ""
    try:
        text = response.text
    except Exception:
        return ""
    text = " ".join(redact(text, secrets).split())
    return text[:200] + ("..." if len(text) > 200 else "")


def _credential_errors() -> tuple[type[BaseException], ...]:
    try:
        from azure.core.exceptions import ClientAuthenticationError
    except ImportError:
        return ()
    return (ClientAuthenticationError,)


def _key_hint(settings: LiveSettings) -> str:
    if settings.auth == "entra":
        return (
            "Assign your identity Azure AI User (or Cognitive Services OpenAI User) on the "
            f"model resource, or configure the gateway to accept {ENTRA_SCOPE} tokens; "
            "role assignments can take a few minutes to apply."
        )
    if settings.key_header:
        return (
            f"Check that LLM_API_KEY is valid for this endpoint and that the gateway expects "
            f"it in the {settings.key_header} header (LLM_API_KEY_HEADER)."
        )
    return (
        "Check that LLM_API_KEY is valid for this endpoint; a gateway may need "
        "LLM_API_KEY_HEADER, for example Ocp-Apim-Subscription-Key."
    )


def _mentions_api_mismatch(response: httpx.Response | None) -> bool:
    try:
        text = response.text.lower() if response is not None else ""
    except Exception:
        return False
    return "reasoning_effort" in text or "/v1/responses" in text


_CONTENT_FILTER_HINTS = (
    "content_filter",
    "content management policy",
    "content_policy_violation",
    "responsibleaipolicyviolation",
)


def filtered_completion_error(settings: LiveSettings, stage: str = "model") -> ModelInferenceError:
    """A completion the provider ended with finish_reason content_filter.

    The output was withheld or cut short by the provider's safety policy, so it is not a
    valid answer and shows nothing about how the agent handles the prompt.
    """
    host = urlsplit(settings.endpoint).hostname or "the model endpoint"
    return ModelInferenceError(
        f"Blocked by provider content filter: {host} withheld the {stage} response "
        "(finish_reason content_filter) under its content safety policy. This is not a "
        "model, deployment or network fault, and filtered output is not a valid answer; "
        "the case is not scored. No offline fallback was used.",
        kind="content_filtered",
        host=host,
    )


def is_content_filtered(error: BaseException) -> bool:
    """Whether a model call was rejected by the provider's content filter."""
    for item in exception_chain(error):
        if isinstance(item, ModelInferenceError):
            if item.kind == "content_filtered":
                return True
            continue
        response = None
        if isinstance(item, openai.APIStatusError):
            response = item.response
        elif isinstance(item, httpx.HTTPStatusError):
            response = item.response
        if response is None or response.status_code != 400:
            continue
        try:
            text = (response.text + " " + str(item)).lower()
        except Exception:
            text = str(item).lower()
        if any(hint in text for hint in _CONTENT_FILTER_HINTS):
            return True
    return False


def _status_hint(
    status: int, settings: LiveSettings, response: httpx.Response | None = None
) -> str:
    if status in (401, 403):
        return _key_hint(settings)
    if 300 <= status < 400:
        return "Redirects are not followed; set LLM_ENDPOINT to the final /v1/ URL."
    if status == 404:
        return "Check that LLM_ENDPOINT ends in /v1/ and LLM_MODEL names a deployed model."
    if status == 400 and _mentions_api_mismatch(response):
        return (
            "This model can't use tools with its reasoning settings on Chat Completions. "
            "Set LLM_API=responses, or LLM_REASONING_EFFORT=none if the model supports it."
        )
    if status == 429:
        return "The endpoint is rate limited or out of quota; wait and retry or raise the quota."
    if status >= 500:
        return "The model service or gateway failed; retry later or check its health."
    return (
        "Check that the deployment supports Chat Completions with tool calling and "
        "structured output."
    )


def _network_detail(chain: list[BaseException]) -> tuple[str, str]:
    messages = " ".join(str(item).lower() for item in chain)
    if any(isinstance(item, (TimeoutError, httpx.TimeoutException)) for item in chain) or any(
        isinstance(item, openai.APITimeoutError) for item in chain
    ):
        return "timeout", "The endpoint did not respond in time; check the network and retry."
    if any(isinstance(item, socket.gaierror) for item in chain) or any(
        hint in messages for hint in _DNS_HINTS
    ):
        return (
            "DNS lookup failure",
            "Check the LLM_ENDPOINT host name and your DNS, VPN or private endpoint settings.",
        )
    if any(isinstance(item, ssl.SSLError) for item in chain) or any(
        hint in messages for hint in _TLS_HINTS
    ):
        return (
            "TLS failure",
            "Check the endpoint certificate and any proxy that intercepts TLS "
            "(set SSL_CERT_FILE or REQUESTS_CA_BUNDLE for a corporate CA).",
        )
    return (
        "connection failure",
        "Check that the endpoint is reachable from this machine (firewall, proxy, private "
        "network).",
    )


def classify_inference_error(error: BaseException, settings: LiveSettings) -> ModelInferenceError:
    """Turn a failed model call into a clear, secret-free ModelInferenceError."""
    chain = exception_chain(error)
    host = urlsplit(settings.endpoint).hostname or "the model endpoint"
    secrets = (settings.api_key,)
    suffix = " No offline fallback was used."

    credential = _credential_errors()
    if credential and any(isinstance(item, credential) for item in chain):
        kind = type(next(item for item in chain if isinstance(item, credential))).__name__
        return ModelInferenceError(
            f"Authentication failed: Entra ID sign-in for {host} failed ({kind}). Run az login "
            "(add --tenant if you have several), or check the managed identity "
            "(AZURE_CLIENT_ID) and its role on the model resource." + suffix,
            kind="authentication",
            host=host,
        )

    for item in chain:
        response = None
        status = None
        if isinstance(item, openai.APIStatusError):
            status, response = item.status_code, item.response
        elif isinstance(item, httpx.HTTPStatusError):
            status, response = item.response.status_code, item.response
        if status is None:
            continue
        if status == 400 and is_content_filtered(item):
            return ModelInferenceError(
                f"Blocked by provider content filter: {host} rejected the request (HTTP 400) "
                "under its content safety policy. This is not a model, deployment or network "
                "fault, and a blocked request shows nothing about how the agent handles the "
                "prompt; the case is not scored." + suffix,
                kind="content_filtered",
                host=host,
                status=status,
            )
        kind = "authentication" if status in (401, 403) else "http"
        label = "Authentication failed" if kind == "authentication" else "HTTP error"
        snippet = _body_snippet(response, secrets)
        body = f' Response: "{snippet}".' if snippet else ""
        return ModelInferenceError(
            f"{label}: {host} returned HTTP {status}.{body} "
            + _status_hint(status, settings, response)
            + suffix,
            kind=kind,
            host=host,
            status=status,
        )

    network_types = (
        openai.APITimeoutError,
        httpx.TransportError,
        TimeoutError,
        ConnectionError,
        socket.gaierror,
        ssl.SSLError,
    )

    def network_failure(item: BaseException) -> bool:
        if isinstance(item, network_types):
            return True
        if isinstance(item, openai.APIConnectionError):
            # openai 2.x wraps any exception raised while sending, including ones that
            # are not network faults; only a transport cause (or none) is a network error.
            causes = exception_chain(item)[1:]
            return not causes or any(isinstance(cause, network_types) for cause in causes)
        return False

    if any(network_failure(item) for item in chain):
        detail, hint = _network_detail(chain)
        return ModelInferenceError(
            f"Network error: {detail} reaching {host}. {hint}" + suffix,
            kind="network",
            host=host,
        )

    names = " <- ".join(dict.fromkeys(type(item).__name__ for item in chain))
    return ModelInferenceError(
        f"Unknown model inference failure calling {host} ({names}). Run "
        "python -m workshop_lab research preflight and see the setup troubleshooting "
        "section." + suffix,
        kind="unknown",
        host=host,
    )
