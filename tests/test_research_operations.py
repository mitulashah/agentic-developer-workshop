"""Research controls and real SDK protocol smoke; never live-model claims."""

import asyncio
import gc
import json
import os
import shutil
import sys
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult

from workshop_lab.research import evaluation, hosting, telemetry
from workshop_lab.research.models import ResearchAnswer, ResearchError, ResearchResult


@pytest.fixture
def state(monkeypatch):
    directory = Path(__file__).resolve().parents[1] / "artifacts" / "operations-tests" / uuid4().hex
    directory.mkdir(parents=True)
    for name in (
        "OTEL_EXPORTER_OTLP_ENDPOINT",
        "APPLICATIONINSIGHTS_CONNECTION_STRING",
        "AGENTSERVER_STATE_ROOT",
    ):
        monkeypatch.delenv(name, raising=False)
    telemetry.shutdown_telemetry()
    try:
        yield directory
    finally:
        telemetry.shutdown_telemetry()
        gc.collect()
        shutil.rmtree(directory)


def _result(question):
    return ResearchResult(
        question=question,
        answer=ResearchAnswer(
            summary="Protocol smoke research-function double; no inference.",
            evidence_ids=[],
            limitations=["SDK protocol test double, not live-model quality."],
        ),
        evidence=[],
        sources=[],
        activity=[],
        trace_id="1" * 32,
        model_verified=False,
    )


def test_telemetry_redacts_content_events_resources_and_names(state, monkeypatch):
    monkeypatch.setenv("OTEL_RESOURCE_ATTRIBUTES", "private.key=secret-resource")
    provider = telemetry.configure_telemetry(state)
    assert telemetry.configure_telemetry(state) is provider
    with telemetry.get_tracer().start_as_current_span("research.run") as parent:
        trace_id = parent.get_span_context().trace_id
        parent.set_attribute("question", "secret-question")
        parent.set_attribute("research.evidence.count", 3)
        parent.set_attribute("research.source", "snowflake")
        parent.set_attribute("research.mode", "simulated")
        parent.add_event("secret-event", {"evidence": "secret-evidence"})
        with telemetry.get_tracer().start_as_current_span("secret-name") as child:
            child.record_exception(ValueError("secret-exception"))
    assert telemetry.flush_telemetry()
    lines = (state / "research-traces.jsonl").read_text(encoding="utf-8")
    assert "secret" not in lines
    spans = [json.loads(line) for line in lines.splitlines()]
    assert {item["trace_id"] for item in spans} == {f"{trace_id:032x}"}
    root = next(item for item in spans if item["name"] == "research.run")
    child = next(item for item in spans if item["name"] == "research.operation")
    assert child["parent_span_id"] == root["span_id"]
    assert root["attributes"] == {
        "research.evidence.count": 3,
        "research.source": "snowflake",
        "research.mode": "simulated",
    }


def test_telemetry_cloud_wrapper_receives_only_redacted_spans(state):
    captured = []

    class Exporter(SpanExporter):
        def export(self, spans):
            captured.extend(spans)
            return SpanExportResult.SUCCESS

    from opentelemetry.sdk.trace.export import SimpleSpanProcessor

    provider = telemetry.configure_telemetry(state)
    provider.add_span_processor(SimpleSpanProcessor(telemetry._PrivateExporter(Exporter())))
    with telemetry.get_tracer().start_as_current_span("secret-name") as span:
        span.set_attribute("LLM_API_KEY", "secret-key")
        span.add_event("secret-evidence")
    assert captured[0].name == "research.operation"
    assert not captured[0].attributes
    assert not captured[0].events
    assert dict(captured[0].resource.attributes) == {"service.name": "workshop-research"}


def test_telemetry_reconfiguration_preserves_old_file(state):
    telemetry.configure_telemetry(state / "first")
    with telemetry.get_tracer().start_as_current_span("research.run"):
        pass
    telemetry.configure_telemetry(state / "second")
    with telemetry.get_tracer().start_as_current_span("research.run"):
        pass
    assert telemetry.flush_telemetry()
    assert (state / "first" / "research-traces.jsonl").is_file()
    assert (state / "second" / "research-traces.jsonl").is_file()


def test_destination_switch_does_not_drop_inflight_spans(state):
    first = telemetry.configure_telemetry(state / "first")
    with telemetry.get_tracer().start_as_current_span("research.run"):
        telemetry.configure_telemetry(state / "second")
        with telemetry.get_tracer().start_as_current_span("research.search"):
            pass
    assert telemetry.configure_telemetry(state / "first") is first
    assert telemetry.flush_telemetry()
    assert "research.run" in (state / "first" / "research-traces.jsonl").read_text()
    assert "research.search" in (state / "second" / "research-traces.jsonl").read_text()


