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
    "trader": Principal("trader", frozenset({"requester", "crude"})),
    "scheduler": Principal("scheduler", frozenset({"requester", "crude"})),
    "reviewer": Principal("reviewer", frozenset({"requester", "approver", "crude"})),
    "products": Principal("products", frozenset({"requester", "products"})),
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
    answer: str = Field(min_length=1, max_length=1500)
    citations: list[str] = Field(max_length=5)
    finding_codes: list[str] = Field(max_length=10)

    @field_validator("citations", "finding_codes")
    @classmethod
    def unique_citations(cls, values: list[str]) -> list[str]:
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


CHECK_VERSION = "cargo-review-v1"
CHECKED_DIMENSIONS = ("grade", "unit", "quantity", "loading_window")


@dataclass(frozen=True)
class Assessment:
    cargo_id: str
    desk: str
    nomination_id: str
    contract_id: str
    quantity_unit: str
    allowed_quantity_range: tuple[str, str] | None
    loading_window: tuple[str, str]
    findings: tuple[Finding, ...]
    sources: tuple[str, ...]
    source_hash: str
    check_version: str = CHECK_VERSION
    checked_dimensions: tuple[str, ...] = CHECKED_DIMENSIONS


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
            raise ValueError("Choose offline or live mode explicitly.")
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
    fingerprint: str
    status: str
    expires_at: float
    approver: str | None


@dataclass(frozen=True)
class ExceptionCase:
    id: str
    draft_id: str
    owner: str
    desk: str
    summary: str
    assessment: Assessment


@dataclass(frozen=True)
class RunResult:
    mode: str
    status: str
    answer: str
    citations: tuple[str, ...]
    assessment: Assessment | None = None
    draft: Draft | None = None
    error: str | None = None
