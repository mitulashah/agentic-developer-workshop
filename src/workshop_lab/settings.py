"""Model endpoint settings shared by the research agent."""

import asyncio
import os
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from dotenv import load_dotenv

AUTH_MODES = ("key", "entra")
API_MODES = ("chat", "responses")
REASONING_EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh")
ENTRA_SCOPE = "https://ai.azure.com/.default"
_HEADER_NAME = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]{1,64}$")
_RESERVED_HEADERS = {
    "connection",
    "content-length",
    "content-type",
    "cookie",
    "host",
    "proxy-authorization",
    "transfer-encoding",
}


class ConfigurationError(Exception):
    code = "CONFIGURATION_ERROR"


@dataclass(frozen=True)
class LiveSettings:
    endpoint: str
    model: str
    api_key: str = field(default="", repr=False)
    auth: str = "key"
    # Empty means the default "Authorization: Bearer <key>"; gateways such as Azure API
    # Management may instead expect the key in a header like Ocp-Apim-Subscription-Key.
    api_key_header: str = ""
    # "chat" uses /v1/chat/completions; "responses" uses /v1/responses. No fallback.
    api: str = "chat"
    # Empty leaves the model's default reasoning effort.
    reasoning_effort: str = ""
    entra_scope: str = ENTRA_SCOPE

    def __post_init__(self) -> None:
        try:
            url = urlsplit(self.endpoint)
            port = url.port
        except ValueError as error:
            raise ConfigurationError("The LLM endpoint is malformed.") from error
        if (
            not url.hostname
            or (
                url.scheme != "https"
                and not (url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"})
            )
            or port == 0
            or url.username is not None
            or url.password is not None
            or url.query
            or url.fragment
            or not url.path.rstrip("/").endswith("/v1")
        ):
            raise ConfigurationError(
                "Use an OpenAI-compatible HTTPS base URL ending in /v1/, such as "
                "https://<resource>.openai.azure.com/openai/v1/ or a gateway in front of it. "
                "HTTP is allowed only for localhost. Do not include credentials, "
                "query parameters, /chat/completions or a Foundry project path."
            )
        if not self.model.strip() or len(self.model) > 128:
            raise ConfigurationError("LLM_MODEL must name a model or deployment.")
        if self.auth not in AUTH_MODES:
            raise ConfigurationError("LLM_AUTH must be key or entra.")
        if self.api not in API_MODES:
            raise ConfigurationError("LLM_API must be chat or responses.")
        if self.reasoning_effort and self.reasoning_effort not in REASONING_EFFORTS:
            raise ConfigurationError(
                "LLM_REASONING_EFFORT must be one of " + ", ".join(REASONING_EFFORTS) + "."
            )
        header = self.api_key_header.strip()
        if header and (not _HEADER_NAME.match(header) or header.lower() in _RESERVED_HEADERS):
            raise ConfigurationError(
                "LLM_API_KEY_HEADER must be an HTTP header name such as "
                "Ocp-Apim-Subscription-Key or api-key."
            )
        if self.auth == "key":
            if not self.api_key.strip():
                raise ConfigurationError(
                    "Set LLM_API_KEY locally, or LLM_AUTH=entra; "
                    "never put a key in a URL or commit it."
                )
            return
        if self.api_key.strip():
            raise ConfigurationError("Unset LLM_API_KEY when LLM_AUTH=entra.")
        if header:
            raise ConfigurationError("Unset LLM_API_KEY_HEADER when LLM_AUTH=entra.")
        if url.scheme != "https":
            raise ConfigurationError("LLM_AUTH=entra requires an https endpoint.")
        if not self.entra_scope or any(char.isspace() for char in self.entra_scope):
            raise ConfigurationError("LLM_ENTRA_SCOPE must be a single nonempty token scope.")

    @property
    def key_header(self) -> str:
        """Custom key header name, or "" for the default Authorization bearer header."""
        header = self.api_key_header.strip()
        return "" if header.lower() == "authorization" else header

    @classmethod
    def from_environment(cls) -> "LiveSettings":
        load_dotenv(".env", override=False)
        endpoint = os.environ.get("LLM_ENDPOINT", "")
        model = os.environ.get("LLM_MODEL", "")
        api_key = os.environ.get("LLM_API_KEY", "")
        auth = os.environ.get("LLM_AUTH", "").strip().lower() or "key"
        api_key_header = os.environ.get("LLM_API_KEY_HEADER", "")
        api = os.environ.get("LLM_API", "").strip().lower() or "chat"
        reasoning_effort = os.environ.get("LLM_REASONING_EFFORT", "").strip().lower()
        entra_scope = os.environ.get("LLM_ENTRA_SCOPE", "").strip() or ENTRA_SCOPE
        if not endpoint or not model or (auth == "key" and not api_key):
            raise ConfigurationError(
                "Set LLM_ENDPOINT, LLM_MODEL and either LLM_API_KEY or LLM_AUTH=entra "
                "in .env or the process environment. "
                "The workshop agent requires a real LLM; there is no offline fallback."
            )
        return cls(
            endpoint, model, api_key, auth, api_key_header, api, reasoning_effort, entra_scope
        )


def entra_token_provider(credential=None, scope: str = ENTRA_SCOPE) -> Callable[[], Awaitable[str]]:
    """Async bearer-token provider; the azure-identity policy caches and refreshes tokens."""
    try:
        from azure.identity import DefaultAzureCredential, get_bearer_token_provider
    except ImportError:
        raise ConfigurationError(
            "LLM_AUTH=entra requires azure-identity: "
            'pip install -c requirements.lock -e ".[research]"'
        ) from None
    if credential is None:
        # Uses managed identity (AZURE_CLIENT_ID) when deployed, or az/azd login locally.
        credential = DefaultAzureCredential(exclude_interactive_browser_credential=True)
    provider = get_bearer_token_provider(credential, scope)

    async def token() -> str:
        return await asyncio.to_thread(provider)

    return token
