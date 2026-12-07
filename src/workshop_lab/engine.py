import re
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from typing import Literal, Never, Protocol

from agent_framework import WorkflowBuilder, WorkflowContext, executor
from opentelemetry.trace import Status, StatusCode

from .domain import PositionSnapshot, prepare_change, reconcile
from .knowledge import Knowledge
from .models import (
    Assessment,
    ConfigurationError,
    Document,
    Draft,
    InvalidPlan,
    LabError,
    Plan,
    Principal,
    Request,
    RunResult,
    SourceChanged,
    Submission,
    ToolTimeout,
)
from .store import Store, payload_fingerprint
from .telemetry import Telemetry


@dataclass(frozen=True)
class Grounding:
    request: Request
    documents: tuple[Document, ...]
    position_id: str | None = None
    snapshot: PositionSnapshot | None = None
    assessment: Assessment | None = None
    now: datetime | None = None
    error: str | None = None
    error_code: str | None = None
    observed: dict[str, Document] = field(default_factory=dict)


@dataclass(frozen=True)
class Decision:
    grounding: Grounding
    plan: Plan


class Planner(Protocol):
    mode: Literal["control", "live"]

    async def plan(
        self,
        grounding: Grounding,
        history: list[dict[str, str]],
        knowledge: Knowledge,
    ) -> Plan: ...


