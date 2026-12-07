from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LabError(Exception):
    code = "LAB_ERROR"


class AccessDenied(LabError):
    code = "ACCESS_DENIED"


class ApprovalRequired(LabError):
    code = "APPROVAL_REQUIRED"


class ApprovalMismatch(LabError):
    code = "APPROVAL_MISMATCH"


class ApprovalExpired(LabError):
    code = "APPROVAL_EXPIRED"


class ToolTimeout(LabError):
    code = "TOOL_TIMEOUT"


class ConfigurationError(LabError):
    code = "CONFIGURATION_ERROR"


class InvalidPlan(LabError):
    code = "INVALID_PLAN"


class SourceUnavailable(LabError):
    code = "SOURCE_UNAVAILABLE"


class SourceChanged(LabError):
    code = "SOURCE_CHANGED"


@dataclass(frozen=True)
class Principal:
    name: str
    roles: frozenset[str]


DEMO_IDENTITIES = {
    "scheduler": Principal("scheduler", frozenset({"requester", "authorizer", "gulf_gas"})),
    "trader": Principal("trader", frozenset({"requester", "authorizer", "gulf_gas"})),
    "analyst": Principal("analyst", frozenset({"requester", "gulf_gas"})),
    "other_desk": Principal("other_desk", frozenset({"requester", "authorizer", "north_gas"})),
    "guest": Principal("guest", frozenset()),
}


def demo_principal(name: str) -> Principal:
    try:
        return DEMO_IDENTITIES[name]
    except KeyError as error:
        raise AccessDenied(f"Unknown demo identity: {name}") from error


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["answer", "draft", "clarify"]
    answer: str = Field(min_length=1, max_length=3000)
    citations: list[str] = Field(max_length=20)
    finding_codes: list[str] = Field(max_length=20)
    alternative_id: str | None = Field(default=None, max_length=80)

    @field_validator("citations", "finding_codes")
    @classmethod
    def unique_values(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("Source IDs and finding codes must be unique.")
        return values


@dataclass(frozen=True)
class Document:
    id: str
    title: str
    keywords: tuple[str, ...]
    reader_roles: frozenset[str]
    text: str
    permits_exception: bool


@dataclass(frozen=True)
class Finding:
    code: str
    expected: str
    observed: str
    explanation: str
    sources: tuple[str, ...]


CHECK_VERSION = "physical-position-v1"


@dataclass(frozen=True)
class PositionInputs:
    net_supply: str
    available_supply: str
    demand: str
    delivery_quantity: str
    storage_quantity: str
    inventory: str
    storage_capacity: str
    other_storage_commitments: str
    injection_limit: str
    storage_route_capacity: str
    delivery_capacity: str
    tolerance: str
    storage_fee: str
    routing_fee: str
    imbalance_penalty: str
    indicative_bid: str
    nomination_version: str
    nomination_id: str
    policy_id: str
    delivery_point: str
    storage_point: str
    gas_day: str
    unit: str


@dataclass(frozen=True)
class NominationChange:
    position_id: str
    gas_day: str
    delivery_point: str
    storage_point: str
    unit: str
    expected_version: str
    delivery_from: str
    delivery_to: str
    storage_from: str
    storage_to: str
    residual_physical_imbalance: str
    remaining_commodity_long: str
    estimated_cost_usd: str


@dataclass(frozen=True)
class Alternative:
    id: str
    label: str
    eligible: bool
    explanation: str
    estimated_cost_usd: str | None
    expected_physical_imbalance: str
    blockers: tuple[str, ...]
    payload: NominationChange | None = None


@dataclass(frozen=True)
class Assessment:
    position_id: str
    desk: str
    inputs: PositionInputs
    physical_imbalance: str
    commodity_long: str
    root_causes: tuple[str, ...]
    findings: tuple[Finding, ...]
    blockers: tuple[str, ...]
    alternatives: tuple[Alternative, ...]
    sources: tuple[str, ...]
    source_hash: str
    deadline: str
    assessed_at: str
    check_version: str = CHECK_VERSION


@dataclass(frozen=True)
class Request:
    principal: Principal
    session: str
    question: str
    mode: Literal["control", "live"] = "live"
    fault: Literal["none", "search_timeout", "reconcile_timeout"] = "none"

    def __post_init__(self) -> None:
        if not self.session.strip() or len(self.session) > 80:
            raise ValueError("Session must contain 1-80 characters.")
        if not self.question.strip() or len(self.question) > 1000:
            raise ValueError("Question must contain 1-1000 characters.")
        if self.mode not in {"control", "live"}:
            raise ValueError("Unknown planner mode.")
        if self.fault not in {"none", "search_timeout", "reconcile_timeout"}:
            raise ValueError("Unknown failure injection.")


@dataclass(frozen=True)
class Draft:
    id: str
    owner: str
    desk: str
    session: str
    summary: str
    policy_id: str
    assessment: Assessment
    payload: NominationChange
    fingerprint: str
    status: str
    expires_at: float
    approver: str | None
    decision_reason: str | None


@dataclass(frozen=True)
class Submission:
    id: str
    draft_id: str
    owner: str
    desk: str
    authorized_by: str
    fingerprint: str
    submitted_at: str
    gateway: str
    nomination_version: str
    payload: NominationChange


@dataclass(frozen=True)
class RunResult:
    mode: str
    status: str
    answer: str
    citations: tuple[str, ...]
    assessment: Assessment | None = None
    draft: Draft | None = None
    error: str | None = None
