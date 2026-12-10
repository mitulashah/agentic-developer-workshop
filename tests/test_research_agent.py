import asyncio
import json
from datetime import datetime, timezone

import httpx
import pytest

from workshop_lab.research.models import Evidence, ResearchAnswer, ResearchError, SourceStatus


@pytest.fixture(autouse=True)
def research_telemetry(tmp_path, monkeypatch):
    from workshop_lab.research.telemetry import configure_telemetry

    for key in ("OTEL_EXPORTER_OTLP_ENDPOINT", "APPLICATIONINSIGHTS_CONNECTION_STRING"):
        monkeypatch.delenv(key, raising=False)
    provider = configure_telemetry(tmp_path)
    yield
    provider.force_flush()


def evidence():
    return Evidence(
        id="weather-test",
        source="weather",
        provider="test fixture",
        mode="simulated",
        observed_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        citation="fixture weather record 1",
        text="A synthetic temperature observation.",
        units="degC",
        record={"metric": "temperature", "value": "20", "location": "Houston"},
    )


class RegistryDouble:
    def __init__(self, state_dir=None):
        pass

    def search(self, source, query, limit=5):
        if source == "rightangle":
            raise ResearchError("Live RightAngle requires ENDPOINT; token sk-test-123456 set.")
        if source == "snowflake":
            raise RuntimeError("connector crashed with secret details")
        return [evidence()]

    def statuses(self):
        return [
            SourceStatus(
                source="weather",
                provider="test fixture",
                mode="simulated",
                available=True,
                detail="Test only",
            ),
            SourceStatus(
                source="rightangle",
                provider="approved bridge",
                mode="live",
                available=True,
                detail="Configured, not verified",
            ),
        ]


def test_grounding_requires_actual_tool_and_valid_inline_citations():
    from workshop_lab.research.agent import ResearchSession, finalize_answer

    session = ResearchSession(RegistryDouble())
    answer = ResearchAnswer(
        summary="Weather [weather-test].", evidence_ids=["weather-test"], limitations=[]
    )
    with pytest.raises(ResearchError, match="did not call"):
        finalize_answer(session, answer)
    asyncio.run(session.search("weather", "temperature"))
    result = finalize_answer(session, answer)
    assert any("simulated" in note for note in result.limitations)
    assert any("48-hour" in note for note in result.limitations)
    with pytest.raises(ResearchError, match="did not retrieve"):
        finalize_answer(session, answer.model_copy(update={"evidence_ids": ["invented"]}))
    with pytest.raises(ResearchError, match="inline"):
        finalize_answer(session, answer.model_copy(update={"summary": "Uncited temperature."}))


def test_unavailable_source_is_not_replaced_by_simulated_success(monkeypatch):
    from workshop_lab.research.agent import ResearchSession, finalize_answer, source_statuses

    monkeypatch.setenv("RESEARCH_RIGHTANGLE_TOKEN", "sk-test-123456")
    session = ResearchSession(RegistryDouble())
    payload = json.loads(asyncio.run(session.search("rightangle", "positions")))
    assert payload["evidence"] == []
    # The model is told what went wrong, but never a configured secret.
    assert payload["error"].startswith("rightangle is unavailable: Live RightAngle requires")
    assert "sk-test-123456" not in json.dumps(payload)
    crashed = json.loads(asyncio.run(session.search("snowflake", "positions")))
    assert crashed["error"] == "snowflake is unavailable: search failed (RuntimeError)"
    answer = finalize_answer(
        session, ResearchAnswer(summary="Cannot verify.", evidence_ids=[], limitations=[])
    )
    assert any("No evidence" in note for note in answer.limitations)
    assert not source_statuses(session)[1].available


