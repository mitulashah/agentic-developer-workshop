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


def test_missing_environment_is_a_configuration_error(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for name in ("LLM_ENDPOINT", "LLM_MODEL", "LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(ConfigurationError):
        LiveSettings.from_environment()


@pytest.mark.parametrize("argv", [[], ["position", "POS-GAS-1001"]])
def test_root_cli_rejects_unknown_commands(argv, capsys):
    from workshop_lab.cli import main

    with pytest.raises(SystemExit) as raised:
        main(argv)
    assert raised.value.code == 2
