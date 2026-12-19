from __future__ import annotations

import csv
import io
import re
from typing import ClassVar

from app.models.timeline import ParsedEvent, SourceType
from app.parsers.base import (
    BaseParser,
    deduplicate_tags,
    detect_private_marker,
    extract_hashtags,
    normalize_date,
    parse_bool_flag,
    sanitize_csv_cell,
)

_NUMERIC_CLEAN_RE = re.compile(r"[$,\s]")

_DATE_HEADERS = ("date", "event_date", "timestamp", "day")
_TITLE_HEADERS = ("title", "description", "item", "merchant", "name", "summary", "activity")
_AMOUNT_HEADERS = ("amount", "cost", "price", "spend", "expense", "total", "usd")
_DURATION_HEADERS = ("duration_mins", "minutes", "duration", "mins", "duration_minutes")
_TAG_HEADERS = ("category", "tags", "tag", "labels")
_CONTENT_HEADERS = ("notes", "content", "details", "memo", "comment")
_PRIVATE_HEADERS = ("is_private", "private", "confidential")


def _pick(row: dict[str, str], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = row.get(key)
        if value is not None and value.strip():
            return value.strip()
    return ""


def _parse_number(raw: str) -> float | None:
    if not raw:
        return None
    cleaned = _NUMERIC_CLEAN_RE.sub("", raw)
    try:
        return float(cleaned)
    except ValueError:
        return None


def _split_tags(raw: str) -> list[str]:
    if not raw:
        return []
    parts = re.split(r"[,;|]", raw)
    return [p.strip() for p in parts if p.strip()]


class CSVParser(BaseParser):
    """Parse expenses, habits, and activity logs from CSV files."""

    supported_extensions: ClassVar[tuple[str, ...]] = (".csv",)
    default_source_type: ClassVar[SourceType] = "expense"

    def parse(
        self,
        text: str,
        filename: str,
        source_type_override: SourceType | None = None,
    ) -> list[ParsedEvent]:
        stream = io.StringIO(text)
        try:
            reader = csv.DictReader(stream)
            fieldnames = reader.fieldnames
        except csv.Error as exc:
            raise ValueError(f"Malformed CSV header in '{filename}': {exc}") from exc

        if not fieldnames:
            raise ValueError(f"CSV file '{filename}' is missing a header row.")

        source_type: SourceType = source_type_override or self.default_source_type
        events: list[ParsedEvent] = []

        while True:
            try:
                raw_row = next(reader)
            except StopIteration:
                break
            except csv.Error:
                continue

            if not raw_row:
                continue

            # Normalize keys to lowercase stripped strings; handle extra columns (key=None).
            row: dict[str, str] = {}
            for k, v in raw_row.items():
                if k is None:
                    continue
                row[k.strip().lower()] = (v or "").strip()

            raw_date = _pick(row, _DATE_HEADERS)
            date_pair = normalize_date(raw_date)
            if date_pair is None:
                continue
            event_date, event_month = date_pair

            raw_title = _pick(row, _TITLE_HEADERS)
            raw_content = _pick(row, _CONTENT_HEADERS)
            raw_amount = _pick(row, _AMOUNT_HEADERS)
            raw_duration = _pick(row, _DURATION_HEADERS)
            raw_tags = _pick(row, _TAG_HEADERS)
            raw_private = _pick(row, _PRIVATE_HEADERS)

            if not raw_title and not raw_content and not raw_amount and not raw_duration:
                continue

            metrics: dict[str, float | int | str] = {}
            amount_val = _parse_number(raw_amount)
            if amount_val is not None:
                metrics["amount"] = round(amount_val, 2)

            duration_val = _parse_number(raw_duration)
            if duration_val is not None:
                metrics["duration_mins"] = (
                    int(duration_val) if duration_val.is_integer() else round(duration_val, 2)
                )

            category_raw = row.get("category", "")
            if category_raw:
                metrics["category"] = sanitize_csv_cell(category_raw)

            safe_title = sanitize_csv_cell(raw_title or raw_content[:60] or "CSV Entry")
            if raw_content:
                safe_content = sanitize_csv_cell(raw_content)
            elif amount_val is not None:
                safe_content = f"{safe_title} (${amount_val:.2f})"
            elif duration_val is not None:
                safe_content = f"{safe_title} ({duration_val:g} mins)"
            else:
                safe_content = safe_title

            combined_tags = _split_tags(raw_tags)
            combined_tags.extend(extract_hashtags(f"{raw_title} {raw_content}"))
            sanitized_tags = [sanitize_csv_cell(t) for t in deduplicate_tags(combined_tags)]

            is_private = parse_bool_flag(raw_private) or detect_private_marker(
                f"{raw_title}\n{raw_content}\n{raw_tags}"
            )

            events.append(
                ParsedEvent(
                    event_date=event_date,
                    event_month=event_month,
                    source_type=source_type,
                    title=safe_title,
                    content=safe_content,
                    metrics=metrics,
                    tags=sanitized_tags,
                    is_private=is_private,
                )
            )

        return events
