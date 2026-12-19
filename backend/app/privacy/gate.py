"""Hard deterministic privacy gate and post-generation leak scanner."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.models.analysis import Insight
from app.models.story import PrivacyAuditReport
from app.models.timeline import TimelineEvent

REDACTED_TOKEN = "[REDACTED]"
MIN_TITLE_MATCH_LEN = 4


@dataclass(frozen=True)
class PrivacyGateResult:
    """Result of stripping private events, files, keywords, and dependent insights."""

    safe_events: list[TimelineEvent]
    safe_insights: list[Insight]
    excluded_events: list[TimelineEvent]
    excluded_event_count: int
    excluded_file_count: int
    excluded_insight_count: int
    matched_keywords: list[str]
    private_event_titles: list[str]
    safe_stats: dict[str, float | int | str | None]


def normalize_keywords(private_keywords: Sequence[str]) -> list[str]:
    """Return unique non-empty lowercase keywords in stable order."""
    seen: set[str] = set()
    normalized: list[str] = []
    for raw in private_keywords:
        kw = raw.strip().lower()
        if not kw or kw in seen:
            continue
        seen.add(kw)
        normalized.append(kw)
    return normalized


def _compile_keyword_patterns(
    keywords: Sequence[str],
) -> list[tuple[str, re.Pattern[str]]]:
    return [
        (kw, re.compile(r"\b" + re.escape(kw) + r"\b", re.IGNORECASE))
        for kw in keywords
    ]


def _find_matched_keywords(
    texts: Sequence[str],
    patterns: Sequence[tuple[str, re.Pattern[str]]],
) -> list[str]:
    matched: list[str] = []
    for kw, pattern in patterns:
        if any(pattern.search(text) for text in texts if text):
            matched.append(kw)
    return matched


def _extract_numeric_metric(metrics: dict[str, float | int | str], keys: Sequence[str]) -> float:
    for key in keys:
        value = metrics.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            return float(value)
    return 0.0


def compute_safe_stats(
    safe_events: Sequence[TimelineEvent],
) -> dict[str, float | int | str | None]:
    """Recompute basic aggregate statistics from non-private events only."""
    monthly_spend: dict[str, float] = {}
    total_spend = 0.0
    total_meeting_mins = 0.0
    months: set[str] = set()

    for event in safe_events:
        if event.event_month:
            months.add(event.event_month)
        if event.source_type == "expense":
            amount = _extract_numeric_metric(event.metrics, ("amount", "cost", "spend"))
            if amount > 0:
                total_spend += amount
                monthly_spend[event.event_month] = (
                    monthly_spend.get(event.event_month, 0.0) + amount
                )
        elif event.source_type == "calendar":
            mins = _extract_numeric_metric(event.metrics, ("duration_mins", "minutes", "duration"))
            if mins > 0:
                total_meeting_mins += mins

    peak_spend_month: str | None = None
    if monthly_spend:
        peak_spend_month = max(monthly_spend.items(), key=lambda item: item[1])[0]

    return {
        "event_count": len(safe_events),
        "total_spend": round(total_spend, 2),
        "peak_spend_month": peak_spend_month,
        "total_meeting_hours": round(total_meeting_mins / 60.0, 2),
        "months_covered": len(months),
    }


def apply_privacy_gate(
    events: Sequence[TimelineEvent],
    insights: Sequence[Insight],
    private_keywords: Sequence[str],
    private_file_ids: set[str] | frozenset[str] | None = None,
) -> PrivacyGateResult:
    """Deterministically filter private events, files, keywords, and orphaned insights."""
    keywords = normalize_keywords(private_keywords)
    patterns = _compile_keyword_patterns(keywords)
    private_files = set(private_file_ids) if private_file_ids else set()

    safe_events: list[TimelineEvent] = []
    excluded_events: list[TimelineEvent] = []
    matched_kw_set: set[str] = set()
    private_titles: list[str] = []
    seen_titles: set[str] = set()

    for event in events:
        event_texts = [event.title, event.content, *event.tags]
        event_kw_matches = _find_matched_keywords(event_texts, patterns)
        if event_kw_matches:
            matched_kw_set.update(event_kw_matches)

        is_excluded = (
            event.is_private
            or event.source_file_id in private_files
            or bool(event_kw_matches)
        )
        if is_excluded:
            excluded_events.append(event)
            cleaned_title = event.title.strip()
            if cleaned_title and cleaned_title.lower() not in seen_titles:
                seen_titles.add(cleaned_title.lower())
                private_titles.append(cleaned_title)
        else:
            safe_events.append(event)

    safe_event_ids = {event.id for event in safe_events}
    safe_short_ids = {event.short_id for event in safe_events}
    excluded_event_ids = {event.id for event in excluded_events}

    safe_insights: list[Insight] = []
    excluded_insight_count = 0

    for insight in insights:
        insight_kw_matches = _find_matched_keywords([insight.title, insight.claim], patterns)
        if insight_kw_matches:
            matched_kw_set.update(insight_kw_matches)

        kept_citations = [
            citation
            for citation in insight.citations
            if not citation.is_private
            and citation.event_id not in excluded_event_ids
            and (
                citation.event_id in safe_event_ids
                or (not citation.event_id and citation.short_id in safe_short_ids)
            )
        ]

        if not kept_citations:
            excluded_insight_count += 1
            continue

        safe_insights.append(insight.model_copy(update={"citations": kept_citations}))

    return PrivacyGateResult(
        safe_events=safe_events,
        safe_insights=safe_insights,
        excluded_events=excluded_events,
        excluded_event_count=len(excluded_events),
        excluded_file_count=len(private_files),
        excluded_insight_count=excluded_insight_count,
        matched_keywords=sorted(matched_kw_set),
        private_event_titles=private_titles,
        safe_stats=compute_safe_stats(safe_events),
    )


def scan_and_redact_story(
    text: str,
    private_keywords: Sequence[str],
    private_event_titles: Sequence[str],
) -> tuple[str, int, list[str]]:
    """Scan generated story text for private keywords and titles, replacing matches."""
    keywords = normalize_keywords(private_keywords)

    # Deduplicate non-trivial titles (>= 4 chars) and avoid matching the redaction token itself.
    title_candidates: list[str] = []
    seen_titles: set[str] = set()
    for raw_title in private_event_titles:
        title = raw_title.strip()
        lower = title.lower()
        if len(title) < MIN_TITLE_MATCH_LEN or lower in seen_titles:
            continue
        if lower == REDACTED_TOKEN.lower():
            continue
        seen_titles.add(lower)
        title_candidates.append(title)

    # Build a single-pass combined pattern sorted longest-first to avoid double redaction.
    entries: list[tuple[str, str, int]] = []
    for title in title_candidates:
        entries.append((title.lower(), re.escape(title), len(title)))
    for kw in keywords:
        if kw == REDACTED_TOKEN.lower():
            continue
        entries.append((kw, r"\b" + re.escape(kw) + r"\b", len(kw)))

    if not entries or not text:
        return text, 0, []

    entries.sort(key=lambda item: item[2], reverse=True)
    group_labels: dict[str, str] = {}
    pattern_parts: list[str] = []
    for idx, (label, expr, _length) in enumerate(entries):
        group_name = f"m{idx}"
        group_labels[group_name] = label
        pattern_parts.append(f"(?P<{group_name}>{expr})")

    combined = re.compile("|".join(pattern_parts), re.IGNORECASE)
    leak_count = 0
    matched_terms: list[str] = []
    seen_matched: set[str] = set()

    def _replace(match: re.Match[str]) -> str:
        nonlocal leak_count
        leak_count += 1
        last_group = match.lastgroup
        term = group_labels.get(last_group, match.group(0).lower()) if last_group else (
            match.group(0).lower()
        )
        if term not in seen_matched:
            seen_matched.add(term)
            matched_terms.append(term)
        return REDACTED_TOKEN

    redacted_text = combined.sub(_replace, text)
    return redacted_text, leak_count, matched_terms


def _pluralize(count: int, singular: str, plural: str | None = None) -> str:
    word = singular if count == 1 else (plural or f"{singular}s")
    return f"{count} {word}"


def build_privacy_audit_report(
    gate_result: PrivacyGateResult,
    leaks_detected: int,
    post_redactions_applied: int,
    restricted_keyword_count: int,
) -> PrivacyAuditReport:
    """Build the user-facing PrivacyAuditReport with an exact summary banner."""
    banner = (
        f"{_pluralize(gate_result.excluded_event_count, 'private event')}, "
        f"{_pluralize(gate_result.excluded_insight_count, 'private insight')}, and "
        f"{_pluralize(restricted_keyword_count, 'restricted keyword')} stripped before "
        f"AI generation. {_pluralize(leaks_detected, 'leak')} detected."
    )
    if post_redactions_applied > 0:
        banner += (
            f" {_pluralize(post_redactions_applied, 'post-generation redaction')} applied."
        )

    return PrivacyAuditReport(
        excluded_events=gate_result.excluded_event_count,
        excluded_files=gate_result.excluded_file_count,
        excluded_insights=gate_result.excluded_insight_count,
        redacted_keywords=restricted_keyword_count,
        matched_keywords=list(gate_result.matched_keywords),
        leaks_detected=leaks_detected,
        post_redactions_applied=post_redactions_applied,
        summary_banner=banner,
    )