def test_search_budget_and_repeats_return_guidance_instead_of_tool_errors():
    from workshop_lab.research.agent import ResearchSession

    session = ResearchSession(RegistryDouble(), max_searches=2)
    first = json.loads(asyncio.run(session.search("weather", "temperature")))
    assert first["error"] is None and first["note"] is None
    repeat = json.loads(asyncio.run(session.search("weather", "temperature yesterday")))
    assert "already retrieved" in repeat["note"]
    over = json.loads(asyncio.run(session.search("weather", "wind")))
    assert over["evidence"] == [] and over["error"].startswith("Search limit reached (2")
    invalid = json.loads(asyncio.run(session.search("weather", " ")))
    assert "nonempty query" in invalid["error"]


def test_research_tool_does_not_raise_after_many_ercot_searches(tmp_path, monkeypatch):
    # The framework turns a raised tool error into an opaque ToolException.
    from workshop_lab.research.agent import MAX_SEARCHES, ResearchSession
    from workshop_lab.research.sources import SourceRegistry

    monkeypatch.setenv("RESEARCH_ERCOT_MODE", "mock")
    session = ResearchSession(SourceRegistry(tmp_path))
    results = [
        json.loads(asyncio.run(session.search("ercot", f"West hub price day {day}")))
        for day in range(MAX_SEARCHES + 3)
    ]
    assert "query does not select other hubs" in results[0]["note"]
    assert "already retrieved" in results[1]["note"]
    assert results[-1]["error"].startswith("Search limit reached")


def test_conflicting_comparable_values_are_flagged():
    from workshop_lab.research.agent import ResearchSession, finalize_answer

    session = ResearchSession(RegistryDouble())
    asyncio.run(session.search("weather", "temperature"))
    other = evidence().model_copy(
        update={
            "id": "weather-other",
            "record": {"metric": "temperature", "value": "21", "location": "Houston"},
        }
    )
    session.evidence[other.id] = other
    answer = finalize_answer(
        session,
        ResearchAnswer(
            summary="Conflicting temperatures [weather-test] [weather-other].",
            evidence_ids=["weather-test", "weather-other"],
            limitations=[],
        ),
    )
    assert any("Conflicting observations" in note for note in answer.limitations)


