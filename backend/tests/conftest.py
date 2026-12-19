"""Shared pytest fixtures for backend tests."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from app.storage.sqlite_repo import SQLiteRepository


@pytest.fixture
async def temp_repo(tmp_path: Path) -> AsyncIterator[SQLiteRepository]:
    """Provide an initialized SQLiteRepository backed by a temporary file."""
    db_file = tmp_path / "test_year_in_review.db"
    repo = SQLiteRepository(str(db_file))
    await repo.init_db()
    try:
        yield repo
    finally:
        await repo.close()
