import json

import httpx
import pytest

from workshop_lab.domain import PositionBook
from workshop_lab.engine import ControlPlanner, Lab
from workshop_lab.models import Plan, demo_principal
from workshop_lab.store import Store
from workshop_lab.telemetry import Telemetry


@pytest.fixture
def lab(tmp_path):
    store = Store(tmp_path / "position.sqlite")
    telemetry = Telemetry(tmp_path / "traces.jsonl")
    try:
        yield Lab(store, telemetry, planner=ControlPlanner())
    finally:
        try:
            store.close()
        finally:
            telemetry.close()


@pytest.fixture
def llm_transport(monkeypatch, tmp_path):
    import workshop_lab.live as live

    assessment = PositionBook.load().assess("POS-GAS-1001", demo_principal("scheduler"))
    state = {"requests": [], "clients": [], "behavior": "tools"}
    state["plan"] = Plan(
        action="draft",
        answer="Synthetic model explanation of the physical position.",
        citations=list(assessment.sources),
        finding_codes=sorted({finding.code for finding in assessment.findings}),
        alternative_id="revise_and_store",
    )

    def respond(request):
        payload = json.loads(request.content)
        state["requests"].append((request, payload))
        if state["behavior"] == "error":
            return httpx.Response(
                401,
                json={
                    "error": {
                        "message": "Synthetic authentication failure",
                        "type": "authentication_error",
                    }
                },
            )
        if state["behavior"] == "redirect":
            return httpx.Response(307, headers={"location": "https://another.example/v1/"})
        if state["behavior"] == "tools" and not any(
            message["role"] == "tool" for message in payload["messages"]
        ):
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": f"call-{index}",
                        "type": "function",
                        "function": {
                            "name": name,
                            "arguments": json.dumps({"position_id": "POS-GAS-1001"}),
                        },
                    }
                    for index, name in enumerate(("read_position", "reconcile_position"))
                ],
            }
            finish = "tool_calls"
        else:
            message = {"role": "assistant", "content": state["plan"].model_dump_json()}
            finish = "stop"
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-synthetic",
                "object": "chat.completion",
                "created": 0,
                "model": "test-model",
                "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            },
        )

    class LocalHTTPClient(httpx.AsyncClient):
        def __init__(self, **kwargs):
            assert kwargs["follow_redirects"] is False
            super().__init__(transport=httpx.MockTransport(respond), **kwargs)
            state["clients"].append(self)

    monkeypatch.setattr(live.httpx, "AsyncClient", LocalHTTPClient)
    monkeypatch.setenv("LLM_ENDPOINT", "https://llm.example/v1/")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_API_KEY", "synthetic-test-key")
    monkeypatch.chdir(tmp_path)
    return state