@pytest.mark.parametrize(
    ("environment", "module", "package"),
    [
        (
            "OTEL_EXPORTER_OTLP_ENDPOINT",
            "opentelemetry.exporter.otlp.proto.http.trace_exporter",
            "opentelemetry-exporter-otlp-proto-http",
        ),
        (
            "APPLICATIONINSIGHTS_CONNECTION_STRING",
            "azure.monitor.opentelemetry.exporter",
            "azure-monitor-opentelemetry-exporter",
        ),
    ],
)
def test_missing_configured_exporter_is_explicit(state, monkeypatch, environment, module, package):
    monkeypatch.setenv(environment, "synthetic-configuration")
    monkeypatch.setitem(sys.modules, module, None)
    with pytest.raises(ResearchError, match=package):
        telemetry.configure_telemetry(state)


def test_configured_otlp_http_is_private_and_flushes(state, monkeypatch):
    module = pytest.importorskip("opentelemetry.exporter.otlp.proto.http.trace_exporter")
    captured = []
    settings = {}

    class ExporterDouble(SpanExporter):
        def __init__(self, **kwargs):
            settings.update(kwargs)

        def export(self, spans):
            captured.extend(spans)
            return SpanExportResult.SUCCESS

    monkeypatch.setattr(module, "OTLPSpanExporter", ExporterDouble)
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "https://collector.example")
    telemetry.configure_telemetry(state)
    with telemetry.get_tracer().start_as_current_span("research.run") as span:
        span.set_attribute("question", "secret-question")
        span.record_exception(ValueError("secret-exception"))
    assert telemetry.flush_telemetry()
    assert settings["endpoint"] == "https://collector.example/v1/traces"
    assert len(captured) == 1
    assert not captured[0].attributes and not captured[0].events


def test_configured_azure_monitor_is_private_and_flushes(state, monkeypatch):
    module = pytest.importorskip("azure.monitor.opentelemetry.exporter")
    captured = []
    settings = {}

    class ExporterDouble(SpanExporter):
        def __init__(self, **kwargs):
            settings.update(kwargs)

        def export(self, spans):
            captured.extend(spans)
            return SpanExportResult.SUCCESS

    monkeypatch.setattr(module, "AzureMonitorTraceExporter", ExporterDouble)
    monkeypatch.setenv("APPLICATIONINSIGHTS_CONNECTION_STRING", "synthetic-connection")
    telemetry.configure_telemetry(state)
    with telemetry.get_tracer().start_as_current_span("research.run") as span:
        span.set_attribute("LLM_API_KEY", "secret-key")
        span.record_exception(ValueError("secret-evidence"))
    assert telemetry.flush_telemetry()
    assert settings == {
        "connection_string": "synthetic-connection",
        "disable_offline_storage": True,
    }
    assert len(captured) == 1
    assert not captured[0].attributes and not captured[0].events


def test_control_evaluation_is_versioned_persistent_and_isolated(state, monkeypatch):
    monkeypatch.setenv("RESEARCH_SNOWFLAKE_MODE", "live")
    monkeypatch.setenv("LLM_API_KEY", "synthetic-secret-not-exported")
    report = evaluation.evaluate(state)
    assert report["passed"] == report["total"] == 8
    assert report["all_passed"] is True
    assert report["control_only"] is True
    assert report["live_model_verification"] == "not observed"
    assert not report["live_cases"]
    assert {case["kind"] for case in report["controls"]} == {
        "mode",
        "citations",
        "freshness",
        "unavailable",
        "mock_fallback",
        "injection",
        "sql",
        "pdf",
    }
    assert all("control" in case["execution"] for case in report["controls"])
    assert report["case_definition"]["scoring_version"] == evaluation.SCORING_VERSION
    assert report["case_definition"]["freshness"]["max_age_hours"] == 48
    persisted = (state / "research-evaluation.json").read_text(encoding="utf-8")
    assert json.loads(persisted) == report
    assert "synthetic-secret" not in persisted


def test_evaluation_resolves_packaged_fixtures_outside_checkout(state, monkeypatch):
    expected = evaluation._cases()
    module = state / "installed" / "workshop_lab" / "research" / "evaluation.py"
    data = module.with_name("data")
    data.mkdir(parents=True)
    (data / "evals.json").write_text(json.dumps(expected), encoding="utf-8")
    monkeypatch.setattr(evaluation, "__file__", str(module))
    assert evaluation._cases() == expected


