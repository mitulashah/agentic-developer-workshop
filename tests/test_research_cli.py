import json

from workshop_lab.cli import main
from workshop_lab.research.models import ResearchAnswer, ResearchResult


def test_primary_source_commands_work_without_model_credentials(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    state = ["--state-dir", str(tmp_path)]
    assert main(["research", "status", *state]) == 0
    statuses = json.loads(capsys.readouterr().out)
    assert {item["source"] for item in statuses} == {
        "research",
        "snowflake",
        "rightangle",
        "weather",
        "financials",
        "ercot",
    }
    assert main(["research", "search", "snowflake", "gas", "--limit", "0", *state]) == 2
    assert "--limit" in json.loads(capsys.readouterr().err)["detail"]
    for key in ("LLM_ENDPOINT", "LLM_MODEL", "LLM_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    assert main(["research", "ask", "Research gas.", *state]) == 2
    assert "real LLM" in json.loads(capsys.readouterr().err)["detail"]


def test_feedback_curated_candidate_and_export_cli(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    trace_id = "0123456789abcdef0123456789abcdef"
    result = ResearchResult(
        question="Research gas.",
        answer=ResearchAnswer(
            summary="No evidence.", evidence_ids=[], limitations=["Unavailable."]
        ),
        evidence=[],
        sources=[],
        activity=[],
        trace_id=trace_id,
        model_verified=True,
    )
    runs = tmp_path / "runs"
    runs.mkdir()
    (runs / f"{trace_id}.json").write_text(result.model_dump_json(), encoding="utf-8")
    state = ["--state-dir", str(tmp_path)]
    assert (
        main(
            [
                "research",
                "feedback",
                trace_id,
                "--rating",
                "2",
                "--category",
                "wrong_source",
                "--expected",
                "Explain missing evidence.",
                *state,
            ]
        )
        == 0
    )
    feedback = json.loads(capsys.readouterr().out)
    assert (
        main(
            [
                "research",
                "curate",
                feedback["id"],
                "--require",
                "evidence",
                *state,
            ]
        )
        == 0
    )
    case = json.loads(capsys.readouterr().out)
    assert case["id"]
    assert (
        main(
            [
                "research",
                "candidate",
                "clear-limits",
                "--guidance",
                "Explain missing evidence.",
                "--retrieval-limit",
                "3",
                *state,
            ]
        )
        == 0
    )
    candidate = json.loads(capsys.readouterr().out)
    assert candidate["id"]
    for key in ("LLM_ENDPOINT", "LLM_MODEL", "LLM_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    assert main(["research", "compare", candidate["id"], *state]) == 2
    assert "real LLM" in json.loads(capsys.readouterr().err)["detail"]
    exported = tmp_path / "improvement-export.json"
    assert main(["research", "improvement-export", "--out", str(exported), *state]) == 0
    assert exported.exists()
    capsys.readouterr()
    assert (
        main(
            [
                "research",
                "promote",
                candidate["id"],
                "--comparison",
                "nonexistent",
                "--actor",
                "lab-reviewer",
                *state,
            ]
        )
        == 2
    )
    assert json.loads(capsys.readouterr().err)["error"]


def test_ui_launcher_is_loopback_noninteractive_and_disables_usage_tracking(tmp_path, monkeypatch):
    import workshop_lab.research.cli as module

    calls = []

    def launch(arguments, *, env):
        calls.append((arguments, env))
        return 0

    monkeypatch.setattr(module.subprocess, "call", launch)
    assert main(["research", "ui", "--state-dir", str(tmp_path), "--port", "8537"]) == 0
    arguments, environment = calls[0]
    assert "--server.address=127.0.0.1" in arguments
    assert "--server.headless=true" in arguments
    assert "--browser.gatherUsageStats=false" in arguments
    assert environment["RESEARCH_STATE_DIR"] == str(tmp_path.resolve())
