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
    assert all(case["source_modes"] for case in report["controls"])
    assert report["controls"][0]["source_modes"]["snowflake"] == "simulated"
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


def _patch_live(monkeypatch, summaries, evidence=None, seen=None):
    from workshop_lab.research import agent
    from workshop_lab.research.models import ToolActivity

    answers = iter(summaries)

    async def run_research(question, state_dir, *, registry):
        if seen is not None:
            seen.append(registry)
        return _result(question).model_copy(
            update={
                "answer": _answer(next(answers)),
                "evidence": evidence or _gas_evidence(),
                "sources": registry.statuses(),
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


def test_sdk_judge_maps_evidence_and_uses_a_reference_only_for_synthetic_data(
    tmp_path, monkeypatch
):
    import math

    from workshop_lab.research import scoring

    calls, outputs, _ = _fake_evaluation_sdk(tmp_path, monkeypatch)
    answer = ResearchAnswer(
        summary=_GOOD, evidence_ids=["ra-1"], limitations=["Synthetic scenario data."]
    )
    evidence = _gas_evidence()

    scores = asyncio.run(scoring.judge_scores("gas", answer, evidence, _RUBRIC, "synthetic"))
    assert set(scores) == {"groundedness", "relevance", "response_completeness"}
    inputs = {metric: (config, values) for metric, config, values in calls}
    config, grounded = inputs["groundedness"]
    assert config["base_url"] == "https://judge.example/openai/v1/"
    assert config["model"] == "judge-model" and config["api_key"] == "test-key"
    assert grounded["response"] == _GOOD and evidence[0].text in grounded["context"]
    assert "Limitations:" in inputs["relevance"][1]["response"]
    reference = inputs["response_completeness"][1]["ground_truth"]
    assert all(item["point"] in reference for item in _RUBRIC["expected_points"])

    calls.clear()
    scores = asyncio.run(scoring.judge_scores("gas", answer, evidence, _RUBRIC, "configured"))
    assert set(scores) == {"groundedness", "relevance"}
    assert "response_completeness" not in {metric for metric, *_ in calls}

    outputs["relevance"] = {"relevance": math.nan, "relevance_status": "skipped"}
    with pytest.raises(scoring.JudgeError, match="no valid relevance score"):
        asyncio.run(scoring.judge_scores("gas", answer, evidence, _RUBRIC, "synthetic"))

    calls.clear()
    monkeypatch.setenv("LLM_API_KEY_HEADER", "Ocp-Apim-Subscription-Key")
    with pytest.raises(scoring.JudgeError, match="LLM_API_KEY_HEADER"):
        asyncio.run(scoring.judge_scores("gas", answer, evidence, _RUBRIC, "synthetic"))
    assert not calls


def _fake_evaluation_sdk(tmp_path, monkeypatch):
    """Stand-in azure.ai.evaluation recording each evaluator's options and inputs."""
    import sys
    import types

    calls, outputs, options = [], {}, {}

    def evaluator(metric):
        class Evaluator:
            def __init__(self, config, **kwargs):
                self.config = config
                options[metric] = kwargs

            def __call__(self, **inputs):
                calls.append((metric, self.config, inputs))
                result = outputs.get(metric, {metric: 4.0, f"{metric}_reason": "ok"})
                if isinstance(result, BaseException):
                    raise result
                return result

        return Evaluator

    fake = types.ModuleType("azure.ai.evaluation")
    fake.OpenAIModelConfiguration = dict
    fake.GroundednessEvaluator = evaluator("groundedness")
    fake.RelevanceEvaluator = evaluator("relevance")
    fake.ResponseCompletenessEvaluator = evaluator("response_completeness")
    monkeypatch.setitem(sys.modules, "azure.ai.evaluation", fake)
    monkeypatch.chdir(tmp_path)
    for name in (
        "LLM_AUTH",
        "LLM_API",
        "LLM_API_KEY_HEADER",
        "LLM_REASONING_EFFORT",
        "LLM_REASONING_MODEL",
        "PF_LOGGING_LEVEL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LLM_ENDPOINT", "https://judge.example/openai/v1/")
    monkeypatch.setenv("LLM_MODEL", "judge-model")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    return calls, outputs, options


def test_judge_reasoning_model_setting_reaches_every_evaluator(tmp_path, monkeypatch):
    import httpx
    import openai

    from workshop_lab.research import scoring

    _, outputs, options = _fake_evaluation_sdk(tmp_path, monkeypatch)
    answer = ResearchAnswer(summary=_GOOD, evidence_ids=["ra-1"], limitations=[])
    args = ("gas", answer, _gas_evidence(), _RUBRIC, "synthetic")
    metrics = {"groundedness", "relevance", "response_completeness"}

    asyncio.run(scoring.judge_scores(*args))
    assert set(options) == metrics and not any(options.values())

    monkeypatch.setenv("LLM_REASONING_MODEL", "true")
    asyncio.run(scoring.judge_scores(*args))
    assert options == {metric: {"is_reasoning_model": True} for metric in metrics}

    # An explicit false overrides the reasoning effort that otherwise implies one.
    options.clear()
    monkeypatch.setenv("LLM_REASONING_EFFORT", "low")
    monkeypatch.setenv("LLM_REASONING_MODEL", "false")
    asyncio.run(scoring.judge_scores(*args))
    assert set(options) == metrics and not any(options.values())
    monkeypatch.delenv("LLM_REASONING_MODEL")
    asyncio.run(scoring.judge_scores(*args))
    assert all(value == {"is_reasoning_model": True} for value in options.values())

    monkeypatch.setenv("LLM_REASONING_MODEL", "maybe")
    with pytest.raises(scoring.JudgeError, match="true or false"):
        asyncio.run(scoring.judge_scores(*args))

    # The SDK wraps the model's 400; the judge names the setting to change instead.
    monkeypatch.delenv("LLM_REASONING_EFFORT")
    monkeypatch.delenv("LLM_REASONING_MODEL")
    request = httpx.Request("POST", "https://judge.example/openai/v1/chat/completions")
    rejected = openai.BadRequestError(
        "Unsupported parameter: 'max_tokens' is not supported with this model. "
        "Use 'max_completion_tokens' instead.",
        response=httpx.Response(400, request=request),
        body=None,
    )
    try:
        raise RuntimeError("wrapped by the SDK") from rejected
    except RuntimeError as error:
        outputs["groundedness"] = error
    with pytest.raises(scoring.JudgeError, match="LLM_REASONING_MODEL=true") as caught:
        asyncio.run(scoring.judge_scores(*args))
    assert "test-key" not in str(caught.value)
    assert os.environ["PF_LOGGING_LEVEL"] == "CRITICAL"


def test_insufficient_evidence_context_is_scoped_to_marked_synthetic_relevance(
    tmp_path, monkeypatch
):
    from workshop_lab.prompts import load_prompt
    from workshop_lab.research import scoring

    calls, _, _ = _fake_evaluation_sdk(tmp_path, monkeypatch)
    guidance = load_prompt("research", "judge-insufficient-evidence")
    answer = ResearchAnswer(summary="No source returned a price.", evidence_ids=[], limitations=[])
    marked = {**_RUBRIC, "answerability": "insufficient-evidence"}

    def queries(rubric, data):
        calls.clear()
        asyncio.run(scoring.judge_scores("price?", answer, [], rubric, data))
        return {metric: values.get("query") for metric, _, values in calls}

    scoped = queries(marked, "synthetic")
    assert scoped["relevance"].startswith("price?") and guidance in scoped["relevance"]
    assert scoped["groundedness"] == "price?"
    others = [values for metric, _, values in calls if metric != "relevance"]
    assert others and all(guidance not in str(values) for values in others)
    for rubric, data in ((_RUBRIC, "synthetic"), (marked, "configured")):
        assert queries(rubric, data)["relevance"] == "price?"
    assert evaluation._valid_rubric({**marked, "id": "x", "question": "q"})
    assert not evaluation._valid_rubric(
        {**_RUBRIC, "id": "x", "question": "q", "answerability": "x"}
    )


def test_marked_case_still_fails_on_a_low_judge_score(state, monkeypatch, tmp_path):
    _, outputs, _ = _fake_evaluation_sdk(tmp_path, monkeypatch)
    outputs["relevance"] = {"relevance": 2.0, "relevance_reason": "withheld"}
    _patch_live(monkeypatch, [_GOOD])
    case = {**_RUBRIC, "id": "gas", "question": "gas", "answerability": "insufficient-evidence"}
    (result,) = asyncio.run(evaluation._live(state, {"live_cases": [case]}, judge=True))
    assert result["scores"]["judge"]["relevance"]["score"] == 2.0
    assert result["minimum_score"] == _RUBRIC["minimum_score"] and not result["passed"]
    assert result["runs"][0]["activity"] == [
        {"source": "rightangle", "status": "completed", "evidence_ids": []}
    ]


def test_groundedness_context_has_search_receipts_distinguishing_failures(tmp_path, monkeypatch):
    from workshop_lab.research import scoring
    from workshop_lab.research.models import ToolActivity

    calls, _, _ = _fake_evaluation_sdk(tmp_path, monkeypatch)
    answer = ResearchAnswer(summary=_GOOD, evidence_ids=["ra-1"], limitations=[])
    activity = [
        ToolActivity(tool="search_source", source="research", evidence_ids=[], elapsed_ms=1),
        ToolActivity(
            tool="search_source",
            source="financials",
            evidence_ids=[],
            elapsed_ms=1,
            error="secret-host.example timed out with query henry hub",
        ),
        ToolActivity(
            tool="search_source", source="rightangle", evidence_ids=["ra-1"], elapsed_ms=1
        ),
    ]
    asyncio.run(
        scoring.judge_scores("gas", answer, _gas_evidence(), _RUBRIC, "synthetic", activity)
    )
    context = next(values["context"] for metric, _, values in calls if metric == "groundedness")
    assert "execution metadata, not market evidence" in context
    assert "source=research status=completed returned_ids=none" in context
    assert "source=financials status=failed returned_ids=none" in context
    assert "source=rightangle status=completed returned_ids=ra-1" in context
    assert "secret-host" not in context and "henry hub" not in context
    relevance = next(values for metric, _, values in calls if metric == "relevance")
    assert "status=" not in str(relevance)


def test_judge_error_message_is_reported(state, monkeypatch):
    from workshop_lab.research import scoring

    async def judge_scores(*args):
        raise scoring.JudgeError(
            "The judge model rejected max_tokens; set LLM_REASONING_MODEL=true"
        )

    monkeypatch.setattr(scoring, "judge_scores", judge_scores)
    _patch_live(monkeypatch, [_GOOD])
    definition = {"live_cases": [{**_RUBRIC, "id": "gas", "question": "gas"}]}
    (case,) = asyncio.run(evaluation._live(state, definition, judge=True))
    assert "LLM_REASONING_MODEL=true" in case["runs"][0]["judge_error"]
    assert not case["scores"]["judge"] and not case["passed"]
    report = {"controls": [], "live_cases": [case], "scoring": "deterministic rubric and judge"}
    assert "LLM_REASONING_MODEL=true" in evaluation.format_report(report)


def _content_filter_error():
    import httpx
    import openai

    request = httpx.Request("POST", "https://judge.example/openai/v1/chat/completions")
    body = (
        '{"error":{"message":"The response was filtered due to the prompt triggering Azure '
        'OpenAI\'s content management policy.","code":"content_filter"}}'
    )
    return openai.BadRequestError(
        "Error code: 400 - content_filter",
        response=httpx.Response(400, request=request, text=body),
        body=None,
    )


def test_content_filtered_agent_call_is_unscored_and_labelled(state, monkeypatch):
    from workshop_lab.research import agent
    from workshop_lab.research.inference_errors import classify_inference_error
    from workshop_lab.research.ui import evaluation_rows
    from workshop_lab.settings import LiveSettings

    settings = LiveSettings("https://judge.example/openai/v1/", "m", "secret-key", "key", "")
    blocked = classify_inference_error(_content_filter_error(), settings)

    async def run_research(*args, **kwargs):
        raise blocked

    monkeypatch.setattr(agent, "run_research", run_research)
    definition = {"live_cases": [{**_RUBRIC, "id": "gas", "question": "gas"}]}
    (case,) = asyncio.run(evaluation._live(state, definition, judge=True, repeat=2))
    assert case["status"] == "content_filtered" and case["score"] is None
    assert not case["metrics"] and not case["scores"]["deterministic"] and not case["passed"]
    assert case["content_filtered"]["stage"] == "agent"
    assert "Blocked by provider content filter" in case["content_filtered"]["detail"]
    assert "Chat Completions" not in case["content_filtered"]["detail"]
    assert "secret-key" not in json.dumps(case)
    report = {"controls": [], "live_cases": [case]}
    text = evaluation.format_report(report)
    assert "Blocked by provider content filter (not scored)" in text and "agent call" in text
    assert "Content scores" not in text
    assert "content filter (agent call)" in evaluation_rows(report)[0]["Failed checks"]
    # A blocked case yields no delta, so it can't be counted as a regression.
    version = {"scoring_version": evaluation.SCORING_VERSION}
    _patch_live(monkeypatch, [_GOOD])
    (good,) = asyncio.run(evaluation._live(state, definition))
    comparison = evaluation.compare_reports(
        {**version, "live_cases": [good]}, {**version, "live_cases": [case]}
    )
    assert not comparison["regressed"] and comparison["content_filtered"] == ["gas"]


def test_content_filtered_judge_keeps_deterministic_scores(tmp_path, monkeypatch):
    from workshop_lab.research import scoring

    _, outputs, _ = _fake_evaluation_sdk(tmp_path, monkeypatch)
    try:
        raise RuntimeError("wrapped by the SDK") from _content_filter_error()
    except RuntimeError as error:
        outputs["groundedness"] = error
    answer = ResearchAnswer(summary=_GOOD, evidence_ids=["ra-1"], limitations=[])
    with pytest.raises(scoring.JudgeError, match="content filter") as caught:
        asyncio.run(scoring.judge_scores("gas", answer, _gas_evidence(), _RUBRIC, "synthetic"))
    assert caught.value.content_filtered
    assert "Chat Completions" not in str(caught.value)

    async def judge_scores(*args):
        raise caught.value

    monkeypatch.setattr(scoring, "judge_scores", judge_scores)
    state = tmp_path / "state"
    _patch_live(monkeypatch, [_GOOD])
    definition = {"live_cases": [{**_RUBRIC, "id": "gas", "question": "gas"}]}
    (case,) = asyncio.run(evaluation._live(state, definition, judge=True))
    assert case["status"] == "scored" and case["judge_status"] == "content_filtered"
    assert case["content_filtered"]["stage"] == "judge"
    assert case["scores"]["deterministic"] and case["scores"]["judge"] is None
    assert case["passed"]
    report = {"controls": [], "live_cases": [case], "scoring": "deterministic rubric and judge"}
    lines = evaluation.format_report(report).splitlines()
    deterministic = lines[lines.index("Content scores, deterministic (1-5):") + 2]
    judged = lines[lines.index("Content scores, judge (1-5):") + 2]
    assert deterministic.rstrip().endswith("yes") and "filter" not in deterministic
    assert "filtered" in judged and "not judged" in judged


def test_judge_output_withheld_by_content_filter_is_not_a_verdict(tmp_path, monkeypatch):
    from workshop_lab.research import scoring

    _, outputs, _ = _fake_evaluation_sdk(tmp_path, monkeypatch)
    # The SDK parsed a plausible score from text the provider then cut off.
    outputs["relevance"] = {
        "relevance": 4.0,
        "relevance_reason": "partial",
        "relevance_properties": {"finish_reason": "content_filter"},
    }
    answer = ResearchAnswer(summary=_GOOD, evidence_ids=["ra-1"], limitations=[])
    with pytest.raises(scoring.JudgeError, match="withheld") as caught:
        asyncio.run(scoring.judge_scores("gas", answer, _gas_evidence(), _RUBRIC, "synthetic"))
    assert caught.value.content_filtered


def test_judge_scores_are_compared_only_with_the_same_judge(state, monkeypatch):
    from workshop_lab.research import scoring

    async def judge_scores(*args):
        return {"groundedness": {"score": 4.0, "reason": "ok"}}

    monkeypatch.setattr(scoring, "judge_scores", judge_scores)
    _patch_live(monkeypatch, [_GOOD])
    definition = {"live_cases": [{**_RUBRIC, "id": "gas", "question": "gas"}]}
    (case,) = asyncio.run(evaluation._live(state, definition, judge=True))
    assert case["passed"] and case["scores"]["judge"]["groundedness"]["score"] == 4.0
    sdk = {"scorer": "azure-ai-evaluation", "version": "1.18.12", "metrics": ["groundedness"]}
    run = {"scoring_version": evaluation.SCORING_VERSION, "judge": sdk, "live_cases": [case]}
    same = evaluation.compare_reports(run, run)
    assert same["judge_compared"] and "judge" in same["cases"]["gas"]
    old = {**run, "judge": None, "scoring": "deterministic rubric and LLM judge"}
    mixed = evaluation.compare_reports(old, run)
    assert not mixed["judge_compared"] and "judge" not in mixed["overall"]
    assert "deterministic" in mixed["cases"]["gas"] and "judge" not in mixed["cases"]["gas"]
    report = {"controls": [], "live_cases": [case], "comparison": mixed}
    assert "Judge scores not compared" in evaluation.format_report(report)


def test_judge_without_the_sdk_fails_before_any_evaluation(state, monkeypatch):
    from workshop_lab.research import scoring

    def missing():
        raise ImportError("--judge llm uses the azure-ai-evaluation SDK")

    monkeypatch.setattr(scoring, "judge_identity", missing)
    with pytest.raises(ResearchError, match="azure-ai-evaluation"):
        evaluation.evaluate(state, live=True, judge=True)
    assert not (state / "research-evaluation.json").exists()


def test_live_answers_with_unverified_citations_are_not_scored(state, monkeypatch):
    _patch_live(monkeypatch, ["Supply 82,000 MMBtu [ra-1] [invented]."])
    definition = {"live_cases": [{**_RUBRIC, "id": "gas", "question": "gas"}]}
    (case,) = asyncio.run(evaluation._live(state, definition))
    assert case["runs"][0]["precondition"]["verified_citations"] is False
    assert "scores" not in case["runs"][0] and not case["passed"]


def test_live_only_options_require_live(state):
    with pytest.raises(ResearchError, match="--live"):
        evaluation.evaluate(state, judge=True)
    with pytest.raises(ResearchError, match="--live"):
        evaluation.evaluate(state, live_data=True)


_GOOD = "Supply 82,000 exceeds demand 67,000 by 15,000 MMBtu [ra-1]."


def test_synthetic_scenarios_ignore_configured_source_modes(state, monkeypatch):
    monkeypatch.setenv("RESEARCH_SNOWFLAKE_MODE", "live")
    monkeypatch.setenv("RESEARCH_RIGHTANGLE_MODE", "live")
    seen = []
    _patch_live(monkeypatch, [_GOOD], seen=seen)
    definition = {"live_cases": [{**_RUBRIC, "id": "gas", "question": "gas"}]}
    (case,) = asyncio.run(evaluation._live(state, definition))
    assert {item.mode for item in seen[0].statuses()} == {"simulated"}
    assert case["status"] == "scored" and case["passed"]
    assert set(case["source_modes"].values()) == {"simulated"}


def test_non_simulated_evidence_in_a_synthetic_scenario_is_flagged_not_scored(state, monkeypatch):
    (item,) = _gas_evidence()
    _patch_live(monkeypatch, [_GOOD], evidence=[item.model_copy(update={"mode": "live"})])
    definition = {"live_cases": [{**_RUBRIC, "id": "gas", "question": "gas"}]}
    (case,) = asyncio.run(evaluation._live(state, definition))
    assert case["status"] == "incompatible" and case["score"] is None
    assert not case["metrics"] and not case["scores"]["deterministic"] and not case["passed"]
    assert "ra-1 is live evidence" in case["incompatible"][0]
    report = {"controls": [], "live_cases": [case], "data": "synthetic"}
    assert "Incompatible data (not scored)" in evaluation.format_report(report)


def test_live_data_case_without_required_live_source_makes_no_inference(state, monkeypatch):
    from workshop_lab.research import agent

    monkeypatch.delenv("RESEARCH_ERCOT_MODE", raising=False)

    async def must_not_run(*args, **kwargs):
        raise AssertionError("inference must not run on incompatible data")

    monkeypatch.setattr(agent, "run_research", must_not_run)
    case = {**_RUBRIC, "id": "power", "question": "power", "requires": {"ercot": ["live"]}}
    (result,) = asyncio.run(evaluation._live(state, {"live_data_cases": [case]}, data="configured"))
    assert result["status"] == "incompatible" and result["score"] is None
    assert result["incompatible"] == ["ercot is in simulated mode; this case needs live"]
    assert result["source_modes"]["ercot"] == "simulated"


def test_live_data_rubrics_reject_fixture_numbers():
    case = {**_RUBRIC, "id": "power", "question": "power", "requires": {"ercot": ["live"]}}
    assert not evaluation._valid_live_data_case(case)
    numberless = {
        **case,
        "expected_points": [{"point": "Price", "terms": ["mwh"]}],
    }
    assert evaluation._valid_live_data_case(numberless)
    assert not evaluation._valid_live_data_case(
        {**numberless, "requires": {"ercot": ["simulated"]}}
    )
    assert evaluation._cases()["live_data_cases"]


def test_reports_on_different_data_are_not_compared():
    version = {"scoring_version": evaluation.SCORING_VERSION}
    with pytest.raises(ResearchError, match="different data"):
        evaluation.compare_reports(
            {**version, "live_cases": []}, {**version, "data": "configured", "live_cases": []}
        )


def test_each_evaluation_uses_fresh_synthetic_state_that_is_removed(state, monkeypatch):
    seen = []
    _patch_live(monkeypatch, [_GOOD] * 20, seen=seen)
    evaluation.evaluate(state, live=True)
    first = {registry.path.parent for registry in seen}
    seen.clear()
    report = evaluation.evaluate(state, live=True)
    second = {registry.path.parent for registry in seen}
    assert len(first) == len(second) == 1 and first != second
    for directory in first | second:
        assert directory.parent == state and directory.name.startswith("evaluation-scenarios-")
        assert not directory.exists()
    (run,) = report["live_cases"][0]["runs"]
    assert run["evidence"][0]["id"] == "ra-1" and run["evidence"][0]["citation"]
    assert set(run["configured_source_modes"].values()) == {"simulated"}


def test_live_data_from_dotenv_records_configured_and_actual_modes(state, monkeypatch, tmp_path):
    from workshop_lab.research import agent

    async def must_not_run(*args, **kwargs):
        raise AssertionError("inference must not run on incompatible data")

    monkeypatch.setattr(agent, "run_research", must_not_run)
    monkeypatch.delenv("RESEARCH_ERCOT_MODE", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("RESEARCH_ERCOT_MODE=live\n", encoding="utf-8")
    try:
        report = evaluation.evaluate(state, live=True, live_data=True)
    finally:
        os.environ.pop("RESEARCH_ERCOT_MODE", None)
    case = next(item for item in report["live_cases"] if item["id"] == "live-data-ercot-power")
    # No credentials: configured live, but the mock API was actually used.
    assert case["configured_source_modes"]["ercot"] == "live"
    assert case["source_modes"]["ercot"] == "mock"
    assert case["status"] == "incompatible" and case["score"] is None


def test_live_data_rejects_simulated_or_mock_evidence_from_any_source():
    from types import SimpleNamespace

    (item,) = _gas_evidence()
    status = SimpleNamespace(source="ercot", mode="live", available=True, detail="")
    requires = {"ercot": ["live"]}
    problems = evaluation._incompatibilities(requires, [status], [item], "configured")
    assert problems == [
        "ra-1 is simulated evidence; live-data cases need live data from every source"
    ]
    assert not evaluation._incompatibilities(requires, [status], [item], "synthetic")


def test_baseline_cases_with_different_source_modes_are_not_compared(state, monkeypatch):
    definition = {"live_cases": [{**_RUBRIC, "id": "gas", "question": "gas"}]}
    _patch_live(monkeypatch, [_GOOD, _GOOD])
    (baseline,) = asyncio.run(evaluation._live(state, definition))
    (candidate,) = asyncio.run(evaluation._live(state, definition))
    candidate["runs"][0]["source_modes"] = {"rightangle": "live"}
    version = {"scoring_version": evaluation.SCORING_VERSION}
    comparison = evaluation.compare_reports(
        {**version, "live_cases": [baseline]}, {**version, "live_cases": [candidate]}
    )
    assert comparison["source_modes_changed"] == ["gas"] and not comparison["cases"]
    assert comparison["unscored"] == ["gas"]
    report = {**version, "controls": [], "live_cases": [candidate], "comparison": comparison}
    assert "Not compared (source modes changed): gas" in evaluation.format_report(report)


def test_any_failed_repeat_leaves_the_case_unscored(state, monkeypatch):
    from workshop_lab.research.ui import evaluation_rows

    _patch_live(monkeypatch, [_GOOD, "Supply 82,000 MMBtu [ra-1] [invented]."])
    definition = {"live_cases": [{**_RUBRIC, "id": "gas", "question": "gas"}]}
    (case,) = asyncio.run(evaluation._live(state, definition, repeat=2))
    assert case["runs"][0]["scores"]["deterministic"]
    assert case["status"] == "failed" and case["score"] is None
    assert not case["metrics"] and not case["scores"]["deterministic"] and not case["passed"]
    report = {"controls": [], "live_cases": [case]}
    assert "verified_citations" in evaluation.format_report(report)
    assert evaluation_rows(report)[0]["Score"] == "not scored"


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