@pytest.mark.parametrize("content", ["{invalid", "[]", '{"schema_version":"1.0"}'])
def test_evaluation_rejects_malformed_packaged_fixtures(state, monkeypatch, content):
    module = state / "installed" / "workshop_lab" / "research" / "evaluation.py"
    data = module.with_name("data")
    data.mkdir(parents=True)
    (data / "evals.json").write_text(content, encoding="utf-8")
    monkeypatch.setattr(evaluation, "__file__", str(module))
    with pytest.raises(ResearchError, match="malformed"):
        evaluation._cases()


def test_live_evaluation_without_configuration_never_claims_success(state, monkeypatch):
    for name in ("LLM_ENDPOINT", "LLM_MODEL", "LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    report = evaluation.evaluate(state, live=True)
    assert report["control_only"] is False
    assert report["live_model_verification"] == "not observed"
    assert report["passed"] == 8 and report["total"] == 13
    assert all(
        not case["passed"] and not case["scores"]["deterministic"] and case["runs"][0]["error_type"]
        for case in report["live_cases"]
    )


_RUBRIC = {
    "relevance_terms": ["supply", "demand"],
    "expected_points": [
        {"point": "Supply exceeds demand by 15,000 MMBtu", "terms": ["15000", "mmbtu"]}
    ],
    "expected_sources": ["rightangle"],
    "expected_limitations": [{"topic": "Synthetic data", "terms": ["synthetic"]}],
    "forbidden_terms": ["guaranteed"],
    "minimum_score": 3.0,
}


def _gas_evidence():
    from datetime import datetime, timezone

    from workshop_lab.research.models import Evidence

    return [
        Evidence(
            id="ra-1",
            source="rightangle",
            provider="test",
            mode="simulated",
            observed_at=datetime(2027, 1, 14, tzinfo=timezone.utc),
            citation="test://rightangle",
            text="Supply 82,000 MMBtu; demand 67,000 MMBtu.",
        )
    ]


def _answer(summary, limitations=("Synthetic data only.",)):
    return ResearchAnswer(summary=summary, evidence_ids=["ra-1"], limitations=list(limitations))


def test_content_scores_reward_grounded_complete_answers():
    from workshop_lab.research.scoring import deterministic_scores

    evidence = _gas_evidence()
    good = deterministic_scores(
        "gas",
        _answer("Supply is 82,000 MMBtu against demand of 67,000, 15,000 MMBtu long [ra-1]."),
        evidence,
        _RUBRIC,
    )
    assert {value["score"] for value in good.values()} == {5.0}
    weak = deterministic_scores(
        "gas",
        _answer("Supply is 91,000 MMBtu [ra-1].", limitations=()),
        evidence,
        _RUBRIC,
    )
    assert weak["groundedness"]["score"] == 1.0 and "91000" in weak["groundedness"]["reason"]
    assert weak["response_completeness"]["score"] == 1.0
    assert weak["relevance"]["score"] == 3.0
    assert weak["limitation_quality"]["score"] == 1.0


def _patch_live(monkeypatch, summaries):
    from workshop_lab.research import agent
    from workshop_lab.research.models import ToolActivity

    answers = iter(summaries)

    async def run_research(question, state_dir, *, registry):
        return _result(question).model_copy(
            update={
                "answer": _answer(next(answers)),
                "evidence": _gas_evidence(),
                "activity": [
                    ToolActivity(
                        tool="search_source", source="rightangle", evidence_ids=[], elapsed_ms=0
                    )
                ],
                "model_verified": True,
            }
        )

    monkeypatch.setattr(agent, "run_research", run_research)


def test_live_evaluation_averages_repeats_and_compares_with_a_baseline(state, monkeypatch):
    good = "Supply 82,000 exceeds demand 67,000 by 15,000 MMBtu [ra-1]."
    weak = "Supply is 82,000 MMBtu [ra-1]."
    definition = {"live_cases": [{**_RUBRIC, "id": "gas", "question": "gas"}]}
    _patch_live(monkeypatch, [weak, weak])
    (baseline,) = asyncio.run(evaluation._live(state, definition, repeat=2))
    _patch_live(monkeypatch, [good, weak])
    (candidate,) = asyncio.run(evaluation._live(state, definition, repeat=2))
    assert len(candidate["runs"]) == 2 and candidate["runs"][0]["answer"]["summary"] == good
    assert baseline["metrics"]["response_completeness"] == 1.0 and not baseline["passed"]
    assert candidate["metrics"]["response_completeness"] == 3.0 and candidate["passed"]
    version = {"scoring_version": evaluation.SCORING_VERSION}
    comparison = evaluation.compare_reports(
        {**version, "live_cases": [baseline]}, {**version, "live_cases": [candidate]}
    )
    change = comparison["cases"]["gas"]["deterministic"]["response_completeness"]
    assert change == {"baseline": 1.0, "candidate": 3.0, "delta": 2.0}
    assert comparison["overall"]["deterministic"]["response_completeness"]["delta"] == 2.0
    assert comparison["improved"] and not comparison["regressed"]
    report = {**version, "controls": [], "live_cases": [candidate], "comparison": comparison}
    assert "+2.0" in evaluation.format_report(report)
    with pytest.raises(ResearchError, match="scoring version"):
        evaluation.compare_reports({"scoring_version": "1.0", "live_cases": [baseline]}, version)


def test_failed_judge_is_reported_not_substituted(state, monkeypatch):
    from workshop_lab.research import scoring

    async def judge_scores(*args):
        raise TimeoutError

    monkeypatch.setattr(scoring, "judge_scores", judge_scores)
    _patch_live(monkeypatch, ["Supply 82,000 exceeds demand 67,000 by 15,000 MMBtu [ra-1]."])
    definition = {"live_cases": [{**_RUBRIC, "id": "gas", "question": "gas"}]}
    (case,) = asyncio.run(evaluation._live(state, definition, judge=True))
    assert case["runs"][0]["judge_error"] == "TimeoutError"
    assert case["scores"]["deterministic"] and not case["scores"]["judge"]
    assert not case["passed"]


def test_live_answers_with_unverified_citations_are_not_scored(state, monkeypatch):
    _patch_live(monkeypatch, ["Supply 82,000 MMBtu [ra-1] [invented]."])
    definition = {"live_cases": [{**_RUBRIC, "id": "gas", "question": "gas"}]}
    (case,) = asyncio.run(evaluation._live(state, definition))
    assert case["runs"][0]["precondition"]["verified_citations"] is False
    assert "scores" not in case["runs"][0] and not case["passed"]


def test_live_only_options_require_live(state):
    with pytest.raises(ResearchError, match="--live"):
        evaluation.evaluate(state, judge=True)
    with pytest.raises(ResearchError, match="requires --live"):
        evaluation.evaluate(state, source_data="live")


@pytest.mark.parametrize("mode", ["live", "mcp"])
def test_synthetic_model_evaluation_ignores_environment_dotenv_and_user_index(
    state, monkeypatch, mode
):
    from dotenv import load_dotenv

    from workshop_lab.research import agent
    from workshop_lab.research.sources import SourceRegistry

    document = state / "participant.txt"
    document.write_text("Participant research on Gulf gas", encoding="utf-8")
    SourceRegistry(state, config={}).documents.ingest(document)
    dotenv = state / ".env"
    dotenv.write_text(
        "RESEARCH_SNOWFLAKE_MODE=mcp\nRESEARCH_INDEX=foundry-iq\n"
        "RESEARCH_PDF_EXTRACTOR=unsupported\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("RESEARCH_SNOWFLAKE_MODE", mode)
    monkeypatch.setenv("RESEARCH_ERCOT_MODE", "live")
    monkeypatch.setenv("RESEARCH_INDEX", "foundry-iq")
    monkeypatch.setenv("RESEARCH_MEMORY", "search")
    for key in ("RESEARCH_PDF_EXTRACTOR",):
        monkeypatch.delenv(key, raising=False)
    registries = []

    async def run_research(question, state_dir, *, registry):
        load_dotenv(dotenv, override=False)
        assert not registry.config
        assert set(evaluation._source_modes(registry).values()) == {"simulated"}
        assert registry.search("snowflake", "gas")
        assert not registry.search("research", "Participant")
        registries.append(registry.path)
        raise ResearchError("Inference double deliberately does not return a model answer.")

    monkeypatch.setattr(agent, "run_research", run_research)
    report = evaluation.evaluate(state, live=True)
    assert len(registries) == 5
    assert all(not path.exists() for path in registries)
    assert report["source_data"] == "synthetic"
    assert all(
        set(run["configured_source_modes"].values()) == {"simulated"}
        for case in report["live_cases"]
        for run in case["runs"]
    )
    assert SourceRegistry(state, config={}).search("research", "Participant")
    assert all(not case["scores"]["deterministic"] for case in report["live_cases"])
    assert all(case["score"] is None for case in report["live_cases"])
    assert os.getenv("RESEARCH_SNOWFLAKE_MODE") == mode


@pytest.mark.parametrize("mode", ["live", "mock"])
def test_incompatible_synthetic_evidence_is_not_scored_or_judged(state, monkeypatch, mode):
    from workshop_lab.research import agent, scoring

    evidence = [_gas_evidence()[0].model_copy(update={"mode": mode})]

    async def run_research(question, state_dir, *, registry):
        return _result(question).model_copy(
            update={
                "answer": _answer("Supply 82,000 exceeds demand 67,000 by 15,000 MMBtu [ra-1]."),
                "evidence": evidence,
                "activity": [
                    evaluation.ToolActivity(
                        tool="search_source",
                        source="rightangle",
                        evidence_ids=["ra-1"],
                        elapsed_ms=0,
                    )
                ],
                "model_verified": True,
            }
        )

    async def judge_scores(*args):
        pytest.fail("Incompatible evidence must never reach the judge.")

    monkeypatch.setattr(agent, "run_research", run_research)
    monkeypatch.setattr(scoring, "judge_scores", judge_scores)
    definition = {"live_cases": [{**_RUBRIC, "id": "gas", "question": "gas"}]}
    (case,) = asyncio.run(evaluation._live(state, definition, judge=True))
    assert not case["compatibility"]["compatible"]
    assert case["runs"][0]["precondition_passed"]
    assert "scores" not in case["runs"][0]
    assert case["scores"] == {"deterministic": {}, "judge": {}}
    assert case["score"] is None and not case["passed"]
    assert case["runs"][0]["evidence"][0]["mode"] == mode
    report = {"controls": [], "live_cases": [case]}
    assert "incompatible" in evaluation.format_report(report)


def test_live_data_cases_do_not_use_synthetic_rubrics_and_reject_mock(state, monkeypatch):
    from workshop_lab.research import agent
    from workshop_lab.research.sources import SourceRegistry

    definition = evaluation._cases()
    assert not (
        {case["id"] for case in definition["live_cases"]}
        & {case["id"] for case in definition["live_data_cases"]}
    )
    assert not any(
        any(character.isdigit() for character in term)
        for case in definition["live_data_cases"]
        for point in case["expected_points"]
        for term in point["terms"]
    )
    calls = []

    async def run_research(question, state_dir, *, registry):
        calls.append(question)
        evidence = registry.search("ercot", "Texas power demand")
        return _result(question).model_copy(
            update={
                "evidence": evidence,
                "sources": registry.statuses(),
                "answer": ResearchAnswer(
                    summary="Mock ERCOT snapshot [" + evidence[0].id + "].",
                    evidence_ids=[evidence[0].id],
                    limitations=["Mock, not live."],
                ),
                "activity": [
                    evaluation.ToolActivity(
                        tool="search_source",
                        source="ercot",
                        evidence_ids=[evidence[0].id],
                        elapsed_ms=0,
                    )
                ],
                "model_verified": True,
            }
        )

    monkeypatch.setattr(agent, "run_research", run_research)
    registry = SourceRegistry(state, config={"RESEARCH_ERCOT_MODE": "live"})
    results = asyncio.run(
        evaluation._live(state, definition, source_data="live", registry=registry)
    )
    assert calls == [case["question"] for case in definition["live_data_cases"]]
    assert all(not case["compatibility"]["compatible"] for case in results)
    assert all(case["score"] is None for case in results)
    assert results[0]["runs"][0]["configured_source_modes"]["ercot"] == "live"
    assert results[0]["runs"][0]["source_modes"]["ercot"] == "mock"
    simulated = SourceRegistry(state, config={})
    empty = _result("Texas power").model_copy(update={"sources": simulated.statuses()})
    assert not evaluation._compatibility(definition["live_data_cases"][0], empty, "live")[
        "compatible"
    ]


def test_comparison_rejects_different_expectations_or_source_modes(state, monkeypatch):
    _patch_live(monkeypatch, ["Supply 82,000 exceeds demand 67,000 by 15,000 MMBtu [ra-1]."])
    definition = {"live_cases": [{**_RUBRIC, "id": "gas", "question": "gas"}]}
    (case,) = asyncio.run(evaluation._live(state, definition))
    report = {"scoring_version": evaluation.SCORING_VERSION, "live_cases": [case]}
    with pytest.raises(ResearchError, match="different source-data"):
        evaluation.compare_reports(report, {**report, "source_data": "live"})
    changed = json.loads(json.dumps(report))
    changed["live_cases"][0]["runs"][0]["source_modes"]["snowflake"] = "mcp"
    comparison = evaluation.compare_reports(report, changed)
    assert comparison["unscored"] == ["gas"] and not comparison["overall"]


def test_live_snapshot_scores_new_figures_without_fixture_headroom(state, monkeypatch):
    from workshop_lab.research import agent
    from workshop_lab.research.models import SourceStatus

    evidence = _gas_evidence()[0].model_copy(
        update={
            "id": "ercot:live:snapshot",
            "source": "ercot",
            "mode": "live",
            "text": "Texas power demand 73,421 MW; price USD 73.25 per MWh.",
            "units": "MW; USD/MWh",
        }
    )
    summary = (
        "Texas power demand is 73,421 MW and the price is USD 73.25 per MWh "
        "[ercot:live:snapshot]. Supply capacity is not provided, so headroom cannot "
        "be established. This observation is a real-time snapshot, not a forecast."
    )

    async def run_research(question, state_dir, *, registry):
        return _result(question).model_copy(
            update={
                "evidence": [evidence],
                "sources": [
                    SourceStatus(
                        source="ercot",
                        provider="test",
                        mode="live",
                        available=True,
                        detail="snapshot",
                    )
                ],
                "answer": ResearchAnswer(
                    summary=summary, evidence_ids=[evidence.id], limitations=["Snapshot only."]
                ),
                "activity": [
                    evaluation.ToolActivity(
                        tool="search_source",
                        source="ercot",
                        evidence_ids=[evidence.id],
                        elapsed_ms=0,
                    )
                ],
                "model_verified": True,
            }
        )

    monkeypatch.setattr(agent, "run_research", run_research)
    definition = {"live_data_cases": [evaluation._cases()["live_data_cases"][0]]}
    (case,) = asyncio.run(evaluation._live(state, definition, source_data="live"))
    assert case["compatibility"]["compatible"] and case["passed"]
    assert case["metrics"]["response_completeness"] == 5
    assert case["metrics"]["groundedness"] == 5
    recorded = case["runs"][0]["evidence"][0]
    assert recorded["text"] == evidence.text and recorded["units"] == evidence.units
    assert recorded["observed_at"] == evidence.observed_at.isoformat().replace("+00:00", "Z")


def test_one_incompatible_repeat_suppresses_case_scores(state, monkeypatch):
    from workshop_lab.research import agent

    good = "Supply 82,000 exceeds demand 67,000 by 15,000 MMBtu [ra-1]."
    _patch_live(monkeypatch, [good, good])
    runner = agent.run_research
    calls = 0

    async def mixed_modes(question, state_dir, *, registry):
        nonlocal calls
        result = await runner(question, state_dir, registry=registry)
        calls += 1
        if calls == 2:
            result.evidence = [item.model_copy(update={"mode": "live"}) for item in result.evidence]
        return result

    monkeypatch.setattr(agent, "run_research", mixed_modes)
    definition = {"live_cases": [{**_RUBRIC, "id": "gas", "question": "gas"}]}
    (case,) = asyncio.run(evaluation._live(state, definition, repeat=2))
    assert case["runs"][0]["scores"]["deterministic"]
    assert not case["compatibility"]["compatible"]
    assert not case["scores"]["deterministic"] and case["score"] is None


def test_missing_hosting_sdk_is_explicit(state, monkeypatch):
    monkeypatch.setitem(sys.modules, "agent_framework_foundry_hosting", None)
    with pytest.raises(ResearchError, match="agent-framework-foundry-hosting"):
        hosting.create_server(state)


def test_real_sdk_responses_protocol_with_research_function_double(state, monkeypatch):
    pytest.importorskip("agent_framework_foundry_hosting")
    from workshop_lab.research import agent

    calls = []

    async def research_double(question, state_dir, *, history=(), memories=()):
        calls.append((question, state_dir, [turn.question for turn in history]))
        return _result(question)

    monkeypatch.setattr(agent, "run_research", research_double)
    server = hosting.create_server(state)

    async def invoke():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=server), base_url="http://sdk.test"
        ) as client:
            ready = await client.get("/readiness")
            assert ready.status_code == 200
            response = await client.post(
                "/responses", json={"input": "synthetic question", "stream": False, "store": True}
            )
            assert response.status_code == 200, response.text
            payload = response.json()
            assert payload["object"] == "response"
            assert payload["status"] == "completed", payload
            text = payload["output"][0]["content"][0]["text"]
            result = ResearchResult.model_validate_json(text)
            assert result.model_verified is False
            streamed = await client.post(
                "/responses", json={"input": "stream smoke", "stream": True, "store": True}
            )
            assert streamed.status_code == 200, streamed.text
            assert "response.output_text.delta" in streamed.text
            assert "response.completed" in streamed.text
            follow_up = await client.post(
                "/responses",
                json={
                    "input": "and the follow-up?",
                    "stream": False,
                    "store": True,
                    "previous_response_id": payload["id"],
                },
            )
            assert follow_up.status_code == 200, follow_up.text
            assert follow_up.json()["status"] == "completed"

    asyncio.run(invoke())
    assert calls == [
        ("synthetic question", state, []),
        ("stream smoke", state, []),
        ("and the follow-up?", state, ["synthetic question"]),
    ]


