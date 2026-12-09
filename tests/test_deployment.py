"""Default deployment must never select UI hosting."""

import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_root_deployment_contains_only_foundry_project_and_agents():
    manifest = (ROOT / "azure.yaml").read_text(encoding="utf-8")
    hosts = re.findall(r"^    host: (.+)$", manifest, re.MULTILINE)
    assert hosts.count("azure.ai.project") == 1
    assert hosts.count("azure.ai.agent") == 3
    assert len(hosts) == 4
    assert not re.search(r"^  \S*-ui:", manifest, re.MULTILINE)
    assert "ui.py down" in manifest
    assert not re.search(r"^      PORT:", manifest, re.MULTILINE)
    assert "RESEARCH_STATE_DIR: /app/state" in manifest
    bicep = (ROOT / "infra" / "main.bicep").read_text(encoding="utf-8")
    assert "modules/apps.bicep" not in bicep
    assert "Microsoft.App/" not in bicep
    assert "output AZURE_LOCATION" not in bicep
    parameters = json.loads((ROOT / "infra" / "main.parameters.json").read_text())
    assert not any("Ui" in name for name in parameters["parameters"])


@pytest.mark.parametrize("track", ["contracts", "finance"])
def test_deployed_prompt_definitions_match_python_agent_contract(track):
    module = importlib.import_module(f"workshop_lab.{track}.agent")
    definition = json.loads((ROOT / "deploy" / "agents" / f"{track}.json").read_text())
    assert definition["instructions"] == module.INSTRUCTIONS
    assert definition["text"]["format"]["schema"] == module.RESPONSE_SCHEMA
    assert definition["text"]["format"]["strict"] is True
    assert definition["name"] == module.DEFAULT_AGENT_NAME


def load_ui_script():
    spec = importlib.util.spec_from_file_location("optional_ui_deploy", ROOT / "deploy" / "ui.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_optional_ui_deploy_copies_only_allowlisted_values(tmp_path, monkeypatch):
    script = load_ui_script()
    monkeypatch.setattr(script, "UI", tmp_path)
    monkeypatch.setattr("sys.argv", ["ui.py", "research"])
    calls = []

    def azd(*args, **kwargs):
        calls.append((args, kwargs))
        if args[:2] == ("env", "get-values"):
            return json.dumps(
                {
                    "AZURE_ENV_NAME": "test",
                    "AZURE_SUBSCRIPTION_ID": "sub",
                    "AZURE_LOCATION": "eastus2",
                    "AZURE_AI_PROJECT_ID": "project-id",
                    "FOUNDRY_AGENT_NAME": "research-agent",
                    "LLM_API_KEY": "must-not-copy",
                }
            )
        return ""

    monkeypatch.setattr(script, "azd", azd)
    script.main()
    assert any(args[:2] == ("deploy", "research-ui") for args, _ in calls)
    assert any(args[:3] == ("env", "set", "DEPLOY_RESEARCH_UI") for args, _ in calls)
    assert "must-not-copy" not in str(calls)
    assert any("test-ui" in args for args, _ in calls)


def test_optional_ui_cleanup_only_targets_existing_companion(tmp_path, monkeypatch):
    script = load_ui_script()
    monkeypatch.setattr(script, "UI", tmp_path)
    monkeypatch.setattr("sys.argv", ["ui.py", "down"])
    calls = []

    def azd(*args, **kwargs):
        calls.append((args, kwargs))
        return json.dumps({"AZURE_ENV_NAME": "test"})

    monkeypatch.setattr(script, "azd", azd)
    script.main()
    assert len(calls) == 1
    folder = tmp_path / ".azure" / "test-ui"
    folder.mkdir(parents=True)
    (folder / ".env").touch()
    script.main()
    assert calls[-1][0] == ("down", "--environment", "test-ui")
    assert calls[-1][1]["cwd"] == tmp_path
