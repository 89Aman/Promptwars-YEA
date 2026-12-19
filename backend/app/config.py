"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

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
    neon_auth_audience: str = ""
    neon_auth_allowed_algs: str = "EdDSA,RS256,ES256"

    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    aws_endpoint_url_s3: str = ""
    aws_region: str = "us-east-2"
    neon_s3_bucket: str = "uploads"

    environment: Literal["development", "test", "production"] = "development"
    trusted_proxies: str = ""
    trusted_proxy_ips: str = ""
    session_secret: str = "replace-with-32-byte-random-secret"
    cors_origins: str = "http://localhost:5173"

    cookie_secure: bool = False
    max_file_bytes: int = 5 * 1024 * 1024
    max_workspace_bytes: int = 20 * 1024 * 1024
    max_batch_files: int = 20
    upload_concurrency_limit: int = 4
    session_ttl_hours: int = 24

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def trusted_proxy_ips_list(self) -> list[str]:
        """Parse explicitly trusted proxy IP addresses or CIDR ranges."""
        combined = ",".join(part for part in (self.trusted_proxies, self.trusted_proxy_ips) if part)
        return [ip.strip() for ip in combined.split(",") if ip.strip()]

    @property
    def trusted_proxies_set(self) -> set[str]:
        """Parse comma-separated trusted proxy IPs (or '*') into a set."""
        return set(self.trusted_proxy_ips_list)

    @property
    def neon_auth_allowed_algs_list(self) -> list[str]:
        """Parse comma-separated allowed JWT signing algorithms for Neon Auth."""
        return [alg.strip() for alg in self.neon_auth_allowed_algs.split(",") if alg.strip()]

    def validate_production_readiness(self) -> None:
        """Fail fast at startup if required production security controls are missing."""
        if self.environment != "production":
            return

        problems: list[str] = []
        default_secret = "replace-with-32-byte-random-secret"
        if (
            not self.session_secret
            or self.session_secret == default_secret
            or len(self.session_secret) < 32
        ):
            problems.append(
                "SESSION_SECRET must be a non-default secret of at least 32 characters."
            )
        if not self.cookie_secure:
            problems.append("COOKIE_SECURE must be true in production.")
        origins = self.cors_origins_list
        if not origins or any(origin == "*" for origin in origins):
            problems.append("CORS_ORIGINS must list explicit origin(s) and must not contain '*'.")
        if not self.is_postgres:
            problems.append("DATABASE_URL must target PostgreSQL in production.")

        if problems:
            raise RuntimeError(
                "Production configuration validation failed: " + " ".join(problems)
            )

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
