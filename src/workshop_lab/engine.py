import re
from dataclasses import dataclass, field, replace
from typing import Literal, Never, Protocol

from agent_framework import WorkflowBuilder, WorkflowContext, executor
from opentelemetry.trace import Status, StatusCode

from .knowledge import Knowledge
from .models import (
    AccessDenied,
    Assessment,
    ConfigurationError,
    Document,
    ExceptionCase,
    InvalidPlan,
    LabError,
    Plan,
    Principal,
    Request,
    RunResult,
    ToolTimeout,
)
from .store import Store
from .telemetry import Telemetry


@dataclass(frozen=True)
class Grounding:
    request: Request
    documents: tuple[Document, ...]
    error: str | None = None
    error_code: str | None = None
    cargo_id: str | None = None
    assessment: Assessment | None = None
    observed: dict[str, Document] = field(default_factory=dict)


@dataclass(frozen=True)
class Decision:
    grounding: Grounding
    plan: Plan


class Planner(Protocol):
    mode: Literal["control", "live"]

    async def plan(
        self, grounding: Grounding, history: list[dict[str, str]], knowledge: Knowledge
    ) -> Plan: ...


class ControlPlanner:
    """Deterministic model test double, not the workshop agent."""

    mode: Literal["control", "live"] = "control"

    async def plan(
        self, grounding: Grounding, history: list[dict[str, str]], knowledge: Knowledge
    ) -> Plan:
        assessment = grounding.assessment
        if assessment is None:
            return Plan(
                action="clarify",
                answer="Provide exactly one cargo ID, for example CARGO-1001, "
                "so I can review its nomination against the linked contract.",
                citations=[],
                finding_codes=[],
            )
        policies = [document for document in grounding.documents if document.permits_exception]
        codes = sorted(finding.code for finding in assessment.findings)
        citations = list(assessment.sources)
        if not policies:
            return Plan(
                action="clarify",
                answer="The cargo was assessed, but no review policy is available. "
                "I cannot prepare an exception case without that policy.",
                citations=citations,
                finding_codes=codes,
            )
        citations.append(policies[0].id)
        wants_draft = bool(
            re.search(
                r"\b(draft|prepare|open|record|create)\b", grounding.request.question, re.IGNORECASE
            )
        )
        action: Literal["answer", "draft"] = "draft" if wants_draft and codes else "answer"
        if codes:
            detail = "; ".join(
                f"{finding.code}: expected {finding.expected}, observed {finding.observed}"
                for finding in assessment.findings
            )
            answer = f"{assessment.cargo_id}: {len(codes)} discrepancies. {detail}."
        else:
            answer = f"{assessment.cargo_id}: no discrepancy in the implemented checks."
        answer += (
            " This is not commercial or shipping approval; "
            "terminal, pricing and credit checks are outside this baseline."
        )
        return Plan(action=action, answer=answer, citations=citations, finding_codes=codes)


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
        self.planner = planner

    def execute(
        self, identifier: str, principal: Principal, *, simulate_lost_response: bool = False
    ) -> ExceptionCase:
        def current_hash(cargo_id: str) -> str:
            draft = self.store.show_draft(identifier, principal)
            policy = next(
                (item for item in self.knowledge.policies if item.id == draft.policy_id), None
            )
            if (
                policy is None
                or not policy.permits_exception
                or not policy.reader_roles.intersection(principal.roles)
            ):
                raise AccessDenied(
                    "The current desk policy does not permit recording this exception."
                )
            return self.knowledge.book.assess(cargo_id, principal).source_hash

        with self.telemetry.tracer.start_as_current_span(
            "application.record_exception", record_exception=False
        ):
            return self.store.execute(
                identifier,
                principal,
                current_source_hash=current_hash,
                simulate_lost_response=simulate_lost_response,
            )

    async def run(self, request: Request) -> RunResult:
        if self.planner is None:
            from .live import LivePlanner, LiveSettings

            self.planner = LivePlanner(LiveSettings.from_environment())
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
                    await ctx.send_message(Grounding(value, (), str(error), error.code))
                    return
                span.set_attribute("document_count", len(documents))
                identifiers = set(re.findall(r"\bCARGO-\d{4}\b", value.question.upper()))
                await ctx.send_message(
                    Grounding(
                        value,
                        documents,
                        cargo_id=next(iter(identifiers)) if len(identifiers) == 1 else None,
                        observed={document.id: document for document in documents},
                    )
                )

        @executor(id="reconcile_cargo")
        async def assess(value: Grounding, ctx: WorkflowContext[Grounding]) -> None:
            if value.error is not None or value.cargo_id is None:
                await ctx.send_message(value)
                return
            with tracer.start_as_current_span("cargo.reconcile", record_exception=False) as span:
                try:
                    assessment = self.knowledge.book.assess(
                        value.cargo_id,
                        value.request.principal,
                        simulate_timeout=value.request.fault == "reconcile_timeout",
                    )
                except LabError as error:
                    span.set_status(Status(StatusCode.ERROR, error.code))
                    await ctx.send_message(replace(value, error=str(error), error_code=error.code))
                    return
                source_ids = set(assessment.sources)
                value.observed.update(
                    {
                        document.id: document
                        for document in self.knowledge.documents
                        if document.id in source_ids
                    }
                )
                span.set_attribute("finding_count", len(assessment.findings))
                await ctx.send_message(replace(value, assessment=assessment))

        @executor(id="plan")
        async def plan(value: Grounding, ctx: WorkflowContext[Decision]) -> None:
            with tracer.start_as_current_span("agent.plan", record_exception=False):
                if value.error is not None:
                    decision = Plan(
                        action="clarify", answer=value.error, citations=[], finding_codes=[]
                    )
                elif value.assessment is None:
                    decision = Plan(
                        action="clarify",
                        answer="Provide exactly one cargo ID, for example CARGO-1001, "
                        "so I can review its nomination against the linked contract.",
                        citations=[],
                        finding_codes=[],
                    )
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
                assessment = grounding.assessment
                if assessment is not None:
                    if set(plan_value.finding_codes) != {
                        finding.code for finding in assessment.findings
                    }:
                        raise InvalidPlan(
                            "The model's finding codes do not match the deterministic checks."
                        )
                    if not set(assessment.sources).issubset(plan_value.citations):
                        raise InvalidPlan(
                            "The assessment must cite its nomination and linked contract."
                        )
                elif plan_value.action != "clarify" or plan_value.finding_codes:
                    raise InvalidPlan("A cargo decision needs an actual reconciliation result.")
                draft = None
                if plan_value.action == "draft":
                    policies = [
                        visible[identifier]
                        for identifier in plan_value.citations
                        if visible[identifier].permits_exception
                    ]
                    if not policies:
                        raise InvalidPlan("The cited policy does not permit drafting an exception.")
                    if assessment is None:
                        raise InvalidPlan("An exception draft needs a cargo assessment.")
                    draft = self.store.create_draft(
                        request.principal, request.session, assessment, policies[0].id
                    )
                status = "awaiting_approval" if draft is not None else plan_value.action
                if plan_value.action == "answer" and assessment is not None:
                    status = "exceptions_found" if assessment.findings else "within_checked_terms"
                if grounding.error is not None:
                    status = "blocked"
                self.store.remember(
                    request.principal, request.session, request.question, plan_value.answer
                )
                await ctx.yield_output(
                    RunResult(
                        mode=request.mode,
                        status=status,
                        answer=plan_value.answer,
                        citations=tuple(plan_value.citations),
                        assessment=assessment,
                        draft=draft,
                        error=grounding.error_code,
                    )
                )

        workflow = (
            WorkflowBuilder(start_executor=retrieve, output_from=[finish])
            .add_edge(retrieve, assess)
            .add_edge(assess, plan)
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