@pytest.mark.parametrize(
    ("auth", "effort", "scope"),
    [
        ("key", "", ""),
        ("entra", "", "https://ai.azure.com/.default"),
        ("entra", "", "api://workshop-gateway/.default"),
        ("key", "low", ""),
    ],
)
def test_real_sdk_protocol_uses_tools_and_typed_answer_without_live_claim(
    auth, effort, scope, monkeypatch, tmp_path
):
    import workshop_lab.research.agent as module

    requests = []
    tokens = []
    real_client = httpx.AsyncClient

    def respond(request):
        payload = json.loads(request.content)
        requests.append(payload)
        expected = "test-key" if auth == "key" else f"entra-token-{len(tokens)}"
        assert request.headers["authorization"] == f"Bearer {expected}"
        assert str(request.url).endswith("/v1/chat/completions")
        assert payload["response_format"]["type"] == "json_schema"
        assert payload.get("reasoning_effort") == (effort or None)
        if not any(message["role"] == "tool" for message in payload["messages"]):
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "research-call",
                        "type": "function",
                        "function": {
                            "name": "search_source",
                            "arguments": json.dumps({"source": "weather", "query": "temperature"}),
                        },
                    }
                ],
            }
            reason = "tool_calls"
        else:
            message = {
                "role": "assistant",
                "content": json.dumps(
                    {
                        "summary": "Synthetic temperature evidence [weather-test].",
                        "evidence_ids": ["weather-test"],
                        "limitations": ["SDK transport double."],
                    }
                ),
            }
            reason = "stop"
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "created": 0,
                "model": "test-model",
                "choices": [{"index": 0, "message": message, "finish_reason": reason}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            },
        )

    class LocalClient(real_client):
        def __init__(self, **kwargs):
            assert kwargs["follow_redirects"] is False
            super().__init__(transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr(module.httpx, "AsyncClient", LocalClient)
    monkeypatch.setattr(module, "SourceRegistry", RegistryDouble)
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.delenv("LLM_API", raising=False)
    monkeypatch.setenv("LLM_REASONING_EFFORT", effort)
    monkeypatch.setenv("LLM_ENTRA_SCOPE", scope)
    if auth == "key":
        monkeypatch.setenv("LLM_ENDPOINT", "https://llm.example/v1/")
        monkeypatch.setenv("LLM_API_KEY", "test-key")
        monkeypatch.delenv("LLM_AUTH", raising=False)
    else:

        async def token():
            tokens.append(None)
            return f"entra-token-{len(tokens)}"

        monkeypatch.setenv("LLM_ENDPOINT", "https://demo.openai.azure.com/openai/v1/")
        monkeypatch.setenv("LLM_AUTH", "entra")
        monkeypatch.delenv("LLM_API_KEY", raising=False)
        expected_scope = scope

        def provider(*, scope):
            assert scope == expected_scope
            return token

        monkeypatch.setattr(module, "entra_token_provider", provider)
        monkeypatch.setattr(module, "_TOKEN_PROVIDERS", {})
    monkeypatch.chdir(tmp_path)
    result = asyncio.run(module.run_research("Research the weather.", tmp_path))
    assert len(requests) == 2
    # The token is fetched once up front and then per request, so refreshed tokens are used.
    assert len(tokens) == (0 if auth == "key" else 3)
    assert result.answer.evidence_ids == ["weather-test"]
    assert result.activity[0].tool == "search_source"
    assert len(result.trace_id) == 32 and int(result.trace_id, 16) > 0
    assert (tmp_path / "latest-run.json").exists()


def _responses_payload(response_id, output):
    return {
        "id": response_id,
        "object": "response",
        "created_at": 0,
        "status": "completed",
        "model": "test-model",
        "output": output,
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        "usage": {
            "input_tokens": 10,
            "output_tokens": 5,
            "total_tokens": 15,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 0},
        },
    }


@pytest.mark.parametrize("auth", ["key", "entra"])
def test_responses_api_uses_tools_typed_answer_and_reasoning_effort(auth, monkeypatch, tmp_path):
    import workshop_lab.research.agent as module

    requests = []
    real_client = httpx.AsyncClient

    def respond(request):
        payload = json.loads(request.content)
        requests.append(payload)
        assert str(request.url) == "https://llm.example/v1/responses"
        expected = "test-key" if auth == "key" else "entra-token"
        assert request.headers["authorization"] == f"Bearer {expected}"
        assert payload["reasoning"] == {"effort": "low"}
        assert "reasoning_effort" not in payload
        assert payload["text"]["format"]["type"] == "json_schema"
        assert payload["tools"][0]["name"] == "search_source"
        if len(requests) == 1:
            output = [
                {
                    "type": "function_call",
                    "id": "fc_1",
                    "call_id": "call_1",
                    "name": "search_source",
                    "arguments": json.dumps({"source": "weather", "query": "temperature"}),
                    "status": "completed",
                }
            ]
        else:
            assert any(item.get("type") == "function_call_output" for item in payload["input"])
            answer = {
                "summary": "Synthetic temperature evidence [weather-test].",
                "evidence_ids": ["weather-test"],
                "limitations": ["SDK transport double."],
            }
            output = [
                {
                    "type": "message",
                    "id": "msg_1",
                    "role": "assistant",
                    "status": "completed",
                    "content": [
                        {"type": "output_text", "text": json.dumps(answer), "annotations": []}
                    ],
                }
            ]
        return httpx.Response(200, json=_responses_payload(f"resp_{len(requests)}", output))

    class LocalClient(real_client):
        def __init__(self, **kwargs):
            assert kwargs["follow_redirects"] is False
            super().__init__(transport=httpx.MockTransport(respond), **kwargs)

    async def token():
        return "entra-token"

    monkeypatch.setattr(module.httpx, "AsyncClient", LocalClient)
    monkeypatch.setattr(module, "SourceRegistry", RegistryDouble)
    monkeypatch.setattr(module, "entra_token_provider", lambda **kwargs: token)
    monkeypatch.setattr(module, "_TOKEN_PROVIDERS", {})
    monkeypatch.setenv("LLM_ENDPOINT", "https://llm.example/v1/")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_API", "responses")
    monkeypatch.setenv("LLM_REASONING_EFFORT", "low")
    monkeypatch.delenv("LLM_API_KEY_HEADER", raising=False)
    if auth == "key":
        monkeypatch.setenv("LLM_API_KEY", "test-key")
        monkeypatch.delenv("LLM_AUTH", raising=False)
    else:
        monkeypatch.setenv("LLM_AUTH", "entra")
        monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    result = asyncio.run(module.run_research("Research the weather.", tmp_path))
    assert len(requests) == 2
    assert result.answer.evidence_ids == ["weather-test"]
    assert result.activity[0].tool == "search_source"
    assert (tmp_path / "latest-run.json").exists()


