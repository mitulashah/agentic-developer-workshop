import re
from dataclasses import dataclass, field
from typing import Literal, Never, Protocol

from agent_framework import WorkflowBuilder, WorkflowContext, executor
from opentelemetry.trace import Status, StatusCode

from .knowledge import Knowledge
from .models import ConfigurationError, Document, InvalidPlan, Plan, Request, RunResult, ToolTimeout
from .store import Store
from .telemetry import Telemetry


@dataclass(frozen=True)
class Grounding:
    request: Request
    documents: tuple[Document, ...]
    error: str | None = None
    observed: dict[str, Document] = field(default_factory=dict)


@dataclass(frozen=True)
class Decision:
    grounding: Grounding
    plan: Plan


class Planner(Protocol):
    mode: Literal["offline", "live"]

    async def plan(
        self, grounding: Grounding, history: list[dict[str, str]], knowledge: Knowledge
    ) -> Plan: ...


class OfflinePlanner:
    mode: Literal["offline", "live"] = "offline"

    async def plan(
        self, grounding: Grounding, history: list[dict[str, str]], knowledge: Knowledge
    ) -> Plan:
        if not grounding.documents:
            return Plan(
                action="clarify",
                answer="I don't have a matching source available to you. "
                "Which demo application or VPN issue do you need help with?",
                citations=[],
            )
        document = grounding.documents[0]
        words = set(re.findall(r"[a-z]+", grounding.request.question.lower()))
        wants_ticket = bool(words.intersection({"draft", "ticket", "request"}))
        action = "draft" if wants_ticket and document.permits_ticket else "answer"
        return Plan(action=action, answer=document.text, citations=[document.id])


class Lab:
    def __init__(
        self,
        store: Store,
        telemetry: Telemetry,
        knowledge: Knowledge | None = None,
        planner: Planner | None = None,
    ) -> None:
        self.store = store
        self.telemetry = telemetry
        self.knowledge = knowledge if knowledge is not None else Knowledge()
        self.planner = planner if planner is not None else OfflinePlanner()

    async def run(self, request: Request) -> RunResult:
        if request.mode != self.planner.mode:
            raise ConfigurationError("The requested mode does not match the configured planner.")
        tracer = self.telemetry.tracer

        @executor(id="retrieve")
        async def retrieve(value: Request, ctx: WorkflowContext[Grounding]) -> None:
            with tracer.start_as_current_span("knowledge.search", record_exception=False) as span:
                try:
                    documents = self.knowledge.search(
                        value.question,
                        value.principal,
                        simulate_timeout=value.fault == "search_timeout",
                    )
                except ToolTimeout as error:
                    span.set_status(Status(StatusCode.ERROR, error.code))
                    await ctx.send_message(Grounding(value, (), str(error)))
                    return
                span.set_attribute("document_count", len(documents))
                await ctx.send_message(
                    Grounding(
                        value, documents, observed={document.id: document for document in documents}
                    )
                )

        @executor(id="plan")
        async def plan(value: Grounding, ctx: WorkflowContext[Decision]) -> None:
            with tracer.start_as_current_span("agent.plan", record_exception=False):
                if value.error is not None:
                    decision = Plan(action="clarify", answer=value.error, citations=[])
                else:
                    decision = await self.planner.plan(
                        value,
                        self.store.history(value.request.principal, value.request.session),
                        self.knowledge,
                    )
                await ctx.send_message(Decision(value, decision))

        @executor(id="validate_and_draft")
        async def finish(value: Decision, ctx: WorkflowContext[Never, RunResult]) -> None:
            with tracer.start_as_current_span("application.validate", record_exception=False):
                grounding = value.grounding
                plan_value = value.plan
                visible = {
                    document.id: document
                    for document in self.knowledge.documents
                    if document.id in grounding.observed
                    and document.reader_roles.intersection(request.principal.roles)
                }
                if set(plan_value.citations) - visible.keys():
                    raise InvalidPlan("The plan cites an unavailable source; no draft was created.")
                if plan_value.action != "clarify" and not plan_value.citations:
                    raise InvalidPlan("An answer or draft needs an available source.")
                draft = None
                if plan_value.action == "draft":
                    policies = [
                        visible[identifier]
                        for identifier in plan_value.citations
                        if visible[identifier].permits_ticket
                    ]
                    if not policies:
                        raise InvalidPlan("The cited policy does not permit drafting a ticket.")
                    summary = " ".join(grounding.request.question.split())[:160]
                    draft = self.store.create_draft(
                        request.principal, request.session, summary, policies[0].id
                    )
                status = "awaiting_approval" if draft is not None else plan_value.action
                if grounding.error is not None:
                    status = "blocked"
                self.store.remember(
                    request.principal, request.session, request.question, plan_value.answer
                )
                await ctx.yield_output(
                    RunResult(
                        request.mode,
                        status,
                        plan_value.answer,
                        tuple(plan_value.citations),
                        draft,
                        "TOOL_TIMEOUT" if grounding.error is not None else None,
                    )
                )

        workflow = (
            WorkflowBuilder(start_executor=retrieve, output_from=[finish])
            .add_edge(retrieve, plan)
            .add_edge(plan, finish)
            .build()
        )
        with tracer.start_as_current_span("lab.run", record_exception=False) as span:
            span.set_attribute("mode", request.mode)
            span.set_attribute("framework", "microsoft-agent-framework")
            try:
                events = await workflow.run(request)
            except (InvalidPlan, ToolTimeout) as error:
                span.set_status(Status(StatusCode.ERROR, error.code))
                raise
            outputs = events.get_outputs()
            if len(outputs) != 1 or not isinstance(outputs[0], RunResult):
                raise InvalidPlan("Workflow did not produce exactly one typed result.")
            result = outputs[0]
            span.set_attribute("result_status", result.status)
            if result.error is not None:
                span.set_status(Status(StatusCode.ERROR, result.error))
            return result
