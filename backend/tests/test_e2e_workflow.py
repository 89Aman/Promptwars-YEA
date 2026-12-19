"""End-to-end 5-stage pipeline workflow test using a test-only AI stub."""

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


def _make_settings(tmp_path: Path) -> Settings:
    db_file = tmp_path / "test_e2e.db"
    return Settings(
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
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
    """Yield an AsyncClient wired to a fresh app & empty temp SQLite database."""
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
    """Exercise register, upload, coverage, synthesis, challenge, QA SSE, plan, and privacy."""
    # 1. Register user -> get empty starter workspace
    reg_resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "e2e@example.com",
            "password": "StrongPassword!123",
            "display_name": "E2E User",
        },
    )
    assert reg_resp.status_code == 201, reg_resp.text
    workspaces = reg_resp.json()["workspaces"]
    assert len(workspaces) == 1
    workspace_id = workspaces[0]["id"]

    state_resp = await client.get(f"/api/v1/workspaces/{workspace_id}/state")
    assert state_resp.status_code == 200
    initial_state = state_resp.json()
    assert initial_state["events"] == []
    assert "workspace" in initial_state
    assert "coverage" in initial_state
    assert "insights" in initial_state

    # 2. Upload CSV (with formula injection) and Markdown (including a sparse August entry)
    csv_bytes = (
        "date,title,amount,category,notes\n"
        "2026-03-10,March Delivery Order,74.50,takeout,Worked late after meetings\n"
        "2026-03-14,Sprint Week Dinner,62.00,takeout,Long sprint week\n"
        "2026-04-15,=SUM(A1),42.50,coffee,Morning café receipt\n"
        "2026-10-12,October Takeout,95.00,takeout,Release crunch dinner\n"
    ).encode()
    csv_upload = await client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        files={"file": ("expenses.csv", csv_bytes, "text/csv")},
        data={"source_type": "expense"},
    )
    assert csv_upload.status_code in (200, 201), csv_upload.text
    csv_events = csv_upload.json()["events"]
    assert len(csv_events) == 4
    formula_event = next(e for e in csv_events if "SUM(A1)" in e["title"])
    assert formula_event["title"].startswith("'="), (
        f"Expected CSV formula neutralization, got: {formula_event['title']!r}"
    )

    md_bytes = (
        b"## 2026-03-12 - Heavy meeting week\n"
        b"Back-to-back syncs left little time for deep work. #meetings #drain\n\n"
        b"## 2026-06-15 - Reset project commitments\n"
        b"Dropped an unsustainable side project and energy rebounded. #focus\n\n"
        b"## 2026-08-05 - Quiet August\n"
        b"Single sparse entry during summer break. #rest\n\n"
        b"## 2026-10-13 - Release week reflection\n"
        b"Late meetings correlated with takeout spend again. #meetings #takeout\n"
    )
    md_upload = await client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        files={"file": ("journal.md", md_bytes, "text/markdown")},
        data={"source_type": "journal"},
    )
    assert md_upload.status_code in (200, 201), md_upload.text
    md_events = md_upload.json()["events"]
    assert len(md_events) == 4

    # Verify oversized file (> 5 MB) is rejected with 413
    oversized_bytes = b"date,title\n" + (b"2026-04-01,oversized-row-data\n" * 200_000)
    assert len(oversized_bytes) > 5 * 1024 * 1024
    oversized_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        files={"file": ("too_big.csv", oversized_bytes, "text/csv")},
    )
    assert oversized_resp.status_code == 413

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
            "user_feedback": "August looks empty because I was on break, not burned out.",
        },
    )
    assert challenge_resp.status_code == 200, challenge_resp.text
    reshaped = challenge_resp.json()["insight"]
    assert reshaped["status"] == "reshaped"
    assert reshaped["original_claim"] == original_claim
    assert challenge_resp.json()["override"]["action"] == "reshape"

    # 6. POST /qa/stream -> parse SSE data frames; verify retrieval, token, done, valid citations
    valid_short_ids = {ev["short_id"] for ev in csv_events} | {ev["short_id"] for ev in md_events}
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
    event_to_hide = csv_events[0]["id"]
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


async def test_batch_upload_supports_partial_success_and_deduplication(
    client: httpx.AsyncClient,
) -> None:
    """Batch ingestion keeps valid files when another item fails and deduplicates retries."""
    register = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "batch@example.com",
            "password": "StrongPassword!123",
            "display_name": "Batch User",
        },
    )
    assert register.status_code == 201, register.text
    workspace_id = register.json()["workspaces"][0]["id"]

    csv_data = b"date,title,amount\n2026-03-10,Notebook,12.50\n"
    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/files/batch",
        files=[
            ("files", ("expenses.csv", csv_data, "text/csv")),
            ("files", ("unsupported.exe", b"nope", "application/octet-stream")),
            ("files", ("expenses-copy.csv", csv_data, "text/csv")),
        ],
    )

    assert response.status_code == 201, response.text
    payload = response.json()
    assert [result["status"] for result in payload["results"]] == [
        "ok",
        "error",
        "duplicate",
    ]
    assert len(payload["files"]) == 1
    assert len(payload["events"]) == 1
    assert payload["results"][1]["error"]
    assert payload["timings_ms"]["total_ms"] >= 0

    state = await client.get(f"/api/v1/workspaces/{workspace_id}/state")
    assert state.status_code == 200
    assert len(state.json()["files"]) == 1
    assert len(state.json()["events"]) == 1