def test_responses_api_failure_has_no_chat_fallback(monkeypatch, tmp_path):
    import workshop_lab.research.agent as module
    from workshop_lab.research.models import ModelInferenceError

    urls = []
    real_client = httpx.AsyncClient

    def respond(request):
        urls.append(str(request.url))
        return httpx.Response(404, text="not found")

    class LocalClient(real_client):
        def __init__(self, **kwargs):
            super().__init__(transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr(module.httpx, "AsyncClient", LocalClient)
    monkeypatch.setattr(module, "SourceRegistry", RegistryDouble)
    monkeypatch.setenv("LLM_ENDPOINT", "https://llm.example/v1/")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_API", "responses")
    for key in ("LLM_AUTH", "LLM_API_KEY_HEADER", "LLM_REASONING_EFFORT"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ModelInferenceError, match="HTTP 404"):
        asyncio.run(module.run_research("Research the weather.", tmp_path))
    assert urls == ["https://llm.example/v1/responses"]
    assert not (tmp_path / "latest-run.json").exists()


def test_entra_sign_in_failure_is_reported_without_fallback(monkeypatch, tmp_path):
    from azure.core.exceptions import ClientAuthenticationError

    import workshop_lab.research.agent as module

    calls = []

    class NoNetwork(httpx.AsyncClient):
        def __init__(self, **kwargs):
            def refuse(request):
                calls.append(request)
                raise AssertionError("no model call without a token")

            super().__init__(transport=httpx.MockTransport(refuse), **kwargs)

    async def token():
        raise ClientAuthenticationError("no credential")

    monkeypatch.setattr(module.httpx, "AsyncClient", NoNetwork)
    monkeypatch.setattr(module, "SourceRegistry", RegistryDouble)
    monkeypatch.setattr(module, "entra_token_provider", lambda **kwargs: token)
    monkeypatch.setattr(module, "_TOKEN_PROVIDERS", {})
    monkeypatch.setenv("LLM_ENDPOINT", "https://demo.openai.azure.com/openai/v1/")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_AUTH", "entra")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ResearchError, match="Entra ID sign-in"):
        asyncio.run(module.run_research("Research the weather.", tmp_path))
    assert calls == []
    assert not (tmp_path / "latest-run.json").exists()


def test_grouped_citations_are_accepted_and_missing_ids_are_named():
    from workshop_lab.research.agent import ResearchSession, finalize_answer
    from workshop_lab.research.models import CitationError

    session = ResearchSession(RegistryDouble())
    asyncio.run(session.search("weather", "temperature"))
    other = evidence().model_copy(update={"id": "weather-other", "record": {}})
    session.evidence[other.id] = other
    ids = ["weather-test", "weather-other"]
    for summary in (
        "Mild weather [weather-test, weather-other].",
        "Mild weather [weather-test; weather-other].",
        "Mild weather \u3010weather-test\u3011 and [weather-other].",
    ):
        finalize_answer(session, ResearchAnswer(summary=summary, evidence_ids=ids, limitations=[]))
    with pytest.raises(CitationError, match="not cited inline: weather-other"):
        finalize_answer(
            session,
            ResearchAnswer(summary="Mild [weather-test].", evidence_ids=ids, limitations=[]),
        )
    with pytest.raises(CitationError, match="unverified inline citation: invented"):
        finalize_answer(
            session,
            ResearchAnswer(
                summary="Mild [weather-test, invented].",
                evidence_ids=["weather-test"],
                limitations=[],
            ),
        )


def _answer_message(summary, ids):
    return {
        "role": "assistant",
        "content": json.dumps({"summary": summary, "evidence_ids": ids, "limitations": []}),
    }


@pytest.mark.parametrize("fixed", [True, False])
def test_citation_failure_gets_one_corrective_retry(fixed, monkeypatch, tmp_path):
    import workshop_lab.research.agent as module
    from workshop_lab.research.models import CitationError

    requests = []
    real_client = httpx.AsyncClient

    def respond(request):
        payload = json.loads(request.content)
        requests.append(payload)
        if len(requests) == 1:
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call",
                        "type": "function",
                        "function": {
                            "name": "search_source",
                            "arguments": json.dumps({"source": "weather", "query": "temp"}),
                        },
                    }
                ],
            }
            reason = "tool_calls"
        elif len(requests) == 3 and fixed:
            message = _answer_message("Mild weather [weather-test].", ["weather-test"])
            reason = "stop"
        else:
            message = _answer_message("Mild weather, see evidence.", ["weather-test"])
            reason = "stop"
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "created": 0,
                "model": "test-model",
                "choices": [{"index": 0, "message": message, "finish_reason": reason}],
            },
        )

    class LocalClient(real_client):
        def __init__(self, **kwargs):
            super().__init__(transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr(module.httpx, "AsyncClient", LocalClient)
    monkeypatch.setattr(module, "SourceRegistry", RegistryDouble)
    monkeypatch.setenv("LLM_ENDPOINT", "https://llm.example/v1/")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    for key in ("LLM_AUTH", "LLM_API_KEY_HEADER", "LLM_API", "LLM_REASONING_EFFORT"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(tmp_path)
    if fixed:
        result = asyncio.run(module.run_research("Research the weather.", tmp_path))
        assert result.answer.summary == "Mild weather [weather-test]."
        assert (tmp_path / "latest-run.json").exists()
    else:
        with pytest.raises(CitationError, match="not cited inline: weather-test"):
            asyncio.run(module.run_research("Research the weather.", tmp_path))
        assert not (tmp_path / "latest-run.json").exists()
    # Exactly one retry, and it names the missing ID.
    assert len(requests) == 3
    retry = json.loads(requests[2]["messages"][-1]["content"])
    assert "weather-test" in retry["citation_problem"]
    assert retry["previous_answer"]["summary"] == "Mild weather, see evidence."


SECRET_KEY = "sk-test-secret-value-1234567890"


def _http_failure(status, body):
    def respond(request):
        return httpx.Response(status, text=body)

    return respond


def _raise(error):
    def respond(request):
        raise error

    return respond


def _filtered_completion(request):
    # A valid-looking answer the provider marked as withheld by its content filter.
    answer = {"summary": "Mild weather [x].", "evidence_ids": ["x"], "limitations": []}
    return httpx.Response(
        200,
        json={
            "id": "c",
            "object": "chat.completion",
            "created": 0,
            "model": "test-model",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "content_filter",
                    "message": {"role": "assistant", "content": json.dumps(answer)},
                }
            ],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        },
    )


