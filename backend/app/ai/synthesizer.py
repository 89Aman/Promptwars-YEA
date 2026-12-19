"""High-level orchestration for synthesis, reshape, Q&A, planning, and story generation."""

from __future__ import annotations

import re
import uuid
from collections.abc import AsyncIterator, Sequence

from app.ai.client import AIClient, SynthesisDraftBundle
from app.ai.prompts import (
    build_plan_prompts,
    build_qa_prompts,
    build_reshape_prompts,
    build_story_prompts,
    build_synthesis_prompts,
)
from app.ai.verifier import verify_insights, verify_qa_citations
from app.config import Settings
from app.models.analysis import Insight, RawInsightDraft, UserOverride
from app.models.plan import Guardrail, HabitRule, QuarterlyFocus, YearAheadPlanData
from app.models.story import PrivacyAuditReport, StoryTone
from app.models.timeline import CoverageReport, TimelineEvent
from app.privacy.gate import (
    apply_privacy_gate,
    build_privacy_audit_report,
    normalize_keywords,
    scan_and_redact_story,
)

_COMPLETE_MARKER_PATTERN = re.compile(r"^\[(EV-\d+)\]$", re.IGNORECASE)
_MAX_BRACKET_BUFFER = 16


def _extract_markdown_title(markdown_body: str, fallback: str) -> str:
    for line in markdown_body.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            candidate = stripped[2:].strip()
            if candidate:
                return candidate
    return fallback


