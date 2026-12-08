"""Model endpoint settings shared by the research agent."""

import os
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from dotenv import load_dotenv


class ConfigurationError(Exception):
    code = "CONFIGURATION_ERROR"


@dataclass(frozen=True)
class LiveSettings:
    endpoint: str
    model: str
    api_key: str = field(repr=False)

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
        if not self.api_key.strip():
            raise ConfigurationError("Set LLM_API_KEY locally; never put it in a URL or commit it.")

    @classmethod
    def from_environment(cls) -> "LiveSettings":
        load_dotenv(".env", override=False)
        endpoint = os.environ.get("LLM_ENDPOINT", "")
        model = os.environ.get("LLM_MODEL", "")
        api_key = os.environ.get("LLM_API_KEY", "")
        if not endpoint or not model or not api_key:
            raise ConfigurationError(
                "Set LLM_ENDPOINT, LLM_MODEL and LLM_API_KEY in .env or the process environment. "
                "The workshop agent requires a real LLM; there is no offline fallback."
            )
        return cls(endpoint, model, api_key)
