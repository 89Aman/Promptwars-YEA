"""End-to-end 5-stage pipeline workflow test with deterministic mock Gemini 3.5."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.ai.synthesizer import YearInReviewSynthesizer
from app.config import Settings
from app.main import create_app
from tests.fake_ai import TestOnlyAIClient

PERSONAL_EMAIL = "evaluator.personal@noventra.local"
PERSONAL_PASSWORD = "DemoReview!2026"


def _make_settings(tmp_path: Path) -> Settings:
    db_file = tmp_path / "test_e2e.db"
    return Settings(
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        auth_demo_mode=True,
        cookie_secure=False,
        neon_auth_base_url="",
        neon_auth_jwks_url="",
        aws_endpoint_url_s3="",
        aws_access_key_id="",
        aws_secret_access_key="",
        session_secret="test-secret-for-e2e-suite-only-32bytes!",
    )


def _parse_sse_frames(body: str) -> list[dict[str, Any]]:
    """Parse SSE 'data: {...}' frames into dictionaries."""
    frames: list[dict[str, Any]] = []
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if not line.startswith("data:"):
            continue
        payload = line[len("data:") :].strip()
        if not payload:
            continue
        frames.append(json.loads(payload))
    return frames


@pytest.fixture
async def client(tmp_path: Path) -> AsyncIterator[httpx.AsyncClient]:
    """Yield an AsyncClient wired to a fresh app & seeded temp SQLite database."""
    settings = _make_settings(tmp_path)
    app = create_app(settings)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as async_client,
    ):
        app.state.synthesizer = YearInReviewSynthesizer(TestOnlyAIClient(), settings)
        yield async_client


async def test_full_five_stage_workflow(client: httpx.AsyncClient) -> None:
    """Exercise ingest, coverage, synthesis cache, challenge, QA SSE, plan, privacy, and reset."""
    # 1. Login -> get workspace state (personal_2026)
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": PERSONAL_EMAIL, "password": PERSONAL_PASSWORD},
    )
    assert login_resp.status_code == 200
    workspaces = login_resp.json()["workspaces"]
    assert len(workspaces) >= 1
    workspace_id = workspaces[0]["id"]

    state_resp = await client.get(f"/api/v1/workspaces/{workspace_id}/state")
    assert state_resp.status_code == 200
    initial_state = state_resp.json()
    initial_event_count = len(initial_state["events"])
    assert initial_event_count > 0
    assert "workspace" in initial_state
    assert "coverage" in initial_state
    assert "insights" in initial_state

    # 2. Upload a small CSV with a formula-injection cell (=SUM(A1)) in April (keep August sparse)
    csv_bytes = (
        "date,title,amount,category,notes\n"
        "2026-04-15,=SUM(A1),42.50,coffee,Morning café receipt\n"
        "2026-04-16,Team Lunch,68.00,food,Quick lunch near office\n"
    ).encode()
    upload_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        files={"file": ("extra_expenses.csv", csv_bytes, "text/csv")},
        data={"source_type": "expense"},
    )
    assert upload_resp.status_code in (200, 201), upload_resp.text
    upload_data = upload_resp.json()
    uploaded_events = upload_data["events"]
    assert len(uploaded_events) == 2
    formula_event = next(e for e in uploaded_events if "SUM(A1)" in e["title"])
    assert formula_event["title"].startswith("'="), (
        f"Expected CSV formula neutralization, got: {formula_event['title']!r}"
    )

    # Verify oversized file (> 5 MB) is rejected with 413 or 400
    oversized_bytes = b"date,title\n" + (b"2026-04-01,oversized-row-data\n" * 200_000)
    assert len(oversized_bytes) > 5 * 1024 * 1024
    oversized_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        files={"file": ("too_big.csv", oversized_bytes, "text/csv")},
    )
    assert oversized_resp.status_code in (400, 413)

    # 3. GET /coverage -> 12 months returned and 2026-08 flagged low_coverage
    cov_resp = await client.get(f"/api/v1/workspaces/{workspace_id}/coverage")
    assert cov_resp.status_code == 200
    coverage = cov_resp.json()
    assert len(coverage["months"]) == 12
    august = next(m for m in coverage["months"] if m["month"] == "2026-08")
    assert august["low_coverage"] is True
    assert "2026-08" in coverage["low_coverage_months"]

    # 4. POST /synthesize -> grounded insights returned; second call without force is cached
    synth_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/synthesize",
        json={"force": True},
    )
    assert synth_resp.status_code == 200, synth_resp.text
    synth_data = synth_resp.json()
    assert len(synth_data["insights"]) > 0
    assert synth_data["dataset_hash"]

    synth_cached_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/synthesize",
        json={"force": False},
    )
    assert synth_cached_resp.status_code == 200
    assert synth_cached_resp.json()["cached"] is True

    # 5. Challenge / reshape an insight -> status == "reshaped" and original_claim preserved
    target_insight = synth_data["insights"][0]
    original_claim = target_insight["claim"]
    challenge_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/insights/{target_insight['id']}/challenge",
        json={
            "action": "reshape",
            "user_feedback": "August looks empty because I was on sabbatical, not burned out.",
        },
    )
    assert challenge_resp.status_code == 200, challenge_resp.text
    reshaped = challenge_resp.json()["insight"]
    assert reshaped["status"] == "reshaped"
    assert reshaped["original_claim"] == original_claim
    assert challenge_resp.json()["override"]["action"] == "reshape"

    # 6. POST /qa/stream -> parse SSE data frames; verify retrieval, token, done, valid citations
    valid_short_ids = {ev["short_id"] for ev in initial_state["events"]} | {
        ev["short_id"] for ev in uploaded_events
    }
    qa_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/qa/stream",
        json={"question": "What happened in March and October with meetings and takeout spend?"},
    )
    assert qa_resp.status_code == 200
    assert "text/event-stream" in qa_resp.headers.get("content-type", "")
    frames = _parse_sse_frames(qa_resp.text)
    frame_types = {frame["type"] for frame in frames}
    assert "retrieval" in frame_types
    assert "token" in frame_types
    assert "done" in frame_types
    retrieval_frame = next(frame for frame in frames if frame["type"] == "retrieval")
    assert isinstance(retrieval_frame.get("event_ids"), list)
    assert len(retrieval_frame["event_ids"]) > 0
    done_frame = next(frame for frame in frames if frame["type"] == "done")
    for cited_id in done_frame["message"]["cited_event_ids"]:
        assert cited_id in valid_short_ids

    # 7. POST /plan -> generate plan, then update/save edited plan and verify persisted
    plan_gen_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/plan",
        json={"target_year": 2027},
    )
    assert plan_gen_resp.status_code == 200, plan_gen_resp.text
    plan_obj = plan_gen_resp.json()
    assert plan_obj["target_year"] == 2027
    edited_plan_data = plan_obj["plan"]
    edited_plan_data["quarterly_focus"][0]["theme"] = "Deep Focus & Recovery"

    plan_save_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/plan",
        json={"target_year": 2027, "plan": edited_plan_data},
    )
    assert plan_save_resp.status_code == 200, plan_save_resp.text
    saved_plan = plan_save_resp.json()
    assert saved_plan["plan"]["quarterly_focus"][0]["theme"] == "Deep Focus & Recovery"

    after_plan_state = await client.get(f"/api/v1/workspaces/{workspace_id}/state")
    assert after_plan_state.status_code == 200
    persisted_plan = after_plan_state.json()["plan"]
    assert persisted_plan is not None
    assert persisted_plan["plan"]["quarterly_focus"][0]["theme"] == "Deep Focus & Recovery"

    # 8. PATCH /privacy -> add restricted keyword & mark event private; generate public_post story
    restricted_kw = "confidentialword2026"
    event_to_hide = uploaded_events[0]["id"]
    privacy_resp = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/privacy",
        json={
            "private_keywords": [restricted_kw, "salary", "medical"],
            "event_updates": [{"event_id": event_to_hide, "is_private": True}],
        },
    )
    assert privacy_resp.status_code == 200, privacy_resp.text
    assert restricted_kw in privacy_resp.json()["workspace"]["private_keywords"]

    story_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/story",
        json={"tone": "public_post"},
    )
    assert story_resp.status_code == 200, story_resp.text
    story = story_resp.json()
    audit = story["privacy_audit"]
    assert audit["leaks_detected"] == 0
    assert audit["summary_banner"]
    assert restricted_kw not in story["markdown_body"].lower()

    # 9. POST /workspaces/demo/personal_2026/reset -> verify workspace restored cleanly
    reset_resp = await client.post("/api/v1/workspaces/demo/personal_2026/reset")
    assert reset_resp.status_code == 200, reset_resp.text
    reset_data = reset_resp.json()
    assert len(reset_data["events"]) == initial_event_count
    assert restricted_kw not in reset_data["workspace"]["private_keywords"]
