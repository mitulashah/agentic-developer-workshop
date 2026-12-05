import asyncio
import json
from types import SimpleNamespace

import pytest
from azure.core.exceptions import AzureError

from workshop_lab.engine import Lab
from workshop_lab.live import LivePlanner, LiveSettings
from workshop_lab.models import ConfigurationError, InvalidPlan, Plan, Request, demo_principal


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://demo.services.ai.azure.com/api/projects/lab",
        "https://demo.services.ai.azure.com.attacker.example/api/projects/lab",
        "https://api.openai.com/api/projects/lab",
        "https://user:password@demo.services.ai.azure.com/api/projects/lab",
        "https://demo.services.ai.azure.com:bad/api/projects/lab",
        "https://demo.services.ai.azure.com/api/projects/lab?override=yes",
        "https://demo.services.ai.azure.com/api/projects/lab#fragment",
    ],
)
def test_live_endpoint_cannot_route_to_unapproved_hosts(endpoint):
    with pytest.raises(ConfigurationError):
        LiveSettings(endpoint, "demo-model")


@pytest.fixture
def live_transport(monkeypatch):
    pytest.importorskip("agent_framework_foundry")
    import agent_framework.foundry as provider

    import workshop_lab.live as live

    observed = {}

    class Credential:
        def __init__(self, **kwargs):
            observed["credential"] = self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            observed["credential_closed"] = True

    class Client:
        def __init__(self, **kwargs):
            observed["client_options"] = kwargs

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            observed["client_closed"] = True

    monkeypatch.setattr(live, "AzureCliCredential", Credential)
    monkeypatch.setattr(provider, "FoundryChatClient", Client)
    return observed


@pytest.mark.parametrize(
    "query,citation,accepted",
    [
        ("access", "KB-ACCESS", True),
        ("payroll", "KB-PAYROLL", False),
    ],
)
def test_live_native_tool_identity_evidence_and_explicit_routing(
    lab, monkeypatch, live_transport, query, citation, accepted
):
    import workshop_lab.live as live

    observed = live_transport

    class Agent:
        def __init__(self, *, tools, **kwargs):
            self.tools = tools

        async def run(self, content, *, options):
            observed["input"] = json.loads(content)
            raw = await self.tools[0].invoke(arguments={"query": query}, skip_parsing=True)
            observed["tool_sources"] = json.loads(raw)
            return SimpleNamespace(
                value=Plan(action="answer", answer="Synthetic model response", citations=[citation])
            )

    monkeypatch.setattr(live, "Agent", Agent)
    settings = LiveSettings("https://demo.services.ai.azure.com/api/projects/lab", "demo-model")
    runtime = Lab(lab.store, lab.telemetry, planner=LivePlanner(settings))
    request = Request(demo_principal("alice"), "live-test", "VPN help", mode="live")
    if accepted:
        result = asyncio.run(runtime.run(request))
        assert result.citations == (citation,)
        assert observed["tool_sources"][0]["id"] == citation
    else:
        with pytest.raises(InvalidPlan):
            asyncio.run(runtime.run(request))
        assert observed["tool_sources"] == []
    assert observed["client_options"]["project_endpoint"] == settings.endpoint
    assert observed["client_options"]["model"] == settings.model
    assert observed["client_options"]["credential"] is observed["credential"]
    assert observed["client_closed"] and observed["credential_closed"]
    assert lab.store.ticket_count() == 0


def test_live_sdk_failure_is_an_error_not_offline_success(lab, monkeypatch, live_transport):
    import workshop_lab.live as live

    class Agent:
        def __init__(self, **kwargs):
            pass

        async def run(self, *args, **kwargs):
            raise AzureError("Synthetic model failure")

    monkeypatch.setattr(live, "Agent", Agent)
    runtime = Lab(
        lab.store,
        lab.telemetry,
        planner=LivePlanner(
            LiveSettings("https://demo.services.ai.azure.com/api/projects/lab", "demo-model")
        ),
    )
    with pytest.raises(ConfigurationError, match="No offline fallback"):
        asyncio.run(
            runtime.run(Request(demo_principal("alice"), "live-test", "VPN help", mode="live"))
        )
    assert not lab.store.history(demo_principal("alice"), "live-test")
    assert live_transport["client_closed"] and live_transport["credential_closed"]
