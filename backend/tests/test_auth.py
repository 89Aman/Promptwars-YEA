"""Authentication, authorization, guest sandbox, and cross-workspace isolation tests."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from app.config import Settings
from app.main import create_app

PERSONAL_EMAIL = "evaluator.personal@noventra.local"
PERSONAL_PASSWORD = "DemoReview!2026"
TEAM_EMAIL = "evaluator.team@noventra.local"
TEAM_PASSWORD = "TeamRetro!2026"


def _make_settings(tmp_path: Path) -> Settings:
    db_file = tmp_path / "test_auth.db"
    return Settings(
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        auth_demo_mode=True,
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
    """Yield an AsyncClient wired to a fresh app & seeded temp SQLite database."""
    app = create_app(_make_settings(tmp_path))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as async_client,
    ):
        yield async_client


@pytest.fixture
def app_instance(tmp_path: Path) -> object:
    """Provide a fresh app instance for multi-client isolation tests."""
    return create_app(_make_settings(tmp_path))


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


async def test_invalid_password_returns_401(client: httpx.AsyncClient) -> None:
    """Wrong password must fail login with 401 and not set a session cookie."""
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": PERSONAL_EMAIL, "password": "WrongPassword!123"},
    )
    assert resp.status_code == 401
    assert "yir_session" not in resp.cookies


async def test_valid_login_sets_httponly_cookie_and_returns_workspace(
    client: httpx.AsyncClient,
) -> None:
    """Valid personal evaluator login sets HttpOnly yir_session cookie and returns demo ws."""
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": PERSONAL_EMAIL, "password": PERSONAL_PASSWORD},
    )
    assert resp.status_code == 200

    set_cookie = resp.headers.get("set-cookie", "")
    assert "yir_session=" in set_cookie
    assert "httponly" in set_cookie.lower()
    assert "yir_session" in client.cookies

    payload = resp.json()
    assert payload["user"]["email"] == PERSONAL_EMAIL
    assert payload["user"]["role"] == "evaluator"
    assert len(payload["workspaces"]) >= 1
    assert any("personal" in ws["name"].lower() for ws in payload["workspaces"])


async def test_auth_me_returns_user_and_demo_mode(client: httpx.AsyncClient) -> None:
    """GET /api/v1/auth/me reflects authenticated user and demo_mode=True."""
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": PERSONAL_EMAIL, "password": PERSONAL_PASSWORD},
    )
    assert login.status_code == 200

    me = await client.get("/api/v1/auth/me")
    assert me.status_code == 200
    data = me.json()
    assert data["user"]["email"] == PERSONAL_EMAIL
    assert data["demo_mode"] is True
    assert len(data["workspaces"]) >= 1


async def test_demo_guest_sandbox_restrictions_and_isolation(tmp_path: Path) -> None:
    """Guest gets an isolated sandbox, cannot upload/create (403), and cannot mutate seeded data."""
    app = create_app(_make_settings(tmp_path))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as guest_client:
            guest_resp = await guest_client.post("/api/v1/auth/demo-guest", json={})
            assert guest_resp.status_code == 200
            guest_data = guest_resp.json()
            assert guest_data["user"]["role"] == "guest"
            assert len(guest_data["workspaces"]) == 1
            guest_ws_id = guest_data["workspaces"][0]["id"]

            # Guest cannot create a workspace
            create_resp = await guest_client.post(
                "/api/v1/workspaces",
                json={"name": "Illegal Guest WS", "workspace_type": "personal", "year": 2026},
            )
            assert create_resp.status_code == 403

            # Guest cannot upload files
            upload_resp = await guest_client.post(
                f"/api/v1/workspaces/{guest_ws_id}/files",
                files={"file": ("note.csv", b"date,title\n2026-04-01,Test\n", "text/csv")},
            )
            assert upload_resp.status_code == 403

            # Guest mutates privacy keywords in sandbox
            patch_resp = await guest_client.patch(
                f"/api/v1/workspaces/{guest_ws_id}/privacy",
                json={"private_keywords": ["guestonlysecret"]},
            )
            assert patch_resp.status_code == 200
            assert "guestonlysecret" in patch_resp.json()["workspace"]["private_keywords"]

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as personal_client:
            login = await personal_client.post(
                "/api/v1/auth/login",
                json={"email": PERSONAL_EMAIL, "password": PERSONAL_PASSWORD},
            )
            assert login.status_code == 200
            personal_ws = login.json()["workspaces"][0]
            assert personal_ws["id"] != guest_ws_id
            assert "guestonlysecret" not in personal_ws["private_keywords"]


async def test_cross_workspace_isolation(tmp_path: Path) -> None:
    """Team Lead must not read or modify Personal evaluator's workspace."""
    app = create_app(_make_settings(tmp_path))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as personal_client:
            p_login = await personal_client.post(
                "/api/v1/auth/login",
                json={"email": PERSONAL_EMAIL, "password": PERSONAL_PASSWORD},
            )
            assert p_login.status_code == 200
            personal_ws_id = p_login.json()["workspaces"][0]["id"]

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as team_client:
            t_login = await team_client.post(
                "/api/v1/auth/login",
                json={"email": TEAM_EMAIL, "password": TEAM_PASSWORD},
            )
            assert t_login.status_code == 200
            assert all(ws["id"] != personal_ws_id for ws in t_login.json()["workspaces"])

            read_resp = await team_client.get(f"/api/v1/workspaces/{personal_ws_id}/state")
            assert read_resp.status_code in (403, 404)

            cov_resp = await team_client.get(f"/api/v1/workspaces/{personal_ws_id}/coverage")
            assert cov_resp.status_code in (403, 404)

            patch_resp = await team_client.patch(
                f"/api/v1/workspaces/{personal_ws_id}/privacy",
                json={"private_keywords": ["hijack"]},
            )
            assert patch_resp.status_code in (403, 404)

            synth_resp = await team_client.post(
                f"/api/v1/workspaces/{personal_ws_id}/synthesize",
                json={"force": True},
            )
            assert synth_resp.status_code in (403, 404)


async def test_logout_revokes_session(client: httpx.AsyncClient) -> None:
    """Logout invalidates the server-side session so /auth/me subsequently returns 401."""
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": PERSONAL_EMAIL, "password": PERSONAL_PASSWORD},
    )
    assert login.status_code == 200
    old_token = client.cookies.get("yir_session")
    assert old_token

    logout = await client.post("/api/v1/auth/logout")
    assert logout.status_code == 200
    assert logout.json().get("ok") is True

    me_after = await client.get("/api/v1/auth/me")
    assert me_after.status_code == 401

    # Replaying the revoked session token directly must also fail with 401
    client.cookies.set("yir_session", old_token)
    replay = await client.get("/api/v1/auth/me")
    assert replay.status_code == 401
