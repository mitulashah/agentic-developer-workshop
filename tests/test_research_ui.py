from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest

from workshop_lab.research import ui
from workshop_lab.research.models import (
    Evidence,
    ResearchAnswer,
    ResearchError,
    ResearchResult,
    SourceStatus,
    ToolActivity,
)


@pytest.mark.parametrize("name", ["../secret.pdf", r"..\secret.pdf", r"C:\secret.pdf", "data.txt"])
def test_upload_rejects_untrusted_names(tmp_path, name):
    with pytest.raises(ResearchError, match="PDF filename"):
        ui.save_pdf(tmp_path, name, b"%PDF-1.7\n")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "content",
    [b"", b"not a PDF", b"%PDF-" + b"x" * ui.MAX_PDF_BYTES],
    ids=["empty", "invalid-header", "oversized"],
)
def test_upload_rejects_empty_invalid_and_oversized_files(tmp_path, content):
    with pytest.raises(ResearchError):
        ui.save_pdf(tmp_path, "research.pdf", content)
    assert not list(tmp_path.iterdir())


def test_upload_saves_inside_documents_without_overwriting(tmp_path):
    content = b"%PDF-1.7\nsynthetic"
    first = ui.save_pdf(tmp_path, "Gulf demand.PDF", content)
    second = ui.save_pdf(tmp_path, "Gulf demand.PDF", content)
    assert first != second
    assert first.parent == tmp_path / "documents"
    assert first.read_bytes() == content == second.read_bytes()


def test_errors_redact_keys_and_configured_headers(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "test-private-key")
    monkeypatch.setenv("RESEARCH_HTTP_HEADERS", '{"x-account": "sensitive-account"}')
    error = ResearchError("test-private-key sensitive-account Bearer unconfigured-secret")
    assert ui.error_message(error) == "[redacted] [redacted] Bearer [redacted]"
    assert "test-private-key" not in ui.error_message(ValueError("test-private-key"))
    monkeypatch.setenv("LLM_API_KEY", 'key-with-"quote')
    assert ui.safe_json({"nested": ['key-with-"quote']}) == {"nested": ["[redacted]"]}


def test_evidence_freshness_preserves_both_timestamps_and_future_warning():
    now = datetime.now(timezone.utc)
    item = Evidence(
        id="e1",
        source="weather",
        provider="synthetic weather",
        mode="simulated",
        observed_at=now - timedelta(hours=2),
        retrieved_at=now,
        citation="fixture:weather",
        text="Synthetic demand estimate.",
    )
    row = ui.evidence_rows([item], now)[0]
    assert row["Age"] == "2.0 hours"
    assert row["Observed at"] != row["Retrieved at"]
    assert row["Mode"] == "simulated"
    future = item.model_copy(update={"observed_at": now + timedelta(hours=1)})
    assert "Future timestamp" in ui.evidence_rows([future], now)[0]["Age"]


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_STATE_DIR", str(tmp_path))
    for name in ui.LLM_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    status = SourceStatus(
        source="weather",
        provider="Synthetic weather",
        mode="simulated",
        available=True,
        detail="Public synthetic fixture",
    )
    registry = SimpleNamespace(statuses=lambda: [status], search=Mock(return_value=[]))
    monkeypatch.setattr(ui, "registry_for", lambda path: registry)
    monkeypatch.setattr(ui, "configure_tracing", lambda path: None)
    return AppTest.from_string(
        "from workshop_lab.research.ui import main\nmain()", default_timeout=20
    )


def button(app, label):
    return next(item for item in app.button if item.label == label)


def test_entra_mode_needs_no_api_key(monkeypatch):
    monkeypatch.setenv("LLM_ENDPOINT", "https://demo.openai.azure.com/openai/v1/")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_AUTH", raising=False)
    assert ui.missing_model_settings() == ["LLM_API_KEY"]
    monkeypatch.setenv("LLM_AUTH", "entra")
    assert ui.missing_model_settings() == []


