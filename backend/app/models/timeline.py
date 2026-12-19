"""Canonical Pydantic v2 models for source files, events, and coverage reports."""

from typing import Literal

from pydantic import BaseModel, Field

SourceType = Literal["journal", "calendar", "expense", "project_log", "retro"]
FileExt = Literal[".csv", ".ics", ".md", ".txt", ".json"]


class SourceFile(BaseModel):
    """Metadata for an uploaded source artifact."""

    id: str
    workspace_id: str
    filename: str
    file_ext: FileExt
    source_type: SourceType
    size_bytes: int
    content_sha256: str
    event_count: int = 0
    is_private: bool = False
    uploaded_at: str = ""


class ParsedEvent(BaseModel):
    """Parser output normalized before persistence."""

    event_date: str
    event_month: str
    source_type: SourceType
    title: str
    content: str
    metrics: dict[str, float | int | str] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    is_private: bool = False


class TimelineEvent(ParsedEvent):
    """Persisted canonical event with workspace-scoped short ID."""

    id: str
    workspace_id: str
    source_file_id: str
    short_id: str
    created_at: str = ""


class MonthCoverage(BaseModel):
    """Event density and category coverage for one calendar month."""

    month: str
    total_events: int
    by_source_type: dict[str, int] = Field(default_factory=dict)
    low_coverage: bool
    missing_categories: list[str] = Field(default_factory=list)
    note: str | None = None


class CoverageRollups(BaseModel):
    """Deterministic quantitative rollups across a workspace timeline."""

    total_events: int
    private_events: int = 0
    total_spend: float = 0.0
    peak_spend_month: str | None = None
    monthly_spend: dict[str, float] = Field(default_factory=dict)
    total_meeting_hours: float = 0.0
    peak_meeting_week: str | None = None
    weekly_meeting_hours: dict[str, float] = Field(default_factory=dict)
    top_tags: list[tuple[str, int]] = Field(default_factory=list)


class CoverageReport(BaseModel):
    """Full 12-month coverage profile passed to the UI and synthesis model."""

    workspace_id: str
    year: int
    months: list[MonthCoverage]
    low_coverage_months: list[str]
    missing_source_types: list[str]
    rollups: CoverageRollups
    thin_data_warnings: list[str] = Field(default_factory=list)
