"""Authentication, registration, and cross-workspace isolation tests."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from app.auth.test_account import TEST_EVALUATOR_EMAIL, TEST_EVALUATOR_PASSWORD
from app.config import Settings
from app.main import create_app

USER_A_EMAIL = "alice@example.com"
USER_A_PASSWORD = "StrongPassword!123"
USER_A_NAME = "Alice"

USER_B_EMAIL = "bob@example.com"
USER_B_PASSWORD = "AnotherPassword!456"
USER_B_NAME = "Bob"


def _make_settings(tmp_path: Path) -> Settings:
    db_file = tmp_path / "test_auth.db"
    return Settings(
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        cookie_secure=False,
        neon_auth_base_url="",
        neon_auth_jwks_url="",
        aws_endpoint_url_s3="",
        aws_access_key_id="",
        aws_secret_access_key="",
        session_secret="test-secret-for-auth-suite-only-32bytes",
    )


@pytest.fixture
async def client(tmp_path: Path) -> AsyncIterator[httpx.AsyncClient]:
    """Yield an AsyncClient wired to a fresh app & empty temp SQLite database."""
    app = create_app(_make_settings(tmp_path))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as async_client,
    ):
        yield async_client


async def _register(
    client: httpx.AsyncClient,
    email: str = USER_A_EMAIL,
    password: str = USER_A_PASSWORD,
    display_name: str = USER_A_NAME,
) -> httpx.Response:
    return await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "display_name": display_name},
    )


async def test_unauthenticated_protected_endpoints_return_401(client: httpx.AsyncClient) -> None:
    """Protected routes must reject unauthenticated requests with 401."""
    fake_ws = "00000000-0000-0000-0000-000000000000"
    checks = [
        ("GET", "/api/v1/auth/me"),
        ("POST", "/api/v1/workspaces"),
        ("GET", f"/api/v1/workspaces/{fake_ws}/state"),
        ("GET", f"/api/v1/workspaces/{fake_ws}/coverage"),
        ("POST", f"/api/v1/workspaces/{fake_ws}/synthesize"),
        ("PATCH", f"/api/v1/workspaces/{fake_ws}/privacy"),
        ("POST", f"/api/v1/workspaces/{fake_ws}/plan"),
        ("POST", f"/api/v1/workspaces/{fake_ws}/story"),
    ]
    for method, path in checks:
        resp = await client.request(method, path, json={})
        assert resp.status_code == 401, f"Expected 401 for {method} {path}, got {resp.status_code}"


async def test_register_creates_user_cookie_and_empty_workspace(
    client: httpx.AsyncClient,
) -> None:
    """POST /api/v1/auth/register returns 201, HttpOnly cookie, and starter workspace."""
    resp = await _register(client, email="  Alice@Example.com  ")
    assert resp.status_code == 201, resp.text

    set_cookie = resp.headers.get("set-cookie", "")
    assert "yir_session=" in set_cookie
    assert "httponly" in set_cookie.lower()
    assert "yir_session" in client.cookies

    payload = resp.json()
    assert "demo_mode" not in payload
    assert payload["user"]["email"] == USER_A_EMAIL
    assert payload["user"]["display_name"] == USER_A_NAME
    assert payload["user"]["role"] == "member"
    assert payload["user"]["is_demo_account"] is False
    assert len(payload["workspaces"]) == 1
    ws = payload["workspaces"][0]
    assert ws["name"] == "My 2026 Review"
    assert ws["workspace_type"] == "personal"
    assert ws["year"] == 2026
    assert ws["is_demo"] is False
    assert ws["event_count"] == 0


async def test_register_duplicate_email_returns_409(client: httpx.AsyncClient) -> None:
    """Registering the same email twice must fail with 409 Conflict."""
    first = await _register(client)
    assert first.status_code == 201

    dup = await _register(client, email="ALICE@example.com")
    assert dup.status_code == 409


async def test_login_valid_and_invalid_credentials(client: httpx.AsyncClient) -> None:
    """Valid login sets HttpOnly cookie; wrong password returns 401 without setting cookie."""
    reg = await _register(client)
    assert reg.status_code == 201
    await client.post("/api/v1/auth/logout")

    bad = await client.post(
        "/api/v1/auth/login",
        json={"email": USER_A_EMAIL, "password": "WrongPassword!999"},
    )
    assert bad.status_code == 401
    assert "yir_session" not in bad.cookies

    good = await client.post(
        "/api/v1/auth/login",
        json={"email": USER_A_EMAIL, "password": USER_A_PASSWORD},
    )
    assert good.status_code == 200
    assert "httponly" in good.headers.get("set-cookie", "").lower()
    assert good.json()["user"]["email"] == USER_A_EMAIL
    assert len(good.json()["workspaces"]) == 1

    me = await client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["email"] == USER_A_EMAIL


async def test_cross_workspace_isolation(tmp_path: Path) -> None:
    """User B must not read or modify User A's workspace."""
    app = create_app(_make_settings(tmp_path))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client_a:
            reg_a = await _register(client_a, USER_A_EMAIL, USER_A_PASSWORD, USER_A_NAME)
            assert reg_a.status_code == 201
            ws_a_id = reg_a.json()["workspaces"][0]["id"]

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client_b:
            reg_b = await _register(client_b, USER_B_EMAIL, USER_B_PASSWORD, USER_B_NAME)
            assert reg_b.status_code == 201
            assert all(ws["id"] != ws_a_id for ws in reg_b.json()["workspaces"])

            read_resp = await client_b.get(f"/api/v1/workspaces/{ws_a_id}/state")
            assert read_resp.status_code in (403, 404)

            cov_resp = await client_b.get(f"/api/v1/workspaces/{ws_a_id}/coverage")
            assert cov_resp.status_code in (403, 404)

            patch_resp = await client_b.patch(
                f"/api/v1/workspaces/{ws_a_id}/privacy",
                json={"private_keywords": ["hijack"]},
            )
            assert patch_resp.status_code in (403, 404)

            synth_resp = await client_b.post(
                f"/api/v1/workspaces/{ws_a_id}/synthesize",
                json={"force": True},
            )
            assert synth_resp.status_code in (403, 404)


