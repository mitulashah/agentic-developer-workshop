from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SourceName = Literal["research", "snowflake", "rightangle", "weather", "financials", "ercot"]


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    source: SourceName
    provider: str
    mode: Literal["live", "simulated", "mock"]
    observed_at: datetime
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    citation: str
    text: str
    units: str = "not applicable"
    record: dict[str, str] = Field(default_factory=dict)

    @field_validator("observed_at", "retrieved_at")
    @classmethod
    def timezone_required(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Evidence timestamps must include a timezone.")
        return value


class SourceStatus(BaseModel):
    source: SourceName
    provider: str
    mode: Literal["live", "simulated", "mock", "mcp"]
    available: bool
    detail: str


class ToolActivity(BaseModel):
    tool: str
    source: SourceName
    evidence_ids: list[str]
    elapsed_ms: float
    error: str | None = None


class ResearchAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(
        description=(
            "Concise analysis. Cite every evidence ID inline as [id] beside the claim it "
            "supports, one ID per bracket, e.g. 'Demand fell [snowflake:simulated:sf-gas-1].'"
        )
    )
    evidence_ids: list[str] = Field(
        description="Exactly the retrieved evidence IDs cited inline in the summary."
    )
    limitations: list[str]


class ResearchResult(BaseModel):
    question: str
    answer: ResearchAnswer
    evidence: list[Evidence]
    sources: list[SourceStatus]
    activity: list[ToolActivity]
    trace_id: str
    model_verified: bool
    configuration_version: str = "baseline"
    context_turns: int = 0
    memories_used: int = 0


class ResearchError(RuntimeError):
    """An explicit configuration, source, inference or grounding failure."""


class ModelInferenceError(ResearchError):
    """A failed model call: authentication, content_filtered, http, network or unknown."""

    def __init__(self, message: str, *, kind: str, host: str, status: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.host = host
        self.status = status


class CitationError(ResearchError):
    """An answer whose inline citations don't match its evidence IDs; the model may retry."""
