from __future__ import annotations

import json
from typing import ClassVar, cast

from app.models.timeline import ParsedEvent, SourceType
from app.parsers.base import (
    BaseParser,
    deduplicate_tags,
    detect_private_marker,
    extract_hashtags,
    normalize_date,
    parse_bool_flag,
)

_CONTAINER_KEYS: tuple[str, ...] = ("events", "items", "logs", "incidents", "projects")
_VALID_SOURCE_TYPES: set[str] = {"journal", "calendar", "expense", "project_log", "retro"}
_DATE_KEYS: tuple[str, ...] = ("event_date", "date", "timestamp", "created_at", "started_at")
_TITLE_KEYS: tuple[str, ...] = ("title", "name", "summary", "project", "incident")
_CONTENT_KEYS: tuple[str, ...] = (
    "content",
    "description",
    "notes",
    "details",
    "resolution",
    "impact",
)
_NUMERIC_METRIC_KEYS: tuple[str, ...] = (
    "amount",
    "cost",
    "duration_mins",
    "hours",
    "hours_spent",
    "revenue",
    "mttr_mins",
    "scope_changes",
    "story_points",
    "severity_score",
)


def _first_str(item: dict[str, object], keys: tuple[str, ...]) -> str:
    for key in keys:
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _extract_tags(item: dict[str, object], title: str, content: str) -> list[str]:
    raw_tags: list[str] = []
    for key in ("tags", "labels", "categories"):
        val = item.get(key)
        if isinstance(val, list):
            raw_tags.extend(str(v) for v in val if v is not None)
        elif isinstance(val, str):
            raw_tags.extend(part.strip() for part in val.split(","))
    if isinstance(item.get("category"), str):
        raw_tags.append(str(item["category"]))
    raw_tags.extend(extract_hashtags(f"{title} {content}"))
    return deduplicate_tags(raw_tags)


def _extract_metrics(item: dict[str, object]) -> dict[str, float | int | str]:
    metrics: dict[str, float | int | str] = {}
    nested = item.get("metrics")
    if isinstance(nested, dict):
        for k, v in nested.items():
            if isinstance(v, bool):
                continue
            if isinstance(v, (int, float, str)):
                metrics[str(k)] = v

    for key in _NUMERIC_METRIC_KEYS:
        val = item.get(key)
        if isinstance(val, bool):
            continue
        if isinstance(val, (int, float)):
            metrics.setdefault(key, val)

    for str_key in ("status", "severity", "outcome"):
        val = item.get(str_key)
        if isinstance(val, str) and val.strip():
            metrics.setdefault(str_key, val.strip())

    return metrics


class JSONParser(BaseParser):
    """Parse structured JSON event arrays or wrapper objects."""

    supported_extensions: ClassVar[tuple[str, ...]] = (".json",)
    default_source_type: ClassVar[SourceType] = "project_log"

    def parse(
        self,
        text: str,
        filename: str,
        source_type_override: SourceType | None = None,
    ) -> list[ParsedEvent]:
        try:
            payload: object = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Malformed JSON in '{filename}': {exc.msg}") from exc

        raw_items: list[object]
        if isinstance(payload, list):
            raw_items = payload
        elif isinstance(payload, dict):
            found: list[object] | None = None
            for key in _CONTAINER_KEYS:
                candidate = payload.get(key)
                if isinstance(candidate, list):
                    found = candidate
                    break
            if found is None:
                expected = ", ".join(_CONTAINER_KEYS)
                raise ValueError(
                    f"JSON object in '{filename}' must contain a list under one of: {expected}."
                )
            raw_items = found
        else:
            raise ValueError(f"JSON root in '{filename}' must be an array or object.")

        events: list[ParsedEvent] = []
        for entry in raw_items:
            if not isinstance(entry, dict):
                continue

            raw_date = _first_str(entry, _DATE_KEYS)
            date_pair = normalize_date(raw_date)
            if date_pair is None:
                continue
            event_date, event_month = date_pair

            title = _first_str(entry, _TITLE_KEYS)
            content = _first_str(entry, _CONTENT_KEYS)
            if not title and not content:
                continue

            source_type: SourceType = source_type_override or self.default_source_type
            if source_type_override is None:
                entry_source = entry.get("source_type")
                if isinstance(entry_source, str) and entry_source in _VALID_SOURCE_TYPES:
                    source_type = cast(SourceType, entry_source)

            metrics = _extract_metrics(entry)
            tags = _extract_tags(entry, title, content)
            is_private = (
                parse_bool_flag(entry.get("is_private"))
                or parse_bool_flag(entry.get("private"))
                or detect_private_marker(f"{title}\n{content}")
            )

            events.append(
                ParsedEvent(
                    event_date=event_date,
                    event_month=event_month,
                    source_type=source_type,
                    title=title or content[:60],
                    content=content or title,
                    metrics=metrics,
                    tags=tags,
                    is_private=is_private,
                )
            )

        return events