def test_missing_model_only_disables_chat_and_live_eval(app, monkeypatch):
    evaluate = Mock(return_value={"passed": True, "model_verified": False})
    monkeypatch.setattr(ui, "run_evaluation", evaluate)
    app.run()
    assert not app.exception
    assert app.chat_input[0].disabled
    assert app.checkbox(key="live_evaluation").disabled
    assert [tab.label for tab in app.tabs] == ["Research", "Sources"]
    assert not button(app, "Search").disabled
    assert not button(app, "Run evaluation").disabled
    assert len(app.file_uploader) == 1
    button(app, "Run evaluation").click().run()
    assert not app.exception
    assert evaluate.call_args.kwargs["live"] is False
    assert not app.json


def test_chat_renders_grounded_answer_activity_and_retains_history(app, monkeypatch):
    for name in ui.LLM_VARIABLES:
        monkeypatch.setenv(name, "synthetic-configured-value")
    now = datetime.now(timezone.utc)
    result = ResearchResult(
        question="Why is demand changing?",
        answer=ResearchAnswer(
            summary="Synthetic weather raises demand.",
            evidence_ids=["e1"],
            limitations=["Not a forecast."],
        ),
        evidence=[
            Evidence(
                id="e1",
                source="weather",
                provider="Synthetic weather",
                mode="simulated",
                observed_at=now,
                citation="fixture:weather",
                text="A synthetic cold front.",
            )
        ],
        sources=[],
        activity=[
            ToolActivity(
                tool="search_weather", source="weather", evidence_ids=["e1"], elapsed_ms=2.0
            )
        ],
        trace_id="trace-123",
        model_verified=True,
    )
    ask = Mock(return_value=result)
    monkeypatch.setattr(ui, "ask_research", ask)
    app.run()
    app.chat_input[0].set_value(result.question).run()
    assert not app.exception
    assert any("trace-123" in item.value for item in app.caption)
    assert any(item.value == "fixture:weather" for item in app.text)
    assert any("Not a forecast." in item.value for item in app.markdown)
    assert len(app.dataframe) >= 2
    assert any(button.label == "Submit" for button in app.button)
    app.run()
    assert not app.exception and ask.call_count == 1


def test_hosted_chat_chains_resets_and_keeps_tools_local(app, monkeypatch):
    monkeypatch.setenv("RESEARCH_AGENT_MODE", "hosted")
    monkeypatch.setenv("FOUNDRY_PROJECT_ENDPOINT", "https://synthetic.example/api/projects/demo")
    monkeypatch.setenv("FOUNDRY_AGENT_NAME", "research")
    result = ResearchResult(
        question="Question",
        answer=ResearchAnswer(summary="No evidence available.", evidence_ids=[], limitations=[]),
        evidence=[],
        sources=[],
        activity=[],
        trace_id="hosted-trace",
        model_verified=True,
    )
    hosted = Mock(return_value={**result.model_dump(mode="json"), "response_id": "resp_1"})
    local = Mock(side_effect=AssertionError("Local agent must not run"))
    monkeypatch.setattr(ui, "ask_hosted", hosted)
    monkeypatch.setattr(ui, "ask_research", local)
    app.run()
    assert not app.chat_input[0].disabled
    assert any("Foundry hosted" in item.value for item in app.caption)
    assert any("not uploaded" in item.value for item in app.caption)
    app.chat_input[0].set_value("Question").run()
    hosted.assert_called_once_with("Question", None)
    assert not any(item.label == "Submit" for item in app.button)
    app.chat_input[0].set_value("Follow up").run()
    assert hosted.call_args.args == ("Follow up", "resp_1")
    button(app, "New conversation").click().run()
    assert "hosted_response_id" not in app.session_state
    app.chat_input[0].set_value("New question").run()
    assert hosted.call_args.args == ("New question", None)
    monkeypatch.setenv("FOUNDRY_AGENT_NAME", "other-agent")
    app.run()
    assert app.session_state["research_history"] == []
    assert "hosted_response_id" not in app.session_state
    local.assert_not_called()
    assert not app.exception


