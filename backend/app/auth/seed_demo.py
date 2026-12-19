"""Idempotent demo account seeding, reset, and guest sandbox cloning."""

import hashlib
import secrets
from typing import Literal

from app.auth.security import hash_password
from app.config import Settings
from app.demo_data import load_demo_files
from app.models.analysis import Insight
from app.models.auth import UserPublic, WorkspaceSummary
from app.models.timeline import FileExt, SourceFile, SourceType, TimelineEvent
from app.parsers.base import parse_file_bytes
from app.storage.factory import AnyRepository

DemoPreset = Literal["personal_2026", "team_2026"]

PERSONAL_DEMO_EMAIL = "evaluator.personal@noventra.local"
PERSONAL_DEMO_PASSWORD = "DemoReview!2026"
TEAM_DEMO_EMAIL = "evaluator.team@noventra.local"
TEAM_DEMO_PASSWORD = "TeamRetro!2026"
GUEST_DEMO_EMAIL = "guest@noventra.local"

_PRESET_META: dict[DemoPreset, tuple[str, Literal["personal", "team"], int, list[str]]] = {
    "personal_2026": (
        "2026 Personal Year in Review (Demo)",
        "personal",
        2026,
        ["medical", "salary", "divorce"],
    ),
    "team_2026": (
        "2026 Platform Team Retro (Demo)",
        "team",
        2026,
        ["compensation", "pip", "medical"],
    ),
}


def _file_ext_for(filename: str) -> FileExt:
    lower = filename.lower()
    if lower.endswith(".csv"):
        return ".csv"
    if lower.endswith(".ics"):
        return ".ics"
    if lower.endswith(".md"):
        return ".md"
    if lower.endswith(".json"):
        return ".json"
    return ".txt"


async def _populate_preset_workspace(
    repo: AnyRepository,
    settings: Settings,
    workspace: WorkspaceSummary,
    preset: DemoPreset,
) -> tuple[list[SourceFile], list[TimelineEvent], list[Insight]]:
    """Ingest real demo source files and compute dataset hash.

    Insights are intentionally left empty until live Vertex Gemini 3.5 synthesis
    runs via POST /api/v1/workspaces/{id}/synthesize (zero mocked insights).
    """
    del settings
    _, _, _, default_keywords = _PRESET_META[preset]
    await repo.update_private_keywords(workspace.id, default_keywords)

    demo_files: list[tuple[str, SourceType, bytes]] = load_demo_files(preset)
    source_files: list[SourceFile] = []
    all_events: list[TimelineEvent] = []

    for filename, source_type, raw_bytes in demo_files:
        parsed_events = parse_file_bytes(filename, raw_bytes, source_type_override=source_type)
        content_sha256 = hashlib.sha256(raw_bytes).hexdigest()
        source_file, persisted_events = await repo.add_source_file_with_events(
            workspace_id=workspace.id,
            filename=filename,
            file_ext=_file_ext_for(filename),
            source_type=source_type,
            size_bytes=len(raw_bytes),
            content_sha256=content_sha256,
            events=parsed_events,
            is_private=False,
        )
        source_files.append(source_file)
        all_events.extend(persisted_events)

    dataset_hash = await repo.compute_dataset_hash(workspace.id)
    await repo.update_dataset_hash(workspace.id, dataset_hash)
    saved_insights = await repo.list_insights(workspace.id)
    return source_files, all_events, saved_insights


async def ensure_demo_user(
    repo: AnyRepository,
    email: str,
    display_name: str,
    role: Literal["evaluator", "member", "guest"],
    password: str,
) -> UserPublic:
    """Create a demo account if absent, otherwise return the existing user."""
    existing = await repo.get_user_by_email(email)
    if existing is not None:
        return UserPublic(
            id=existing.id,
            email=existing.email,
            display_name=existing.display_name,
            role=existing.role,
            is_demo_account=existing.is_demo_account,
        )
    return await repo.create_user(
        email=email,
        display_name=display_name,
        role=role,
        password_hash=hash_password(password),
        is_demo_account=True,
    )


