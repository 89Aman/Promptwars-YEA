"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_ROOT = Path(__file__).resolve().parents[1]
_ENV_FILES = (
    str(_BACKEND_ROOT / ".env"),
    str(_REPO_ROOT / ".env"),
    str(_REPO_ROOT / ".env.local"),
)


class Settings(BaseSettings):
    """Typed runtime settings for the Year-in-Review Analyst API."""

    model_config = SettingsConfigDict(
        env_file=_ENV_FILES,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    google_genai_use_vertexai: bool = True
    google_cloud_project: str = "indigo-cider-518205-a4"
    google_cloud_location: str = "global"
    model_garden_synthesis_model: str = "gemini-3.5-flash"
    model_garden_qa_model: str = "gemini-3.5-flash-lite"

    database_url: str = "sqlite+aiosqlite:///./data/year_in_review.db"
    database_url_unpooled: str = ""
    neon_branch: str = ""
    neon_branch_id: str = ""

    neon_auth_base_url: str = ""
    neon_auth_jwks_url: str = ""

    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    aws_endpoint_url_s3: str = ""
    aws_region: str = "us-east-2"
    neon_s3_bucket: str = "uploads"

    session_secret: str = "replace-with-32-byte-random-secret"
    auth_demo_mode: bool = True
    demo_access_code: str = "REVIEW-2026-DEMO"
    cors_origins: str = "http://localhost:5173"

    cookie_secure: bool = False
    max_file_bytes: int = 5 * 1024 * 1024
    max_workspace_bytes: int = 20 * 1024 * 1024
    session_ttl_hours: int = 24

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_postgres(self) -> bool:
        """Return True when database_url targets PostgreSQL."""
        url = self.database_url.strip().lower()
        return url.startswith("postgres://") or url.startswith("postgresql://")

    @property
    def neon_auth_enabled(self) -> bool:
        """Return True when Neon Auth base URL and JWKS URL are configured."""
        return bool(self.neon_auth_base_url.strip() and self.neon_auth_jwks_url.strip())

    @property
    def object_storage_enabled(self) -> bool:
        """Return True when S3-compatible Neon Object Storage credentials are configured."""
        return bool(
            self.aws_endpoint_url_s3.strip()
            and self.aws_access_key_id.strip()
            and self.aws_secret_access_key.strip()
            and self.neon_s3_bucket.strip()
        )

    @property
    def sqlite_path(self) -> str:
        """Extract the SQLite filesystem path (or ':memory:') from database_url."""
        url = self.database_url.strip()
        for prefix in ("sqlite+aiosqlite:///", "sqlite:///"):
            if url.startswith(prefix):
                path = url[len(prefix) :]
                if path == ":memory:" or not path:
                    return ":memory:"
                return path
        if url.startswith("sqlite+aiosqlite://") or url.startswith("sqlite://"):
            return ":memory:"
        return url


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
