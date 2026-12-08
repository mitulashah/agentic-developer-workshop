"""Model endpoint settings shared by the research agent."""

import asyncio
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from dotenv import load_dotenv

AUTH_MODES = ("key", "entra")
ENTRA_SCOPE = "https://ai.azure.com/.default"
# Bearer tokens are sent only to Azure OpenAI / Foundry inference hosts.
ENTRA_HOST_SUFFIXES = (
    ".openai.azure.com",
    ".services.ai.azure.com",
    ".cognitiveservices.azure.com",
)


class ConfigurationError(Exception):
    code = "CONFIGURATION_ERROR"


@dataclass(frozen=True)
class LiveSettings:
    endpoint: str
    model: str
    api_key: str = field(default="", repr=False)
    auth: str = "key"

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
                "Use an approved OpenAI-compatible HTTPS base URL ending in /v1/, "
                "for example https://<resource>.openai.azure.com/openai/v1/. "
                "HTTP is allowed only for localhost. Do not include credentials, "
                "query parameters, /chat/completions or a Foundry project path."
            )
        if not self.model.strip() or len(self.model) > 128:
            raise ConfigurationError("LLM_MODEL must name a model or deployment.")
        if self.auth not in AUTH_MODES:
            raise ConfigurationError("LLM_AUTH must be key or entra.")
        if self.auth == "key":
            if not self.api_key.strip():
                raise ConfigurationError(
                    "Set LLM_API_KEY locally, or LLM_AUTH=entra for an Azure endpoint; "
                    "never put a key in a URL or commit it."
                )
            return
        if self.api_key.strip():
            raise ConfigurationError("Unset LLM_API_KEY when LLM_AUTH=entra.")
        if url.scheme != "https" or not url.hostname.lower().endswith(ENTRA_HOST_SUFFIXES):
            raise ConfigurationError(
                "LLM_AUTH=entra requires an https Azure OpenAI or Foundry endpoint "
                "(*.openai.azure.com, *.services.ai.azure.com or *.cognitiveservices.azure.com)."
            )

    @classmethod
    def from_environment(cls) -> "LiveSettings":
        load_dotenv(".env", override=False)
        endpoint = os.environ.get("LLM_ENDPOINT", "")
        model = os.environ.get("LLM_MODEL", "")
        api_key = os.environ.get("LLM_API_KEY", "")
        auth = os.environ.get("LLM_AUTH", "").strip().lower() or "key"
        if not endpoint or not model or (auth == "key" and not api_key):
            raise ConfigurationError(
                "Set LLM_ENDPOINT, LLM_MODEL and either LLM_API_KEY or LLM_AUTH=entra "
                "in .env or the process environment. "
                "The workshop agent requires a real LLM; there is no offline fallback."
            )
        return cls(endpoint, model, api_key, auth)


def entra_token_provider(credential=None, scope: str = ENTRA_SCOPE) -> Callable[[], Awaitable[str]]:
    """Async bearer-token provider; the azure-identity policy caches and refreshes tokens."""
    try:
        from azure.identity import DefaultAzureCredential, get_bearer_token_provider
    except ImportError:
        raise ConfigurationError(
            'LLM_AUTH=entra requires azure-identity: pip install -e ".[research]"'
        ) from None
    if credential is None:
        # Uses managed identity (AZURE_CLIENT_ID) when deployed, or az/azd login locally.
        credential = DefaultAzureCredential(exclude_interactive_browser_credential=True)
    provider = get_bearer_token_provider(credential, scope)

    async def token() -> str:
        return await asyncio.to_thread(provider)

    return token