def test_hosted_failure_displays_error_without_falling_back(app, monkeypatch):
    monkeypatch.setenv("RESEARCH_AGENT_MODE", "hosted")
    monkeypatch.setenv("FOUNDRY_PROJECT_ENDPOINT", "https://synthetic.example")
    monkeypatch.setenv("FOUNDRY_AGENT_NAME", "research")
    monkeypatch.setattr(
        ui, "ask_hosted", Mock(side_effect=ResearchError("Access denied: Azure AI User required."))
    )
    local = Mock()
    monkeypatch.setattr(ui, "ask_research", local)
    app.run()
    app.chat_input[0].set_value("Question").run()
    assert any("Azure AI User" in item.value for item in app.error)
    assert app.session_state["research_history"] == []
    assert "hosted_response_id" not in app.session_state
    local.assert_not_called()


def test_failed_evaluation_clears_previous_result_and_redacts_error(app, monkeypatch):
    evaluate = Mock(return_value={"passed": True})
    monkeypatch.setattr(ui, "run_evaluation", evaluate)
    app.run()
    button(app, "Run evaluation").click().run()
    monkeypatch.setenv("LLM_API_KEY", "sensitive-value")
    evaluate.side_effect = ResearchError("Failed with sensitive-value")
    button(app, "Run evaluation").click().run()
    assert not app.exception
    assert any(item.value == "Failed with [redacted]" for item in app.error)
    assert "evaluation_report" not in app.session_state


def test_removing_model_configuration_restores_control_evaluation(app, monkeypatch):
    for name in ui.LLM_VARIABLES:
        monkeypatch.setenv(name, "synthetic-configured-value")
    evaluate = Mock(return_value={"passed": True})
    monkeypatch.setattr(ui, "run_evaluation", evaluate)
    app.run()
    app.checkbox(key="live_evaluation").check().run()
    monkeypatch.delenv("LLM_MODEL")
    app.run()
    assert not app.checkbox(key="live_evaluation").value
    button(app, "Run evaluation").click().run()
    assert not app.exception
    assert evaluate.call_args.kwargs["live"] is False


def test_source_search_failure_removes_stale_evidence(app, monkeypatch):
    registry = SimpleNamespace(
        statuses=lambda: [
            SourceStatus(
                source="weather",
                provider="Synthetic",
                mode="simulated",
                available=True,
                detail="Fixture",
            )
        ],
        search=Mock(return_value=[]),
    )
    monkeypatch.setattr(ui, "registry_for", lambda path: registry)
    app.run()
    next(item for item in app.text_input if item.label == "Search evidence").set_value("demand")
    button(app, "Search").click().run()
    assert "source_evidence" in app.session_state
    registry.search.side_effect = ResearchError("Weather source unavailable")
    button(app, "Search").click().run()
    assert not app.exception
    assert "source_evidence" not in app.session_state
    assert any(item.value == "Weather source unavailable" for item in app.error)


def test_standalone_streamlit_entrypoint_uses_research_state(tmp_path, monkeypatch):
    from workshop_lab.research import telemetry

    monkeypatch.setenv("RESEARCH_STATE_DIR", str(tmp_path))
    monkeypatch.setattr(telemetry, "configure_telemetry", lambda path: None)
    for name in ui.LLM_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    for source in ("RESEARCH", "SNOWFLAKE", "RIGHTANGLE", "WEATHER", "FINANCIALS", "ERCOT"):
        monkeypatch.setenv(f"RESEARCH_{source}_MODE", "simulated")
    app = AppTest.from_file(ui.__file__, default_timeout=20).run()
    assert not app.exception
    assert app.chat_input[0].disabled
    assert (tmp_path / "research.sqlite").is_file()
    assert not (tmp_path / "position.sqlite").exists()
    assert not button(app, "Run evaluation").disabled


