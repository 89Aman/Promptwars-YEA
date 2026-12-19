"""File ingestion (single + bounded bulk), coverage profiling, and privacy triage routes."""

import asyncio
import contextlib
import hashlib
import re
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from app.analytics.profiler import build_coverage_report
from app.api.deps import (
    CurrentUserDep,
    NonGuestUserDep,
    ObjectStoreDep,
    RepoDep,
    SettingsDep,
    get_owned_workspace,
    rate_limit_dependency,
)
from app.models.auth import WorkspaceSummary
from app.models.timeline import (
    CoverageReport,
    FileExt,
    ParsedEvent,
    SourceFile,
    SourceType,
    TimelineEvent,
)
from app.parsers.base import parse_file_bytes

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["ingest"])

_upload_rate_limit = rate_limit_dependency(max_requests=30, window_seconds=60)
_ALLOWED_EXTENSIONS: set[str] = {".csv", ".ics", ".md", ".txt", ".json"}
_READ_CHUNK_BYTES = 64 * 1024


def _sanitize_s3_filename(raw_filename: str) -> str:
    """Restrict S3 key filename segment to safe characters and bounded length."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", raw_filename)[:120].strip("._")
    return cleaned or "upload"


class UploadFileResponse(BaseModel):
    """Response returned after ingesting and parsing an uploaded artifact."""

    file: SourceFile
    events: list[TimelineEvent]
    coverage: CoverageReport
    workspace: WorkspaceSummary | None = None
    timings_ms: dict[str, float] = Field(default_factory=dict)


class BatchFileResult(BaseModel):
    """Per-file outcome inside a bulk upload response."""

    filename: str
    status: Literal["ok", "error", "duplicate"]
    error: str | None = None
    file: SourceFile | None = None
    event_count: int = 0


class BatchUploadResponse(BaseModel):
    """Aggregate response returned after a bounded bulk file upload."""

    results: list[BatchFileResult]
    files: list[SourceFile]
    events: list[TimelineEvent]
    coverage: CoverageReport
    workspace: WorkspaceSummary | None = None
    timings_ms: dict[str, float] = Field(default_factory=dict)


class EventPrivacyUpdate(BaseModel):
    """Privacy toggle update for a single timeline event."""

    event_id: str
    is_private: bool


class FilePrivacyUpdate(BaseModel):
    """Privacy toggle update for a single source file (cascades to events)."""

    file_id: str
    is_private: bool


class PrivacyUpdateRequest(BaseModel):
    """Batch privacy toggle updates for events, files, and restricted keywords."""

    event_updates: list[EventPrivacyUpdate] = Field(default_factory=list)
    file_updates: list[FilePrivacyUpdate] = Field(default_factory=list)
    private_keywords: list[str] | None = None


class PrivacyUpdateResponse(BaseModel):
    """Updated workspace metadata and refreshed events list after privacy changes."""

    workspace: WorkspaceSummary
    updated_events: list[TimelineEvent]


@dataclass
class _PreparedUpload:
    index: int
    filename: str
    file_ext: FileExt
    source_type: SourceType
    content_type: str
    data: bytes
    content_sha256: str
    file_id: str
    parsed_events: list[ParsedEvent] | None = None
    object_key: str | None = None
    error: str | None = None


def _default_source_type(file_ext: FileExt) -> SourceType:
    if file_ext == ".csv":
        return "expense"
    if file_ext == ".ics":
        return "calendar"
    if file_ext == ".json":
        return "project_log"
    return "journal"


def _round_ms(elapsed_seconds: float) -> float:
    return round(elapsed_seconds * 1000.0, 2)


async def _read_upload_bytes(upload: UploadFile, max_bytes: int) -> bytes | None:
    """Read upload stream incrementally in 64 KB chunks.

    Returns None if the stream exceeds max_bytes.
    """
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


async def _safe_delete_object(object_store: ObjectStoreDep, key: str) -> None:
    """Best-effort object rollback cleanup without masking the primary error."""
    with contextlib.suppress(Exception):
        await object_store.delete_object(key)


@router.post(
    "/files",
    response_model=UploadFileResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_upload_rate_limit)],
)
async def upload_file(
    workspace_id: str,
    user: NonGuestUserDep,
    repo: RepoDep,
    object_store: ObjectStoreDep,
    settings: SettingsDep,
    file: UploadFile = File(...),
    source_type: SourceType | None = Form(default=None),
) -> UploadFileResponse:
    """Upload, validate size caps, parse, and persist a single timeline artifact."""
    t_start = time.perf_counter()
    workspace = await get_owned_workspace(workspace_id, user, repo)

    raw_filename = Path(file.filename or "upload.txt").name
    ext_lower = Path(raw_filename).suffix.lower()
    if ext_lower not in _ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Unsupported file extension '{ext_lower}'. "
                "Allowed: .csv, .ics, .md, .txt, .json."
            ),
        )
    file_ext: FileExt = ext_lower  # type: ignore[assignment]

    t_read = time.perf_counter()
    data = await _read_upload_bytes(file, settings.max_file_bytes)
    read_ms = _round_ms(time.perf_counter() - t_read)

    if data is None:
        max_mb = settings.max_file_bytes // (1024 * 1024)
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds the {max_mb} MB per-file limit.",
        )
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    current_bytes = await repo.get_workspace_total_size_bytes(workspace.id)
    if current_bytes + len(data) > settings.max_workspace_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=(
                f"Workspace storage cap of "
                f"{settings.max_workspace_bytes // (1024 * 1024)} MB exceeded."
            ),
        )

    resolved_source_type: SourceType = source_type or _default_source_type(file_ext)
    t_parse = time.perf_counter()
    try:
        parsed_events = await asyncio.to_thread(
            parse_file_bytes,
            raw_filename,
            data,
            source_type_override=source_type,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    parse_ms = _round_ms(time.perf_counter() - t_parse)

    file_id = str(uuid.uuid4())
    content_sha256 = hashlib.sha256(data).hexdigest()

    storage_ms = 0.0
    object_key: str | None = None
    if object_store.enabled:
        t_storage = time.perf_counter()
        safe_name = _sanitize_s3_filename(raw_filename)
        key = f"workspaces/{workspace.id}/files/{file_id}/{safe_name}"
        content_type = file.content_type or "application/octet-stream"
        try:
            object_key = await object_store.upload_bytes(key, data, content_type=content_type)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Object storage upload failed. No changes were saved.",
            ) from exc
        storage_ms = _round_ms(time.perf_counter() - t_storage)

    t_db = time.perf_counter()
    try:
        source_file, persisted_events = await repo.add_source_file_with_events(
            workspace_id=workspace.id,
            filename=raw_filename,
            file_ext=file_ext,
            source_type=resolved_source_type,
            size_bytes=len(data),
            content_sha256=content_sha256,
            events=parsed_events,
            is_private=False,
            file_id=file_id,
        )
    except Exception:
        if object_key is not None:
            await _safe_delete_object(object_store, object_key)
        raise
    db_ms = _round_ms(time.perf_counter() - t_db)

    t_cov = time.perf_counter()
    all_events = await repo.list_events(workspace.id)
    coverage = build_coverage_report(workspace.id, workspace.year, all_events)
    dataset_hash = await repo.compute_dataset_hash(workspace.id)
    await repo.update_dataset_hash(workspace.id, dataset_hash)
    refreshed_ws = await repo.get_workspace_by_id(workspace.id)
    coverage_hash_ms = _round_ms(time.perf_counter() - t_cov)

    audit_meta: dict[str, str | int] = {
        "filename": raw_filename,
        "source_type": resolved_source_type,
        "size_bytes": len(data),
        "event_count": len(persisted_events),
    }
    if object_key is not None:
        audit_meta["object_key"] = object_key
    await repo.log_audit(
        user_id=user.id,
        workspace_id=workspace.id,
        event_type="file_uploaded",
        metadata=audit_meta,
    )

    timings_ms = {
        "read_ms": read_ms,
        "parse_ms": parse_ms,
        "storage_ms": storage_ms,
        "db_ms": db_ms,
        "coverage_hash_ms": coverage_hash_ms,
        "total_ms": _round_ms(time.perf_counter() - t_start),
    }
    return UploadFileResponse(
        file=source_file,
        events=persisted_events,
        coverage=coverage,
        workspace=refreshed_ws if refreshed_ws is not None else workspace,
        timings_ms=timings_ms,
    )


@router.post(
    "/files/batch",
    response_model=BatchUploadResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_upload_rate_limit)],
)
async def upload_files_batch(
    workspace_id: str,
    user: NonGuestUserDep,
    repo: RepoDep,
    object_store: ObjectStoreDep,
    settings: SettingsDep,
    files: list[UploadFile] = File(...),
    source_type: SourceType | None = Form(default=None),
) -> BatchUploadResponse:
    """Upload multiple artifacts with bounded concurrency, dedupe, and per-file outcomes."""
    t_start = time.perf_counter()
    workspace = await get_owned_workspace(workspace_id, user, repo)

    if not files or len(files) > settings.max_batch_files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Upload between 1 and {settings.max_batch_files} files per batch.",
        )

    results: list[BatchFileResult] = [
        BatchFileResult(filename=Path(f.filename or "upload.txt").name, status="error")
        for f in files
    ]
    current_bytes = await repo.get_workspace_total_size_bytes(workspace.id)
    accepted_bytes = 0
    seen_hashes: set[str] = set()
    candidates: list[_PreparedUpload] = []

    t_read = time.perf_counter()
    for idx, upload in enumerate(files):
        raw_filename = Path(upload.filename or "upload.txt").name
        ext_lower = Path(raw_filename).suffix.lower()
        if ext_lower not in _ALLOWED_EXTENSIONS:
            results[idx] = BatchFileResult(
                filename=raw_filename,
                status="error",
                error=f"Unsupported extension '{ext_lower}'.",
            )
            continue
        file_ext: FileExt = ext_lower  # type: ignore[assignment]

        data = await _read_upload_bytes(upload, settings.max_file_bytes)
        if data is None:
            max_mb = settings.max_file_bytes // (1024 * 1024)
            results[idx] = BatchFileResult(
                filename=raw_filename,
                status="error",
                error=f"Exceeds {max_mb} MB per-file limit.",
            )
            continue
        if not data:
            results[idx] = BatchFileResult(
                filename=raw_filename,
                status="error",
                error="File is empty.",
            )
            continue

        content_sha256 = hashlib.sha256(data).hexdigest()
        if content_sha256 in seen_hashes:
            results[idx] = BatchFileResult(
                filename=raw_filename,
                status="duplicate",
                error="Duplicate file in this upload batch.",
            )
            continue
        existing = await repo.find_file_by_hash(workspace.id, content_sha256)
        if existing is not None:
            results[idx] = BatchFileResult(
                filename=raw_filename,
                status="duplicate",
                error=f"Already uploaded as '{existing.filename}'.",
                file=existing,
                event_count=existing.event_count,
            )
            seen_hashes.add(content_sha256)
            continue

        if current_bytes + accepted_bytes + len(data) > settings.max_workspace_bytes:
            cap_mb = settings.max_workspace_bytes // (1024 * 1024)
            results[idx] = BatchFileResult(
                filename=raw_filename,
                status="error",
                error=f"Workspace storage cap of {cap_mb} MB exceeded.",
            )
            continue

        seen_hashes.add(content_sha256)
        accepted_bytes += len(data)
        candidates.append(
            _PreparedUpload(
                index=idx,
                filename=raw_filename,
                file_ext=file_ext,
                source_type=source_type or _default_source_type(file_ext),
                content_type=upload.content_type or "application/octet-stream",
                data=data,
                content_sha256=content_sha256,
                file_id=str(uuid.uuid4()),
            )
        )
    read_ms = _round_ms(time.perf_counter() - t_read)

    semaphore = asyncio.Semaphore(max(1, settings.upload_concurrency_limit))

    t_parse = time.perf_counter()

    async def _parse_one(item: _PreparedUpload) -> None:
        async with semaphore:
            try:
                item.parsed_events = await asyncio.to_thread(
                    parse_file_bytes,
                    item.filename,
                    item.data,
                    source_type_override=source_type,
                )
            except ValueError as exc:
                item.error = str(exc)

    if candidates:
        await asyncio.gather(*(_parse_one(item) for item in candidates))
    parse_ms = _round_ms(time.perf_counter() - t_parse)

    parsed_ok = [
        item for item in candidates if item.error is None and item.parsed_events is not None
    ]
    for item in candidates:
        if item.error is not None:
            results[item.index] = BatchFileResult(
                filename=item.filename,
                status="error",
                error=item.error,
            )

    t_storage = time.perf_counter()

    async def _upload_one(item: _PreparedUpload) -> None:
        if not object_store.enabled:
            return
        async with semaphore:
            safe_name = _sanitize_s3_filename(item.filename)
            key = f"workspaces/{workspace.id}/files/{item.file_id}/{safe_name}"
            try:
                item.object_key = await object_store.upload_bytes(
                    key,
                    item.data,
                    content_type=item.content_type,
                )
            except Exception:
                item.error = "Object storage upload failed."

    if parsed_ok and object_store.enabled:
        await asyncio.gather(*(_upload_one(item) for item in parsed_ok))
    storage_ms = _round_ms(time.perf_counter() - t_storage)

    t_db = time.perf_counter()
    saved_files: list[SourceFile] = []
    saved_events: list[TimelineEvent] = []

    for item in parsed_ok:
        if item.error is not None or item.parsed_events is None:
            results[item.index] = BatchFileResult(
                filename=item.filename,
                status="error",
                error=item.error or "Upload preparation failed.",
            )
            continue
        try:
            source_file, persisted_events = await repo.add_source_file_with_events(
                workspace_id=workspace.id,
                filename=item.filename,
                file_ext=item.file_ext,
                source_type=item.source_type,
                size_bytes=len(item.data),
                content_sha256=item.content_sha256,
                events=item.parsed_events,
                is_private=False,
                file_id=item.file_id,
            )
        except Exception:
            if item.object_key is not None:
                await _safe_delete_object(object_store, item.object_key)
            results[item.index] = BatchFileResult(
                filename=item.filename,
                status="error",
                error="Database write failed.",
            )
            continue

        saved_files.append(source_file)
        saved_events.extend(persisted_events)
        results[item.index] = BatchFileResult(
            filename=item.filename,
            status="ok",
            file=source_file,
            event_count=len(persisted_events),
        )
    db_ms = _round_ms(time.perf_counter() - t_db)

    t_cov = time.perf_counter()
    all_events = await repo.list_events(workspace.id)
    coverage = build_coverage_report(workspace.id, workspace.year, all_events)
    if saved_files:
        dataset_hash = await repo.compute_dataset_hash(workspace.id)
        await repo.update_dataset_hash(workspace.id, dataset_hash)
    refreshed_ws = await repo.get_workspace_by_id(workspace.id)
    coverage_hash_ms = _round_ms(time.perf_counter() - t_cov)

    duplicate_count = sum(1 for r in results if r.status == "duplicate")
    error_count = sum(1 for r in results if r.status == "error")
    await repo.log_audit(
        user_id=user.id,
        workspace_id=workspace.id,
        event_type="files_batch_uploaded",
        metadata={
            "total_files": len(files),
            "succeeded": len(saved_files),
            "duplicates": duplicate_count,
            "failed": error_count,
            "events_added": len(saved_events),
        },
    )

    timings_ms = {
        "read_ms": read_ms,
        "parse_ms": parse_ms,
        "storage_ms": storage_ms,
        "db_ms": db_ms,
        "coverage_hash_ms": coverage_hash_ms,
        "total_ms": _round_ms(time.perf_counter() - t_start),
    }
    return BatchUploadResponse(
        results=results,
        files=saved_files,
        events=saved_events,
        coverage=coverage,
        workspace=refreshed_ws if refreshed_ws is not None else workspace,
        timings_ms=timings_ms,
    )


@router.get("/coverage", response_model=CoverageReport)
async def get_coverage(
    workspace_id: str,
    user: CurrentUserDep,
    repo: RepoDep,
) -> CoverageReport:
    """Return deterministic 12-month CoverageReport and thin-data warnings."""
    workspace = await get_owned_workspace(workspace_id, user, repo)
    events = await repo.list_events(workspace.id)
    return build_coverage_report(workspace.id, workspace.year, events)


@router.patch("/privacy", response_model=PrivacyUpdateResponse)
async def update_privacy(
    workspace_id: str,
    payload: PrivacyUpdateRequest,
    user: CurrentUserDep,
    repo: RepoDep,
) -> PrivacyUpdateResponse:
    """Toggle privacy flags on events/files or update workspace restricted keywords."""
    workspace = await get_owned_workspace(workspace_id, user, repo)

    for file_update in payload.file_updates:
        await repo.update_file_privacy(workspace.id, file_update.file_id, file_update.is_private)

    for event_update in payload.event_updates:
        await repo.update_event_privacy(
            workspace.id,
            event_update.event_id,
            event_update.is_private,
        )

    if payload.private_keywords is not None:
        normalized_keywords = [kw.strip().lower() for kw in payload.private_keywords if kw.strip()]
        await repo.update_private_keywords(workspace.id, normalized_keywords)

    dataset_hash = await repo.compute_dataset_hash(workspace.id)
    await repo.update_dataset_hash(workspace.id, dataset_hash)
    await repo.log_audit(
        user_id=user.id,
        workspace_id=workspace.id,
        event_type="privacy_toggle",
        metadata={
            "event_updates": len(payload.event_updates),
            "file_updates": len(payload.file_updates),
            "keywords_updated": payload.private_keywords is not None,
        },
    )

    refreshed_ws = await repo.get_workspace_by_id(workspace.id)
    updated_events = await repo.list_events(workspace.id)
    return PrivacyUpdateResponse(
        workspace=refreshed_ws if refreshed_ws is not None else workspace,
        updated_events=updated_events,
    )
