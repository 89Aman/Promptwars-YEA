from __future__ import annotations

import re
from typing import ClassVar

from app.models.timeline import ParsedEvent, SourceType
from app.parsers.base import (
    BaseParser,
    deduplicate_tags,
    detect_private_marker,
    extract_hashtags,
    normalize_date,
)

_HEADING_DATE_RE = re.compile(r"^#{1,4}\s*\[?(\d{4}-\d{2}-\d{2})\]?\s*(?:[-—:|]\s*)?(.*)$")
_BRACKET_DATE_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2})\]\s*(?:[-—:|]\s*)?(.*)$")
_HEADING_MONTH_RE = re.compile(r"^#{1,4}\s*\[?(\d{4}-\d{2})\]?\s*(?:[-—:|]\s*)?(.*)$")
_BULLET_DATE_RE = re.compile(r"^\s*[-*]\s+\[?(\d{4}-\d{2}-\d{2})\]?\s*(?:[-—:|]\s*)?(.+)$")
_INLINE_METRIC_RE = re.compile(
    r"\b(duration_mins|hours|mood|energy|amount|story_points)\s*:\s*(-?\d+(?:\.\d+)?)\b",
    re.IGNORECASE,
)


def _extract_inline_metrics(text: str) -> dict[str, float | int | str]:
    metrics: dict[str, float | int | str] = {}
    for match in _INLINE_METRIC_RE.finditer(text):
        key = match.group(1).lower()
        val = float(match.group(2))
        metrics[key] = int(val) if val.is_integer() else round(val, 2)
    return metrics


class MarkdownParser(BaseParser):
    """Parse dated sections or bullet logs from Markdown (.md) and plain text (.txt)."""

    supported_extensions: ClassVar[tuple[str, ...]] = (".md", ".txt")
    default_source_type: ClassVar[SourceType] = "journal"

    def parse(
        self,
        text: str,
        filename: str,
        source_type_override: SourceType | None = None,
    ) -> list[ParsedEvent]:
        del filename
        source_type: SourceType = source_type_override or self.default_source_type
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")
        lines = normalized.split("\n")

        sections: list[tuple[str, str, str, list[str]]] = []
        current_date: tuple[str, str] | None = None
        current_title = ""
        current_body: list[str] = []

        def flush_current() -> None:
            nonlocal current_date, current_title, current_body
            if current_date is None:
                return
            body_text = "\n".join(current_body).strip()
            if current_title or body_text:
                sections.append((current_date[0], current_date[1], current_title, current_body[:]))
            current_date = None
            current_title = ""
            current_body = []

        for line in lines:
            stripped = line.strip()

            if match := _HEADING_DATE_RE.match(stripped):
                date_pair = normalize_date(match.group(1))
                if date_pair is not None:
                    flush_current()
                    current_date = date_pair
                    current_title = match.group(2).strip() or f"Entry {date_pair[0]}"
                    continue

            if match := _BRACKET_DATE_RE.match(stripped):
                date_pair = normalize_date(match.group(1))
                if date_pair is not None:
                    flush_current()
                    current_date = date_pair
                    current_title = match.group(2).strip() or f"Entry {date_pair[0]}"
                    continue

            if match := _HEADING_MONTH_RE.match(stripped):
                date_pair = normalize_date(match.group(1))
                if date_pair is not None:
                    flush_current()
                    current_date = date_pair
                    current_title = match.group(2).strip() or f"Summary {date_pair[1]}"
                    continue

            if match := _BULLET_DATE_RE.match(line):
                date_pair = normalize_date(match.group(1))
                if date_pair is not None:
                    bullet_text = match.group(2).strip()
                    if current_date is None:
                        sections.append(
                            (date_pair[0], date_pair[1], bullet_text[:80], [bullet_text])
                        )
                        continue
                    # Drop an empty month-summary header when dated bullets follow directly.
                    if not current_body and current_title.startswith("Summary "):
                        current_date = None
                        current_title = ""
                        sections.append(
                            (date_pair[0], date_pair[1], bullet_text[:80], [bullet_text])
                        )
                        continue

            if current_date is not None:
                current_body.append(line)

        flush_current()

        events: list[ParsedEvent] = []
        for event_date, event_month, title, body_lines in sections:
            content = "\n".join(body_lines).strip() or title
            tags = deduplicate_tags(extract_hashtags(f"{title}\n{content}"))
            is_private = detect_private_marker(f"{title}\n{content}")
            metrics = _extract_inline_metrics(content)
            events.append(
                ParsedEvent(
                    event_date=event_date,
                    event_month=event_month,
                    source_type=source_type,
                    title=title,
                    content=content,
                    metrics=metrics,
                    tags=tags,
                    is_private=is_private,
                )
            )

        return events
