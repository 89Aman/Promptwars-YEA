"""File ingestion, coverage profiling, and privacy triage routes."""

import hashlib
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from app.analytics.profiler import build_coverage_report
from app.api.deps import (
    CurrentUserDep,
    NonGuestUserDep,
    ObjectStoreDep,
    RepoDep,
    SettingsDep,
    get_owned_workspace,
)
from app.models.auth import WorkspaceSummary
from app.models.timeline import CoverageReport, FileExt, SourceFile, SourceType, TimelineEvent
from app.parsers.base import parse_file_bytes

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["ingest"])

_ALLOWED_EXTENSIONS: set[str] = {".csv", ".ics", ".md", ".txt", ".json"}


class UploadFileResponse(BaseModel):
    """Response returned after ingesting and parsing an uploaded artifact."""

    file: SourceFile
    events: list[TimelineEvent]
    coverage: CoverageReport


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


def _default_source_type(file_ext: FileExt) -> SourceType:
    if file_ext == ".csv":
        return "expense"
    if file_ext == ".ics":
        return "calendar"
    if file_ext == ".json":
        return "project_log"
    return "journal"


@router.post("/files", response_model=UploadFileResponse, status_code=status.HTTP_201_CREATED)
async def upload_file(
    workspace_id: str,
    user: NonGuestUserDep,
    repo: RepoDep,
    object_store: ObjectStoreDep,
    settings: SettingsDep,
    file: UploadFile = File(...),
    source_type: SourceType | None = Form(default=None),
) -> UploadFileResponse:
    """Upload, validate size caps, parse, and persist a timeline artifact."""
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

    data = await file.read(settings.max_file_bytes + 1)
    if len(data) > settings.max_file_bytes:
        max_mb = settings.max_file_bytes // (1024 * 1024)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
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
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=(
                f"Workspace storage cap of "
                f"{settings.max_workspace_bytes // (1024 * 1024)} MB exceeded."
            ),
        )

    resolved_source_type: SourceType = source_type or _default_source_type(file_ext)
    try:
        parsed_events = parse_file_bytes(
            raw_filename,
            data,
            source_type_override=source_type,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    content_sha256 = hashlib.sha256(data).hexdigest()
    source_file, persisted_events = await repo.add_source_file_with_events(
        workspace_id=workspace.id,
        filename=raw_filename,
        file_ext=file_ext,
        source_type=resolved_source_type,
        size_bytes=len(data),
        content_sha256=content_sha256,
        events=parsed_events,
        is_private=False,
    )

    object_key: str | None = None
    if object_store.enabled:
        key = f"workspaces/{workspace.id}/files/{source_file.id}/{raw_filename}"
        content_type = file.content_type or "application/octet-stream"
        object_key = await object_store.upload_bytes(key, data, content_type=content_type)

    all_events = await repo.list_events(workspace.id)
    coverage = build_coverage_report(workspace.id, workspace.year, all_events)
    dataset_hash = await repo.compute_dataset_hash(workspace.id)
    await repo.update_dataset_hash(workspace.id, dataset_hash)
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
    return UploadFileResponse(file=source_file, events=persisted_events, coverage=coverage)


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
