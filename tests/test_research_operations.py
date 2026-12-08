"""Research controls and real SDK protocol smoke; never live-model claims."""

import asyncio
import gc
import json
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
    assert report["case_definition"]["scoring_version"] == "1.0"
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
    assert report["passed"] == 8 and report["total"] == 11
    assert all(not case["passed"] and "error_type" in case for case in report["live_cases"])


def test_live_evaluation_requires_evidence_from_several_sources(state, monkeypatch):
    from datetime import datetime, timezone

    from workshop_lab.research import agent
    from workshop_lab.research.models import Evidence, ToolActivity

    evidence = [
        Evidence(
            id=f"{source}-1",
            source=source,
            provider="test",
            mode="simulated",
            observed_at=datetime(2027, 1, 14, tzinfo=timezone.utc),
            citation=f"test://{source}",
            text="Synthetic evidence.",
        )
        for source in ("rightangle", "weather")
    ]

    async def run_research(question, state_dir):
        cited = [item.id for item in evidence if item.source in question]
        return _result(question).model_copy(
            update={
                "answer": ResearchAnswer(
                    summary=" ".join(f"[{item}]" for item in cited),
                    evidence_ids=cited,
                    limitations=["Synthetic data."],
                ),
                "evidence": evidence,
                "activity": [
                    ToolActivity(
                        tool="search_source", source="rightangle", evidence_ids=[], elapsed_ms=0
                    )
                ],
                "model_verified": True,
            }
        )

    monkeypatch.setattr(agent, "run_research", run_research)
    case = {"minimum_citations": 1, "minimum_sources": 2, "minimum_limitations": 1}
    definition = {
        "live_cases": [
            {**case, "id": "one", "question": "rightangle", "minimum_score": 1.0},
            {**case, "id": "two", "question": "rightangle weather", "minimum_score": 1.0},
        ]
    }
    one, two = asyncio.run(evaluation._live(state, definition))
    assert one["metrics"]["minimum_sources"] is False and not one["passed"]
    assert two["metrics"]["minimum_sources"] is True and two["passed"]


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
                id="resp_1", output_text=_result(kwargs["input"]).model_dump_json()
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
