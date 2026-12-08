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
        "https://demo.cognitiveservices.azure.com/openai/v1/",
    ],
)
def test_entra_auth_accepts_azure_endpoints_without_a_key(endpoint):
    assert LiveSettings(endpoint, "test-model", auth="entra").auth == "entra"


@pytest.mark.parametrize(
    ("endpoint", "key", "auth"),
    [
        ("https://approved-gateway.example/v1/", "", "entra"),
        ("https://openai.azure.com.example/v1/", "", "entra"),
        ("http://localhost:11434/v1/", "", "entra"),
        ("https://demo.openai.azure.com/openai/v1/", "synthetic-test-key", "entra"),
        ("https://demo.openai.azure.com/openai/v1/", "synthetic-test-key", "managed"),
        ("https://demo.openai.azure.com/openai/v1/", "", "key"),
    ],
)
def test_entra_auth_rejects_non_azure_hosts_and_ambiguous_settings(endpoint, key, auth):
    with pytest.raises(ConfigurationError):
        LiveSettings(endpoint, "test-model", key, auth)


def test_entra_environment_needs_no_key(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LLM_ENDPOINT", "https://demo.openai.azure.com/openai/v1/")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_AUTH", "Entra")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert LiveSettings.from_environment().auth == "entra"


def test_token_provider_requests_the_ai_azure_scope():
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

    provider = entra_token_provider(Credential())
    assert asyncio.run(provider()) == "synthetic-token"
    assert asyncio.run(provider()) == "synthetic-token"
    assert scopes == [("https://ai.azure.com/.default",)]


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
