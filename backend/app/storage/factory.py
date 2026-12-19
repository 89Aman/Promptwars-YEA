"""Repository factory selecting Postgres (Neon) or SQLite from settings."""

from app.config import Settings
from app.storage.postgres_repo import PostgresRepository
from app.storage.sqlite_repo import DuplicateEmailError, SQLiteRepository

AnyRepository = SQLiteRepository | PostgresRepository

__all__ = ["AnyRepository", "DuplicateEmailError", "create_repository"]


def create_repository(settings: Settings) -> AnyRepository:
    """Instantiate PostgresRepository for postgres:// URLs, else SQLiteRepository."""
    if settings.is_postgres:
        return PostgresRepository(
            settings.database_url,
            unpooled_url=settings.database_url_unpooled,
        )
    return SQLiteRepository(settings.sqlite_path)
