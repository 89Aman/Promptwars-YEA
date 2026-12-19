from __future__ import annotations

import math
import re
from collections import Counter

from app.models.timeline import TimelineEvent

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_-]*")
_ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_ISO_MONTH_RE = re.compile(r"\b(\d{4}-\d{2})\b")
_QUARTER_RE = re.compile(r"\bq([1-4])\b", re.IGNORECASE)

_STOPWORDS: frozenset[str] = frozenset(
    {
        "the",
        "and",
        "for",
        "was",
        "were",
        "are",
        "with",
        "that",
        "this",
        "from",
        "have",
        "had",
        "has",
        "what",
        "when",
        "where",
        "why",
        "how",
        "did",
        "does",
        "about",
        "into",
        "over",
        "under",
        "during",
        "between",
        "my",
        "our",
        "your",
        "me",
        "all",
        "any",
        "most",
        "more",
        "less",
        "year",
    }
)

_MONTH_PATTERNS: tuple[tuple[int, str, str], ...] = (
    (1, "january", "jan"),
    (2, "february", "feb"),
    (3, "march", "mar"),
    (4, "april", "apr"),
    (5, "may", "may"),
    (6, "june", "jun"),
    (7, "july", "jul"),
    (8, "august", "aug"),
    (9, "september", "sep|sept"),
    (10, "october", "oct"),
    (11, "november", "nov"),
    (12, "december", "dec"),
)

_QUARTER_MONTHS: dict[int, tuple[int, int, int]] = {
    1: (1, 2, 3),
    2: (4, 5, 6),
    3: (7, 8, 9),
    4: (10, 11, 12),
}

_MAY_CONTEXT_RE = re.compile(
    r"(?:\b(?:in|during|of|for|about|from|to|month|since|until|before|after)\s+may\b"
    r"|\bmay\s+20\d{2}\b|\bMay\b)"
)


def _tokenize(text: str) -> list[str]:
    return [
        tok for tok in _TOKEN_RE.findall(text.lower()) if tok not in _STOPWORDS and len(tok) > 1
    ]


def extract_temporal_targets(query: str) -> tuple[set[str], set[int], set[int]]:
    """Extract (iso_dates, month_numbers, quarters) referenced in a natural-language query."""
    iso_dates: set[str] = set(_ISO_DATE_RE.findall(query))
    iso_months = _ISO_MONTH_RE.findall(query)
    month_numbers: set[int] = set()
    quarters: set[int] = set()

    for ym in iso_months:
        try:
            month_numbers.add(int(ym.split("-", 1)[1]))
        except (ValueError, IndexError):
            continue

    for d in iso_dates:
        try:
            month_numbers.add(int(d.split("-", 2)[1]))
        except (ValueError, IndexError):
            continue

    for month_num, full_name, abbr_pattern in _MONTH_PATTERNS:
        if month_num == 5:
            if _MAY_CONTEXT_RE.search(query):
                month_numbers.add(5)
            continue
        pattern = rf"\b(?:{full_name}|{abbr_pattern})\b"
        if re.search(pattern, query, re.IGNORECASE):
            month_numbers.add(month_num)

    for q_match in _QUARTER_RE.finditer(query):
        quarters.add(int(q_match.group(1)))

    return iso_dates, month_numbers, quarters


def _event_month_num(event: TimelineEvent) -> int | None:
    try:
        return int(event.event_month.split("-", 1)[1])
    except (ValueError, IndexError):
        return None


def _doc_text(event: TimelineEvent) -> str:
    tags = " ".join(event.tags)
    return f"{event.title} {event.content} {tags} {event.source_type} {event.event_date}"


def retrieve_relevant_events(
    query: str,
    events: list[TimelineEvent],
    top_k: int = 18,
) -> tuple[list[TimelineEvent], bool]:
    """Rank events using pure-Python BM25 plus temporal boosts.

    Returns (top_events, thin_evidence).
    """
    if not events or top_k <= 0:
        return [], True

    iso_dates, month_numbers, quarters = extract_temporal_targets(query)
    quarter_months: set[int] = set()
    for q in quarters:
        quarter_months.update(_QUARTER_MONTHS[q])

    target_months: set[int] = set(month_numbers) | quarter_months
    month_counts: Counter[int] = Counter()
    for ev in events:
        m_num = _event_month_num(ev)
        if m_num is not None:
            month_counts[m_num] += 1

    query_tokens = _tokenize(query)
    docs_tokens = [_tokenize(_doc_text(ev)) for ev in events]
    num_docs = len(events)
    avgdl = (sum(len(dt) for dt in docs_tokens) / num_docs) if num_docs else 1.0
    if avgdl == 0:
        avgdl = 1.0

    # Document frequency per term
    df: Counter[str] = Counter()
    for dt in docs_tokens:
        for term in set(dt):
            df[term] += 1

    k1 = 1.5
    b = 0.75

    scored: list[tuple[float, str, TimelineEvent, bool]] = []
    for ev, dt in zip(events, docs_tokens, strict=True):
        tf = Counter(dt)
        doc_len = len(dt)
        bm25_score = 0.0
        for term in query_tokens:
            freq = tf.get(term, 0)
            if freq == 0:
                continue
            doc_freq = df[term]
            idf = math.log(1.0 + (num_docs - doc_freq + 0.5) / (doc_freq + 0.5))
            denom = freq + k1 * (1.0 - b + b * (doc_len / avgdl))
            bm25_score += idf * ((freq * (k1 + 1.0)) / denom)

        temporal_boost = 0.0
        temporal_match = False
        m_num = _event_month_num(ev)

        if ev.event_date in iso_dates:
            temporal_boost += 6.0
            temporal_match = True
        if m_num is not None and m_num in month_numbers:
            temporal_boost += 3.5
            temporal_match = True
        elif m_num is not None and m_num in quarter_months:
            temporal_boost += 2.5
            temporal_match = True

        total_score = bm25_score + temporal_boost
        scored.append((total_score, ev.event_date, ev, temporal_match))

    scored.sort(key=lambda item: (-item[0], item[1], item[2].short_id))

    # Determine thin evidence honestly.
    thin_evidence = False
    if target_months:
        matched_in_targets = sum(month_counts[m] for m in target_months)
        if matched_in_targets < 3 or any(month_counts[m] < 3 for m in month_numbers):
            thin_evidence = True
    if iso_dates:
        exact_hits = sum(1 for ev in events if ev.event_date in iso_dates)
        if exact_hits < 1:
            thin_evidence = True

    positive_matches = [item for item in scored if item[0] > 0]
    if len(positive_matches) < 3:
        thin_evidence = True

    # Prefer strictly positive matches when we have at least one, but if sparse and temporal
    # query targeted a specific empty/sparse month, return whatever matches exist (up to top_k).
    if positive_matches:
        selected = [item[2] for item in positive_matches[:top_k]]
        if len(selected) < min(3, len(events)) and not target_months:
            seen_ids = {ev.id for ev in selected}
            for _, _, ev, _ in scored:
                if ev.id not in seen_ids:
                    selected.append(ev)
                    seen_ids.add(ev.id)
                if len(selected) >= min(top_k, len(events)):
                    break
    else:
        selected = [item[2] for item in scored[: min(top_k, len(events))]]

    return selected, thin_evidence
