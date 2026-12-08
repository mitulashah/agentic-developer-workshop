"""Foundry Responses protocol hosting; independent of the Streamlit UI."""

from __future__ import annotations

import os
from pathlib import Path

from .models import ResearchError

HOSTING_REQUIREMENT = "agent-framework-foundry-hosting==1.0.0b261112"


def create_hosted_agent(state_dir: Path):
    """Adapt the validated core, not the raw model agent, to the SDK interface."""
    from agent_framework import (
        AgentResponse,
        AgentResponseUpdate,
        BaseAgent,
        Content,
        Message,
        ResponseStream,
        normalize_messages,
    )

    class ResearchHostedAgent(BaseAgent):
        def __init__(self):
            super().__init__(
                name="TradingAnalyticsResearch",
                description="Read-only research with verified citations and explicit limitations.",
            )

        async def _research(self, messages):
            from .agent import run_research

            users = [message for message in normalize_messages(messages) if message.role == "user"]
            if not users or not users[-1].text.strip():
                raise ResearchError("Hosted research requires a nonempty user text question.")
            result = await run_research(users[-1].text, Path(state_dir))
            return result.model_dump_json()

        async def _respond(self, messages):
            text = await self._research(messages)
            return AgentResponse(messages=[Message("assistant", [Content.from_text(text)])])

        async def _stream(self, messages):
            # Research is validated before any output is released; this is one
            # completed response chunk, not token-by-token model streaming.
            text = await self._research(messages)
            yield AgentResponseUpdate(role="assistant", contents=[Content.from_text(text)])

        def run(self, messages=None, *, stream=False, session=None, **kwargs):
            if stream:
                return ResponseStream(self._stream(messages), finalizer=AgentResponse.from_updates)
            return self._respond(messages)

    return ResearchHostedAgent()


def create_server(state_dir: Path):
    os.environ.setdefault("OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT", "false")
    os.environ.setdefault("AGENTSERVER_STATE_ROOT", str(Path(state_dir).resolve() / "host-sdk"))
    try:
        from agent_framework_foundry_hosting import ResponsesHostServer
    except ImportError as exc:
        raise ResearchError(
            f"Foundry hosting requires the optional package {HOSTING_REQUIREMENT}."
        ) from exc
    # The SDK owns protocol, routing, cancellation and lifecycle. Fresh adapters
    # per request keep mutable research sessions out of shared server instances.
    return ResponsesHostServer(
        lambda: create_hosted_agent(state_dir),
        history_source="agent",
        configure_observability=lambda **kwargs: None,
    )


def main(state_dir: Path | None = None, host: str | None = None, port: int | None = None) -> None:
    from .telemetry import configure_telemetry, shutdown_telemetry

    state = state_dir or Path(os.getenv("RESEARCH_STATE_DIR", ".research-state"))
    bind = host or os.getenv("RESEARCH_HOST", "127.0.0.1")
    configure_telemetry(state)
    try:
        create_server(state).run(host=bind, port=port)
    finally:
        shutdown_telemetry()


if __name__ == "__main__":
    main()
