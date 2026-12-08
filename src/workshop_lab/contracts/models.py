from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Status = Literal["equivalent", "different", "missing", "needs_review"]
STATUSES: tuple[Status, ...] = ("equivalent", "different", "missing", "needs_review")
Side = Literal["A", "B"]
Reviewer = Literal["rules", "foundry-agent"]


class ContractError(RuntimeError):
    """Raised for configuration, extraction or review failures shown to the user."""


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamps must be timezone-aware")
    return value


class Clause(BaseModel):
    id: str
    side: Side
    number: str | None = None
    heading: str
    text: str
    page: int | None = None

    def citation(self, document: str) -> str:
        parts = [document]
        if self.number:
            parts.append(f"§{self.number}")
        if self.page is not None:
            parts.append(f"p.{self.page}")
        return " ".join(parts)


class ExtractedDocument(BaseModel):
    side: Side
    name: str
    sha256: str
    provider: str
    extracted_at: datetime
    page_count: int | None = None
    clauses: list[Clause]

    _check_time = field_validator("extracted_at")(_aware)


class Citation(BaseModel):
    clause_id: str
    citation: str
    quote: str


class Finding(BaseModel):
    term: str
    label: str
    status: Status
    detail: str = ""
    a: list[Citation] = Field(default_factory=list)
    b: list[Citation] = Field(default_factory=list)
    a_values: list[str] = Field(default_factory=list)
    b_values: list[str] = Field(default_factory=list)
    reviewer: Reviewer = "rules"


class ComparisonReport(BaseModel):
    id: str
    created_at: datetime
    document_a: ExtractedDocument
    document_b: ExtractedDocument
    reviewer: Reviewer
    agent: str | None = None
    summary: str = ""
    findings: list[Finding]

    _check_time = field_validator("created_at")(_aware)

    def counts(self) -> dict[str, int]:
        return {status: sum(f.status == status for f in self.findings) for status in STATUSES}
