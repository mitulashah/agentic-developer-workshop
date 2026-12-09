import pytest

from workshop_lab.settings import ConfigurationError, LiveSettings


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://remote.example/v1/",
        "https://llm.example/chat/completions",
        "https://user:password@llm.example/v1/",
        "https://llm.example:bad/v1/",
        "https://llm.example/v1/?key=secret",
        "https://llm.example/v1/#fragment",
        "https://demo.services.ai.azure.com/api/projects/lab",
    ],
)
def test_endpoint_rejects_insecure_or_wrong_protocol_urls(endpoint):
    with pytest.raises(ConfigurationError):
        LiveSettings(endpoint, "test-model", "synthetic-test-key")


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://demo.openai.azure.com/openai/v1/",
        "https://demo.services.ai.azure.com/openai/v1/",
        "https://approved-gateway.example/v1/",
        "http://localhost:11434/v1/",
    ],
)
def test_compatible_endpoint_is_accepted_and_key_is_not_in_repr(endpoint):
    settings = LiveSettings(endpoint, "test-model", "synthetic-test-key")
    assert settings.endpoint == endpoint
    assert "synthetic-test-key" not in repr(settings)


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://demo.openai.azure.com/openai/v1/",
        "https://demo.services.ai.azure.com/openai/v1/",
        "https://apim-lab.azure-api.net/openai/v1/",
        "https://approved-gateway.example/v1/",
    ],
)
def test_entra_auth_accepts_any_https_endpoint_including_gateways(endpoint):
    assert LiveSettings(endpoint, "test-model", auth="entra").auth == "entra"


@pytest.mark.parametrize(
    ("endpoint", "key", "auth", "header"),
    [
        ("http://localhost:11434/v1/", "", "entra", ""),
        ("https://demo.openai.azure.com/openai/v1/", "synthetic-test-key", "entra", ""),
        ("https://demo.openai.azure.com/openai/v1/", "", "entra", "Ocp-Apim-Subscription-Key"),
        ("https://demo.openai.azure.com/openai/v1/", "synthetic-test-key", "managed", ""),
        ("https://demo.openai.azure.com/openai/v1/", "", "key", ""),
        ("https://gw.example/v1/", "synthetic-test-key", "key", "Bad Header"),
        ("https://gw.example/v1/", "synthetic-test-key", "key", "Host"),
    ],
)
def test_ambiguous_or_invalid_auth_settings_are_rejected(endpoint, key, auth, header):
    with pytest.raises(ConfigurationError):
        LiveSettings(endpoint, "test-model", key, auth, header)


def test_gateway_key_header_replaces_bearer_and_redirects_stay_off():
    import asyncio

    import httpx
    from openai import AsyncOpenAI

    from workshop_lab.research.agent import model_api_key, model_http_client

    settings = LiveSettings(
        "https://apim-lab.azure-api.net/openai/v1/",
        "test-model",
        "synthetic-test-key",
        api_key_header="Ocp-Apim-Subscription-Key",
    )
    seen = []

    def handler(request):
        seen.append(request.headers)
        return httpx.Response(307, headers={"location": "https://elsewhere.example/v1/"})

    configured = model_http_client(settings)
    assert configured.follow_redirects is False

    async def call():
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler), auth=configured.auth)
        async with AsyncOpenAI(
            base_url=settings.endpoint,
            api_key=model_api_key(settings),
            max_retries=0,
            http_client=client,
        ) as openai:
            with pytest.raises(Exception):
                await openai.chat.completions.create(model="test-model", messages=[])

    asyncio.run(call())
    assert len(seen) == 1
    assert seen[0]["Ocp-Apim-Subscription-Key"] == "synthetic-test-key"
    assert "authorization" not in seen[0]
    default = LiveSettings("https://gw.example/v1/", "test-model", "synthetic-test-key")
    assert model_api_key(default) == "synthetic-test-key"
    assert model_http_client(default).auth is None


@pytest.mark.parametrize(
    ("scope", "expected"),
    [
        (None, "https://ai.azure.com/.default"),
        ("", "https://ai.azure.com/.default"),
        ("  ", "https://ai.azure.com/.default"),
        (
            " https://cognitiveservices.azure.com/.default ",
            "https://cognitiveservices.azure.com/.default",
        ),
        ("api://Workshop-Gateway/.default", "api://Workshop-Gateway/.default"),
    ],
)
def test_entra_environment_needs_no_key(monkeypatch, tmp_path, scope, expected):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LLM_ENDPOINT", "https://demo.openai.azure.com/openai/v1/")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_AUTH", "Entra")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_API_KEY_HEADER", raising=False)
    monkeypatch.delenv("LLM_API", raising=False)
    if scope is None:
        monkeypatch.delenv("LLM_ENTRA_SCOPE", raising=False)
    else:
        monkeypatch.setenv("LLM_ENTRA_SCOPE", scope)
    settings = LiveSettings.from_environment()
    assert settings.auth == "entra"
    assert settings.entra_scope == expected
    assert settings.api == "chat"


