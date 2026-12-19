"""Async PostgreSQL repository (Neon Lakebase Postgres) matching SQLiteRepository."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast

import asyncpg

from app.models.analysis import (
    Citation,
    ConfidenceLevel,
    Insight,
    InsightCategory,
    InsightStatus,
    OverrideAction,
    QAMessage,
    UserOverride,
)
from app.models.auth import UserPublic, UserRole, WorkspaceSummary
from app.models.plan import YearAheadPlan, YearAheadPlanData
from app.models.story import PrivacyAuditReport, ShareableStory, StoryTone
from app.models.timeline import FileExt, ParsedEvent, SourceFile, SourceType, TimelineEvent
from app.storage.sqlite_repo import DuplicateEmailError

_SCHEMA_PATH = Path(__file__).parent / "postgres_schema.sql"
_UTC_FORMAT = "%Y-%m-%d %H:%M:%S"


def _utc_now_str() -> str:
    return datetime.now(UTC).strftime(_UTC_FORMAT)


def _normalize_timestamp(value: str) -> str:
    """Normalize ISO-8601 or UTC timestamps to 'YYYY-MM-DD HH:MM:SS'."""
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
    except ValueError:
        return cleaned
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).strftime(_UTC_FORMAT)


def _normalize_keywords(keywords: list[str]) -> list[str]:
    """Return deduplicated, stripped, lowercase private keywords sorted deterministically."""
    unique = {kw.strip().lower() for kw in keywords if kw.strip()}
    return sorted(unique)


def _parse_affected_rows(status: str) -> int:
    """Extract row count from an asyncpg command status string (e.g. 'DELETE 1')."""
    parts = status.split()
    if parts and parts[-1].isdigit():
        return int(parts[-1])
    return 0


def _row_to_user(row: asyncpg.Record) -> UserPublic:
    return UserPublic(
        id=str(row["id"]),
        email=str(row["email"]),
        display_name=str(row["display_name"]),
        role=cast(UserRole, row["role"]),
        is_demo_account=bool(row["is_demo_account"]),
    )


def _row_to_source_file(row: asyncpg.Record) -> SourceFile:
    return SourceFile(
        id=str(row["id"]),
        workspace_id=str(row["workspace_id"]),
        filename=str(row["filename"]),
        file_ext=cast(FileExt, row["file_ext"]),
        source_type=cast(SourceType, row["source_type"]),
        size_bytes=int(row["size_bytes"]),
        content_sha256=str(row["content_sha256"]),
        event_count=int(row["event_count"]),
        is_private=bool(row["is_private"]),
        uploaded_at=str(row["uploaded_at"]),
    )


def _row_to_event(row: asyncpg.Record) -> TimelineEvent:
    metrics_raw = json.loads(str(row["metrics_json"]))
    tags_raw = json.loads(str(row["tags_json"]))
    return TimelineEvent(
        id=str(row["id"]),
        workspace_id=str(row["workspace_id"]),
        source_file_id=str(row["source_file_id"]),
        short_id=str(row["short_id"]),
        event_date=str(row["event_date"]),
        event_month=str(row["event_month"]),
        source_type=cast(SourceType, row["source_type"]),
        title=str(row["title"]),
        content=str(row["content"]),
        metrics=metrics_raw if isinstance(metrics_raw, dict) else {},
        tags=[str(t) for t in tags_raw] if isinstance(tags_raw, list) else [],
        is_private=bool(row["is_private"]),
        created_at=str(row["created_at"]),
    )


def _normalize_dsn(url: str) -> str:
    """Normalize postgres:// or postgresql+asyncpg:// URLs for asyncpg."""
    cleaned = url.strip()
    if cleaned.startswith("postgresql+asyncpg://"):
        return "postgresql://" + cleaned[len("postgresql+asyncpg://") :]
    if cleaned.startswith("postgres://"):
        return "postgresql://" + cleaned[len("postgres://") :]
    return cleaned


