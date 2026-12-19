from __future__ import annotations

import pytest

from app.analytics.profiler import build_coverage_report
from app.analytics.retriever import extract_temporal_targets, retrieve_relevant_events
from app.demo_data import load_demo_files
from app.models.timeline import ParsedEvent, TimelineEvent
from app.parsers.base import detect_private_marker, parse_file_bytes, sanitize_csv_cell


def _to_timeline_events(
    parsed: list[ParsedEvent],
    workspace_id: str = "ws-test",
    source_file_id: str = "file-1",
    start_idx: int = 1,
) -> list[TimelineEvent]:
    return [
        TimelineEvent(
            id=f"ev-{start_idx + i}",
            workspace_id=workspace_id,
            source_file_id=f"{source_file_id}-{ev.source_type}",
            short_id=f"EV-{start_idx + i:04d}",
            event_date=ev.event_date,
            event_month=ev.event_month,
            source_type=ev.source_type,
            title=ev.title,
            content=ev.content,
            metrics=ev.metrics,
            tags=ev.tags,
            is_private=ev.is_private,
            created_at="2026-12-19T00:00:00Z",
        )
        for i, ev in enumerate(parsed)
    ]


class TestBaseHelpers:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("=SUM(A1:A2)", "'=SUM(A1:A2)"),
            ("+cmd|' /C calc'!A0", "'+cmd|' /C calc'!A0"),
            ("-2+3", "'-2+3"),
            ("@IMPORTXML()", "'@IMPORTXML()"),
            ("\tleading-tab", "'\tleading-tab"),
            ("\rleading-cr", "'\rleading-cr"),
            ("Normal merchant", "Normal merchant"),
            ("", ""),
        ],
    )
    def test_sanitize_csv_cell(self, raw: str, expected: str) -> None:
        assert sanitize_csv_cell(raw) == expected

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("Follow-up lab visit #private", True),
            ("[PRIVATE] Salary notes", True),
            ("Meeting agenda private: true", True),
            ("Private: True", True),
            ("Regular team sync", False),
            ("Discussed #privacy settings", False),
        ],
    )
    def test_detect_private_marker(self, text: str, expected: bool) -> None:
        assert detect_private_marker(text) is expected

    def test_dispatcher_rejects_unsupported_and_empty(self) -> None:
        with pytest.raises(ValueError, match="Unsupported file extension"):
            parse_file_bytes("notes.pdf", b"hello")
        with pytest.raises(ValueError, match="empty"):
            parse_file_bytes("notes.md", b"")
        with pytest.raises(ValueError, match="no readable content"):
            parse_file_bytes("notes.txt", b"   \n\t  ")
        with pytest.raises(ValueError, match="not valid UTF-8"):
            parse_file_bytes("notes.md", b"\xff\xfe\x00\x01")


class TestCSVParser:
    def test_valid_and_formula_injection_and_malformed_row(self) -> None:
        csv_data = (
            b"date,merchant,amount,duration_mins,category,notes,is_private\n"
            b'2026-03-10,"=CMD|\' /C calc\'!A0",-45.50,30,+takeout,"@evil note",false\n'
            b"bad-date,Broken Merchant,10.00,,misc,should skip,false\n"
            b"2026-03-11,Good Cafe,$18.25,15,coffee,Morning espresso,true\n"
            b"2026-03-12,,,,,\n"
        )

        events = parse_file_bytes("expenses.csv", csv_data)
        assert len(events) == 2

        first = events[0]
        assert first.event_date == "2026-03-10"
        assert first.title.startswith("'=")
        assert first.content.startswith("'@")
        assert first.tags == ["'+takeout"]
        assert first.metrics["amount"] == -45.5
        assert first.metrics["duration_mins"] == 30
        assert first.is_private is False

        second = events[1]
        assert second.event_date == "2026-03-11"
        assert second.metrics["amount"] == 18.25
        assert second.is_private is True

    def test_missing_headers_raises(self) -> None:
        csv_data = b"   \n"
        with pytest.raises(ValueError):
            parse_file_bytes("empty.csv", csv_data)


