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


def test_missing_model_only_disables_chat_and_live_eval(app, monkeypatch):
    evaluate = Mock(return_value={"passed": True, "model_verified": False})
    monkeypatch.setattr(ui, "run_evaluation", evaluate)
    app.run()
    assert not app.exception
    assert app.chat_input[0].disabled
    assert app.checkbox(key="live_evaluation").disabled
    assert not button(app, "Search source").disabled
    assert not button(app, "Run evaluation").disabled
    assert len(app.file_uploader) == 1
    button(app, "Run evaluation").click().run()
    assert not app.exception
    assert evaluate.call_args.kwargs["live"] is False
    assert any('"requested_mode": "control"' in item.value for item in app.json)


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
    assert len(app.dataframe) >= 3
    app.run()
    assert not app.exception and ask.call_count == 1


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
    button(app, "Search source").click().run()
    assert "source_evidence" in app.session_state
    registry.search.side_effect = ResearchError("Weather source unavailable")
    button(app, "Search source").click().run()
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


@pytest.fixture
def improvement_app(tmp_path, monkeypatch):
    for name in ui.LLM_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    store = SimpleNamespace(
        status=Mock(return_value={"active": {"id": "baseline"}, "runs": []}),
        feedback=Mock(return_value={"id": "feedback-1"}),
        curate=Mock(return_value={"id": "case-1"}),
        candidate=Mock(return_value={"id": "candidate-1"}),
        compare=Mock(),
        promote=Mock(return_value={"id": "promotion-1"}),
        rollback=Mock(return_value={"id": "rollback-1"}),
        export=Mock(return_value={"schema_version": "1.0"}),
    )
    monkeypatch.setattr(ui, "improvement_for", lambda path: store)
    app = AppTest.from_string(
        "from pathlib import Path\n"
        "from workshop_lab.research.ui import improvement_viewer\n"
        f"improvement_viewer(Path({str(tmp_path)!r}))",
        default_timeout=20,
    ).run()
    return app, store


def set_input(app, label, value):
    next(item for item in app.text_input if item.label == label).set_value(value)


def set_area(app, label, value):
    next(item for item in app.text_area if item.label == label).set_value(value)


def test_improvement_feedback_and_curated_terms_are_explicit(improvement_app):
    app, store = improvement_app
    set_input(app, "Run trace ID", "trace-1")
    set_area(app, "Expected behavior", "Cite the current weather evidence.")
    set_area(app, "Feedback notes", "Missing citation.")
    button(app, "Save feedback").click().run()
    assert not app.exception
    store.feedback.assert_called_once_with(
        "trace-1", 3, "wrong_source", "Cite the current weather evidence.", "Missing citation."
    )
    assert not store.curate.called and not store.candidate.called and not store.promote.called
    set_input(app, "Feedback ID for curation", "feedback-1")
    set_area(app, "Expected evidence IDs (comma-separated or one per line)", "e1, e2\ne1")
    set_area(app, "Required terms (comma-separated or one per line)", "cold front\nMMBtu")
    set_area(app, "Forbidden terms (comma-separated or one per line)", "firm quote")
    button(app, "Save curated case").click().run()
    assert not app.exception
    store.curate.assert_called_once_with(
        "feedback-1", ["e1", "e2"], ["cold front", "MMBtu"], ["firm quote"], split="evaluation"
    )


def test_missing_model_disables_only_comparison_in_improvement(improvement_app):
    app, store = improvement_app
    assert not app.exception and button(app, "Compare candidate").disabled
    for label in ("Save feedback", "Save curated case", "Save candidate", "Prepare history export"):
        assert not button(app, label).disabled
    set_input(app, "Candidate name", "Weather guidance")
    set_area(app, "Candidate guidance", "Check timestamps and cite evidence.")
    button(app, "Save candidate").click().run()
    assert not app.exception
    store.candidate.assert_called_once_with(
        "Weather guidance",
        "Check timestamps and cite evidence.",
        5,
        "Search the configured read-only research sources.",
    )
    assert not store.compare.called and not store.promote.called
    button(app, "Prepare history export").click().run()
    assert store.export.called


