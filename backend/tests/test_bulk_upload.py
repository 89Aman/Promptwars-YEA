"""Bulk upload, deduplication, storage caps, S3 failure/rollback, and timing tests."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI

from app.config import Settings
from app.main import create_app


def _make_settings(
    tmp_path: Path,
    *,
    max_file_bytes: int = 5 * 1024 * 1024,
    max_workspace_bytes: int = 20 * 1024 * 1024,
    max_batch_files: int = 20,
) -> Settings:
    db_file = tmp_path / "test_bulk.db"
    return Settings(
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        ai_mock_mode=True,
        cookie_secure=False,
        session_secret="test-secret-for-bulk-suite-32bytes!!!",
        max_file_bytes=max_file_bytes,
        max_workspace_bytes=max_workspace_bytes,
        max_batch_files=max_batch_files,
    )


@pytest.fixture
async def registered_ctx(tmp_path: Path) -> AsyncIterator[tuple[FastAPI, httpx.AsyncClient, str]]:
    app = create_app(_make_settings(tmp_path))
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
                "email": "bulk@example.com",
                "password": "StrongPassword!123",
                "display_name": "Bulk Tester",
            },
        )
        assert reg.status_code == 201
        ws_id = reg.json()["workspaces"][0]["id"]
        yield app, client, ws_id


async def test_bulk_upload_mixed_valid_invalid_duplicate_and_timings(
    registered_ctx: tuple[FastAPI, httpx.AsyncClient, str],
) -> None:
    """Mixed batch persists valid files, flags invalid/duplicates, and returns safe timings_ms."""
    _, client, ws_id = registered_ctx
    good_csv = b"date,title,amount,category\n2026-04-10,Coffee Shop,6.50,food\n"
    good_md = b"## 2026-05-01 Spring Note\nFelt energized after shipping the release.\n"
    bad_ext = b"binary-ish"
    empty_txt = b""

    resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/files/batch",
        files=[
            ("files", ("expenses.csv", good_csv, "text/csv")),
            ("files", ("journal.md", good_md, "text/markdown")),
            ("files", ("expenses_copy.csv", good_csv, "text/csv")),  # duplicate in batch
            ("files", ("malware.exe", bad_ext, "application/octet-stream")),
            ("files", ("empty.txt", empty_txt, "text/plain")),
        ],
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()

    statuses = {item["filename"]: item["status"] for item in body["results"]}
    assert statuses["expenses.csv"] == "ok"
    assert statuses["journal.md"] == "ok"
    assert statuses["expenses_copy.csv"] == "duplicate"
    assert statuses["malware.exe"] == "error"
    assert statuses["empty.txt"] == "error"
    assert len(body["files"]) == 2
    assert len(body["events"]) == 2

    timings = body["timings_ms"]
    for key in ("read_ms", "parse_ms", "storage_ms", "db_ms", "coverage_hash_ms", "total_ms"):
        assert key in timings
        assert isinstance(timings[key], (int, float))
        assert timings[key] >= 0
    assert "Coffee Shop" not in str(timings)

    # Re-uploading an already-persisted file returns duplicate
    dup_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/files/batch",
        files=[("files", ("expenses_again.csv", good_csv, "text/csv"))],
    )
    assert dup_resp.status_code == 201
    assert dup_resp.json()["results"][0]["status"] == "duplicate"


async def test_bulk_upload_enforces_batch_and_workspace_caps(tmp_path: Path) -> None:
    """Enforces max_batch_files (400) and aggregate max_workspace_bytes per file."""
    app = create_app(
        _make_settings(
            tmp_path,
            max_batch_files=2,
            max_workspace_bytes=200,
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
                "email": "caps@example.com",
                "password": "StrongPassword!123",
                "display_name": "Caps Tester",
            },
        )
        ws_id = reg.json()["workspaces"][0]["id"]

        too_many = await client.post(
            f"/api/v1/workspaces/{ws_id}/files/batch",
            files=[
                ("files", ("a.csv", b"date,title\n2026-01-01,A\n", "text/csv")),
                ("files", ("b.csv", b"date,title\n2026-01-02,B\n", "text/csv")),
                ("files", ("c.csv", b"date,title\n2026-01-03,C\n", "text/csv")),
            ],
        )
        assert too_many.status_code == 400

        small = b"date,title\n2026-01-01,Small\n"
        large = b"date,title\n" + (b"2026-01-02,TooLargeEntryData\n" * 10)
        cap_resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/files/batch",
            files=[
                ("files", ("small.csv", small, "text/csv")),
                ("files", ("large.csv", large, "text/csv")),
            ],
        )
        assert cap_resp.status_code == 201
        by_name = {r["filename"]: r for r in cap_resp.json()["results"]}
        assert by_name["small.csv"]["status"] == "ok"
        assert by_name["large.csv"]["status"] == "error"
        assert "cap" in (by_name["large.csv"]["error"] or "").lower()


async def test_single_upload_object_store_failure_returns_503_with_no_db_mutation(
    registered_ctx: tuple[FastAPI, httpx.AsyncClient, str],
) -> None:
    """Object-store timeout/failure returns 503 and persists zero DB rows."""
    app, client, ws_id = registered_ctx
    store = app.state.object_store
    store._enabled = True  # type: ignore[attr-defined]
    store.upload_bytes = AsyncMock(side_effect=TimeoutError("S3 timeout"))
    store.delete_object = AsyncMock()

    resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/files",
        files={"file": ("s3_fail.csv", b"date,title\n2026-03-01,Hello\n", "text/csv")},
    )
    assert resp.status_code == 503
    state = await client.get(f"/api/v1/workspaces/{ws_id}/state")
    assert state.status_code == 200
    assert len(state.json()["files"]) == 0
    assert len(state.json()["events"]) == 0


async def test_single_upload_db_failure_cleans_up_uploaded_object(
    registered_ctx: tuple[FastAPI, httpx.AsyncClient, str],
) -> None:
    """If DB write fails after S3 upload, object_store.delete_object(key) is called."""
    app, client, ws_id = registered_ctx
    store = app.state.object_store
    store._enabled = True  # type: ignore[attr-defined]
    store.upload_bytes = AsyncMock(return_value="workspaces/mock/files/123/db_fail.csv")
    store.delete_object = AsyncMock()

    repo = app.state.repo
    repo.add_source_file_with_events = AsyncMock(side_effect=RuntimeError("DB disk full"))

    with pytest.raises(RuntimeError, match="DB disk full"):
        await client.post(
            f"/api/v1/workspaces/{ws_id}/files",
            files={"file": ("db_fail.csv", b"date,title\n2026-03-01,Boom\n", "text/csv")},
        )

    store.delete_object.assert_awaited_once_with("workspaces/mock/files/123/db_fail.csv")
