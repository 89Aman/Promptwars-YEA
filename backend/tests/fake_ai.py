"""Test-only deterministic AI client stub (strictly under backend/tests/)."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, TypeVar, cast

from pydantic import BaseModel

from app.ai.client import SynthesisDraftBundle
from app.models.analysis import RawInsightDraft
from app.models.plan import Guardrail, HabitRule, QuarterlyFocus, YearAheadPlanData
from app.models.story import StoryTone

T = TypeVar("T", bound=BaseModel)

_FENCED_SECTION_PATTERN = re.compile(
    r'<untrusted_user_data section="(?P<section>[^"]+)">\n(?P<body>.*?)\n</untrusted_user_data>',
    re.DOTALL,
)
_EVENT_LINE_PATTERN = re.compile(
    r"^\[(?P<short_id>EV-\d+)\]\s+date=(?P<date>\S+)\s+month=(?P<month>\S+)\s+"
    r"type=(?P<type>\S+)\s+file=(?P<file>\S+)\s+title=(?P<title>.+?)\s+"
    r"tags=\[(?P<tags>.*?)\]\s+metrics=(?P<metrics>\{.*?\})\s+content=(?P<content>.*)$"
)


@dataclass(frozen=True)
class _ParsedPromptEvent:
    short_id: str
    event_date: str
    event_month: str
    source_type: str
    source_file_id: str
    title: str
    tags: str
    metrics: dict[str, Any]
    content: str


def _extract_sections(user_prompt: str) -> dict[str, str]:
    return {
        match.group("section"): match.group("body")
        for match in _FENCED_SECTION_PATTERN.finditer(user_prompt)
    }


def _parse_prompt_events(raw_block: str) -> list[_ParsedPromptEvent]:
    events: list[_ParsedPromptEvent] = []
    for line in raw_block.splitlines():
        match = _EVENT_LINE_PATTERN.match(line.strip())
        if not match:
            continue
        raw_metrics = match.group("metrics")
        try:
            metrics = json.loads(raw_metrics)
            if not isinstance(metrics, dict):
                metrics = {}
        except json.JSONDecodeError:
            metrics = {}
        raw_title = match.group("title")
        if (raw_title.startswith("'") and raw_title.endswith("'")) or (
            raw_title.startswith('"') and raw_title.endswith('"')
        ):
            title = raw_title[1:-1]
        else:
            title = raw_title
        events.append(
            _ParsedPromptEvent(
                short_id=match.group("short_id"),
                event_date=match.group("date"),
                event_month=match.group("month"),
                source_type=match.group("type"),
                source_file_id=match.group("file"),
                title=title,
                tags=match.group("tags"),
                metrics=metrics,
                content=match.group("content"),
            )
        )
    return events


def _safe_json_dict(raw: str) -> dict[str, Any]:
    try:
        loaded = json.loads(raw)
        return loaded if isinstance(loaded, dict) else {}
    except json.JSONDecodeError:
        return {}


def _extract_insight_ids(raw_block: str) -> list[str]:
    return re.findall(r"^- id=(\S+)", raw_block, flags=re.MULTILINE)


class TestOnlyAIClient:
    """Offline test stub implementing AIClient protocol for pytest suites only."""

    async def generate_structured_json(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        model_id: str,
    ) -> T:
        del system_prompt, model_id
        sections = _extract_sections(user_prompt)

        if schema is SynthesisDraftBundle:
            bundle = self._synth(sections)
            return schema.model_validate(bundle.model_dump())
        if schema is RawInsightDraft:
            reshaped = self._reshape(sections)
            return schema.model_validate(reshaped.model_dump())
        if schema is YearAheadPlanData:
            plan = self._plan(sections)
            return schema.model_validate(plan.model_dump())

        raise ValueError(f"TestOnlyAIClient does not support schema {schema.__name__}.")

    async def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        model_id: str,
    ) -> str:
        del system_prompt, model_id
        sections = _extract_sections(user_prompt)
        return self._story(user_prompt, sections)

    async def stream_text(
        self,
        system_prompt: str,
        user_prompt: str,
        model_id: str,
    ) -> AsyncIterator[str]:
        del system_prompt, model_id
        sections = _extract_sections(user_prompt)
        answer = self._qa(sections)
        words = answer.split(" ")
        chunk_size = 5
        for idx in range(0, len(words), chunk_size):
            part = " ".join(words[idx : idx + chunk_size])
            if idx + chunk_size < len(words):
                part += " "
            yield part
            await asyncio.sleep(0)

    def _synth(self, sections: dict[str, str]) -> SynthesisDraftBundle:
        events = _parse_prompt_events(sections.get("timeline_events", ""))
        coverage = _safe_json_dict(sections.get("coverage_report", ""))
        low_months = coverage.get("low_coverage_months") or []
        if not isinstance(low_months, list):
            low_months = []

        drafts: list[RawInsightDraft] = []
        if events:
            ids = [ev.short_id for ev in events[:3]]
            is_multi_source = len({e.source_file_id for e in events[:3]}) > 1
            drafts.append(
                RawInsightDraft(
                    category="pattern",
                    title="Energy drain spikes around heavy meeting and spend cycles",
                    claim="Meeting load and convenience spending cluster together.",
                    confidence="strong" if is_multi_source else "moderate",
                    evidence_ids=ids,
                    thin_evidence_note=None,
                )
            )
            drafts.append(
                RawInsightDraft(
                    category="turning_point",
                    title="Mid-year boundary reset shifted focus and energy",
                    claim="A deliberate mid-year decision reduced chronic friction.",
                    confidence="strong" if len(events) >= 2 else "moderate",
                    evidence_ids=[ev.short_id for ev in events[:2]],
                    thin_evidence_note=None,
                )
            )
            drafts.append(
                RawInsightDraft(
                    category="blind_spot",
                    title="Calendar allocation contradicts stated priority goals",
                    claim="Logs describe a shortage of time for deep work.",
                    confidence="moderate",
                    evidence_ids=[ev.short_id for ev in events[-2:]],
                    thin_evidence_note=None,
                )
            )

        sparse = [
            ev
            for ev in events
            if ev.event_month in low_months or ev.event_month.endswith("-08")
        ]
        if sparse:
            aug_ev = sparse[0]
            drafts.append(
                RawInsightDraft(
                    category="pattern",
                    title=f"Limited visibility during {aug_ev.event_month}",
                    claim=f"Only minimal activity was recorded in {aug_ev.event_month}.",
                    confidence="thin_evidence",
                    evidence_ids=[aug_ev.short_id],
                    thin_evidence_note=(
                        f"Sparse evidence: very few entries exist for {aug_ev.event_month}."
                    ),
                )
            )

        summary = f"Analyzed {len(events)} events."
        if low_months:
            summary += f" Low-coverage months flagged: {', '.join(str(m) for m in low_months)}."
        return SynthesisDraftBundle(drafts=drafts, coverage_summary=summary)

    def _reshape(self, sections: dict[str, str]) -> RawInsightDraft:
        original = sections.get("original_insight", "")
        feedback = sections.get("user_feedback", "").strip()
        events = _parse_prompt_events(sections.get("timeline_events", ""))
        category = "pattern"
        cat_match = re.search(r"^category=(\S+)", original, flags=re.MULTILINE)
        if cat_match and cat_match.group(1) in {"pattern", "turning_point", "blind_spot"}:
            category = cat_match.group(1)
        title = "Updated insight"
        title_match = re.search(r"^title=(.+)$", original, flags=re.MULTILINE)
        if title_match:
            title = title_match.group(1).strip()
        cite_ids = re.findall(r"EV-\d+", original) or [ev.short_id for ev in events[:2]]
        available = {ev.short_id for ev in events}
        if available:
            cite_ids = [cid for cid in cite_ids if cid in available] or [events[0].short_id]
        return RawInsightDraft(
            category=cast(Any, category),
            title=f"{title} (Reshaped)",
            claim=f"Revised with your context: {feedback}",
            confidence="moderate" if len(cite_ids) >= 2 else "thin_evidence",
            evidence_ids=cite_ids[:4],
            thin_evidence_note="Reshaped based on user-supplied context.",
        )

    def _plan(self, sections: dict[str, str]) -> YearAheadPlanData:
        insight_ids = _extract_insight_ids(sections.get("verified_insights", ""))
        first_id = [insight_ids[0]] if insight_ids else []
        return YearAheadPlanData(
            quarterly_focus=[
                QuarterlyFocus(
                    quarter="Q1",
                    theme="Audit calendar load",
                    objectives=["Protect focus blocks."],
                    linked_insight_ids=first_id,
                )
            ],
            habit_rules=[
                HabitRule(
                    action="start",
                    rule="Friday 15-minute check-in.",
                    rationale="Catches drain spikes early.",
                    linked_insight_ids=first_id,
                )
            ],
            guardrails=[
                Guardrail(
                    trigger="Weekly meetings exceed 16 hours.",
                    response_action="Audit recurring syncs.",
                    linked_insight_ids=first_id,
                )
            ],
        )

    def _qa(self, sections: dict[str, str]) -> str:
        question = sections.get("question", "").strip()
        thin_flag = "thin_evidence=true" in sections.get("evidence_flag", "").lower()
        events = _parse_prompt_events(sections.get("retrieved_events", ""))
        if not events:
            return f"Insufficient data to answer '{question}'."
        top = events[:3]
        citations = " ".join(f"[{ev.short_id}]" for ev in top)
        if thin_flag:
            return f"Evidence is thin for this question ({citations})."
        return f"Based on your timeline records ({citations}), these entries show the key pattern."

    def _story(self, user_prompt: str, sections: dict[str, str]) -> str:
        tone: StoryTone = "personal"
        if "'team_retro'" in user_prompt:
            tone = "team_retro"
        elif "'public_post'" in user_prompt:
            tone = "public_post"
        events = _parse_prompt_events(sections.get("safe_events", ""))
        heading = {
            "team_retro": "# 2026 Team Retrospective",
            "public_post": "# Lessons from 2026",
            "personal": "# My 2026 Year in Review",
        }[tone]
        lines = "\n".join(f"- **{ev.event_date}** — {ev.title}" for ev in events[:3])
        return f"{heading}\n\n{lines}\n"
