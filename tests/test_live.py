import asyncio

import pytest

from workshop_lab.engine import Lab
from workshop_lab.live import LivePlanner, LiveSettings
from workshop_lab.models import ConfigurationError, InvalidPlan, Request, demo_principal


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
def test_configured_compatible_endpoint_is_explicit_and_key_is_not_in_repr(endpoint):
    settings = LiveSettings(endpoint, "test-model", "synthetic-test-key")
    assert settings.endpoint == endpoint
    assert "synthetic-test-key" not in repr(settings)


def test_real_sdk_uses_endpoint_native_tools_and_structured_output(lab, llm_transport):
    runtime = Lab(
        lab.store,
        lab.telemetry,
        planner=LivePlanner(LiveSettings.from_environment()),
    )
    result = asyncio.run(
        runtime.run(
            Request(demo_principal("scheduler"), "live-test", "Prepare an action for POS-GAS-1001")
        )
    )
    assert result.status == "awaiting_authorization" and result.draft is not None
    assert {item.code for item in result.draft.assessment.findings} == {
        "LONG_PHYSICAL_POSITION",
        "DELIVERY_NOMINATION_MISMATCH",
        "DEMAND_FORECAST_CHANGED",
    }
    requests = llm_transport["requests"]
    assert len(requests) == 2
    assert all(
        str(request.url) == "https://llm.example/v1/chat/completions" for request, _ in requests
    )
    assert all(
        request.headers["authorization"] == "Bearer synthetic-test-key" for request, _ in requests
    )
    assert requests[0][1]["model"] == "test-model"
    assert requests[0][1]["response_format"]["type"] == "json_schema"
    messages = [item for item in requests[1][1]["messages"] if item["role"] == "tool"]
    assert len(messages) == 2
    assert any("LONG_PHYSICAL_POSITION" in item["content"] for item in messages)
    assert all(client.is_closed for client in llm_transport["clients"])
    assert lab.store.submission_count() == 0


@pytest.mark.parametrize("behavior", ["error", "redirect"])
def test_sdk_failures_are_explicit_without_retries_or_fallback(lab, llm_transport, behavior):
    llm_transport["behavior"] = behavior
    runtime = Lab(lab.store, lab.telemetry)
    with pytest.raises(ConfigurationError, match="No offline fallback"):
        asyncio.run(
            runtime.run(
                Request(demo_principal("scheduler"), "live-test", "Investigate POS-GAS-1001")
            )
        )
    assert len(llm_transport["requests"]) == 1
    assert not lab.store.history(demo_principal("scheduler"), "live-test")
    assert all(client.is_closed for client in llm_transport["clients"])
    assert lab.store.submission_count() == 0


def test_a_model_answer_without_reconciliation_is_rejected(lab, llm_transport):
    llm_transport["behavior"] = "no-tool"
    with pytest.raises(InvalidPlan, match="required read-only"):
        asyncio.run(
            Lab(lab.store, lab.telemetry).run(
                Request(demo_principal("scheduler"), "live-test", "Investigate POS-GAS-1001")
            )
        )
    assert lab.store.submission_count() == 0


def test_model_cannot_suppress_an_actual_finding(lab, llm_transport):
    llm_transport["plan"] = llm_transport["plan"].model_copy(
        update={"finding_codes": ["LONG_PHYSICAL_POSITION"]}
    )
    with pytest.raises(InvalidPlan, match="deterministic checks"):
        asyncio.run(
            Lab(lab.store, lab.telemetry).run(
                Request(
                    demo_principal("scheduler"), "live-test", "Prepare an action for POS-GAS-1001"
                )
            )
        )
    assert lab.store.submission_count() == 0
