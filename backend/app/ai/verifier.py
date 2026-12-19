"""Post-LLM deterministic citation verification and hallucination stripping."""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence

from app.models.analysis import Citation, ConfidenceLevel, Insight, RawInsightDraft
from app.models.timeline import TimelineEvent

_QA_CITATION_PATTERN = re.compile(r"\[(EV-\d+)\]", re.IGNORECASE)
_SPACE_BEFORE_PUNCT_PATTERN = re.compile(r"[ \t]+([.,;:!?])")
_MULTI_SPACE_PATTERN = re.compile(r"[ \t]{2,}")


def make_excerpt(event: TimelineEvent, max_len: int = 180) -> str:
    """Create a clean truncated plain-text excerpt from a TimelineEvent."""
    raw = event.content.strip() if event.content.strip() else event.title.strip()
    collapsed = " ".join(raw.split())
    if len(collapsed) <= max_len:
        return collapsed
    return collapsed[: max_len - 3].rstrip() + "..."


def _normalize_evidence_id(raw_id: str) -> str:
    return raw_id.strip().strip("[]").strip()


def _append_note(parts: list[str], note: str) -> None:
    cleaned = note.strip()
    if cleaned and cleaned not in parts:
        parts.append(cleaned)


def verify_insights(
    drafts: Sequence[RawInsightDraft],
    events: Sequence[TimelineEvent],
    workspace_id: str,
    dataset_hash: str,
) -> tuple[list[Insight], list[str]]:
    """Verify insight citations against workspace events and downgrade weak claims."""
    workspace_events = [event for event in events if event.workspace_id == workspace_id]
    by_short_id = {event.short_id.upper(): event for event in workspace_events}
    by_id = {event.id: event for event in workspace_events}

    verified: list[Insight] = []
    warnings: list[str] = []

    for draft in drafts:
        matched_events: list[TimelineEvent] = []
        seen_event_ids: set[str] = set()
        dropped_ids: list[str] = []

        for raw_id in draft.evidence_ids:
            cleaned = _normalize_evidence_id(raw_id)
            if not cleaned:
                continue
            event = by_short_id.get(cleaned.upper()) or by_id.get(cleaned)
            if event is None:
                dropped_ids.append(cleaned)
                continue
            if event.id in seen_event_ids:
                continue
            seen_event_ids.add(event.id)
            matched_events.append(event)

        if dropped_ids:
            warnings.append(
                f"Insight '{draft.title}' referenced unknown evidence IDs that were stripped: "
                f"{', '.join(dropped_ids)}."
            )

        citations = [
            Citation(
                event_id=event.id,
                short_id=event.short_id,
                snippet=make_excerpt(event),
                event_date=event.event_date,
                title=event.title,
                source_type=event.source_type,
                is_private=event.is_private,
            )
            for event in matched_events
        ]

        confidence: ConfidenceLevel = draft.confidence
        note_parts: list[str] = []
        if draft.thin_evidence_note:
            _append_note(note_parts, draft.thin_evidence_note)

        if not citations:
            confidence = "thin_evidence"
            _append_note(
                note_parts,
                "No verified source events backed this claim; treat it as thin evidence "
                "until more records are added.",
            )
            warnings.append(
                f"Insight '{draft.title}' has 0 verified citations and was downgraded to "
                "thin_evidence."
            )
        else:
            source_file_ids = {event.source_file_id for event in matched_events}
            event_months = {event.event_month for event in matched_events if event.event_month}

            if len(source_file_ids) == 1:
                _append_note(
                    note_parts,
                    "All cited evidence comes from a single source file; cross-check against "
                    "other records before acting on it.",
                )
                if confidence == "strong":
                    confidence = "moderate"
                warnings.append(
                    f"Insight '{draft.title}' relies on a single source file."
                )

            if len(event_months) == 1:
                only_month = next(iter(event_months))
                _append_note(
                    note_parts,
                    f"All cited evidence comes from a single month ({only_month}); this may not "
                    "reflect a full-year pattern.",
                )
                warnings.append(
                    f"Insight '{draft.title}' relies on events from a single month ({only_month})."
                )

        thin_note = " ".join(note_parts) if note_parts else None
        verified.append(
            Insight(
                id=str(uuid.uuid4()),
                workspace_id=workspace_id,
                category=draft.category,
                title=draft.title.strip(),
                claim=draft.claim.strip(),
                original_claim=None,
                confidence=confidence,
                thin_evidence_note=thin_note,
                status="active",
                citations=citations,
                dataset_hash=dataset_hash,
            )
        )

    return verified, warnings


def verify_qa_citations(
    text: str,
    events: Sequence[TimelineEvent],
) -> tuple[str, list[str]]:
    """Strip fabricated [EV-xxxx] markers from Q&A text and return verified short IDs."""
    valid_ids = {event.short_id.upper() for event in events}
    verified_unique: list[str] = []
    seen: set[str] = set()

    def _replace(match: re.Match[str]) -> str:
        candidate = match.group(1).upper()
        if candidate not in valid_ids:
            return ""
        if candidate not in seen:
            seen.add(candidate)
            verified_unique.append(candidate)
        return f"[{candidate}]"

    replaced = _QA_CITATION_PATTERN.sub(_replace, text)
    # Clean stray horizontal spacing caused by removed markers while keeping line breaks intact.
    cleaned_lines: list[str] = []
    for line in replaced.splitlines():
        normalized = _MULTI_SPACE_PATTERN.sub(" ", line)
        normalized = _SPACE_BEFORE_PUNCT_PATTERN.sub(r"\1", normalized)
        cleaned_lines.append(normalized.rstrip())

    cleaned_text = "\n".join(cleaned_lines)
    if text.endswith("\n"):
        cleaned_text += "\n"
    return cleaned_text, verified_unique
