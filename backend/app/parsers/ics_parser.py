from __future__ import annotations

import re
from datetime import date, datetime
from typing import ClassVar

from app.models.timeline import ParsedEvent, SourceType
from app.parsers.base import (
    BaseParser,
    deduplicate_tags,
    detect_private_marker,
    extract_hashtags,
)

_ICS_DATETIME_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z?$")
_ICS_DATE_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})$")
_ISO_DURATION_RE = re.compile(
    r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$",
    re.IGNORECASE,
)


def _unfold_ics_lines(text: str) -> list[str]:
    """Unfold RFC 5545 folded lines beginning with a single space or tab."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    unfolded: list[str] = []
    for line in normalized.split("\n"):
        if line.startswith((" ", "\t")) and unfolded:
            unfolded[-1] += line[1:]
        else:
            unfolded.append(line)
    return unfolded


def _unescape_ics_text(value: str) -> str:
    return (
        value.replace("\\n", "\n")
        .replace("\\N", "\n")
        .replace("\\,", ",")
        .replace("\\;", ";")
        .replace("\\\\", "\\")
        .strip()
    )


def _parse_ics_temporal(raw: str) -> datetime | date | None:
    value = raw.strip()
    if match := _ICS_DATETIME_RE.match(value):
        try:
            return datetime(
                int(match.group(1)),
                int(match.group(2)),
                int(match.group(3)),
                int(match.group(4)),
                int(match.group(5)),
                int(match.group(6)),
            )
        except ValueError:
            return None

    if match := _ICS_DATE_RE.match(value):
        try:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return None

    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def _parse_iso_duration_mins(raw: str) -> float | None:
    match = _ISO_DURATION_RE.match(raw.strip())
    if not match:
        return None
    days = int(match.group(1) or 0)
    hours = int(match.group(2) or 0)
    minutes = int(match.group(3) or 0)
    seconds = int(match.group(4) or 0)
    total = days * 1440 + hours * 60 + minutes + (seconds / 60.0)
    return round(total, 2) if total > 0 else None


def _compute_duration_mins(
    start: datetime | date,
    end: datetime | date | None,
    duration_raw: str | None,
) -> float | int | None:
    if end is not None:
        if isinstance(start, datetime) and isinstance(end, datetime):
            mins = (end - start).total_seconds() / 60.0
            if mins >= 0:
                return int(mins) if mins.is_integer() else round(mins, 2)
        elif not isinstance(start, datetime) and not isinstance(end, datetime):
            days = (end - start).days
            if days >= 0:
                return days * 1440

    if duration_raw:
        parsed = _parse_iso_duration_mins(duration_raw)
        if parsed is not None:
            return int(parsed) if parsed.is_integer() else parsed
    return None


class ICSParser(BaseParser):
    """Parse RFC 5545 calendar exports (.ics) into canonical calendar events."""

    supported_extensions: ClassVar[tuple[str, ...]] = (".ics",)
    default_source_type: ClassVar[SourceType] = "calendar"

    def parse(
        self,
        text: str,
        filename: str,
        source_type_override: SourceType | None = None,
    ) -> list[ParsedEvent]:
        if "BEGIN:VCALENDAR" not in text.upper() and "BEGIN:VEVENT" not in text.upper():
            raise ValueError(f"File '{filename}' is not a valid ICS calendar export.")

        source_type: SourceType = source_type_override or self.default_source_type
        lines = _unfold_ics_lines(text)

        events: list[ParsedEvent] = []
        in_event = False
        props: dict[str, list[str]] = {}

        for line in lines:
            stripped = line.strip()
            upper = stripped.upper()
            if upper == "BEGIN:VEVENT":
                in_event = True
                props = {}
                continue
            if upper == "END:VEVENT":
                if in_event:
                    parsed = self._build_event(props, source_type)
                    if parsed is not None:
                        events.append(parsed)
                in_event = False
                props = {}
                continue
            if not in_event or ":" not in stripped:
                continue

            raw_key, raw_value = stripped.split(":", 1)
            key = raw_key.split(";", 1)[0].strip().upper()
            props.setdefault(key, []).append(raw_value.strip())

        return events

    def _build_event(
        self,
        props: dict[str, list[str]],
        source_type: SourceType,
    ) -> ParsedEvent | None:
        dtstart_list = props.get("DTSTART")
        if not dtstart_list:
            return None

        start_val = _parse_ics_temporal(dtstart_list[0])
        if start_val is None:
            return None

        end_val: datetime | date | None = None
        if dtend_list := props.get("DTEND"):
            end_val = _parse_ics_temporal(dtend_list[0])

        duration_raw = props["DURATION"][0] if props.get("DURATION") else None
        duration_mins = _compute_duration_mins(start_val, end_val, duration_raw)

        event_date = (
            start_val.date().isoformat()
            if isinstance(start_val, datetime)
            else start_val.isoformat()
        )
        event_month = event_date[:7]

        summary = (
            _unescape_ics_text(props["SUMMARY"][0]) if props.get("SUMMARY") else "Calendar Event"
        )
        description = (
            _unescape_ics_text(props["DESCRIPTION"][0]) if props.get("DESCRIPTION") else ""
        )
        location = _unescape_ics_text(props["LOCATION"][0]) if props.get("LOCATION") else ""

        content_parts: list[str] = []
        if description:
            content_parts.append(description)
        elif summary:
            content_parts.append(summary)
        if location:
            content_parts.append(f"Location: {location}")
        content = "\n".join(content_parts)

        metrics: dict[str, float | int | str] = {}
        if duration_mins is not None:
            metrics["duration_mins"] = duration_mins
            metrics["hours"] = round(float(duration_mins) / 60.0, 2)
        if isinstance(start_val, datetime):
            metrics["start_time"] = start_val.strftime("%H:%M")

        raw_tags: list[str] = []
        for cat_line in props.get("CATEGORIES", []):
            raw_tags.extend(part.strip() for part in _unescape_ics_text(cat_line).split(","))
        raw_tags.extend(extract_hashtags(f"{summary} {description}"))
        tags = deduplicate_tags(raw_tags)

        ics_class = props["CLASS"][0].strip().upper() if props.get("CLASS") else ""
        is_private = ics_class in {"PRIVATE", "CONFIDENTIAL"} or detect_private_marker(
            f"{summary}\n{description}"
        )

        return ParsedEvent(
            event_date=event_date,
            event_month=event_month,
            source_type=source_type,
            title=summary,
            content=content,
            metrics=metrics,
            tags=tags,
            is_private=is_private,
        )