class YearInReviewSynthesizer:
    """Service coordinating prompt building, Gemini 3.5 calls, verification, and privacy."""

    def __init__(self, client: AIClient, settings: Settings) -> None:
        self._client = client
        self._settings = settings

    async def synthesize(
        self,
        workspace_id: str,
        events: Sequence[TimelineEvent],
        coverage: CoverageReport,
        overrides: Sequence[UserOverride],
        dataset_hash: str,
    ) -> tuple[list[Insight], str, list[str]]:
        """Synthesize insights, verify citations deterministically, and return warnings."""
        system_prompt, user_prompt = build_synthesis_prompts(events, coverage, overrides)
        bundle = await self._client.generate_structured_json(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            schema=SynthesisDraftBundle,
            model_id=self._settings.model_garden_synthesis_model,
        )
        insights, warnings = verify_insights(
            drafts=bundle.drafts,
            events=events,
            workspace_id=workspace_id,
            dataset_hash=dataset_hash,
        )
        return insights, bundle.coverage_summary.strip(), warnings

    async def reshape_insight(
        self,
        insight: Insight,
        user_feedback: str,
        events: Sequence[TimelineEvent],
        dataset_hash: str,
    ) -> Insight:
        """Reshape a single insight with user context while preserving original_claim."""
        system_prompt, user_prompt = build_reshape_prompts(insight, user_feedback, events)
        draft = await self._client.generate_structured_json(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            schema=RawInsightDraft,
            model_id=self._settings.model_garden_synthesis_model,
        )
        verified_list, _warnings = verify_insights(
            drafts=[draft],
            events=events,
            workspace_id=insight.workspace_id,
            dataset_hash=dataset_hash,
        )
        reshaped = verified_list[0]
        original_claim = insight.original_claim or insight.claim
        return reshaped.model_copy(
            update={
                "id": insight.id,
                "original_claim": original_claim,
                "status": "reshaped",
                "dataset_hash": dataset_hash,
                "created_at": insight.created_at,
            }
        )

    async def stream_qa(
        self,
        question: str,
        retrieved_events: Sequence[TimelineEvent],
        coverage: CoverageReport,
        thin_evidence: bool,
    ) -> AsyncIterator[str]:
        """Stream Q&A answer chunks while stripping any fabricated [EV-xxxx] markers."""
        system_prompt, user_prompt = build_qa_prompts(
            question=question,
            retrieved_events=retrieved_events,
            coverage=coverage,
            thin_evidence=thin_evidence,
        )
        valid_ids = {event.short_id.upper() for event in retrieved_events}
        buffer = ""

        async for chunk in self._client.stream_text(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            model_id=self._settings.model_garden_qa_model,
        ):
            for ch in chunk:
                if buffer:
                    buffer += ch
                    if ch == "]":
                        marker_match = _COMPLETE_MARKER_PATTERN.match(buffer)
                        if marker_match:
                            cid = marker_match.group(1).upper()
                            if cid in valid_ids:
                                yield f"[{cid}]"
                        else:
                            yield buffer
                        buffer = ""
                    elif len(buffer) >= _MAX_BRACKET_BUFFER or ch in {" ", "\n", "\t"}:
                        yield buffer
                        buffer = ""
                elif ch == "[":
                    buffer = "["
                else:
                    yield ch

        if buffer:
            yield buffer

    def verify_qa_response(
        self,
        text: str,
        retrieved_events: Sequence[TimelineEvent],
    ) -> tuple[str, list[str]]:
        """Post-check a full Q&A response to extract unique verified short IDs."""
        return verify_qa_citations(text, retrieved_events)

    async def generate_plan(
        self,
        workspace_id: str,
        target_year: int,
        insights: Sequence[Insight],
        overrides: Sequence[UserOverride],
        coverage: CoverageReport,
        dataset_hash: str,
    ) -> YearAheadPlanData:
        """Generate an editable Year-Ahead Plan linked strictly to valid insight IDs."""
        del workspace_id, dataset_hash  # Retained for clean service signature consistency.
        active_insights = [ins for ins in insights if ins.status != "dismissed"]
        system_prompt, user_prompt = build_plan_prompts(
            target_year=target_year,
            insights=active_insights,
            overrides=overrides,
            coverage=coverage,
        )
        plan = await self._client.generate_structured_json(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            schema=YearAheadPlanData,
            model_id=self._settings.model_garden_synthesis_model,
        )

        valid_ids = {ins.id for ins in active_insights}
        filtered_quarters = [
            QuarterlyFocus(
                quarter=q.quarter,
                theme=q.theme,
                objectives=q.objectives,
                linked_insight_ids=[iid for iid in q.linked_insight_ids if iid in valid_ids],
            )
            for q in plan.quarterly_focus
        ]
        filtered_habits = [
            HabitRule(
                action=h.action,
                rule=h.rule,
                rationale=h.rationale,
                linked_insight_ids=[iid for iid in h.linked_insight_ids if iid in valid_ids],
            )
            for h in plan.habit_rules
        ]
        filtered_guardrails = [
            Guardrail(
                trigger=g.trigger,
                response_action=g.response_action,
                linked_insight_ids=[iid for iid in g.linked_insight_ids if iid in valid_ids],
            )
            for g in plan.guardrails
        ]
        return YearAheadPlanData(
            quarterly_focus=filtered_quarters,
            habit_rules=filtered_habits,
            guardrails=filtered_guardrails,
        )

    async def generate_story(
        self,
        tone: StoryTone,
        year: int,
        events: Sequence[TimelineEvent],
        insights: Sequence[Insight],
        private_keywords: Sequence[str],
        private_file_ids: set[str] | frozenset[str] | None = None,
    ) -> tuple[str, str, PrivacyAuditReport]:
        """Run the hard Privacy Gate, generate a tone-adapted story, and scan for leaks."""
        normalized_kws = normalize_keywords(private_keywords)
        gate_result = apply_privacy_gate(
            events=events,
            insights=insights,
            private_keywords=normalized_kws,
            private_file_ids=private_file_ids,
        )
        safe_active_insights = [
            ins for ins in gate_result.safe_insights if ins.status != "dismissed"
        ]
        system_prompt, user_prompt = build_story_prompts(
            tone=tone,
            year=year,
            safe_events=gate_result.safe_events,
            safe_insights=safe_active_insights,
            safe_stats=gate_result.safe_stats,
        )
        raw_markdown = await self._client.generate_text(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            model_id=self._settings.model_garden_synthesis_model,
        )

        raw_title = _extract_markdown_title(raw_markdown, fallback=f"{year} Year in Review")
        redacted_body, body_leaks, _body_terms = scan_and_redact_story(
            text=raw_markdown,
            private_keywords=normalized_kws,
            private_event_titles=gate_result.private_event_titles,
        )
        redacted_title, title_leaks, _title_terms = scan_and_redact_story(
            text=raw_title,
            private_keywords=normalized_kws,
            private_event_titles=gate_result.private_event_titles,
        )
        # Avoid double-counting when the title line also appears inside raw_markdown.
        title_line_in_body = f"# {raw_title}" in raw_markdown
        total_leaks = body_leaks if title_line_in_body else (body_leaks + title_leaks)

        audit_report = build_privacy_audit_report(
            gate_result=gate_result,
            leaks_detected=total_leaks,
            post_redactions_applied=total_leaks,
            restricted_keyword_count=len(normalized_kws),
        )
        return redacted_title, redacted_body, audit_report

    @staticmethod
    def new_override(
        workspace_id: str,
        insight_id: str,
        user_feedback: str,
    ) -> UserOverride:
        """Convenience factory for a reshape UserOverride."""
        return UserOverride(
            id=str(uuid.uuid4()),
            workspace_id=workspace_id,
            insight_id=insight_id,
            action="reshape",
            user_feedback=user_feedback.strip(),
        )