def test_promotion_and_rollback_require_named_explicit_human_actions(improvement_app):
    app, store = improvement_app
    button(app, "Promote candidate").click().run()
    assert not store.promote.called
    assert any("named human" in item.value for item in app.error)
    set_input(app, "Candidate ID to promote", "candidate-1")
    set_input(app, "Comparison ID authorizing promotion", "comparison-1")
    set_input(app, "Named human promoting candidate", "Synthetic Reviewer")
    next(
        item
        for item in app.checkbox
        if item.label == "I explicitly approve this candidate promotion"
    ).check()
    button(app, "Promote candidate").click().run()
    assert not app.exception
    store.promote.assert_called_once_with("candidate-1", "comparison-1", "Synthetic Reviewer", True)
    button(app, "Roll back configuration").click().run()
    assert not store.rollback.called
    set_input(app, "Version ID to restore", "baseline")
    set_input(app, "Named human rolling back", "Synthetic Reviewer")
    next(
        item
        for item in app.checkbox
        if item.label == "I explicitly approve this configuration rollback"
    ).check()
    button(app, "Roll back configuration").click().run()
    assert not app.exception
    store.rollback.assert_called_once_with("baseline", "Synthetic Reviewer", True)


def test_comparison_failure_is_not_success_or_automatic_promotion(improvement_app, monkeypatch):
    app, store = improvement_app
    for name in ui.LLM_VARIABLES:
        monkeypatch.setenv(name, "synthetic-configured-value")

    async def fail(candidate_id):
        raise ResearchError("Model comparison unavailable")

    store.compare = fail
    app.run()
    set_input(app, "Candidate ID to compare", "candidate-1")
    button(app, "Compare candidate").click().run()
    assert not app.exception
    assert any(item.value == "Model comparison unavailable" for item in app.error)
    assert "improvement_receipt" not in app.session_state
    assert not store.promote.called


def test_improvement_ui_persists_curated_cases_without_model_calls(tmp_path, monkeypatch):
    from workshop_lab.research.improvement import ImprovementStore

    for name in ui.LLM_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    # A synthetic immutable run fixture, not a live-model verification.
    run = ResearchResult(
        question="Explain synthetic weather demand.",
        answer=ResearchAnswer(summary="Cold weather.", evidence_ids=["weather-1"], limitations=[]),
        evidence=[
            Evidence(
                id="weather-1",
                source="weather",
                provider="Synthetic",
                mode="simulated",
                observed_at=datetime.now(timezone.utc),
                citation="fixture:weather",
                text="Cold weather.",
            )
        ],
        sources=[],
        activity=[],
        trace_id="synthetic-run-1",
        model_verified=True,
    )
    run_dir = tmp_path / "runs"
    run_dir.mkdir()
    (run_dir / f"{run.trace_id}.json").write_text(run.model_dump_json(), encoding="utf-8")
    app = AppTest.from_string(
        "from pathlib import Path\n"
        "from workshop_lab.research.ui import improvement_viewer\n"
        f"improvement_viewer(Path({str(tmp_path)!r}))",
        default_timeout=20,
    ).run()
    set_input(app, "Run trace ID", run.trace_id)
    set_area(app, "Expected behavior", "Cite synthetic weather evidence.")
    button(app, "Save feedback").click().run()
    assert not app.exception and not app.error
    store = ImprovementStore(tmp_path)
    feedback = store.status()["feedback"][0]
    set_input(app, "Feedback ID for curation", feedback["id"])
    set_area(app, "Expected evidence IDs (comma-separated or one per line)", "weather-1")
    set_area(app, "Required terms (comma-separated or one per line)", "cold")
    button(app, "Save curated case").click().run()
    assert not app.exception and not app.error
    status = store.status()
    assert status["cases"][0]["expected_evidence_ids"] == ["weather-1"]
    assert status["cases"][0]["required_terms"] == ["cold"]
    assert status["active"]["id"] == "baseline-v1"
    assert not status["comparisons"] and not status["promotions"]
    assert button(app, "Compare candidate").disabled


def test_improvement_backend_validation_is_visible_without_a_success_receipt(improvement_app):
    app, store = improvement_app
    store.feedback.side_effect = ValueError(
        "Feedback requires an existing immutable successful run."
    )
    set_input(app, "Run trace ID", "unknown-run")
    button(app, "Save feedback").click().run()
    assert not app.exception
    assert any("existing immutable successful run" in item.value for item in app.error)
    assert "improvement_receipt" not in app.session_state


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
    assert [item.value for item in app.caption] == ["PDF · 20 MiB maximum"]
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


def test_improvement_has_direct_actions_and_retains_explicit_confirmations(improvement_app):
    app, _ = improvement_app
    assert not app.caption and not app.warning
    assert next(
        item
        for item in app.checkbox
        if item.label == "I explicitly approve this candidate promotion"
    )
    assert next(
        item
        for item in app.checkbox
        if item.label == "I explicitly approve this configuration rollback"
    )
    assert [item.value for item in app.info] == [
        "Comparison unavailable: missing LLM_ENDPOINT, LLM_MODEL, LLM_API_KEY."
    ]