def test_source_rows_keep_provenance_and_only_concise_availability_errors(monkeypatch):
    monkeypatch.setenv("RESEARCH_API_KEY", "sensitive-key")
    statuses = [
        SourceStatus(
            source="research",
            provider="Local documents",
            mode="simulated",
            available=True,
            detail="Actual uploaded text; lexical retrieval, no OCR or embeddings. Implementation.",
        ),
        SourceStatus(
            source="ercot",
            provider="ERCOT",
            mode="live",
            available=False,
            detail="Live ERCOT is unavailable: no endpoint is implemented. Configure simulated.",
        ),
        SourceStatus(
            source="weather",
            provider="Open-Meteo",
            mode="live",
            available=False,
            detail="Request failed for sensitive-key; no fallback.",
        ),
    ]
    rows = ui.source_rows(statuses)
    assert rows[0] == {
        "source": "research",
        "provider": "Local documents",
        "mode": "simulated",
        "available": True,
        "error": "",
    }
    assert rows[1]["error"] == "Live ERCOT is unavailable"
    assert rows[2]["error"] == "Request failed for [redacted]"
    assert all("detail" not in row for row in rows)


def test_empty_workbench_has_concise_copy_without_internal_notes(app, monkeypatch):
    for name in ui.LLM_VARIABLES:
        monkeypatch.setenv(name, "synthetic-configured-value")
    app.run()
    assert not app.exception
    assert app.chat_input[0].placeholder == "Ask a research question"
    assert [item.value for item in app.caption] == ["Agent: local · runs on this machine"]
    assert not app.warning
    displayed = " ".join(
        item.value for kind in (app.info, app.caption, app.markdown) for item in kind
    )
    for removed in (
        "Research workbench",
        "agent hosting",
        "not authentication",
        "not a live-model",
        "curated by a human",
        "never promotes",
        "trade execution",
        "such as:",
    ):
        assert removed not in displayed


def test_evaluation_shows_counts_and_failed_cases_not_raw_json(app, monkeypatch):
    report = {
        "passed": 1,
        "total": 2,
        "all_passed": False,
        "controls": [
            {"id": "ok", "passed": True, "score": 1.0, "minimum_score": 1.0, "metrics": {}},
            {
                "id": "stale",
                "passed": False,
                "score": 0.5,
                "minimum_score": 1.0,
                "metrics": {"stale_disclosed": True, "future_disclosed": False},
            },
        ],
        "live_cases": [],
    }
    monkeypatch.setattr(ui, "run_evaluation", Mock(return_value=report))
    app.run()
    button(app, "Run evaluation").click().run()
    assert not app.exception and not app.json
    assert any(item.value == "1/2 cases passed" for item in app.error)
    assert ui.evaluation_rows(report) == [
        {"Case": "stale", "Score": "0.50 / 1.00", "Failed checks": "future_disclosed"}
    ]


def test_evaluation_displays_incompatible_case_without_a_score():
    assert ui.evaluation_rows(
        {
            "live_cases": [
                {
                    "id": "gas",
                    "passed": False,
                    "score": None,
                    "minimum_score": 3,
                    "compatibility": {
                        "compatible": False,
                        "reasons": ["rightangle uses live data"],
                    },
                }
            ]
        }
    ) == [
        {
            "Case": "gas",
            "Score": "Not scored",
            "Failed checks": "incompatible, rightangle uses live data",
        }
    ]


def test_report_an_issue_records_feedback_for_the_answer_trace(tmp_path, monkeypatch):
    feedback = Mock(return_value={"id": "feedback-1"})
    monkeypatch.setattr(ui, "improvement_for", lambda path: SimpleNamespace(feedback=feedback))
    result = ResearchResult(
        question="Q",
        answer=ResearchAnswer(summary="A", evidence_ids=[], limitations=[]),
        evidence=[],
        sources=[],
        activity=[],
        trace_id="trace-xyz",
        model_verified=True,
    )
    monkeypatch.setattr(ui, "_test_result", result, raising=False)
    app = AppTest.from_string(
        "from pathlib import Path\n"
        "from workshop_lab.research import ui\n"
        f"ui.render_result(ui._test_result, Path({str(tmp_path)!r}))",
        default_timeout=20,
    ).run()
    button(app, "Submit").click().run()
    assert not feedback.called
    assert any(item.value == "Describe the expected answer." for item in app.error)
    next(item for item in app.text_area if item.label == "Expected answer").set_value("Cite it.")
    button(app, "Submit").click().run()
    assert not app.exception
    feedback.assert_called_once_with("trace-xyz", 2, "wrong_source", "Cite it.", "")
    assert any("feedback-1" in item.value for item in app.success)
