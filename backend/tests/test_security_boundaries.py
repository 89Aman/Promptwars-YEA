"""Security boundary tests: Neon Auth JWT, rate limiter, CSRF, and atomic registration."""

from __future__ import annotations

import asyncio
import base64
import json
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI

from app.api.deps import rate_limit_dependency
from app.auth import neon_auth
from app.auth.security import hash_password
from app.config import Settings
from app.main import create_app


def _b64url_uint(value: int) -> str:
    length = (value.bit_length() + 7) // 8
    return base64.urlsafe_b64encode(value.to_bytes(length, "big")).rstrip(b"=").decode("ascii")


def _generate_rsa_jwk(kid: str, *, alg: str = "RS256") -> tuple[rsa.RSAPrivateKey, dict[str, Any]]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    numbers = private_key.public_key().public_numbers()
    jwk = {
        "kty": "RSA",
        "kid": kid,
        "use": "sig",
        "alg": alg,
        "n": _b64url_uint(numbers.n),
        "e": _b64url_uint(numbers.e),
    }
    return private_key, jwk


def _make_settings(
    tmp_path: Path,
    *,
    neon_base_url: str = "",
    neon_jwks_url: str = "",
    neon_audience: str = "",
    cors_origins: str = "http://localhost:5173",
    trusted_proxies: str = "",
) -> Settings:
    db_file = tmp_path / "test_security.db"
    return Settings(
        environment="test",
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        ai_mock_mode=True,
        cookie_secure=False,
        session_secret="test-secret-for-security-suite-32bytes!",
        cors_origins=cors_origins,
        trusted_proxies=trusted_proxies,
        trusted_proxy_ips="",
        neon_auth_base_url=neon_base_url,
        neon_auth_jwks_url=neon_jwks_url,
        neon_auth_audience=neon_audience,
    )


def _sign_rs256(
    private_key: rsa.RSAPrivateKey,
    *,
    kid: str,
    issuer: str,
    audience: str,
    email: str = "alice@example.com",
    email_verified: bool = True,
) -> str:
    now = int(time.time())
    payload = {
        "sub": "user-123",
        "email": email,
        "email_verified": email_verified,
        "name": "Alice",
        "iss": issuer,
        "aud": audience,
        "iat": now,
        "exp": now + 300,
    }
    return jwt.encode(payload, private_key, algorithm="RS256", headers={"kid": kid})


def _make_unsigned_token(alg: str, payload: dict[str, Any]) -> str:
    hdr = base64.urlsafe_b64encode(json.dumps({"alg": alg, "typ": "JWT"}).encode()).rstrip(b"=")
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).rstrip(b"=")
    return f"{hdr.decode()}.{body.decode()}."


@pytest.fixture
async def security_app(tmp_path: Path) -> AsyncIterator[FastAPI]:
    app = create_app(
        _make_settings(
            tmp_path,
            neon_base_url="https://auth.example.test/api/auth",
            neon_jwks_url="https://auth.example.test/.well-known/jwks.json",
            neon_audience="https://auth.example.test",
            cors_origins="http://localhost:5173",
        )
    )
    async with app.router.lifespan_context(app):
        yield app