async def seed_demo_data(repo: AnyRepository, settings: Settings) -> None:
    """Idempotently seed evaluator accounts and demo workspaces when AUTH_DEMO_MODE=true."""
    if not settings.auth_demo_mode:
        return

    personal_user = await ensure_demo_user(
        repo,
        email=PERSONAL_DEMO_EMAIL,
        display_name="Alex Rivera (Evaluator)",
        role="evaluator",
        password=PERSONAL_DEMO_PASSWORD,
    )
    team_user = await ensure_demo_user(
        repo,
        email=TEAM_DEMO_EMAIL,
        display_name="Jordan Chen (Team Lead)",
        role="evaluator",
        password=TEAM_DEMO_PASSWORD,
    )
    await ensure_demo_user(
        repo,
        email=GUEST_DEMO_EMAIL,
        display_name="Guest Evaluator",
        role="guest",
        password=secrets.token_urlsafe(32),
    )

    await _ensure_seeded_workspace(repo, settings, personal_user.id, "personal_2026")
    await _ensure_seeded_workspace(repo, settings, team_user.id, "team_2026")


async def _ensure_seeded_workspace(
    repo: AnyRepository,
    settings: Settings,
    owner_user_id: str,
    preset: DemoPreset,
) -> WorkspaceSummary:
    name, ws_type, year, _ = _PRESET_META[preset]
    existing_workspaces = await repo.list_workspaces_for_user(owner_user_id)
    for ws in existing_workspaces:
        if ws.is_demo and ws.workspace_type == ws_type:
            if ws.event_count > 0:
                return ws
            await _populate_preset_workspace(repo, settings, ws, preset)
            refreshed = await repo.get_workspace_by_id(ws.id)
            return refreshed if refreshed is not None else ws

    ws = await repo.create_workspace(
        owner_user_id=owner_user_id,
        name=name,
        workspace_type=ws_type,
        year=year,
        is_demo=True,
    )
    await _populate_preset_workspace(repo, settings, ws, preset)
    refreshed = await repo.get_workspace_by_id(ws.id)
    return refreshed if refreshed is not None else ws


async def reset_demo_workspace(
    repo: AnyRepository,
    settings: Settings,
    preset: DemoPreset,
    owner_user_id: str,
) -> tuple[WorkspaceSummary, list[SourceFile], list[TimelineEvent], list[Insight]]:
    """Restore a demo workspace for owner_user_id back to its clean seeded state."""
    name, ws_type, year, _ = _PRESET_META[preset]
    existing_workspaces = await repo.list_workspaces_for_user(owner_user_id)
    target: WorkspaceSummary | None = None
    for ws in existing_workspaces:
        if ws.is_demo and ws.workspace_type == ws_type:
            target = ws
            break

    if target is None:
        target = await repo.create_workspace(
            owner_user_id=owner_user_id,
            name=name,
            workspace_type=ws_type,
            year=year,
            is_demo=True,
        )
    else:
        await repo.delete_workspace_content(target.id)

    files, events, insights = await _populate_preset_workspace(repo, settings, target, preset)
    refreshed = await repo.get_workspace_by_id(target.id)
    final_ws = refreshed if refreshed is not None else target
    return final_ws, files, events, insights


async def clone_guest_sandbox(
    repo: AnyRepository,
    settings: Settings,
    guest_user_id: str,
) -> WorkspaceSummary:
    """Create an isolated ephemeral sandbox workspace cloned from personal_2026."""
    _, ws_type, year, _ = _PRESET_META["personal_2026"]
    sandbox = await repo.create_workspace(
        owner_user_id=guest_user_id,
        name=f"Guest Sandbox ({year} Personal Demo)",
        workspace_type=ws_type,
        year=year,
        is_demo=True,
    )
    await _populate_preset_workspace(repo, settings, sandbox, "personal_2026")
    refreshed = await repo.get_workspace_by_id(sandbox.id)
    return refreshed if refreshed is not None else sandbox
