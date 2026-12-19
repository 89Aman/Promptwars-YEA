"""Unit tests for the hard deterministic privacy gate and leak scanner."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TypeVar

import pytest
from pydantic import BaseModel

from app.ai.synthesizer import YearInReviewSynthesizer
from app.config import Settings
from app.models.analysis import Citation, Insight
from app.models.timeline import TimelineEvent
from app.privacy.gate import (
    apply_privacy_gate,
    build_privacy_audit_report,
    scan_and_redact_story,
)

T = TypeVar("T", bound=BaseModel)


def _make_event(
    event_id: str,
    short_id: str,
    title: str,
    content: str,
    *,
    source_file_id: str = "file-public",
    source_type: str = "journal",
    event_date: str = "2026-03-10",
    tags: list[str] | None = None,
    metrics: dict[str, float | int | str] | None = None,
    is_private: bool = False,
) -> TimelineEvent:
    return TimelineEvent(
        id=event_id,
        workspace_id="ws-1",
        source_file_id=source_file_id,
        short_id=short_id,
        event_date=event_date,
        event_month=event_date[:7],
        source_type=source_type,  # type: ignore[arg-type]
        title=title,
        content=content,
        tags=tags or [],
        metrics=metrics or {},
        is_private=is_private,
    )


def _make_insight(insight_id: str, title: str, claim: str, citations: list[Citation]) -> Insight:
    return Insight(
        id=insight_id,
        workspace_id="ws-1",
        category="pattern",
        title=title,
        claim=claim,
        confidence="strong",
        citations=citations,
    )


def test_apply_privacy_gate_excludes_flags_files_and_word_boundary_keywords() -> None:
    events = [
        _make_event(
            "e1",
            "EV-0001",
            "Normal deep work session",
            "Finished the therapist-free coding sprint and planned roadmap.",
            source_type="expense",
            metrics={"amount": 120.0},
        ),
        _make_event(
            "e2",
            "EV-0002",
            "Annual physical checkup",
            "Clinic visit scheduled.",
            is_private=True,
            source_type="expense",
            metrics={"amount": 500.0},
        ),
        _make_event(
            "e3",
            "EV-0003",
            "Confidential HR memo",
            "Stored in private folder.",
            source_file_id="file-secret",
            source_type="calendar",
            metrics={"duration_mins": 120},
        ),
        _make_event(
            "e4",
            "EV-0004",
            "Evening reflection",
            "Discussed salary review with leadership.",
            source_type="expense",
            metrics={"amount": 300.0},
        ),
        _make_event(
            "e5",
            "EV-0005",
            "Medication pickup",
            "Picked up items.",
            tags=["pharmacy", "health"],
            source_type="expense",
            metrics={"amount": 80.0},
        ),
        _make_event(
            "e6",
            "EV-0006",
            "Weekend hike",
            "Enjoyed a healthy meal after the trail.",
            source_type="calendar",
            metrics={"duration_mins": 90},
        ),
        _make_event(
            "e7",
            "EV-0007",
            "Team workshop",
            "Learned how to assess risk effectively without mentioning ass.",
            source_type="calendar",
            metrics={"duration_mins": 60},
        ),
    ]
    # Add another event with exact "therapy" to verify word-boundary matching vs "therapist".
    events.append(
        _make_event(
            "e8",
            "EV-0008",
            "Morning note",
            "Attended THERAPY session at 9am.",
        )
    )

    insights = [
        _make_insight(
            "ins-private-only",
            "Health spend spike",
            "Medical costs climbed.",
            [
                Citation(event_id="e2", short_id="EV-0002", snippet="Clinic visit"),
                Citation(event_id="e4", short_id="EV-0004", snippet="salary review"),
            ],
        ),
        _make_insight(
            "ins-mixed",
            "Mixed pattern",
            "Work and personal items overlapped.",
            [
                Citation(event_id="e1", short_id="EV-0001", snippet="deep work"),
                Citation(
                    event_id="e2",
                    short_id="EV-0002",
                    snippet="Clinic visit",
                    is_private=True,
                ),
                Citation(event_id="e3", short_id="EV-0003", snippet="HR memo"),
            ],
        ),
    ]

    result = apply_privacy_gate(
        events=events,
        insights=insights,
        private_keywords=["Salary", "therapy", "pharmacy", ""],
        private_file_ids={"file-secret"},
    )

    safe_ids = {e.id for e in result.safe_events}
    excluded_ids = {e.id for e in result.excluded_events}

    # Word-boundary check: "therapist-free" must NOT match "therapy", while "THERAPY" must match.
    assert "e1" in safe_ids
    assert "e6" in safe_ids
    assert "e7" in safe_ids
    assert excluded_ids == {"e2", "e3", "e4", "e5", "e8"}
    assert result.excluded_event_count == 5
    assert result.excluded_file_count == 1
    assert result.excluded_insight_count == 1
    assert result.matched_keywords == ["pharmacy", "salary", "therapy"]

    # Mixed insight survives with only safe citation e1.
    assert len(result.safe_insights) == 1
    assert [c.event_id for c in result.safe_insights[0].citations] == ["e1"]

    # Safe aggregates exclude private expense/calendar events.
    assert result.safe_stats["event_count"] == 3
    assert result.safe_stats["total_spend"] == 120.0
    assert result.safe_stats["peak_spend_month"] == "2026-03"
    assert result.safe_stats["total_meeting_hours"] == 2.5


def test_scan_and_redact_story_catches_keywords_and_titles_only() -> None:
    text = (
        "In 2026 I reflected on my Annual Medical Appointment and salary negotiations. "
        "Separately I worked on art, and my partner watched a marathon."
    )
    redacted, leak_count, matched_terms = scan_and_redact_story(
        text=text,
        private_keywords=["salary", "art"],
        private_event_titles=["Annual Medical Appointment", "Cat"],  # "Cat" < 4 chars skipped
    )

    assert "Annual Medical Appointment" not in redacted
    assert "salary" not in redacted.lower()
    # "art" matches standalone "art" only, not "partner".
    assert "partner" in redacted
    assert redacted.count("[REDACTED]") == 3
    assert leak_count == 3
    assert "annual medical appointment" in matched_terms
    assert "salary" in matched_terms
    assert "art" in matched_terms


def test_build_privacy_audit_report_banner_pluralization() -> None:
    events = [
        _make_event("e1", "EV-0001", "Private one", "note", is_private=True),
    ]
    result = apply_privacy_gate(events=events, insights=[], private_keywords=["alpha"])

    singular = build_privacy_audit_report(
        gate_result=result,
        leaks_detected=1,
        post_redactions_applied=0,
        restricted_keyword_count=1,
    )
    assert singular.summary_banner == (
        "1 private event, 0 private insights, and 1 restricted keyword stripped before "
        "AI generation. 1 leak detected."
    )

    plural = build_privacy_audit_report(
        gate_result=result,
        leaks_detected=0,
        post_redactions_applied=0,
        restricted_keyword_count=3,
    )
    assert plural.summary_banner == (
        "1 private event, 0 private insights, and 3 restricted keywords stripped before "
        "AI generation. 0 leaks detected."
    )


class _LeakingFakeClient:
    async def generate_structured_json(
        self, system_prompt: str, user_prompt: str, schema: type[T], model_id: str
    ) -> T:
        raise NotImplementedError

    async def generate_text(self, system_prompt: str, user_prompt: str, model_id: str) -> str:
        # Simulate an adversarial LLM accidentally hallucinating a private keyword and title.
        assert "Salary Negotiation Meeting" not in user_prompt
        return (
            "# My 2026 Review\n\n"
            "I kept focusing on my goals despite the Salary Negotiation Meeting and "
            "my secret burnout keyword."
        )

    async def stream_text(
        self, system_prompt: str, user_prompt: str, model_id: str
    ) -> AsyncIterator[str]:
        if False:
            yield ""


@pytest.mark.asyncio
async def test_synthesizer_generate_story_blocks_pre_and_post_leaks() -> None:
    events = [
        _make_event("e1", "EV-0001", "Shipped v2 launch", "Great team release."),
        _make_event(
            "e2",
            "EV-0002",
            "Salary Negotiation Meeting",
            "Discussed compensation package.",
            is_private=True,
        ),
    ]
    insights = [
        _make_insight(
            "i1",
            "Launch momentum",
            "Shipping v2 improved morale.",
            [Citation(event_id="e1", short_id="EV-0001", snippet="Shipped v2 launch")],
        ),
        _make_insight(
            "i2",
            "Comp stress",
            "Negotiations caused stress.",
            [Citation(event_id="e2", short_id="EV-0002", snippet="compensation package")],
        ),
    ]
    settings = Settings()
    synthesizer = YearInReviewSynthesizer(client=_LeakingFakeClient(), settings=settings)

    title, body, audit = await synthesizer.generate_story(
        tone="public_post",
        year=2026,
        events=events,
        insights=insights,
        private_keywords=["burnout"],
    )

    assert title == "My 2026 Review"
    assert "Salary Negotiation Meeting" not in body
    assert "burnout" not in body.lower()
    assert body.count("[REDACTED]") == 2
    assert audit.excluded_events == 1
    assert audit.excluded_insights == 1
    assert audit.redacted_keywords == 1
    assert audit.leaks_detected == 2
    assert audit.post_redactions_applied == 2
