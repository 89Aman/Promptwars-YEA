"""Canonical Pydantic v2 models for Year-Ahead Plans."""

from typing import Literal

from pydantic import BaseModel, Field


class QuarterlyFocus(BaseModel):
    """Quarterly theme and objectives tied to verified insights."""

    quarter: Literal["Q1", "Q2", "Q3", "Q4"]
    theme: str
    objectives: list[str] = Field(default_factory=list)
    linked_insight_ids: list[str] = Field(default_factory=list)


class HabitRule(BaseModel):
    """Stop / start / continue behavioral rule."""

    action: Literal["stop", "start", "continue"]
    rule: str
    rationale: str
    linked_insight_ids: list[str] = Field(default_factory=list)


class Guardrail(BaseModel):
    """Early-warning guardrail triggered by past drain signals."""

    trigger: str
    response_action: str
    linked_insight_ids: list[str] = Field(default_factory=list)


class YearAheadPlanData(BaseModel):
    """Structured content of a Year-Ahead Plan."""

    quarterly_focus: list[QuarterlyFocus] = Field(default_factory=list)
    habit_rules: list[HabitRule] = Field(default_factory=list)
    guardrails: list[Guardrail] = Field(default_factory=list)


class YearAheadPlan(BaseModel):
    """Persisted Year-Ahead Plan tied to a workspace dataset state."""

    id: str
    workspace_id: str
    target_year: int = 2027
    plan: YearAheadPlanData
    linked_insight_ids: list[str] = Field(default_factory=list)
    dataset_hash: str = ""
    updated_at: str = ""
