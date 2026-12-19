"""Production config readiness validation and /api/v1/health endpoint tests."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from app.config import Settings
from app.main import create_app


def _valid_prod_settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "environment": "production",
        "database_url": "postgresql://user:pass@db.neon.tech/neondb?sslmode=require",
        "session_secret": "a-real-random-production-secret-at-least-32-chars",
        "cookie_secure": True,
        "cors_origins": "https://yearreview.example.com",
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def test_production_readiness_passes_with_valid_config() -> None:
    """Valid production settings pass validate_production_readiness() without error."""
    _valid_prod_settings().validate_production_readiness()


@pytest.mark.parametrize(
    "overrides,match",
    [
        ({"session_secret": "replace-with-32-byte-random-secret"}, "SESSION_SECRET"),
        ({"session_secret": "too-short"}, "SESSION_SECRET"),
        ({"cookie_secure": False}, "COOKIE_SECURE"),
        ({"cors_origins": "*"}, "CORS_ORIGINS"),
        ({"cors_origins": ""}, "CORS_ORIGINS"),
        ({"database_url": "sqlite+aiosqlite:///./data/local.db"}, "DATABASE_URL"),
    ],
)
def test_production_readiness_rejects_unsafe_defaults(
    overrides: dict[str, object],
    match: str,
) -> None:
    """Each unsafe production default raises RuntimeError naming the offending setting."""
    settings = _valid_prod_settings(**overrides)
    with pytest.raises(RuntimeError, match=match):
        settings.validate_production_readiness()


async def test_api_v1_health_returns_runtime_capabilities(tmp_path: Path) -> None:
    """GET /api/v1/health returns status, database, object_storage, and neon_auth flags."""
    db_file = tmp_path / "test_health.db"
    app = create_app(
        Settings(
            database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
            ai_mock_mode=True,
            cookie_secure=False,
            session_secret="test-secret-for-health-suite-32bytes!",
        )
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client,
    ):
        resp = await client.get("/api/v1/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["database"] == "sqlite"
        assert isinstance(body["object_storage"], bool)
        assert isinstance(body["neon_auth"], bool)
