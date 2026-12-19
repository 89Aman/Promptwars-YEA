"""Shared, side-effect-light helpers for upload routes."""

from __future__ import annotations

import asyncio
import contextlib
import re
from pathlib import Path

from fastapi import UploadFile

from app.models.timeline import FileExt, ParsedEvent, SourceType
from app.storage.object_store import NeonObjectStore

ALLOWED_UPLOAD_EXTENSIONS: frozenset[str] = frozenset({".csv", ".ics", ".md", ".txt", ".json"})
_READ_CHUNK_BYTES = 64 * 1024


def safe_upload_filename(filename: str | None) -> str:
    """Return a basename safe to display and store as source-file metadata."""
    return Path(filename or "upload.txt").name


def safe_object_filename(filename: str) -> str:
    """Restrict an object-storage key segment to safe characters and bounded length."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", filename)[:120].strip("._")
    return cleaned or "upload"


def default_source_type(file_ext: FileExt) -> SourceType:
    """Choose a source type from an uploaded file's extension."""
    if file_ext == ".csv":
        return "expense"
    if file_ext == ".ics":
        return "calendar"
    if file_ext == ".json":
        return "project_log"
    return "journal"


async def read_upload_bytes(upload: UploadFile, max_bytes: int) -> bytes | None:
    """Read an upload in bounded chunks; return None when it exceeds max_bytes."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(_READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


async def safe_delete_object(object_store: NeonObjectStore, key: str) -> None:
    """Best-effort object rollback cleanup without masking the primary error."""
    with contextlib.suppress(Exception):
        await object_store.delete_object(key)


async def parse_upload(
    filename: str,
    data: bytes,
    source_type: SourceType | None,
) -> list[ParsedEvent]:
    """Run CPU-bound parsing off the async event loop."""
    from app.parsers.base import parse_file_bytes

    return await asyncio.to_thread(
        parse_file_bytes,
        filename,
        data,
        source_type_override=source_type,
    )
