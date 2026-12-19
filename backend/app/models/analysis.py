"""Canonical Pydantic v2 models for insights, citations, overrides, and Q&A."""

from typing import Literal

from pydantic import BaseModel, Field

InsightCategory = Literal["pattern", "turning_point", "blind_spot"]
ConfidenceLevel = Literal["strong", "moderate", "thin_evidence"]
InsightStatus = Literal["active", "reshaped", "dismissed"]
OverrideAction = Literal["reshape", "dismiss", "restore"]


class Citation(BaseModel):
    """Verified citation referencing a real persisted TimelineEvent."""

    event_id: str
    short_id: str
    snippet: str
    event_date: str = ""
    title: str = ""
    source_type: str = ""
    is_private: bool = False


class RawInsightDraft(BaseModel):
    """Unverified structured insight draft emitted by Gemini 3.5."""

    category: InsightCategory
    title: str
    claim: str
    confidence: ConfidenceLevel
    evidence_ids: list[str] = Field(default_factory=list)
    thin_evidence_note: str | None = None


class Insight(BaseModel):
    """Verified insight persisted for a workspace."""

    id: str
    workspace_id: str
    category: InsightCategory
    title: str
    claim: str
    original_claim: str | None = None
    confidence: ConfidenceLevel
    thin_evidence_note: str | None = None
    status: InsightStatus = "active"
    citations: list[Citation] = Field(default_factory=list)
    dataset_hash: str = ""
    created_at: str = ""
    updated_at: str = ""


class UserOverride(BaseModel):
    """User challenge, reshape, dismiss, or restore action on an insight."""

    id: str
    workspace_id: str
    insight_id: str
    action: OverrideAction
    user_feedback: str
    created_at: str = ""


class SynthesisResult(BaseModel):
    """Output of grounded synthesis (fresh or served from dataset_hash cache)."""

    workspace_id: str
    dataset_hash: str
    cached: bool
    insights: list[Insight]
    coverage_summary: str
    verification_warnings: list[str] = Field(default_factory=list)


class QAMessage(BaseModel):
    """Persisted Q&A message in a workspace conversation."""

    id: str
    workspace_id: str
    role: Literal["user", "assistant"]
    content: str
    cited_event_ids: list[str] = Field(default_factory=list)
    thin_evidence: bool = False
    created_at: str = ""