async def test_neon_jwt_rejects_bad_algs_bad_sig_wrong_aud_and_jwk_mismatch(
    tmp_path: Path,
) -> None:
    """verify_neon_jwt enforces alg allowlist, signature, audience, and JWK alg match."""
    issuer = "https://auth.example.test"
    settings = _make_settings(
        tmp_path,
        neon_base_url=f"{issuer}/api/auth",
        neon_jwks_url=f"{issuer}/.well-known/jwks.json",
        neon_audience=issuer,
    )
    priv1, jwk1 = _generate_rsa_jwk("kid-1", alg="RS256")
    priv2, _ = _generate_rsa_jwk("kid-2", alg="RS256")
    jwk_bad_alg = dict(jwk1, alg="ES256")

    # 1. alg=none rejected
    none_tok = _make_unsigned_token("none", {"sub": "x", "iss": issuer, "aud": issuer})
    with (
        patch.object(neon_auth, "fetch_jwks", new=AsyncMock(return_value={"keys": [jwk1]})),
        pytest.raises(ValueError, match="Disallowed JWT signing algorithm"),
    ):
        await neon_auth.verify_neon_jwt(none_tok, settings)

    # 2. HS256 rejected
    hs_tok = jwt.encode(
        {"sub": "x", "iss": issuer, "aud": issuer, "exp": int(time.time()) + 60},
        "shared-secret-key-at-least-32-bytes-long",
        algorithm="HS256",
    )
    with (
        patch.object(neon_auth, "fetch_jwks", new=AsyncMock(return_value={"keys": [jwk1]})),
        pytest.raises(ValueError, match="Disallowed JWT signing algorithm"),
    ):
        await neon_auth.verify_neon_jwt(hs_tok, settings)

    # 3. Invalid signature rejected
    wrong_sig_tok = _sign_rs256(priv2, kid="kid-1", issuer=issuer, audience=issuer)
    with (
        patch.object(neon_auth, "fetch_jwks", new=AsyncMock(return_value={"keys": [jwk1]})),
        pytest.raises(jwt.InvalidSignatureError),
    ):
        await neon_auth.verify_neon_jwt(wrong_sig_tok, settings)

    # 4. Wrong audience rejected
    bad_aud_tok = _sign_rs256(priv1, kid="kid-1", issuer=issuer, audience="https://other.test")
    with (
        patch.object(neon_auth, "fetch_jwks", new=AsyncMock(return_value={"keys": [jwk1]})),
        pytest.raises(jwt.InvalidAudienceError),
    ):
        await neon_auth.verify_neon_jwt(bad_aud_tok, settings)

    # 5. Conflicting JWK alg rejected
    good_tok = _sign_rs256(priv1, kid="kid-1", issuer=issuer, audience=issuer)
    with (
        patch.object(neon_auth, "fetch_jwks", new=AsyncMock(return_value={"keys": [jwk_bad_alg]})),
        pytest.raises(ValueError, match="JWK alg does not match"),
    ):
        await neon_auth.verify_neon_jwt(good_tok, settings)


async def test_neon_jwt_kid_rotation_refreshes_once_and_missing_kid_fails(tmp_path: Path) -> None:
    """Missing kid forces one JWKS refresh; still-missing kid raises ValueError (no keys[0])."""
    issuer = "https://auth.example.test"
    settings = _make_settings(
        tmp_path,
        neon_base_url=f"{issuer}/api/auth",
        neon_jwks_url=f"{issuer}/.well-known/jwks.json",
        neon_audience=issuer,
    )
    _, old_jwk = _generate_rsa_jwk("old-kid")
    new_priv, new_jwk = _generate_rsa_jwk("new-kid")
    rotated_tok = _sign_rs256(new_priv, kid="new-kid", issuer=issuer, audience=issuer)

    # Rotation succeeds after single forced refresh
    fetch_mock = AsyncMock(side_effect=[{"keys": [old_jwk]}, {"keys": [old_jwk, new_jwk]}])
    with patch.object(neon_auth, "fetch_jwks", new=fetch_mock):
        claims = await neon_auth.verify_neon_jwt(rotated_tok, settings)
    assert claims["email"] == "alice@example.com"
    assert fetch_mock.await_count == 2
    assert fetch_mock.call_args_list[1].kwargs.get("force_refresh") is True

    # Unknown kid after refresh raises ValueError instead of falling back to keys[0]
    fetch_miss = AsyncMock(return_value={"keys": [old_jwk]})
    with (
        patch.object(neon_auth, "fetch_jwks", new=fetch_miss),
        pytest.raises(ValueError, match="No matching JWK for kid"),
    ):
        await neon_auth.verify_neon_jwt(rotated_tok, settings)
    assert fetch_miss.await_count == 2