@pytest.mark.parametrize("scope", ["", " ", "scope-one scope-two", "scope\nother"])
def test_entra_rejects_empty_or_multiple_scopes(scope):
    with pytest.raises(ConfigurationError, match="LLM_ENTRA_SCOPE"):
        LiveSettings("https://llm.example/v1/", "test-model", auth="entra", entra_scope=scope)


@pytest.mark.parametrize(
    "scope", ["https://ai.azure.com/.default", "https://cognitiveservices.azure.com/.default"]
)
def test_token_provider_requests_the_configured_scope(scope):
    import asyncio

    from azure.core.credentials import AccessToken

    from workshop_lab.settings import entra_token_provider

    scopes = []

    class Credential:
        def get_token(self, *requested, **kwargs):
            scopes.append(requested)
            return AccessToken("synthetic-token", 4102444800)

        def get_token_info(self, *requested, options=None):
            from azure.core.credentials import AccessTokenInfo

            scopes.append(requested)
            return AccessTokenInfo("synthetic-token", 4102444800)

    provider = entra_token_provider(Credential(), scope=scope)
    assert asyncio.run(provider()) == "synthetic-token"
    assert asyncio.run(provider()) == "synthetic-token"
    assert scopes == [(scope,)]


def test_model_token_providers_are_cached_per_scope_and_unused_with_keys(monkeypatch):
    import workshop_lab.research.agent as module

    scopes = []

    def provider(*, scope):
        scopes.append(scope)

        async def token():
            return f"token-for:{scope}"

        return token

    monkeypatch.setattr(module, "entra_token_provider", provider)
    monkeypatch.setattr(module, "_TOKEN_PROVIDERS", {})
    default = LiveSettings("https://llm.example/v1/", "test-model", auth="entra")
    custom = LiveSettings(
        "https://llm.example/v1/",
        "test-model",
        auth="entra",
        entra_scope="api://workshop-gateway/.default",
    )
    default_provider = module.model_api_key(default)
    custom_provider = module.model_api_key(custom)
    assert default_provider is not custom_provider
    assert module.model_api_key(default) is default_provider
    assert module.model_api_key(custom) is custom_provider
    key = LiveSettings(
        "https://llm.example/v1/", "test-model", "test-key", entra_scope=custom.entra_scope
    )
    assert module.model_api_key(key) == "test-key"
    assert scopes == [default.entra_scope, custom.entra_scope]


def test_missing_environment_is_a_configuration_error(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for name in ("LLM_ENDPOINT", "LLM_MODEL", "LLM_API_KEY", "LLM_AUTH"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(ConfigurationError):
        LiveSettings.from_environment()


@pytest.mark.parametrize("argv", [[], ["position", "POS-GAS-1001"]])
def test_root_cli_rejects_unknown_commands(argv, capsys):
    from workshop_lab.cli import main

    with pytest.raises(SystemExit) as raised:
        main(argv)
    assert raised.value.code == 2


def test_model_api_and_reasoning_effort_settings(monkeypatch, tmp_path):
    from workshop_lab.settings import ConfigurationError, LiveSettings

    endpoint = "https://gw.example/v1/"
    default = LiveSettings(endpoint, "test-model", "synthetic-test-key")
    assert (default.api, default.reasoning_effort) == ("chat", "")
    with pytest.raises(ConfigurationError, match="LLM_API"):
        LiveSettings(endpoint, "test-model", "synthetic-test-key", api="assistants")
    with pytest.raises(ConfigurationError, match="LLM_REASONING_EFFORT"):
        LiveSettings(endpoint, "test-model", "synthetic-test-key", reasoning_effort="max")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LLM_ENDPOINT", endpoint)
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_API_KEY", "synthetic-test-key")
    monkeypatch.setenv("LLM_API", " Responses ")
    monkeypatch.setenv("LLM_REASONING_EFFORT", "LOW")
    settings = LiveSettings.from_environment()
    assert (settings.api, settings.reasoning_effort) == ("responses", "low")