class PostgresRepository:
    """Async repository over Neon Lakebase Postgres using asyncpg pool."""

    def __init__(self, database_url: str, *, unpooled_url: str = "") -> None:
        self.dsn = _normalize_dsn(database_url)
        self.direct_dsn = _normalize_dsn(unpooled_url) if unpooled_url.strip() else self.dsn
        self._pool: asyncpg.Pool | None = None

    async def _ensure_pool(self) -> asyncpg.Pool:
        if self._pool is None:
            # statement_cache_size=0 is required for Neon's PgBouncer pooled endpoint.
            self._pool = await asyncpg.create_pool(
                dsn=self.dsn,
                min_size=1,
                max_size=10,
                statement_cache_size=0,
                command_timeout=30.0,
                max_inactive_connection_lifetime=300.0,
            )
        return self._pool

    async def close(self) -> None:
        """Close the underlying asyncpg connection pool."""
        if self._pool is not None:
            await self._pool.close()
            self._pool = None

    async def init_db(self) -> None:
        """Create all 12 tables and indexes idempotently using the direct connection."""
        schema_sql = _SCHEMA_PATH.read_text(encoding="utf-8")
        conn = await asyncpg.connect(dsn=self.direct_dsn, statement_cache_size=0)
        try:
            await conn.execute(schema_sql)
        finally:
            await conn.close()
        await self._ensure_pool()

    # ------------------------------------------------------------------
    # Users
    # ------------------------------------------------------------------

    async def register_user_with_workspace_and_session(
        self,
        *,
        email: str,
        display_name: str,
        password_hash: str,
        workspace_name: str,
        workspace_type: Literal["personal", "team"],
        year: int,
        token_hash: str,
        expires_at: str,
    ) -> tuple[UserPublic, WorkspaceSummary]:
        """Atomically create a member user, starter workspace, and session."""
        uid = str(uuid.uuid4())
        wid = str(uuid.uuid4())
        sid = str(uuid.uuid4())
        normalized_email = email.strip().lower()
        clean_name = display_name.strip()
        clean_ws_name = workspace_name.strip()
        now = _utc_now_str()
        normalized_expiry = _normalize_timestamp(expires_at)

        pool = await self._ensure_pool()
        try:
            async with pool.acquire() as conn, conn.transaction():
                await conn.execute(
                    """
                    INSERT INTO users (
                        id, email, display_name, role, password_hash, is_demo_account, created_at
                    )
                    VALUES ($1, $2, $3, 'member', $4, 0, $5)
                    """,
                    uid,
                    normalized_email,
                    clean_name,
                    password_hash,
                    now,
                )
                await conn.execute(
                    """
                    INSERT INTO workspaces (
                        id, owner_user_id, name, workspace_type, year, is_demo,
                        private_keywords, dataset_hash, created_at, updated_at
                    )
                    VALUES ($1, $2, $3, $4, $5, 0, '[]', NULL, $6, $7)
                    """,
                    wid,
                    uid,
                    clean_ws_name,
                    workspace_type,
                    year,
                    now,
                    now,
                )
                await conn.execute(
                    """
                    INSERT INTO auth_sessions (id, user_id, token_hash, expires_at, created_at)
                    VALUES ($1, $2, $3, $4, $5)
                    """,
                    sid,
                    uid,
                    token_hash,
                    normalized_expiry,
                    now,
                )
        except asyncpg.UniqueViolationError as exc:
            raise DuplicateEmailError("An account with that email already exists.") from exc

        user = UserPublic(
            id=uid,
            email=normalized_email,
            display_name=clean_name,
            role="member",
            is_demo_account=False,
        )
        workspace = WorkspaceSummary(
            id=wid,
            owner_user_id=uid,
            name=clean_ws_name,
            workspace_type=workspace_type,
            year=year,
            is_demo=False,
            private_keywords=[],
            dataset_hash=None,
            event_count=0,
            created_at=now,
            updated_at=now,
        )
        return user, workspace

    async def create_user(
        self,
        *,
        email: str,
        display_name: str,
        role: UserRole,
        password_hash: str,
        is_demo_account: bool = False,
        user_id: str | None = None,
    ) -> UserPublic:
        uid = user_id or str(uuid.uuid4())
        normalized_email = email.strip().lower()
        created_at = _utc_now_str()
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO users (
                    id, email, display_name, role, password_hash, is_demo_account, created_at
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7)
                """,
                uid,
                normalized_email,
                display_name.strip(),
                role,
                password_hash,
                int(is_demo_account),
                created_at,
            )
        return UserPublic(
            id=uid,
            email=normalized_email,
            display_name=display_name.strip(),
            role=role,
            is_demo_account=is_demo_account,
        )

    async def get_user_by_email(self, email: str) -> UserPublic | None:
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT id, email, display_name, role, is_demo_account
                FROM users WHERE email = $1
                """,
                email.strip().lower(),
            )
        return _row_to_user(row) if row is not None else None

    async def get_user_auth_by_email(self, email: str) -> tuple[UserPublic, str] | None:
        """Return (UserPublic, password_hash) for authentication checks only."""
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT id, email, display_name, role, is_demo_account, password_hash
                FROM users WHERE email = $1
                """,
                email.strip().lower(),
            )
        if row is None:
            return None
        return _row_to_user(row), str(row["password_hash"])

    async def get_user_by_id(self, user_id: str) -> UserPublic | None:
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT id, email, display_name, role, is_demo_account
                FROM users WHERE id = $1
                """,
                user_id,
            )
        return _row_to_user(row) if row is not None else None

    # ------------------------------------------------------------------
    # Sessions
    # ------------------------------------------------------------------

    async def create_session(
        self,
        *,
        user_id: str,
        token_hash: str,
        expires_at: str,
        session_id: str | None = None,
    ) -> str:
        sid = session_id or str(uuid.uuid4())
        normalized_expiry = _normalize_timestamp(expires_at)
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO auth_sessions (id, user_id, token_hash, expires_at, created_at)
                VALUES ($1, $2, $3, $4, $5)
                """,
                sid,
                user_id,
                token_hash,
                normalized_expiry,
                _utc_now_str(),
            )
        return sid

    async def get_valid_session_user(
        self,
        token_hash: str,
        *,
        now_iso: str | None = None,
    ) -> UserPublic | None:
        now_str = _normalize_timestamp(now_iso) if now_iso else _utc_now_str()
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT u.id, u.email, u.display_name, u.role, u.is_demo_account, s.expires_at
                FROM auth_sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token_hash = $1
                """,
                token_hash,
            )
        if row is None:
            return None
        if _normalize_timestamp(str(row["expires_at"])) <= now_str:
            return None
        return _row_to_user(row)

    async def delete_session_by_token_hash(self, token_hash: str) -> bool:
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            status = await conn.execute(
                "DELETE FROM auth_sessions WHERE token_hash = $1",
                token_hash,
            )
        return _parse_affected_rows(status) > 0

    async def delete_expired_sessions(self, *, now_iso: str | None = None) -> int:
        now_str = _normalize_timestamp(now_iso) if now_iso else _utc_now_str()
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            status = await conn.execute(
                "DELETE FROM auth_sessions WHERE expires_at <= $1",
                now_str,
            )
        return _parse_affected_rows(status)

    # ------------------------------------------------------------------
    # Workspaces
    # ------------------------------------------------------------------

    async def create_workspace(
        self,
        *,
        owner_user_id: str,
        name: str,
        workspace_type: Literal["personal", "team"],
        year: int = 2026,
        is_demo: bool = False,
        private_keywords: list[str] | None = None,
        workspace_id: str | None = None,
    ) -> WorkspaceSummary:
        wid = workspace_id or str(uuid.uuid4())
        kws = _normalize_keywords(private_keywords or [])
        now = _utc_now_str()
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO workspaces (
                    id, owner_user_id, name, workspace_type, year, is_demo,
                    private_keywords, dataset_hash, created_at, updated_at
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, NULL, $8, $9)
                """,
                wid,
                owner_user_id,
                name.strip(),
                workspace_type,
                year,
                int(is_demo),
                json.dumps(kws),
                now,
                now,
            )
        return WorkspaceSummary(
            id=wid,
            owner_user_id=owner_user_id,
            name=name.strip(),
            workspace_type=workspace_type,
            year=year,
            is_demo=is_demo,
            private_keywords=kws,
            dataset_hash=None,
            event_count=0,
            created_at=now,
            updated_at=now,
        )

    def _row_to_workspace(self, row: asyncpg.Record) -> WorkspaceSummary:
        kws_raw = json.loads(str(row["private_keywords"]))
        kws = [str(k) for k in kws_raw] if isinstance(kws_raw, list) else []
        return WorkspaceSummary(
            id=str(row["id"]),
            owner_user_id=str(row["owner_user_id"]),
            name=str(row["name"]),
            workspace_type=cast(Literal["personal", "team"], row["workspace_type"]),
            year=int(row["year"]),
            is_demo=bool(row["is_demo"]),
            private_keywords=kws,
            dataset_hash=str(row["dataset_hash"]) if row["dataset_hash"] is not None else None,
            event_count=int(row["event_count"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    async def get_workspace_by_id(self, workspace_id: str) -> WorkspaceSummary | None:
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT w.*, COUNT(e.id) AS event_count
                FROM workspaces w
                LEFT JOIN timeline_events e ON e.workspace_id = w.id
                WHERE w.id = $1
                GROUP BY w.id
                """,
                workspace_id,
            )
        return self._row_to_workspace(row) if row is not None else None

    async def list_workspaces_for_user(self, user_id: str) -> list[WorkspaceSummary]:
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT w.*, COUNT(e.id) AS event_count
                FROM workspaces w
                LEFT JOIN timeline_events e ON e.workspace_id = w.id
                WHERE w.owner_user_id = $1
                GROUP BY w.id
                ORDER BY w.is_demo DESC, w.created_at ASC
                """,
                user_id,
            )
        return [self._row_to_workspace(row) for row in rows]

    async def update_private_keywords(
        self,
        workspace_id: str,
        keywords: list[str],
    ) -> WorkspaceSummary | None:
        normalized = _normalize_keywords(keywords)
        now = _utc_now_str()
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            status = await conn.execute(
                """
                UPDATE workspaces
                SET private_keywords = $1, updated_at = $2
                WHERE id = $3
                """,
                json.dumps(normalized),
                now,
                workspace_id,
            )
        if _parse_affected_rows(status) == 0:
            return None
        return await self.get_workspace_by_id(workspace_id)

    async def update_dataset_hash(self, workspace_id: str, dataset_hash: str | None) -> None:
        now = _utc_now_str()
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "UPDATE workspaces SET dataset_hash = $1, updated_at = $2 WHERE id = $3",
                dataset_hash,
                now,
                workspace_id,
            )

    async def delete_workspace(self, workspace_id: str) -> bool:
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            status = await conn.execute(
                "DELETE FROM workspaces WHERE id = $1",
                workspace_id,
            )
        return _parse_affected_rows(status) > 0

    async def get_workspace_total_size_bytes(self, workspace_id: str) -> int:
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT COALESCE(SUM(size_bytes), 0) AS total
                FROM source_files WHERE workspace_id = $1
                """,
                workspace_id,
            )
        return int(row["total"]) if row is not None else 0

    # ------------------------------------------------------------------
    # Source Files & Timeline Events
    # ------------------------------------------------------------------

    async def add_source_file_with_events(
        self,
        *,
        workspace_id: str,
        filename: str,
        file_ext: FileExt,
        source_type: SourceType,
        size_bytes: int,
        content_sha256: str,
        events: list[ParsedEvent],
        is_private: bool = False,
        file_id: str | None = None,
    ) -> tuple[SourceFile, list[TimelineEvent]]:
        fid = file_id or str(uuid.uuid4())
        now = _utc_now_str()
        persisted_events: list[TimelineEvent] = []

        pool = await self._ensure_pool()
        async with pool.acquire() as conn, conn.transaction():
            row = await conn.fetchrow(
                """
                SELECT COALESCE(MAX(CAST(SUBSTRING(short_id FROM 4) AS INTEGER)), 0) AS max_num
                FROM timeline_events
                WHERE workspace_id = $1 AND short_id LIKE 'EV-%'
                """,
                workspace_id,
            )
            next_num = (int(row["max_num"]) if row is not None else 0) + 1

            await conn.execute(
                """
                INSERT INTO source_files (
                    id, workspace_id, filename, file_ext, source_type,
                    size_bytes, content_sha256, event_count, is_private, uploaded_at
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
                """,
                fid,
                workspace_id,
                filename,
                file_ext,
                source_type,
                size_bytes,
                content_sha256,
                len(events),
                int(is_private),
                now,
            )

            event_rows: list[tuple[Any, ...]] = []
            for ev in events:
                eid = str(uuid.uuid4())
                short_id = f"EV-{next_num:04d}"
                next_num += 1
                effective_private = bool(is_private or ev.is_private)
                event_rows.append(
                    (
                        eid,
                        workspace_id,
                        fid,
                        short_id,
                        ev.event_date,
                        ev.event_month,
                        ev.source_type,
                        ev.title,
                        ev.content,
                        json.dumps(ev.metrics, sort_keys=True),
                        json.dumps(ev.tags),
                        int(effective_private),
                        now,
                    )
                )
                persisted_events.append(
                    TimelineEvent(
                        id=eid,
                        workspace_id=workspace_id,
                        source_file_id=fid,
                        short_id=short_id,
                        event_date=ev.event_date,
                        event_month=ev.event_month,
                        source_type=ev.source_type,
                        title=ev.title,
                        content=ev.content,
                        metrics=ev.metrics,
                        tags=ev.tags,
                        is_private=effective_private,
                        created_at=now,
                    )
                )

            if event_rows:
                await conn.executemany(
                    """
                    INSERT INTO timeline_events (
                        id, workspace_id, source_file_id, short_id, event_date, event_month,
                        source_type, title, content, metrics_json, tags_json, is_private, created_at
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13)
                    """,
                    event_rows,
                )

            await conn.execute(
                "UPDATE workspaces SET updated_at = $1 WHERE id = $2",
                now,
                workspace_id,
            )

        source_file = SourceFile(
            id=fid,
            workspace_id=workspace_id,
            filename=filename,
            file_ext=file_ext,
            source_type=source_type,
            size_bytes=size_bytes,
            content_sha256=content_sha256,
            event_count=len(events),
            is_private=is_private,
            uploaded_at=now,
        )
        return source_file, persisted_events

    async def find_file_by_hash(
        self,
        workspace_id: str,
        content_sha256: str,
    ) -> SourceFile | None:
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT * FROM source_files
                WHERE workspace_id = $1 AND content_sha256 = $2
                ORDER BY uploaded_at ASC, id ASC
                LIMIT 1
                """,
                workspace_id,
                content_sha256,
            )
        return _row_to_source_file(row) if row is not None else None

    async def delete_source_file(self, workspace_id: str, file_id: str) -> bool:
        now = _utc_now_str()
        pool = await self._ensure_pool()
        async with pool.acquire() as conn, conn.transaction():
            status = await conn.execute(
                "DELETE FROM source_files WHERE workspace_id = $1 AND id = $2",
                workspace_id,
                file_id,
            )
            deleted = _parse_affected_rows(status) > 0
            if deleted:
                await conn.execute(
                    "UPDATE workspaces SET updated_at = $1 WHERE id = $2",
                    now,
                    workspace_id,
                )
        return deleted

    async def list_files(self, workspace_id: str) -> list[SourceFile]:
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT * FROM source_files
                WHERE workspace_id = $1
                ORDER BY uploaded_at ASC, id ASC
                """,
                workspace_id,
            )
        return [_row_to_source_file(row) for row in rows]

    async def list_events(
        self,
        workspace_id: str,
        *,
        include_private: bool = True,
        month: str | None = None,
        source_type: SourceType | None = None,
    ) -> list[TimelineEvent]:
        clauses = ["workspace_id = $1"]
        params: list[Any] = [workspace_id]
        if not include_private:
            clauses.append("is_private = 0")
        if month is not None:
            params.append(month)
            clauses.append(f"event_month = ${len(params)}")
        if source_type is not None:
            params.append(source_type)
            clauses.append(f"source_type = ${len(params)}")

        sql = f"""
            SELECT * FROM timeline_events
            WHERE {' AND '.join(clauses)}
            ORDER BY event_date ASC, short_id ASC
        """
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(sql, *params)
        return [_row_to_event(row) for row in rows]

    async def get_event_by_id(self, workspace_id: str, event_id: str) -> TimelineEvent | None:
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM timeline_events WHERE workspace_id = $1 AND id = $2",
                workspace_id,
                event_id,
            )
        return _row_to_event(row) if row is not None else None

    async def get_event_by_short_id(
        self,
        workspace_id: str,
        short_id: str,
    ) -> TimelineEvent | None:
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM timeline_events WHERE workspace_id = $1 AND short_id = $2",
                workspace_id,
                short_id.strip().upper(),
            )
        return _row_to_event(row) if row is not None else None

    async def update_file_privacy(
        self,
        workspace_id: str,
        file_id: str,
        is_private: bool,
    ) -> SourceFile | None:
        now = _utc_now_str()
        pool = await self._ensure_pool()
        async with pool.acquire() as conn, conn.transaction():
            status = await conn.execute(
                "UPDATE source_files SET is_private = $1 WHERE workspace_id = $2 AND id = $3",
                int(is_private),
                workspace_id,
                file_id,
            )
            if _parse_affected_rows(status) == 0:
                return None
            await conn.execute(
                """
                UPDATE timeline_events
                SET is_private = $1
                WHERE workspace_id = $2 AND source_file_id = $3
                """,
                int(is_private),
                workspace_id,
                file_id,
            )
            await conn.execute(
                "UPDATE workspaces SET updated_at = $1 WHERE id = $2",
                now,
                workspace_id,
            )
            row = await conn.fetchrow(
                "SELECT * FROM source_files WHERE workspace_id = $1 AND id = $2",
                workspace_id,
                file_id,
            )
        return _row_to_source_file(row) if row is not None else None

    async def update_event_privacy(
        self,
        workspace_id: str,
        event_id: str,
        is_private: bool,
    ) -> TimelineEvent | None:
        now = _utc_now_str()
        pool = await self._ensure_pool()
        async with pool.acquire() as conn, conn.transaction():
            status = await conn.execute(
                "UPDATE timeline_events SET is_private = $1 WHERE workspace_id = $2 AND id = $3",
                int(is_private),
                workspace_id,
                event_id,
            )
            if _parse_affected_rows(status) == 0:
                return None
            await conn.execute(
                "UPDATE workspaces SET updated_at = $1 WHERE id = $2",
                now,
                workspace_id,
            )
            row = await conn.fetchrow(
                "SELECT * FROM timeline_events WHERE workspace_id = $1 AND id = $2",
                workspace_id,
                event_id,
            )
        return _row_to_event(row) if row is not None else None

    async def delete_workspace_content(self, workspace_id: str) -> None:
        """Delete all files, events, derived analyses, plans, and stories for a workspace."""
        now = _utc_now_str()
        pool = await self._ensure_pool()
        async with pool.acquire() as conn, conn.transaction():
            await conn.execute("DELETE FROM qa_messages WHERE workspace_id = $1", workspace_id)
            await conn.execute(
                "DELETE FROM year_ahead_plans WHERE workspace_id = $1",
                workspace_id,
            )
            await conn.execute(
                "DELETE FROM shareable_stories WHERE workspace_id = $1",
                workspace_id,
            )
            await conn.execute("DELETE FROM user_overrides WHERE workspace_id = $1", workspace_id)
            await conn.execute("DELETE FROM insights WHERE workspace_id = $1", workspace_id)
            await conn.execute("DELETE FROM source_files WHERE workspace_id = $1", workspace_id)
            await conn.execute(
                "UPDATE workspaces SET dataset_hash = NULL, updated_at = $1 WHERE id = $2",
                now,
                workspace_id,
            )

    # ------------------------------------------------------------------
    # Dataset Hash
    # ------------------------------------------------------------------

    async def compute_dataset_hash(self, workspace_id: str) -> str:
        """Compute canonical SHA-256 hash over events, privacy flags, keywords, and overrides."""
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            ws_row = await conn.fetchrow(
                "SELECT private_keywords FROM workspaces WHERE id = $1",
                workspace_id,
            )
            kws_raw = json.loads(str(ws_row["private_keywords"])) if ws_row is not None else []
            private_keywords = _normalize_keywords(
                [str(k) for k in kws_raw] if isinstance(kws_raw, list) else []
            )

            ev_rows = await conn.fetch(
                """
                SELECT short_id, event_date, source_type, title, content,
                       metrics_json, tags_json, is_private
                FROM timeline_events
                WHERE workspace_id = $1
                ORDER BY short_id ASC
                """,
                workspace_id,
            )
            ov_rows = await conn.fetch(
                """
                SELECT insight_id, action, user_feedback
                FROM user_overrides
                WHERE workspace_id = $1
                ORDER BY created_at ASC, id ASC
                """,
                workspace_id,
            )
            status_rows = await conn.fetch(
                """
                SELECT id, status
                FROM insights
                WHERE workspace_id = $1 AND status IN ('reshaped', 'dismissed')
                ORDER BY id ASC
                """,
                workspace_id,
            )

        payload = {
            "private_keywords": private_keywords,
            "events": [
                {
                    "short_id": str(r["short_id"]),
                    "event_date": str(r["event_date"]),
                    "source_type": str(r["source_type"]),
                    "title": str(r["title"]),
                    "content": str(r["content"]),
                    "metrics_json": str(r["metrics_json"]),
                    "tags_json": str(r["tags_json"]),
                    "is_private": int(r["is_private"]),
                }
                for r in ev_rows
            ],
            "overrides": [
                {
                    "insight_id": str(r["insight_id"]),
                    "action": str(r["action"]),
                    "user_feedback": str(r["user_feedback"]),
                }
                for r in ov_rows
            ],
            "override_states": [
                {"id": str(r["id"]), "status": str(r["status"])} for r in status_rows
            ],
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    # ------------------------------------------------------------------
    # Insights & Citations
    # ------------------------------------------------------------------

    async def _hydrate_citations(
        self,
        conn: asyncpg.Connection,
        insight_ids: list[str],
    ) -> dict[str, list[Citation]]:
        if not insight_ids:
            return {}
        rows = await conn.fetch(
            """
            SELECT c.insight_id, c.event_id, c.snippet,
                   e.short_id, e.event_date, e.title, e.source_type, e.is_private
            FROM insight_citations c
            JOIN timeline_events e ON e.id = c.event_id
            WHERE c.insight_id = ANY($1::text[])
            ORDER BY e.short_id ASC
            """,
            insight_ids,
        )
        grouped: dict[str, list[Citation]] = {iid: [] for iid in insight_ids}
        for row in rows:
            grouped[str(row["insight_id"])].append(
                Citation(
                    event_id=str(row["event_id"]),
                    short_id=str(row["short_id"]),
                    snippet=str(row["snippet"]),
                    event_date=str(row["event_date"]),
                    title=str(row["title"]),
                    source_type=str(row["source_type"]),
                    is_private=bool(row["is_private"]),
                )
            )
        return grouped

    def _row_to_insight(self, row: asyncpg.Record, citations: list[Citation]) -> Insight:
        return Insight(
            id=str(row["id"]),
            workspace_id=str(row["workspace_id"]),
            category=cast(InsightCategory, row["category"]),
            title=str(row["title"]),
            claim=str(row["claim"]),
            original_claim=(
                str(row["original_claim"]) if row["original_claim"] is not None else None
            ),
            confidence=cast(ConfidenceLevel, row["confidence"]),
            thin_evidence_note=(
                str(row["thin_evidence_note"]) if row["thin_evidence_note"] is not None else None
            ),
            status=cast(InsightStatus, row["status"]),
            citations=citations,
            dataset_hash=str(row["dataset_hash"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    async def replace_insights(
        self,
        workspace_id: str,
        insights: list[Insight],
        dataset_hash: str,
    ) -> list[Insight]:
        now = _utc_now_str()
        pool = await self._ensure_pool()
        async with pool.acquire() as conn, conn.transaction():
            await conn.execute("DELETE FROM insights WHERE workspace_id = $1", workspace_id)

            for item in insights:
                iid = item.id or str(uuid.uuid4())
                await conn.execute(
                    """
                    INSERT INTO insights (
                        id, workspace_id, category, title, claim, original_claim,
                        confidence, thin_evidence_note, status, dataset_hash, created_at, updated_at
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
                    """,
                    iid,
                    workspace_id,
                    item.category,
                    item.title,
                    item.claim,
                    item.original_claim,
                    item.confidence,
                    item.thin_evidence_note,
                    item.status,
                    dataset_hash,
                    now,
                    now,
                )
                seen_events: set[str] = set()
                for citation in item.citations:
                    if citation.event_id in seen_events:
                        continue
                    seen_events.add(citation.event_id)
                    await conn.execute(
                        """
                        INSERT INTO insight_citations (insight_id, event_id, snippet)
                        VALUES ($1, $2, $3)
                        """,
                        iid,
                        citation.event_id,
                        citation.snippet,
                    )

            await conn.execute(
                "UPDATE workspaces SET dataset_hash = $1, updated_at = $2 WHERE id = $3",
                dataset_hash,
                now,
                workspace_id,
            )

        return await self.list_insights(workspace_id)

    async def list_insights(
        self,
        workspace_id: str,
        *,
        status: InsightStatus | None = None,
    ) -> list[Insight]:
        sql = "SELECT * FROM insights WHERE workspace_id = $1"
        params: list[Any] = [workspace_id]
        if status is not None:
            params.append(status)
            sql += f" AND status = ${len(params)}"
        sql += " ORDER BY created_at ASC, id ASC"

        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(sql, *params)
            citation_map = await self._hydrate_citations(conn, [str(r["id"]) for r in rows])

        return [self._row_to_insight(row, citation_map.get(str(row["id"]), [])) for row in rows]

    async def get_insight(self, workspace_id: str, insight_id: str) -> Insight | None:
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM insights WHERE workspace_id = $1 AND id = $2",
                workspace_id,
                insight_id,
            )
            if row is None:
                return None
            citation_map = await self._hydrate_citations(conn, [insight_id])
        return self._row_to_insight(row, citation_map.get(insight_id, []))

    async def update_insight(
        self,
        workspace_id: str,
        insight_id: str,
        *,
        title: str | None = None,
        claim: str | None = None,
        original_claim: str | None = None,
        confidence: ConfidenceLevel | None = None,
        thin_evidence_note: str | None = None,
        status: InsightStatus | None = None,
        citations: list[Citation] | None = None,
        dataset_hash: str | None = None,
    ) -> Insight | None:
        updates: list[str] = ["updated_at = $1"]
        params: list[Any] = [_utc_now_str()]

        def _add(column: str, value: Any) -> None:
            params.append(value)
            updates.append(f"{column} = ${len(params)}")

        if title is not None:
            _add("title", title)
        if claim is not None:
            _add("claim", claim)
        if original_claim is not None:
            _add("original_claim", original_claim)
        if confidence is not None:
            _add("confidence", confidence)
        if thin_evidence_note is not None:
            _add("thin_evidence_note", thin_evidence_note)
        if status is not None:
            _add("status", status)
        if dataset_hash is not None:
            _add("dataset_hash", dataset_hash)

        params.append(workspace_id)
        ws_idx = len(params)
        params.append(insight_id)
        id_idx = len(params)

        pool = await self._ensure_pool()
        async with pool.acquire() as conn, conn.transaction():
            cmd_status = await conn.execute(
                f"UPDATE insights SET {', '.join(updates)} "
                f"WHERE workspace_id = ${ws_idx} AND id = ${id_idx}",
                *params,
            )
            if _parse_affected_rows(cmd_status) == 0:
                return None
            if citations is not None:
                await conn.execute(
                    "DELETE FROM insight_citations WHERE insight_id = $1",
                    insight_id,
                )
                seen_events: set[str] = set()
                for citation in citations:
                    if citation.event_id in seen_events:
                        continue
                    seen_events.add(citation.event_id)
                    await conn.execute(
                        """
                        INSERT INTO insight_citations (insight_id, event_id, snippet)
                        VALUES ($1, $2, $3)
                        """,
                        insight_id,
                        citation.event_id,
                        citation.snippet,
                    )

        return await self.get_insight(workspace_id, insight_id)

    # ------------------------------------------------------------------
    # Overrides
    # ------------------------------------------------------------------

    async def create_override(
        self,
        *,
        workspace_id: str,
        insight_id: str,
        action: OverrideAction,
        user_feedback: str,
        override_id: str | None = None,
    ) -> UserOverride:
        oid = override_id or str(uuid.uuid4())
        now = _utc_now_str()
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO user_overrides (
                    id, workspace_id, insight_id, action, user_feedback, created_at
                )
                VALUES ($1, $2, $3, $4, $5, $6)
                """,
                oid,
                workspace_id,
                insight_id,
                action,
                user_feedback,
                now,
            )
        return UserOverride(
            id=oid,
            workspace_id=workspace_id,
            insight_id=insight_id,
            action=action,
            user_feedback=user_feedback,
            created_at=now,
        )

    async def list_overrides(
        self,
        workspace_id: str,
        *,
        insight_id: str | None = None,
    ) -> list[UserOverride]:
        sql = "SELECT * FROM user_overrides WHERE workspace_id = $1"
        params: list[Any] = [workspace_id]
        if insight_id is not None:
            params.append(insight_id)
            sql += f" AND insight_id = ${len(params)}"
        sql += " ORDER BY created_at ASC, id ASC"

        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(sql, *params)
        return [
            UserOverride(
                id=str(row["id"]),
                workspace_id=str(row["workspace_id"]),
                insight_id=str(row["insight_id"]),
                action=cast(OverrideAction, row["action"]),
                user_feedback=str(row["user_feedback"]),
                created_at=str(row["created_at"]),
            )
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Q&A Messages
    # ------------------------------------------------------------------

    async def add_qa_message(
        self,
        *,
        workspace_id: str,
        role: Literal["user", "assistant"],
        content: str,
        cited_event_ids: list[str] | None = None,
        thin_evidence: bool = False,
        message_id: str | None = None,
    ) -> QAMessage:
        mid = message_id or str(uuid.uuid4())
        cited = list(cited_event_ids or [])
        now = _utc_now_str()
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO qa_messages (
                    id, workspace_id, role, content, cited_event_ids, thin_evidence, created_at
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7)
                """,
                mid,
                workspace_id,
                role,
                content,
                json.dumps(cited),
                int(thin_evidence),
                now,
            )
        return QAMessage(
            id=mid,
            workspace_id=workspace_id,
            role=role,
            content=content,
            cited_event_ids=cited,
            thin_evidence=thin_evidence,
            created_at=now,
        )

    async def list_qa_messages(self, workspace_id: str) -> list[QAMessage]:
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT * FROM qa_messages
                WHERE workspace_id = $1
                ORDER BY created_at ASC, id ASC
                """,
                workspace_id,
            )
        messages: list[QAMessage] = []
        for row in rows:
            cited_raw = json.loads(str(row["cited_event_ids"]))
            messages.append(
                QAMessage(
                    id=str(row["id"]),
                    workspace_id=str(row["workspace_id"]),
                    role=cast(Literal["user", "assistant"], row["role"]),
                    content=str(row["content"]),
                    cited_event_ids=[str(c) for c in cited_raw]
                    if isinstance(cited_raw, list)
                    else [],
                    thin_evidence=bool(row["thin_evidence"]),
                    created_at=str(row["created_at"]),
                )
            )
        return messages

    # ------------------------------------------------------------------
    # Year-Ahead Plans
    # ------------------------------------------------------------------

    async def upsert_plan(
        self,
        *,
        workspace_id: str,
        target_year: int,
        plan: YearAheadPlanData,
        linked_insight_ids: list[str],
        dataset_hash: str,
        plan_id: str | None = None,
    ) -> YearAheadPlan:
        now = _utc_now_str()
        plan_json = plan.model_dump_json()
        linked_json = json.dumps(linked_insight_ids)

        pool = await self._ensure_pool()
        async with pool.acquire() as conn, conn.transaction():
            existing = await conn.fetchrow(
                """
                SELECT id FROM year_ahead_plans
                WHERE workspace_id = $1 AND target_year = $2
                ORDER BY updated_at DESC LIMIT 1
                """,
                workspace_id,
                target_year,
            )
            if existing is not None:
                pid = str(existing["id"])
                await conn.execute(
                    """
                    UPDATE year_ahead_plans
                    SET plan_json = $1, linked_insight_ids = $2, dataset_hash = $3, updated_at = $4
                    WHERE id = $5
                    """,
                    plan_json,
                    linked_json,
                    dataset_hash,
                    now,
                    pid,
                )
            else:
                pid = plan_id or str(uuid.uuid4())
                await conn.execute(
                    """
                    INSERT INTO year_ahead_plans (
                        id, workspace_id, target_year, plan_json,
                        linked_insight_ids, dataset_hash, updated_at
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, $7)
                    """,
                    pid,
                    workspace_id,
                    target_year,
                    plan_json,
                    linked_json,
                    dataset_hash,
                    now,
                )

        return YearAheadPlan(
            id=pid,
            workspace_id=workspace_id,
            target_year=target_year,
            plan=plan,
            linked_insight_ids=linked_insight_ids,
            dataset_hash=dataset_hash,
            updated_at=now,
        )

    async def get_latest_plan(self, workspace_id: str) -> YearAheadPlan | None:
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT * FROM year_ahead_plans
                WHERE workspace_id = $1
                ORDER BY updated_at DESC, id DESC
                LIMIT 1
                """,
                workspace_id,
            )
        if row is None:
            return None
        linked_raw = json.loads(str(row["linked_insight_ids"]))
        return YearAheadPlan(
            id=str(row["id"]),
            workspace_id=str(row["workspace_id"]),
            target_year=int(row["target_year"]),
            plan=YearAheadPlanData.model_validate_json(str(row["plan_json"])),
            linked_insight_ids=[str(i) for i in linked_raw]
            if isinstance(linked_raw, list)
            else [],
            dataset_hash=str(row["dataset_hash"]),
            updated_at=str(row["updated_at"]),
        )

    # ------------------------------------------------------------------
    # Shareable Stories
    # ------------------------------------------------------------------

    async def add_story(
        self,
        *,
        workspace_id: str,
        tone: StoryTone,
        title: str,
        markdown_body: str,
        privacy_audit: PrivacyAuditReport,
        story_id: str | None = None,
    ) -> ShareableStory:
        sid = story_id or str(uuid.uuid4())
        now = _utc_now_str()
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO shareable_stories (
                    id, workspace_id, tone, title, markdown_body, privacy_audit_json, created_at
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7)
                """,
                sid,
                workspace_id,
                tone,
                title,
                markdown_body,
                privacy_audit.model_dump_json(),
                now,
            )
        return ShareableStory(
            id=sid,
            workspace_id=workspace_id,
            tone=tone,
            title=title,
            markdown_body=markdown_body,
            privacy_audit=privacy_audit,
            created_at=now,
        )

    async def list_stories(self, workspace_id: str) -> list[ShareableStory]:
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT * FROM shareable_stories
                WHERE workspace_id = $1
                ORDER BY created_at DESC, id DESC
                """,
                workspace_id,
            )
        return [
            ShareableStory(
                id=str(row["id"]),
                workspace_id=str(row["workspace_id"]),
                tone=cast(StoryTone, row["tone"]),
                title=str(row["title"]),
                markdown_body=str(row["markdown_body"]),
                privacy_audit=PrivacyAuditReport.model_validate_json(
                    str(row["privacy_audit_json"])
                ),
                created_at=str(row["created_at"]),
            )
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Audit Logs
    # ------------------------------------------------------------------

    async def log_audit(
        self,
        *,
        event_type: str,
        user_id: str | None = None,
        workspace_id: str | None = None,
        model_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        aid = str(uuid.uuid4())
        now = _utc_now_str()
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO audit_logs (
                    id, user_id, workspace_id, event_type, model_id, metadata_json, created_at
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7)
                """,
                aid,
                user_id,
                workspace_id,
                event_type,
                model_id,
                json.dumps(metadata or {}, sort_keys=True),
                now,
            )
        return aid