class TestICSParser:
    def test_folded_lines_duration_and_malformed_event_skipped(self) -> None:
        ics_data = (
            b"BEGIN:VCALENDAR\r\n"
            b"VERSION:2.0\r\n"
            b"BEGIN:VEVENT\r\n"
            b"DTSTART:20260309T090000Z\r\n"
            b"DTEND:20260309T103000Z\r\n"
            b"SUMMARY:Long Folded\r\n"
            b"  Meeting Title\r\n"
            b"DESCRIPTION:Line one\\nLine two\r\n"
            b" , continued description\r\n"
            b"CATEGORIES:meetings,sync\r\n"
            b"END:VEVENT\r\n"
            b"BEGIN:VEVENT\r\n"
            b"DTSTART:INVALID-DATE\r\n"
            b"SUMMARY:Malformed Event\r\n"
            b"END:VEVENT\r\n"
            b"BEGIN:VEVENT\r\n"
            b"DTSTART:20260507T140000Z\r\n"
            b"DTEND:20260507T150000Z\r\n"
            b"SUMMARY:Confidential Check-in\r\n"
            b"CLASS:PRIVATE\r\n"
            b"END:VEVENT\r\n"
            b"END:VCALENDAR\r\n"
        )

        events = parse_file_bytes("calendar.ics", ics_data)
        assert len(events) == 2

        first = events[0]
        assert first.title == "Long Folded Meeting Title"
        assert "continued description" in first.content
        assert first.metrics["duration_mins"] == 90
        assert first.metrics["hours"] == 1.5
        assert "meetings" in first.tags
        assert first.is_private is False

        second = events[1]
        assert second.is_private is True
        assert second.metrics["duration_mins"] == 60

    def test_corrupt_ics_raises(self) -> None:
        with pytest.raises(ValueError, match="not a valid ICS"):
            parse_file_bytes("bad.ics", b"just random text")


class TestMarkdownParser:
    def test_parses_headings_brackets_month_and_bullets(self) -> None:
        md_data = (
            b"# Journal\n\n"
            b"## 2026-01-10 - Kickoff\n"
            b"Great momentum today. #goals #energy\n"
            b"mood: 4\n\n"
            b"[2026-02-14] Therapy note\n"
            b"[PRIVATE] Working on boundaries. #health\n\n"
            b"## 2026-04\n"
            b"- 2026-04-02 Shipped parser refactor #engineering\n"
            b"- 2026-04-15 Quiet Friday reset #focus\n"
        )

        events = parse_file_bytes("journal.md", md_data, source_type_override="journal")
        assert len(events) == 4
        assert events[0].event_date == "2026-01-10"
        assert events[0].metrics["mood"] == 4
        assert "goals" in events[0].tags
        assert events[1].event_date == "2026-02-14"
        assert events[1].is_private is True
        assert events[2].event_date == "2026-04-02"
        assert events[3].event_date == "2026-04-15"


class TestJSONParser:
    def test_array_and_wrapper_objects(self) -> None:
        payload = (
            b'{"incidents": ['
            b'{"date": "2026-04-12", "title": "SEV-1 Outage", "description": "Lock wait", '
            b'"mttr_mins": 120, "tags": ["incident", "release"]},'
            b'{"date": "bad", "title": "Skip me"},'
            b'"not-a-dict"'
            b"]}"
        )

        events = parse_file_bytes("incidents.json", payload)
        assert len(events) == 1
        assert events[0].event_date == "2026-04-12"
        assert events[0].metrics["mttr_mins"] == 120
        assert events[0].source_type == "project_log"

        array_payload = b'[{"date": "2026-06-01", "title": "Solo Log", "private": true}]'
        array_events = parse_file_bytes("logs.json", array_payload)
        assert len(array_events) == 1
        assert array_events[0].is_private is True

    def test_malformed_json_raises(self) -> None:
        with pytest.raises(ValueError, match="Malformed JSON"):
            parse_file_bytes("broken.json", b"{not valid json")

    def test_unsupported_object_shape_raises(self) -> None:
        with pytest.raises(ValueError, match="must contain a list"):
            parse_file_bytes("shape.json", b'{"foo": []}')


