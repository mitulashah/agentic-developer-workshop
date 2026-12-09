"""Offline checks for the one-off AI Search setup script (deploy/search_setup.py)."""

import importlib.util
import json
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("search_setup", ROOT / "deploy" / "search_setup.py")
search_setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(search_setup)

ENV = {
    "RESEARCH_SEARCH_ENDPOINT": "https://demo.search.windows.net",
    "RESEARCH_SEARCH_STORAGE_RESOURCE_ID": (
        "/subscriptions/0000/resourceGroups/rg/providers/Microsoft.Storage/"
        "storageAccounts/demostore"
    ),
    "RESEARCH_SEARCH_EMBEDDING_URL": "https://apim-demo.azure-api.net/embed",
    "RESEARCH_SEARCH_EMBEDDING_AUTH_RESOURCE_ID": "api://11111111-2222-3333-4444-555555555555",
    "RESEARCH_SEARCH_EMBEDDING_DIMENSIONS": "1536",
    "RESEARCH_SEARCH_AI_SERVICES_URL": "https://demo-ai.cognitiveservices.azure.com/",
}


def _run(argv, capsys, responses=None, environ=ENV):
    calls = []

    def respond(request):
        calls.append((request.method, request.url.path))
        status, body = (responses or {}).get((request.method, request.url.path), (204, None))
        return httpx.Response(status, json=body) if body is not None else httpx.Response(status)

    code = search_setup.main(
        argv,
        environ=environ,
        token_provider=lambda scope: "token",
        transport=httpx.MockTransport(respond),
    )
    out, err = capsys.readouterr()
    return code, calls, out, err


def test_dry_run_prints_and_writes_definitions_without_calling_azure(tmp_path, capsys):
    code, calls, out, _ = _run(
        ["create", "--dry-run", "--out", str(tmp_path), "--index", "custom-index"], capsys
    )
    assert code == 0 and calls == []
    plan = json.loads(out)
    assert [step["path"].split("(")[0] for step in plan] == [
        "/datasources",
        "/indexes",
        "/skillsets",
        "/indexers",
        "/knowledgesources",
        "/knowledgebases",
    ]
    assert plan[1]["body"]["name"] == "custom-index"
    assert plan[2]["body"]["indexProjections"]["selectors"][0]["targetIndexName"] == (
        "custom-index"
    )
    assert (tmp_path / "indexes-custom-index.json").is_file()
    assert len(list(tmp_path.glob("*.json"))) == 6


def test_settings_precedence_is_flag_then_environment_then_env_file(tmp_path):
    env_file = tmp_path / "search.env"
    env_file.write_text("RESEARCH_SEARCH_INDEX=from-file\nRESEARCH_SEARCH_INDEXER=file-indexer\n")
    args = search_setup.parse(["status", "--env-file", str(env_file), "--skillset", "from-flag"])
    settings = search_setup.settings(args, {"RESEARCH_SEARCH_INDEX": "from-env"})
    assert settings["RESEARCH_SEARCH_INDEX"] == "from-env"
    assert settings["RESEARCH_SEARCH_INDEXER"] == "file-indexer"
    assert settings["RESEARCH_SEARCH_SKILLSET"] == "from-flag"


def test_create_can_skip_knowledge_base_and_rerun_with_reset(capsys):
    code, calls, out, _ = _run(["create", "--skip-knowledge-base"], capsys)
    assert code == 0 and all(method == "PUT" for method, _ in calls)
    assert [path.split("(")[0] for _, path in calls][-1] == "/knowledgesources"
    assert "knowledge_base" not in json.loads(out)
    code, calls, _, _ = _run(["run", "--reset"], capsys)
    assert calls == [
        ("POST", "/indexers('research-indexer')/reset"),
        ("POST", "/indexers('research-indexer')/run"),
    ]


def test_status_reports_indexer_and_chunk_count(capsys):
    responses = {
        ("GET", "/indexers('research-indexer')/status"): (
            200,
            {"status": "running", "lastResult": {"status": "success", "itemsProcessed": 3}},
        ),
        ("GET", "/indexes('research-index')/stats"): (200, {"documentCount": 42}),
    }
    code, _, out, _ = _run(["status"], capsys, responses)
    result = json.loads(out)
    assert code == 0 and result["last_run"] == "success" and result["chunks"] == 42


def test_delete_needs_confirmation_and_runs_in_reverse_order(capsys):
    code, calls, _, err = _run(["delete"], capsys)
    assert code == 2 and calls == [] and "--yes" in err
    responses = {("DELETE", "/knowledgebases('research-kb')"): (404, {"error": {}})}
    code, calls, out, _ = _run(
        ["delete", "--yes"],
        capsys,
        responses,
        environ={"RESEARCH_SEARCH_ENDPOINT": ENV["RESEARCH_SEARCH_ENDPOINT"]},
    )
    assert code == 0
    assert [path.split("(")[0] for _, path in calls] == [
        "/knowledgebases",
        "/knowledgesources",
        "/indexers",
        "/skillsets",
        "/indexes",
        "/datasources",
    ]
    assert json.loads(out)["/knowledgebases('research-kb')"] == "not found"


def test_failures_include_azure_message_and_exit_nonzero(capsys):
    responses = {
        ("PUT", "/indexes('research-index')"): (
            400,
            {"error": {"message": "Existing field 'content_vector' cannot be changed."}},
        )
    }
    code, calls, _, err = _run(["create"], capsys, responses)
    assert code == 2 and len(calls) == 2
    assert "HTTP 400" in err and "content_vector" in err


def test_upload_rejects_non_pdf(tmp_path, capsys):
    text = tmp_path / "notes.txt"
    text.write_text("x")
    code, calls, _, err = _run(["upload", str(text)], capsys)
    assert code == 2 and calls == [] and "not a PDF" in err