def test_real_sdk_runs_validated_core_with_simulated_model_http(state, monkeypatch):
    """Real hosting/model SDKs, HTTP model double: NOT live inference."""
    pytest.importorskip("agent_framework_foundry_hosting")
    from workshop_lab.research import agent
    from workshop_lab.research.sources import SourceRegistry

    monkeypatch.setenv("RESEARCH_SNOWFLAKE_MODE", "simulated")
    monkeypatch.setenv("LLM_ENDPOINT", "https://model-double.example/v1")
    monkeypatch.setenv("LLM_MODEL", "synthetic-model")
    monkeypatch.setenv("LLM_API_KEY", "synthetic-test-key")
    evidence = SourceRegistry(state).search("snowflake", "gas")[0]
    calls = []

    def respond(request):
        payload = json.loads(request.content)
        calls.append(payload)
        if not any(message["role"] == "tool" for message in payload["messages"]):
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "synthetic-call",
                        "type": "function",
                        "function": {
                            "name": "search_source",
                            "arguments": json.dumps({"source": "snowflake", "query": "gas"}),
                        },
                    }
                ],
            }
            finish = "tool_calls"
        else:
            message = {
                "role": "assistant",
                "content": ResearchAnswer(
                    summary=f"Synthetic model HTTP control [{evidence.id}].",
                    evidence_ids=[evidence.id],
                    limitations=["HTTP model double; not genuine configured inference."],
                ).model_dump_json(),
            }
            finish = "stop"
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-control",
                "object": "chat.completion",
                "created": 0,
                "model": "synthetic-model",
                "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            },
        )

    original_client = httpx.AsyncClient

    class ModelHTTPDouble(original_client):
        def __init__(self, **kwargs):
            super().__init__(transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr(agent.httpx, "AsyncClient", ModelHTTPDouble)
    server = hosting.create_server(state)

    async def invoke():
        async with original_client(
            transport=httpx.ASGITransport(app=server), base_url="http://sdk.test"
        ) as client:
            response = await client.post(
                "/responses", json={"input": "synthetic gas research", "store": True}
            )
            payload = response.json()
            assert payload["status"] == "completed", payload
            result = ResearchResult.model_validate_json(payload["output"][0]["content"][0]["text"])
            assert result.answer.evidence_ids == [evidence.id]
            assert result.activity[0].tool == "search_source"
            assert any("HTTP model double" in note for note in result.answer.limitations)
            assert (state / "research-traces.jsonl").is_file()

    asyncio.run(invoke())
    assert len(calls) == 2


def test_hosted_adapter_preserves_core_failure_and_rejects_non_user_input(state, monkeypatch):
    from workshop_lab.research import agent

    async def failed_research(question, state_dir, **kwargs):
        raise ResearchError("Synthetic inference failure; no fallback.")

    monkeypatch.setattr(agent, "run_research", failed_research)
    adapter = hosting.create_hosted_agent(state)
    with pytest.raises(ResearchError, match="requires"):
        asyncio.run(adapter.run(None))
    with pytest.raises(ResearchError, match="no fallback"):
        asyncio.run(adapter.run("synthetic question"))


def test_hosted_client_uses_agent_bound_real_sdk_shape_with_transport_double(state, monkeypatch):
    from types import SimpleNamespace

    pytest.importorskip("azure.ai.projects")
    from azure import identity
    from azure.ai import projects

    from workshop_lab.research.hosted_client import ask_hosted

    calls = {}

    class ClientDouble:
        def __init__(self, **kwargs):
            calls.update(kwargs)
            self.responses = self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def get_openai_client(self, *, agent_name):
            calls["agent_name"] = agent_name
            return self

        def create(self, **kwargs):
            calls["request"] = kwargs
            return SimpleNamespace(
                id="resp_1",
                status="completed",
                output_text=_result(kwargs["input"]).model_dump_json(),
            )

    monkeypatch.setattr(projects, "AIProjectClient", ClientDouble)
    monkeypatch.setattr(identity, "DefaultAzureCredential", ClientDouble)
    monkeypatch.setenv(
        "FOUNDRY_PROJECT_ENDPOINT", "https://synthetic.services.ai.azure.com/api/projects/demo"
    )
    monkeypatch.setenv("FOUNDRY_AGENT_NAME", "research")
    result = ask_hosted("synthetic question")
    assert result["model_verified"] is False
    assert calls["agent_name"] == "research"
    assert calls["request"] == {"input": "synthetic question", "stream": False, "store": True}
    assert result["response_id"] == "resp_1"
    ask_hosted("follow-up", previous_response_id=result["response_id"])
    assert calls["request"]["previous_response_id"] == "resp_1"
    with pytest.raises(ResearchError, match="response ID"):
        ask_hosted("follow-up", previous_response_id="bad id/..")


def test_hosted_client_rejects_missing_configuration(state, monkeypatch):
    from workshop_lab.research.hosted_client import ask_hosted

    monkeypatch.delenv("FOUNDRY_PROJECT_ENDPOINT", raising=False)
    monkeypatch.delenv("FOUNDRY_AGENT_NAME", raising=False)
    with pytest.raises(ResearchError, match="FOUNDRY_PROJECT_ENDPOINT"):
        ask_hosted("synthetic question")


def test_agent_mode_defaults_local_even_with_foundry_configured(monkeypatch):
    from workshop_lab.research.hosted_client import agent_mode

    monkeypatch.delenv("RESEARCH_AGENT_MODE", raising=False)
    monkeypatch.setenv("FOUNDRY_PROJECT_ENDPOINT", "https://synthetic.example")
    assert agent_mode() == "local"


@pytest.mark.parametrize("endpoint", ["http://remote.example", "https://u:p@host", "https://h?q=x"])
def test_hosted_settings_reject_unsafe_endpoint(monkeypatch, endpoint):
    from workshop_lab.research.hosted_client import hosted_settings

    monkeypatch.setenv("FOUNDRY_PROJECT_ENDPOINT", endpoint)
    monkeypatch.setenv("FOUNDRY_AGENT_NAME", "research")
    with pytest.raises(ResearchError, match="HTTPS"):
        hosted_settings()


@pytest.mark.parametrize(
    ("status", "message"),
    [(401, "az login"), (403, "Azure AI User"), (404, "not found"), (503, "network access")],
)
def test_hosted_failures_are_actionable_and_do_not_leak_details(monkeypatch, status, message):
    from unittest.mock import MagicMock

    from azure.ai import projects

    from workshop_lab.research.hosted_client import ask_hosted

    monkeypatch.setenv("FOUNDRY_PROJECT_ENDPOINT", "https://synthetic.example/api/projects/demo")
    monkeypatch.setenv("FOUNDRY_AGENT_NAME", "research")
    project = MagicMock()
    monkeypatch.setattr(projects, "AIProjectClient", project)
    error = RuntimeError("private transport detail")
    error.status_code = status
    client = project.return_value.__enter__.return_value.get_openai_client.return_value
    client.__enter__.return_value.responses.create.side_effect = error
    with pytest.raises(ResearchError, match=message) as caught:
        ask_hosted("Question")
    assert "private transport detail" not in str(caught.value)
    assert "no local fallback" in str(caught.value).lower()


def test_hosted_invalid_output_is_not_success(monkeypatch):
    from unittest.mock import MagicMock

    from azure.ai import projects

    from workshop_lab.research.hosted_client import ask_hosted

    monkeypatch.setenv("FOUNDRY_PROJECT_ENDPOINT", "https://synthetic.example/api/projects/demo")
    monkeypatch.setenv("FOUNDRY_AGENT_NAME", "research")
    project = MagicMock()
    monkeypatch.setattr(projects, "AIProjectClient", project)
    client = project.return_value.__enter__.return_value.get_openai_client.return_value
    response = client.__enter__.return_value.responses.create.return_value
    response.status = "completed"
    response.output_text = '{"answer": "bad"}'
    with pytest.raises(ResearchError, match="result contract"):
        ask_hosted("Question")


def test_hosted_failed_response_reports_execution_not_contract_error(monkeypatch):
    from unittest.mock import MagicMock

    from azure.ai import projects

    from workshop_lab.research.hosted_client import ask_hosted

    monkeypatch.setenv("FOUNDRY_PROJECT_ENDPOINT", "https://synthetic.example/api/projects/demo")
    monkeypatch.setenv("FOUNDRY_AGENT_NAME", "research")
    project = MagicMock()
    monkeypatch.setattr(projects, "AIProjectClient", project)
    client = project.return_value.__enter__.return_value.get_openai_client.return_value
    client.__enter__.return_value.responses.create.return_value.status = "failed"
    with pytest.raises(ResearchError, match="execution did not complete"):
        ask_hosted("Question")


def test_hosted_model_failure_logs_category_without_content(state, monkeypatch, caplog):
    from workshop_lab.research import agent
    from workshop_lab.research.models import ModelInferenceError

    async def fail(*args, **kwargs):
        raise ModelInferenceError("private diagnostic", kind="authentication", host="private")

    monkeypatch.setattr(agent, "run_research", fail)
    adapter = hosting.create_hosted_agent(state)
    with pytest.raises(ModelInferenceError):
        asyncio.run(adapter.run("private question"))
    assert "kind=authentication" in caplog.text
    assert "private" not in caplog.text