def _wrapped(error):
    try:
        raise error
    except Exception as cause:
        try:
            raise httpx.ConnectError("connection failed") from cause
        except httpx.ConnectError as wrapped:
            return wrapped


@pytest.mark.parametrize(
    ("respond", "kind", "fragments"),
    [
        (
            _http_failure(500, '{"error": "upstream broke", "api_key": "' + SECRET_KEY + '"}'),
            "http",
            ["HTTP 500", "upstream broke", "[redacted]"],
        ),
        (
            _http_failure(
                400,
                "Function tools with reasoning_effort are not supported in "
                "/v1/chat/completions. Use /v1/responses.",
            ),
            "http",
            ["HTTP 400", "LLM_API=responses", "LLM_REASONING_EFFORT=none"],
        ),
        (
            _http_failure(429, "rate limited"),
            "http",
            ["HTTP 429", "rate limited"],
        ),
        (
            _http_failure(401, "Access denied due to invalid subscription key."),
            "authentication",
            ["HTTP 401", "LLM_API_KEY_HEADER"],
        ),
        (_http_failure(403, "forbidden"), "authentication", ["HTTP 403"]),
        (
            _raise(httpx.ConnectError("connection refused")),
            "network",
            ["connection failure"],
        ),
        (_raise(httpx.ReadTimeout("read timed out")), "network", ["timeout"]),
        (
            _raise(_wrapped(__import__("socket").gaierror(11001, "getaddrinfo failed"))),
            "network",
            ["DNS lookup failure"],
        ),
        (
            _raise(_wrapped(__import__("ssl").SSLError(1, "CERTIFICATE_VERIFY_FAILED"))),
            "network",
            ["TLS failure"],
        ),
        (_raise(RuntimeError("something odd")), "unknown", ["Unknown model inference failure"]),
        (
            _filtered_completion,
            "content_filtered",
            ["Blocked by provider content filter", "finish_reason content_filter"],
        ),
    ],
    ids=[
        "http-500",
        "http-400-api",
        "http-429",
        "auth-401",
        "auth-403",
        "connect",
        "timeout",
        "dns",
        "tls",
        "unknown",
        "output-content-filter",
    ],
)
def test_model_failures_are_classified_without_secrets_or_fallback(
    respond, kind, fragments, monkeypatch, tmp_path
):
    import workshop_lab.research.agent as module
    from workshop_lab.research.models import ModelInferenceError

    real_client = httpx.AsyncClient

    class FailingClient(real_client):
        def __init__(self, **kwargs):
            super().__init__(transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr(module.httpx, "AsyncClient", FailingClient)
    monkeypatch.setattr(module, "SourceRegistry", RegistryDouble)
    monkeypatch.setenv("LLM_ENDPOINT", "https://gateway.example/v1/")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_API_KEY", SECRET_KEY)
    monkeypatch.delenv("LLM_AUTH", raising=False)
    monkeypatch.delenv("LLM_API_KEY_HEADER", raising=False)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ModelInferenceError) as caught:
        asyncio.run(module.run_research("Research the weather.", tmp_path))
    message = str(caught.value)
    assert caught.value.kind == kind
    assert caught.value.host == "gateway.example" and "gateway.example" in message
    assert "ChatClientException" not in message or kind == "unknown"
    assert "No offline fallback" in message
    assert SECRET_KEY not in message
    for fragment in fragments:
        assert fragment in message
    assert not (tmp_path / "latest-run.json").exists()


