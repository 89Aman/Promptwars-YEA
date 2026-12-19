"""AI failure handling and citation verification safety tests."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock

import httpx
from google.auth.exceptions import DefaultCredentialsError

from app.ai.verifier import verify_insights
from app.config import Settings
from app.main import create_app
from app.models.analysis import RawInsightDraft
from app.models.timeline import TimelineEvent


async def test_synthesize_default_credentials_error_returns_503(tmp_path: Path) -> None:
    """DefaultCredentialsError during /synthesize maps to 503 with actionable ADC message."""
    db_file = tmp_path / "test_ai_fail.db"
    app = create_app(
        Settings(
            database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
            ai_mock_mode=True,
            cookie_secure=False,
            session_secret="test-secret-for-ai-fail-suite-32bytes",
        )
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client,
    ):
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "aifail@example.com",
                "password": "StrongPassword!123",
                "display_name": "AI Tester",
            },
        )
        assert reg.status_code == 201
        ws_id = reg.json()["workspaces"][0]["id"]

        note_bytes = b"## 2026-04-01 Note\nSolid focus week.\n"
        upload = await client.post(
            f"/api/v1/workspaces/{ws_id}/files",
            files={"file": ("note.md", note_bytes, "text/markdown")},
        )
        assert upload.status_code == 201

        app.state.synthesizer.synthesize = AsyncMock(
            side_effect=DefaultCredentialsError("ADC not found")
        )
        resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/synthesize",
            json={"force": True},
        )
        assert resp.status_code == 503
        detail = resp.json()["detail"].lower()
        assert "application default credentials" in detail
        assert "gcloud auth application-default login" in detail


def test_verify_insights_strips_fake_citations_and_downgrades_zero_citations() -> None:
    """verify_insights safely strips fake IDs and downgrades zero-citation drafts."""
    events = [
        TimelineEvent(
            id="ev-real-1",
            workspace_id="ws-1",
            source_file_id="f-1",
            short_id="EV-0001",
            event_date="2026-03-10",
            event_month="2026-03",
            source_type="journal",
            title="Real note",
            content="Worked late on product launch.",
            metrics={},
            tags=["work"],
            is_private=False,
        )
    ]
    drafts = [
        RawInsightDraft(
            category="pattern",
            title="Hallucinated Insight",
            claim="Everything was based on fake IDs.",
            confidence="strong",
            evidence_ids=["EV-9999", "EV-8888", ""],
        ),
        RawInsightDraft(
            category="blind_spot",
            title="Mixed Citations",
            claim="Has one real and one fake ID.",
            confidence="strong",
            evidence_ids=["EV-0001", "EV-7777"],
        ),
    ]
    insights, warnings = verify_insights(drafts, events, "ws-1", "hash-1")
    assert len(insights) == 2

    hallucinated = insights[0]
    assert hallucinated.citations == []
    assert hallucinated.confidence == "thin_evidence"
    assert hallucinated.thin_evidence_note is not None
    assert any("EV-9999" in w or "no verified" in w.lower() for w in warnings)

    mixed = insights[1]
    assert [c.short_id for c in mixed.citations] == ["EV-0001"]
    assert mixed.confidence in ("moderate", "thin_evidence")
