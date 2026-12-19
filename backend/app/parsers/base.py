from __future__ import annotations

import re
from abc import ABC, abstractmethod
from datetime import date, datetime
from pathlib import Path
from typing import ClassVar

from app.models.timeline import ParsedEvent, SourceType

SUPPORTED_EXTENSIONS: tuple[str, ...] = (".csv", ".ics", ".md", ".txt", ".json")

_DANGEROUS_CSV_PREFIXES: tuple[str, ...] = ("=", "+", "-", "@", "\t", "\r")
_PRIVATE_MARKER_RE = re.compile(
    r"(?:(?<!\w)#private\b|\[private\]|\bprivate\s*:\s*true\b)",
    re.IGNORECASE,
)
_HASHTAG_RE = re.compile(r"(?<!\w)#([a-zA-Z][a-zA-Z0-9_-]{0,48})")
_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T\s].*)?$")
_SLASH_YMD_RE = re.compile(r"^(\d{4})/(\d{1,2})/(\d{1,2})(?:\s.*)?$")
_SLASH_MDY_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})(?:\s.*)?$")
_COMPACT_DATE_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})(?:T\d{6}Z?)?$")
_YEAR_MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")


def sanitize_csv_cell(value: str) -> str:
    """Neutralize CSV formula injection prefixes by prepending a single quote."""
    if value and value.startswith(_DANGEROUS_CSV_PREFIXES):
        return "'" + value
    return value


def detect_private_marker(text: str) -> bool:
    """Return True if text contains #private, [PRIVATE], or private: true."""
    if not text:
        return False
    return bool(_PRIVATE_MARKER_RE.search(text))


def extract_hashtags(text: str) -> list[str]:
    """Extract deduplicated lowercase hashtags from text."""
    seen: set[str] = set()
    tags: list[str] = []
    for match in _HASHTAG_RE.finditer(text):
        tag = match.group(1).lower()
        if tag not in seen:
            seen.add(tag)
            tags.append(tag)
    return tags


def deduplicate_tags(raw_tags: list[str]) -> list[str]:
    """Normalize, strip leading #, and deduplicate tags preserving order."""
    seen: set[str] = set()
    cleaned: list[str] = []
    for raw in raw_tags:
        tag = raw.strip().lstrip("#").lower()
        if tag and tag not in seen:
            seen.add(tag)
            cleaned.append(tag)
    return cleaned


def _valid_date_pair(year: int, month: int, day: int) -> tuple[str, str] | None:
    try:
        parsed = date(year, month, day)
    except ValueError:
        return None
    event_date = parsed.isoformat()
    return event_date, event_date[:7]


def normalize_date(raw: str) -> tuple[str, str] | None:
    """Normalize common date strings to (YYYY-MM-DD, YYYY-MM)."""
    value = raw.strip()
    if not value:
        return None

    if match := _ISO_DATE_RE.match(value):
        return _valid_date_pair(int(match.group(1)), int(match.group(2)), int(match.group(3)))

    if match := _SLASH_YMD_RE.match(value):
        return _valid_date_pair(int(match.group(1)), int(match.group(2)), int(match.group(3)))

    if match := _SLASH_MDY_RE.match(value):
        return _valid_date_pair(int(match.group(3)), int(match.group(1)), int(match.group(2)))

    if match := _COMPACT_DATE_RE.match(value):
        return _valid_date_pair(int(match.group(1)), int(match.group(2)), int(match.group(3)))

    if match := _YEAR_MONTH_RE.match(value):
        return _valid_date_pair(int(match.group(1)), int(match.group(2)), 1)

    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        event_date = dt.date().isoformat()
        return event_date, event_date[:7]
    except ValueError:
        return None


def decode_bytes(data: bytes, filename: str) -> str:
    """Decode UTF-8 text bytes (handling optional BOM) or raise ValueError."""
    if not data:
        raise ValueError(f"File '{filename}' is empty.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"File '{filename}' is not valid UTF-8 text.") from exc
    if not text.strip():
        raise ValueError(f"File '{filename}' contains no readable content.")
    return text


def parse_bool_flag(raw: object) -> bool:
    """Interpret common boolean representations from CSV/JSON inputs."""
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        return raw != 0
    if isinstance(raw, str):
        return raw.strip().lower() in {"1", "true", "yes", "y", "private"}
    return False


class BaseParser(ABC):
    """Abstract base class for pure, stateless timeline parsers."""

    supported_extensions: ClassVar[tuple[str, ...]]
    default_source_type: ClassVar[SourceType]

    @abstractmethod
    def parse(
        self,
        text: str,
        filename: str,
        source_type_override: SourceType | None = None,
    ) -> list[ParsedEvent]:
        """Parse decoded text content into canonical ParsedEvent objects."""


def parse_file_bytes(
    filename: str,
    data: bytes,
    source_type_override: SourceType | None = None,
) -> list[ParsedEvent]:
    """Dispatch raw uploaded bytes to the appropriate parser by extension."""
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        supported = ", ".join(SUPPORTED_EXTENSIONS)
        raise ValueError(
            f"Unsupported file extension '{ext or '(none)'}' for '{filename}'. "
            f"Supported: {supported}."
        )

    text = decode_bytes(data, filename)

    # Local imports avoid circular dependency at module load time.
    from app.parsers.csv_parser import CSVParser
    from app.parsers.ics_parser import ICSParser
    from app.parsers.json_parser import JSONParser
    from app.parsers.markdown_parser import MarkdownParser

    parser_map: dict[str, BaseParser] = {
        ".csv": CSVParser(),
        ".ics": ICSParser(),
        ".md": MarkdownParser(),
        ".txt": MarkdownParser(),
        ".json": JSONParser(),
    }
    parser = parser_map[ext]
    return parser.parse(text=text, filename=filename, source_type_override=source_type_override)