def test_classifier_walks_context_chain_and_redacts_tokens():
    from openai import APIStatusError

    from workshop_lab.research.inference_errors import classify_inference_error
    from workshop_lab.settings import LiveSettings

    request = httpx.Request("POST", "https://apim.example/v1/chat/completions")
    response = httpx.Response(
        502, request=request, text="bad gateway Authorization: Bearer abc.def.ghi"
    )
    status = APIStatusError("bad gateway", response=response, body=None)
    try:
        try:
            raise status
        except APIStatusError:
            raise RuntimeError("outer")
    except RuntimeError as error:
        outer = error
    settings = LiveSettings("https://apim.example/v1/", "m", "key-value", "key", "")
    failure = classify_inference_error(outer, settings)
    assert (failure.kind, failure.status, failure.host) == ("http", 502, "apim.example")
    assert "abc.def.ghi" not in str(failure) and "[redacted]" in str(failure)


@pytest.mark.parametrize(
    ("cause", "kind"),
    [
        (RuntimeError("something odd"), "unknown"),
        (httpx.ConnectError("refused"), "network"),
        (None, "network"),
    ],
    ids=["wrapped-non-network", "wrapped-transport", "bare"],
)
def test_connection_error_wrapper_is_network_only_with_a_transport_cause(cause, kind):
    # openai 2.x wraps any exception raised while sending as APIConnectionError; 3.x
    # re-raises non-transport errors, so build the 2.x chain directly.
    from openai import APIConnectionError

    from workshop_lab.research.inference_errors import classify_inference_error
    from workshop_lab.settings import LiveSettings

    request = httpx.Request("POST", "https://apim.example/v1/chat/completions")
    try:
        try:
            if cause is not None:
                raise cause
            raise APIConnectionError(request=request)
        except APIConnectionError:
            raise
        except Exception as error:
            raise APIConnectionError(request=request) from error
    except APIConnectionError as error:
        wrapped = error
    settings = LiveSettings("https://apim.example/v1/", "m", "key-value", "key", "")
    assert classify_inference_error(wrapped, settings).kind == kind