async def test_neon_exchange_requires_email_verified(security_app: FastAPI) -> None:
    """/auth/neon/exchange returns 403 for unverified email and 200+HttpOnly when verified."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=security_app),
        base_url="http://test",
    ) as client:
        with patch(
            "app.api.routes.auth.verify_neon_jwt",
            new=AsyncMock(
                return_value={"email": "unverified@example.com", "email_verified": False}
            ),
        ):
            unverified_resp = await client.post(
                "/api/v1/auth/neon/exchange",
                json={"token": "header.payload.signature"},
            )
        assert unverified_resp.status_code == 403

        with patch(
            "app.api.routes.auth.verify_neon_jwt",
            new=AsyncMock(
                return_value={
                    "email": "verified@example.com",
                    "email_verified": True,
                    "name": "Verified User",
                }
            ),
        ):
            ok_resp = await client.post(
                "/api/v1/auth/neon/exchange",
                json={"token": "header.payload.signature"},
            )
        assert ok_resp.status_code == 200
        assert "httponly" in ok_resp.headers.get("set-cookie", "").lower()
        assert "yir_session" in client.cookies


async def test_rate_limiter_ignores_spoofed_xff_from_untrusted_peer(tmp_path: Path) -> None:
    """Rate limiter ignores X-Forwarded-For from untrusted peer and respects trusted proxy."""
    from fastapi import Depends

    # Untrusted peer: spoofed X-Forwarded-For must NOT bypass 429
    untrusted_app = FastAPI()
    untrusted_app.state.settings = _make_settings(tmp_path, trusted_proxies="")
    limiter_dep = rate_limit_dependency(max_requests=2, window_seconds=60)

    @untrusted_app.get("/limited", dependencies=[Depends(limiter_dep)])
    async def _limited() -> dict[str, bool]:
        return {"ok": True}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=untrusted_app, client=("203.0.113.10", 12345)),
        base_url="http://test",
    ) as client:
        r1 = await client.get("/limited", headers={"X-Forwarded-For": "1.1.1.1"})
        assert r1.status_code == 200
        r2 = await client.get("/limited", headers={"X-Forwarded-For": "2.2.2.2"})
        assert r2.status_code == 200
        blocked = await client.get("/limited", headers={"X-Forwarded-For": "3.3.3.3"})
        assert blocked.status_code == 429

    # Trusted proxy: distinct X-Forwarded-For client IPs get separate buckets
    trusted_app = FastAPI()
    trusted_app.state.settings = _make_settings(tmp_path, trusted_proxies="10.0.0.1")
    trusted_limiter = rate_limit_dependency(max_requests=2, window_seconds=60)

    @trusted_app.get("/limited-trusted", dependencies=[Depends(trusted_limiter)])
    async def _limited_trusted() -> dict[str, bool]:
        return {"ok": True}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=trusted_app, client=("10.0.0.1", 12345)),
        base_url="http://test",
    ) as client:
        assert (
            await client.get("/limited-trusted", headers={"X-Forwarded-For": "198.51.100.1"})
        ).status_code == 200
        assert (
            await client.get("/limited-trusted", headers={"X-Forwarded-For": "198.51.100.1"})
        ).status_code == 200
        assert (
            await client.get("/limited-trusted", headers={"X-Forwarded-For": "198.51.100.1"})
        ).status_code == 429
        # Different forwarded IP still allowed
        assert (
            await client.get("/limited-trusted", headers={"X-Forwarded-For": "198.51.100.2"})
        ).status_code == 200


async def test_csrf_origin_middleware_blocks_untrusted_cookie_mutations(
    security_app: FastAPI,
) -> None:
    """Cookie-authenticated POST/PATCH with untrusted Origin returns 403; trusted succeeds."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=security_app),
        base_url="http://test",
    ) as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "csrf@example.com",
                "password": "StrongPassword!123",
                "display_name": "CSRF Tester",
            },
        )
        assert reg.status_code == 201
        ws_id = reg.json()["workspaces"][0]["id"]

        bad_patch = await client.patch(
            f"/api/v1/workspaces/{ws_id}/privacy",
            json={"private_keywords": ["secret"]},
            headers={"Origin": "https://evil.example"},
        )
        assert bad_patch.status_code == 403

        ok_patch = await client.patch(
            f"/api/v1/workspaces/{ws_id}/privacy",
            json={"private_keywords": ["secret"]},
            headers={"Origin": "http://localhost:5173"},
        )
        assert ok_patch.status_code == 200

        sec_fetch_patch = await client.patch(
            f"/api/v1/workspaces/{ws_id}/privacy",
            json={"private_keywords": ["secret"]},
            headers={"Sec-Fetch-Site": "cross-site"},
        )
        assert sec_fetch_patch.status_code == 403

        referer_patch = await client.patch(
            f"/api/v1/workspaces/{ws_id}/privacy",
            json={"private_keywords": ["secret"]},
            headers={"Referer": "https://evil.example/phish"},
        )
        assert referer_patch.status_code == 403