async def test_logout_revokes_session(client: httpx.AsyncClient) -> None:
    """Logout invalidates the server-side session so /auth/me subsequently returns 401."""
    reg = await _register(client)
    assert reg.status_code == 201
    old_token = client.cookies.get("yir_session")
    assert old_token

    logout = await client.post("/api/v1/auth/logout")
    assert logout.status_code == 200
    assert logout.json().get("ok") is True

    me_after = await client.get("/api/v1/auth/me")
    assert me_after.status_code == 401

    client.cookies.set("yir_session", old_token)
    replay = await client.get("/api/v1/auth/me")
    assert replay.status_code == 401


async def test_startup_test_evaluator_account_logs_in_with_empty_workspace(
    client: httpx.AsyncClient,
) -> None:
    """Single startup test account logs in (200) and starts with zero files/events/insights."""
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": TEST_EVALUATOR_EMAIL, "password": TEST_EVALUATOR_PASSWORD},
    )
    assert login.status_code == 200, login.text
    payload = login.json()
    assert payload["user"]["email"] == TEST_EVALUATOR_EMAIL
    assert payload["user"]["display_name"] == "Evaluator"
    assert payload["user"]["role"] == "member"
    assert payload["user"]["is_demo_account"] is False
    assert len(payload["workspaces"]) == 1

    ws = payload["workspaces"][0]
    assert ws["name"] == "My 2026 Review"
    assert ws["workspace_type"] == "personal"
    assert ws["year"] == 2026
    assert ws["is_demo"] is False
    assert ws["event_count"] == 0

    state = await client.get(f"/api/v1/workspaces/{ws['id']}/state")
    assert state.status_code == 200
    body = state.json()
    assert body["files"] == []
    assert body["events"] == []
    assert body["insights"] == []