def test_missing_model_configuration_does_not_fake_an_answer(monkeypatch, tmp_path):
    from workshop_lab.research.agent import run_research

    monkeypatch.chdir(tmp_path)
    for key in ("LLM_ENDPOINT", "LLM_MODEL", "LLM_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ResearchError, match="real LLM"):
        asyncio.run(run_research("Research the weather.", tmp_path))


def test_conversation_and_memory_are_context_not_evidence(monkeypatch, tmp_path):
    import workshop_lab.research.agent as module
    from workshop_lab.research.conversation import Turn

    payloads = []
    real_client = httpx.AsyncClient

    def respond(request):
        payload = json.loads(request.content)
        payloads.append(payload)
        if not any(message["role"] == "tool" for message in payload["messages"]):
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call",
                        "type": "function",
                        "function": {
                            "name": "search_source",
                            "arguments": json.dumps({"source": "weather", "query": "temperature"}),
                        },
                    }
                ],
            }
            reason = "tool_calls"
        else:
            message = {
                "role": "assistant",
                "content": json.dumps(
                    {
                        "summary": "Cites old turn evidence [old-evidence] and [weather-test].",
                        "evidence_ids": ["old-evidence", "weather-test"],
                        "limitations": [],
                    }
                ),
            }
            reason = "stop"
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "created": 0,
                "model": "test-model",
                "choices": [{"index": 0, "message": message, "finish_reason": reason}],
            },
        )

    class LocalClient(real_client):
        def __init__(self, **kwargs):
            super().__init__(transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr(module.httpx, "AsyncClient", LocalClient)
    monkeypatch.setattr(module, "SourceRegistry", RegistryDouble)
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_ENDPOINT", "https://llm.example/v1/")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.delenv("LLM_AUTH", raising=False)
    history = [
        Turn(question=f"Question {index}", answer="Earlier [old-evidence].") for index in range(8)
    ]
    with pytest.raises(ResearchError):
        asyncio.run(
            module.run_research(
                "And for Houston?",
                tmp_path,
                history=history,
                memories=["Prefer degC."],
                persist=False,
            )
        )
    sent = json.loads(payloads[0]["messages"][-1]["content"])
    assert sent["question"] == "And for Houston?"
    assert [turn["question"] for turn in sent["conversation"]] == [
        f"Question {index}" for index in range(2, 8)
    ]
    assert sent["user_memory"] == ["Prefer degC."]
    assert "never evidence" in payloads[0]["messages"][0]["content"]