def test_rate_limiter_bounds_memory_with_lru_eviction() -> None:
    """SlidingWindowRateLimiter evicts oldest key when exceeding max_keys."""
    from app.api.deps import SlidingWindowRateLimiter

    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60, max_keys=3)
    limiter.check("ip-1")
    limiter.check("ip-2")
    limiter.check("ip-3")
    assert len(limiter._hits) == 3

    limiter.check("ip-4")
    assert len(limiter._hits) == 3
    assert "ip-1" not in limiter._hits
    assert list(limiter._hits.keys()) == ["ip-2", "ip-3", "ip-4"]


def test_sanitize_s3_filename_strips_unsafe_characters() -> None:
    """_sanitize_s3_filename produces a safe ASCII filename for S3 object keys."""
    from app.api.upload_helpers import safe_object_filename as _sanitize_s3_filename

    cleaned = _sanitize_s3_filename("my report (final)!.csv")
    assert " " not in cleaned
    assert "(" not in cleaned
    assert ")" not in cleaned
    assert "!" not in cleaned
    assert cleaned.endswith(".csv")
    assert _sanitize_s3_filename("../../etc/passwd") != "../../etc/passwd"


async def test_concurrent_duplicate_registration_is_atomic(security_app: FastAPI) -> None:
    """5 concurrent /register calls for same email yield exactly 1x 201 and 4x 409."""
    async def _register_once() -> int:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=security_app),
            base_url="http://test",
        ) as client:
            resp = await client.post(
                "/api/v1/auth/register",
                json={
                    "email": "race@example.com",
                    "password": "StrongPassword!123",
                    "display_name": "Race User",
                },
            )
            return resp.status_code

    statuses = await asyncio.gather(*(_register_once() for _ in range(5)))
    assert statuses.count(201) == 1, f"Expected 1x 201, got {statuses}"
    assert statuses.count(409) == 4, f"Expected 4x 409, got {statuses}"


async def test_registration_rollback_leaves_no_partial_user_row(tmp_path: Path) -> None:
    """If session insert fails inside transaction, no partial user row remains in SQLite."""
    from app.storage.sqlite_repo import SQLiteRepository

    db_file = tmp_path / "rollback.db"
    repo = SQLiteRepository(db_file.as_posix())
    await repo.init_db()
    try:
        # Force an error inside the transaction by seeding a duplicate session token_hash first.
        u1, _ = await repo.register_user_with_workspace_and_session(
            email="first@example.com",
            display_name="First",
            password_hash=hash_password("StrongPass!123"),
            workspace_name="WS1",
            workspace_type="personal",
            year=2026,
            token_hash="collision-token-hash",
            expires_at="2099-01-01T00:00:00+00:00",
        )
        assert u1.email == "first@example.com"

        with pytest.raises(Exception):  # noqa: B017
            await repo.register_user_with_workspace_and_session(
                email="second@example.com",
                display_name="Second",
                password_hash=hash_password("StrongPass!123"),
                workspace_name="WS2",
                workspace_type="personal",
                year=2026,
                token_hash="collision-token-hash",
                expires_at="2099-01-01T00:00:00+00:00",
            )

        assert await repo.get_user_by_email("second@example.com") is None
    finally:
        await repo.close()
