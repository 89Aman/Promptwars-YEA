from __future__ import annotations

import calendar
from collections import Counter
from datetime import date

from app.models.timeline import (
    CoverageReport,
    CoverageRollups,
    MonthCoverage,
    SourceType,
    TimelineEvent,
)

ALL_SOURCE_TYPES: tuple[SourceType, ...] = (
    "journal",
    "calendar",
    "expense",
    "project_log",
    "retro",
)

LOW_COVERAGE_THRESHOLD = 3


def _to_float(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _month_label(month_str: str) -> str:
    try:
        year_part, month_part = month_str.split("-", 1)
        return f"{calendar.month_name[int(month_part)]} {year_part}"
    except (ValueError, IndexError):
        return month_str


def _iso_week_key(event_date: str) -> str | None:
    try:
        parsed = date.fromisoformat(event_date)
    except ValueError:
        return None
    iso_year, iso_week, _ = parsed.isocalendar()
    return f"{iso_year}-W{iso_week:02d}"


def _event_spend(event: TimelineEvent) -> float:
    for key in ("amount", "cost", "spend", "expense"):
        val = _to_float(event.metrics.get(key))
        if val is not None and val > 0:
            return val
    return 0.0


def _event_meeting_hours(event: TimelineEvent) -> float:
    if event.source_type != "calendar":
        return 0.0
    duration_mins = _to_float(event.metrics.get("duration_mins"))
    if duration_mins is not None and duration_mins > 0:
        return duration_mins / 60.0
    hours = _to_float(event.metrics.get("hours"))
    if hours is not None and hours > 0:
        return hours
    return 0.0


def build_coverage_report(
    workspace_id: str,
    year: int,
    events: list[TimelineEvent],
) -> CoverageReport:
    """Compute deterministic 12-month coverage stats, rollups, and thin-data warnings."""
    year_prefix = f"{year}-"
    year_events = [ev for ev in events if ev.event_month.startswith(year_prefix)]
    if not year_events and events:
        # Preserve visibility if callers pass events without matching filter year.
        year_events = events

    present_sources: set[str] = {ev.source_type for ev in year_events}
    active_sources: list[str] = [s for s in ALL_SOURCE_TYPES if s in present_sources]
    missing_source_types: list[str] = [s for s in ALL_SOURCE_TYPES if s not in present_sources]

    by_month: dict[str, list[TimelineEvent]] = {f"{year}-{m:02d}": [] for m in range(1, 13)}
    for ev in year_events:
        if ev.event_month in by_month:
            by_month[ev.event_month].append(ev)

    months: list[MonthCoverage] = []
    low_coverage_months: list[str] = []
    thin_data_warnings: list[str] = []

    monthly_spend: dict[str, float] = {}
    weekly_meeting_hours: dict[str, float] = {}
    tag_counter: Counter[str] = Counter()
    total_spend = 0.0
    total_meeting_hours = 0.0
    private_events = 0

    for ev in year_events:
        if ev.is_private:
            private_events += 1
        spend = _event_spend(ev)
        if spend > 0:
            total_spend += spend
            monthly_spend[ev.event_month] = round(monthly_spend.get(ev.event_month, 0.0) + spend, 2)
        hours = _event_meeting_hours(ev)
        if hours > 0:
            total_meeting_hours += hours
            week_key = _iso_week_key(ev.event_date)
            if week_key is not None:
                weekly_meeting_hours[week_key] = round(
                    weekly_meeting_hours.get(week_key, 0.0) + hours, 2
                )
        for tag in ev.tags:
            tag_counter[tag.lower()] += 1

    for month_key, month_events in by_month.items():
        counts: dict[str, int] = {}
        for ev in month_events:
            counts[ev.source_type] = counts.get(ev.source_type, 0) + 1

        total = len(month_events)
        missing_categories = [s for s in active_sources if counts.get(s, 0) == 0]
        is_low = total < LOW_COVERAGE_THRESHOLD or (
            len(active_sources) > 1 and len(missing_categories) > 0
        )

        note: str | None = None
        if total == 0:
            note = f"No events recorded in {_month_label(month_key)}."
            thin_data_warnings.append(
                f"{_month_label(month_key)} has 0 recorded events — "
                "treat any claim about this month as unsupported."
            )
        elif total < LOW_COVERAGE_THRESHOLD:
            noun = "event" if total == 1 else "events"
            note = f"Only {total} {noun} recorded; evidence is thin."
            thin_data_warnings.append(
                f"{_month_label(month_key)} has only {total} {noun} — "
                "conclusions for this month are low-confidence."
            )
        elif missing_categories:
            joined = ", ".join(missing_categories)
            note = f"Missing {joined} data for this month."
            thin_data_warnings.append(
                f"{_month_label(month_key)} is missing {joined} records — "
                "cross-source patterns may be incomplete."
            )

        if is_low:
            low_coverage_months.append(month_key)

        months.append(
            MonthCoverage(
                month=month_key,
                total_events=total,
                by_source_type=counts,
                low_coverage=is_low,
                missing_categories=missing_categories,
                note=note,
            )
        )

    if not year_events:
        thin_data_warnings.insert(
            0,
            f"No timeline events found for {year}. Upload files or load a demo workspace first.",
        )

    peak_spend_month = (
        max(monthly_spend.items(), key=lambda item: item[1])[0] if monthly_spend else None
    )
    peak_meeting_week = (
        max(weekly_meeting_hours.items(), key=lambda item: item[1])[0]
        if weekly_meeting_hours
        else None
    )

    top_tags = sorted(tag_counter.items(), key=lambda item: (-item[1], item[0]))[:12]

    rollups = CoverageRollups(
        total_events=len(year_events),
        private_events=private_events,
        total_spend=round(total_spend, 2),
        peak_spend_month=peak_spend_month,
        monthly_spend=dict(sorted(monthly_spend.items())),
        total_meeting_hours=round(total_meeting_hours, 2),
        peak_meeting_week=peak_meeting_week,
        weekly_meeting_hours=dict(sorted(weekly_meeting_hours.items())),
        top_tags=top_tags,
    )

    return CoverageReport(
        workspace_id=workspace_id,
        year=year,
        months=months,
        low_coverage_months=low_coverage_months,
        missing_source_types=missing_source_types,
        rollups=rollups,
        thin_data_warnings=thin_data_warnings,
    )
