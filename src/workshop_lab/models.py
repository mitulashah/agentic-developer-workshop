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


@dataclass(frozen=True)
class Principal:
    name: str
    roles: frozenset[str]


DEMO_IDENTITIES = {
    "alice": Principal("alice", frozenset({"requester"})),
    "bob": Principal("bob", frozenset({"requester", "approver"})),
    "payroll": Principal("payroll", frozenset({"requester", "payroll"})),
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

    @field_validator("citations")
    @classmethod
    def unique_citations(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("Citations must be unique.")
        return values


@dataclass(frozen=True)
class Document:
    id: str
    title: str
    keywords: tuple[str, ...]
    reader_roles: frozenset[str]
    text: str
    permits_ticket: bool


@dataclass(frozen=True)
class Request:
    principal: Principal
    session: str
    question: str
    mode: Literal["offline", "live"] = "offline"
    fault: Literal["none", "search_timeout"] = "none"

    def __post_init__(self) -> None:
        if not self.session.strip() or len(self.session) > 80:
            raise ValueError("Session must contain 1-80 characters.")
        if not self.question.strip() or len(self.question) > 1000:
            raise ValueError("Question must contain 1-1000 characters.")
        if self.mode not in {"offline", "live"}:
            raise ValueError("Choose offline or live mode explicitly.")
        if self.fault not in {"none", "search_timeout"}:
            raise ValueError("Unknown failure injection.")


@dataclass(frozen=True)
class Draft:
    id: str
    owner: str
    session: str
    summary: str
    policy_id: str
    fingerprint: str
    status: str
    expires_at: float
    approver: str | None


@dataclass(frozen=True)
class Ticket:
    id: str
    draft_id: str
    owner: str
    summary: str


@dataclass(frozen=True)
class RunResult:
    mode: str
    status: str
    answer: str
    citations: tuple[str, ...]
    draft: Draft | None = None
    error: str | None = None