class ControlPlanner:
    """Test double for controls/evaluation, never the normal workshop agent."""

    mode: Literal["control", "live"] = "control"

    async def plan(
        self,
        grounding: Grounding,
        history: list[dict[str, str]],
        knowledge: Knowledge,
    ) -> Plan:
        assessment = grounding.assessment
        if assessment is None:
            raise InvalidPlan("A recommendation needs reconciled physical evidence.")
        wants_action = bool(
            re.search(
                r"\b(draft|prepare|propose|submit|change)\b",
                grounding.request.question,
                re.IGNORECASE,
            )
        )
        eligible = next((item for item in assessment.alternatives if item.eligible), None)
        action = "draft" if wants_action and eligible is not None else "answer"
        return Plan(
            action=action,
            answer=f"{assessment.position_id}: physical imbalance {assessment.physical_imbalance} "
            f"MMBtu. Causes: {', '.join(assessment.root_causes) or 'none'}. "
            + (
                f"Propose: {eligible.label}. Estimated cost {eligible.estimated_cost_usd} USD. "
                if eligible
                else "No executable nomination change is required or permitted. "
            )
            + "Only explicit named-human authorization can submit. Storage is planned, not moved; "
            f"commodity long remains {assessment.commodity_long} MMBtu.",
            citations=list(assessment.sources),
            finding_codes=sorted({finding.code for finding in assessment.findings}),
            alternative_id=eligible.id if action == "draft" else None,
        )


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

    def snapshot(self, identifier: str, principal: Principal) -> PositionSnapshot:
        return self.store.effective_snapshot(self.knowledge.book.position(identifier, principal))

    def assess(self, identifier: str, principal: Principal) -> Assessment:
        return reconcile(
            self.snapshot(identifier, principal),
            self.store.demo_now(self.knowledge.book.data.simulated_start),
        )

    def execute(
        self,
        identifier: str,
        principal: Principal,
        *,
        simulate_lost_response: bool = False,
    ) -> Submission:
        with self.telemetry.tracer.start_as_current_span(
            "application.submit_nomination",
            record_exception=False,
        ):
            return self.store.execute(
                identifier,
                principal,
                current_assessment=lambda key: self.assess(key, principal),
                simulate_lost_response=simulate_lost_response,
            )

    def authorize_and_submit(
        self,
        identifier: str,
        fingerprint: str,
        principal: Principal,
        *,
        simulate_lost_response: bool = False,
    ) -> Submission:
        with self.telemetry.tracer.start_as_current_span(
            "human.authorize",
            record_exception=False,
        ):
            self.store.approve(identifier, fingerprint, principal)
        return self.execute(identifier, principal, simulate_lost_response=simulate_lost_response)

    def modify(
        self,
        identifier: str,
        fingerprint: str,
        principal: Principal,
        delivery_quantity: Decimal,
    ) -> Draft:
        draft = self.store.show_draft(identifier, principal)
        return self.store.modify(
            identifier,
            fingerprint,
            principal,
            self.assess(draft.assessment.position_id, principal),
            delivery_quantity,
        )

    async def poll(self, principal: Principal, session: str = "monitor") -> list[RunResult]:
        results = []
        for position in self.knowledge.book.data.positions:
            if position.desk not in principal.roles:
                continue
            assessment = self.assess(position.id, principal)
            signature = payload_fingerprint(
                {
                    "source_hash": assessment.source_hash,
                    "findings": [
                        {
                            "code": item.code,
                            "sources": item.sources,
                            "observed": "closed"
                            if item.code == "DEADLINE_PASSED"
                            else item.observed,
                        }
                        for item in assessment.findings
                    ],
                    "blockers": assessment.blockers,
                    "eligible": [item.id for item in assessment.alternatives if item.eligible],
                }
            )
            if signature == self.store.monitor_signature(principal, position.id):
                continue
            if assessment.findings:
                result = await self.run(
                    Request(
                        principal,
                        session,
                        f"Prepare the recommended action for {position.id}",
                        mode=self.planner.mode if self.planner else "live",
                    )
                )
                results.append(result)
            self.store.remember_monitor(principal, position.id, signature)
        return results

    async def run(self, request: Request) -> RunResult:
        if self.planner is None:
            from .live import LivePlanner, LiveSettings

            self.planner = LivePlanner(LiveSettings.from_environment())
        if request.mode != self.planner.mode:
            raise ConfigurationError("The request mode does not match the configured planner.")
        tracer = self.telemetry.tracer

        @executor(id="gather")
        async def gather(value: Request, ctx: WorkflowContext[Grounding]) -> None:
            with tracer.start_as_current_span("sources.gather", record_exception=False):
                try:
                    documents = self.knowledge.search(
                        value.question,
                        value.principal,
                        simulate_timeout=value.fault == "search_timeout",
                    )
                    ids = set(re.findall(r"\bPOS-GAS-\d{4}\b", value.question.upper()))
                    identifier = next(iter(ids)) if len(ids) == 1 else None
                    snapshot = self.snapshot(identifier, value.principal) if identifier else None
                    observed = {document.id: document for document in documents}
                    if snapshot:
                        for document in self.knowledge.documents:
                            if document.id in {feed.id for feed in snapshot.feeds()}:
                                observed[document.id] = document
                    await ctx.send_message(
                        Grounding(
                            value,
                            documents,
                            identifier,
                            snapshot,
                            now=self.store.demo_now(self.knowledge.book.data.simulated_start),
                            observed=observed,
                        )
                    )
                except LabError as error:
                    await ctx.send_message(
                        Grounding(
                            value,
                            (),
                            error=str(error),
                            error_code=error.code,
                        )
                    )

        @executor(id="reconcile_position")
        async def assess(value: Grounding, ctx: WorkflowContext[Grounding]) -> None:
            if value.snapshot is None or value.now is None or value.error:
                await ctx.send_message(value)
                return
            with tracer.start_as_current_span("position.reconcile", record_exception=False) as span:
                if value.request.fault == "reconcile_timeout":
                    await ctx.send_message(
                        replace(
                            value,
                            error="Position reconciliation timed out.",
                            error_code=ToolTimeout.code,
                        )
                    )
                    return
                result = reconcile(value.snapshot, value.now)
                span.set_attribute("finding_count", len(result.findings))
                await ctx.send_message(replace(value, assessment=result))

        @executor(id="recommend")
        async def recommend(value: Grounding, ctx: WorkflowContext[Decision]) -> None:
            with tracer.start_as_current_span("agent.recommend", record_exception=False):
                if value.error or value.assessment is None:
                    decision = Plan(
                        action="clarify",
                        answer=value.error
                        or "Provide exactly one position ID, such as POS-GAS-1001.",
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

        @executor(id="prepare_action")
        async def finish(value: Decision, ctx: WorkflowContext[Never, RunResult]) -> None:
            with tracer.start_as_current_span("application.prepare", record_exception=False):
                grounding, plan = value.grounding, value.plan
                if set(plan.citations) - grounding.observed.keys():
                    raise InvalidPlan("The plan cites an unavailable source.")
                for identifier in plan.citations:
                    if not grounding.observed[identifier].reader_roles.intersection(
                        request.principal.roles
                    ):
                        raise InvalidPlan("The cited evidence is outside this desk.")
                assessment = grounding.assessment
                draft = None
                if assessment is None:
                    if plan.action != "clarify" or plan.finding_codes or plan.alternative_id:
                        raise InvalidPlan("A position decision needs actual reconciled evidence.")
                else:
                    if set(plan.finding_codes) != {item.code for item in assessment.findings}:
                        raise InvalidPlan(
                            "Model finding codes do not match the deterministic checks."
                        )
                    if not set(assessment.sources).issubset(plan.citations):
                        raise InvalidPlan(
                            "Cite every source used in the position and action checks."
                        )
                    if plan.action == "draft":
                        alternative = next(
                            (
                                item
                                for item in assessment.alternatives
                                if item.id == plan.alternative_id
                            ),
                            None,
                        )
                        if (
                            alternative is None
                            or not alternative.eligible
                            or alternative.payload is None
                        ):
                            raise InvalidPlan(
                                "The chosen alternative has no authorized executable payload."
                            )
                        current = self.assess(assessment.position_id, request.principal)
                        if current.source_hash != assessment.source_hash:
                            raise SourceChanged(
                                "Sources changed during inference; reconcile again."
                            )
                        payload = prepare_change(current, Decimal(alternative.payload.delivery_to))
                        draft = self.store.create_draft(
                            request.principal,
                            request.session,
                            current,
                            payload,
                        )
                    elif plan.alternative_id is not None:
                        raise InvalidPlan(
                            "Only an action proposal may select an executable alternative."
                        )
                status = "awaiting_authorization" if draft else plan.action
                if assessment and not draft:
                    status = (
                        "blocked"
                        if assessment.blockers
                        or (
                            assessment.findings
                            and not any(item.eligible for item in assessment.alternatives)
                        )
                        else "intervention_required"
                        if assessment.findings
                        else "balanced"
                    )
                if grounding.error:
                    status = "blocked"
                self.store.remember(
                    request.principal, request.session, request.question, plan.answer
                )
                await ctx.yield_output(
                    RunResult(
                        request.mode,
                        status,
                        plan.answer,
                        tuple(plan.citations),
                        assessment,
                        draft,
                        grounding.error_code,
                    )
                )

        workflow = (
            WorkflowBuilder(start_executor=gather, output_from=[finish])
            .add_edge(gather, assess)
            .add_edge(assess, recommend)
            .add_edge(recommend, finish)
            .build()
        )
        with tracer.start_as_current_span("lab.run", record_exception=False) as span:
            span.set_attribute("mode", request.mode)
            span.set_attribute("framework", "microsoft-agent-framework")
            events = await workflow.run(request)
            outputs = events.get_outputs()
            if len(outputs) != 1 or not isinstance(outputs[0], RunResult):
                raise InvalidPlan("Workflow did not produce exactly one typed result.")
            result = outputs[0]
            span.set_attribute("result_status", result.status)
            if result.error:
                span.set_status(Status(StatusCode.ERROR, result.error))
            return result
