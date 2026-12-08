from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

SCENARIOS = ("Actual", "Budget")
ACCOUNTS = ("Revenue", "COGS", "Opex")
COLUMNS = ("Scenario", "Period", "Segment", "Account", "Amount", "Currency")
IssueKind = Literal[
    "missing_value",
    "invalid_value",
    "uncached_formula",
    "mixed_currency",
    "not_calculated",
]


class FinanceError(RuntimeError):
    """A user-facing finance error with an actionable message."""


class Fact(BaseModel):
    id: str
    scenario: str
    period: str
    segment: str
    account: str
    amount: Decimal
    currency: str
    citation: str


class DataIssue(BaseModel):
    kind: IssueKind
    detail: str
    citations: list[str] = Field(default_factory=list)


class Dataset(BaseModel):
    source: str
    name: str
    provider: str
    loaded_at: datetime
    facts: list[Fact]
    issues: list[DataIssue] = Field(default_factory=list)
    unusable: list[tuple[str, str, str, str]] = Field(default_factory=list)
    sha256: str | None = None


class Figure(BaseModel):
    id: str
    label: str
    segment: str
    period: str
    metric: str
    value: Decimal
    unit: str
    display: str
    formula: str
    inputs: list[str]


class Finding(BaseModel):
    statement: str
    figure_ids: list[str]


class Narrative(BaseModel):
    reviewer: str
    summary: str
    findings: list[Finding]
    agent: str | None = None


class Analysis(BaseModel):
    id: str
    kind: Literal["summary", "variance", "trend"]
    parameters: dict[str, str]
    source: str
    dataset: str
    computed_at: datetime
    figures: list[Figure]
    facts: list[Fact]
    issues: list[DataIssue]
    narrative: Narrative | None = None

    def figure_map(self) -> dict[str, Figure]:
        return {figure.id: figure for figure in self.figures}

    def fact_map(self) -> dict[str, Fact]:
        return {fact.id: fact for fact in self.facts}


class Passage(BaseModel):
    citation: str
    text: str