class TestDemoDatasetsAndAnalytics:
    def test_personal_2026_demo_structure_and_profiler(self) -> None:
        all_parsed: list[ParsedEvent] = []
        for filename, source_type, raw in load_demo_files("personal_2026"):
            parsed = parse_file_bytes(filename, raw, source_type_override=source_type)
            assert len(parsed) > 0, f"{filename} produced 0 events"
            all_parsed.extend(parsed)

        events = _to_timeline_events(all_parsed, workspace_id="personal_2026")
        august_events = [ev for ev in events if ev.event_month == "2026-08"]
        assert len(august_events) == 1

        private_events = [ev for ev in events if ev.is_private]
        assert 6 <= len(private_events) <= 12

        report = build_coverage_report("personal_2026", 2026, events)
        assert len(report.months) == 12
        assert "2026-08" in report.low_coverage_months
        assert report.rollups.total_events == len(events)
        assert report.rollups.private_events == len(private_events)
        assert report.rollups.total_spend > 0
        assert report.rollups.peak_spend_month in {"2026-03", "2026-10"}
        assert report.rollups.total_meeting_hours > 0
        assert report.rollups.peak_meeting_week is not None
        assert report.rollups.peak_meeting_week.startswith("2026-W")
        assert any("August 2026" in w for w in report.thin_data_warnings)

    def test_team_2026_demo_structure_and_q3_retro_gap(self) -> None:
        all_parsed: list[ParsedEvent] = []
        for filename, source_type, raw in load_demo_files("team_2026"):
            parsed = parse_file_bytes(filename, raw, source_type_override=source_type)
            assert len(parsed) > 0
            all_parsed.extend(parsed)

        events = _to_timeline_events(all_parsed, workspace_id="team_2026")
        q3_retros = [
            ev
            for ev in events
            if ev.source_type == "retro" and ev.event_month in {"2026-07", "2026-08", "2026-09"}
        ]
        assert q3_retros == []
        assert sum(1 for ev in events if ev.is_private) >= 4

        report = build_coverage_report("team_2026", 2026, events)
        for q3_month in ("2026-07", "2026-08", "2026-09"):
            month_cov = next(m for m in report.months if m.month == q3_month)
            assert month_cov.low_coverage is True
            assert "retro" in month_cov.missing_categories

    def test_retriever_temporal_bm25_and_thin_evidence(self) -> None:
        all_parsed: list[ParsedEvent] = []
        for filename, source_type, raw in load_demo_files("personal_2026"):
            all_parsed.extend(parse_file_bytes(filename, raw, source_type_override=source_type))
        events = _to_timeline_events(all_parsed, workspace_id="personal_2026")

        iso_dates, months, quarters = extract_temporal_targets(
            "What happened in August and Q1 on 2026-03-17?"
        )
        assert "2026-03-17" in iso_dates
        assert 8 in months
        assert 1 in quarters

        # Ensure lowercase modal verb "may" is not mistaken for the month of May.
        _, may_months, _ = extract_temporal_targets("What may have caused the takeout spike?")
        assert 5 not in may_months

        aug_results, aug_thin = retrieve_relevant_events(
            "What happened in August?", events, top_k=10
        )
        assert aug_thin is True
        assert aug_results[0].event_month == "2026-08"

        takeout_results, takeout_thin = retrieve_relevant_events(
            "Why did late-night takeout spike in March and October?", events, top_k=12
        )
        assert takeout_thin is False
        assert any(
            ev.event_month in {"2026-03", "2026-10"} and "takeout" in ev.tags
            for ev in takeout_results[:6]
        )

        empty_results, empty_thin = retrieve_relevant_events("anything", [], top_k=5)
        assert empty_results == []
        assert empty_thin is True
