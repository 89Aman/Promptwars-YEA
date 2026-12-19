"""Workspace management, state retrieval, and demo reset routes."""

from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.analytics.profiler import build_coverage_report
from app.api.deps import (
    CurrentUserDep,
    NonGuestUserDep,
    RepoDep,
    SettingsDep,
    get_owned_workspace,
)
from app.auth.seed_demo import DemoPreset, reset_demo_workspace
from app.models.analysis import Insight, QAMessage, UserOverride
from app.models.auth import WorkspaceSummary
from app.models.plan import YearAheadPlan
from app.models.story import ShareableStory
from app.models.timeline import CoverageReport, SourceFile, TimelineEvent

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


class CreateWorkspaceRequest(BaseModel):
    """Payload to create a new personal or team workspace."""

    name: str = Field(min_length=1, max_length=120)
    workspace_type: Literal["personal", "team"]
    year: int = Field(default=2026, ge=2000, le=2100)


class DemoResetResponse(BaseModel):
    """Workspace state returned after resetting a demo preset."""

    workspace: WorkspaceSummary
    files: list[SourceFile]
    events: list[TimelineEvent]
    insights: list[Insight]


class WorkspaceStateResponse(BaseModel):
    """Full workspace snapshot hydrated on page load."""

    workspace: WorkspaceSummary
    files: list[SourceFile]
    events: list[TimelineEvent]
    coverage: CoverageReport
    insights: list[Insight]
    overrides: list[UserOverride]
    qa_messages: list[QAMessage]
    plan: YearAheadPlan | None
    stories: list[ShareableStory]


@router.post("", response_model=WorkspaceSummary, status_code=status.HTTP_201_CREATED)
async def create_workspace(
    payload: CreateWorkspaceRequest,
    user: NonGuestUserDep,
    repo: RepoDep,
) -> WorkspaceSummary:
    """Create a new workspace owned by the authenticated non-guest user."""
    workspace = await repo.create_workspace(
        owner_user_id=user.id,
        name=payload.name.strip(),
        workspace_type=payload.workspace_type,
        year=payload.year,
        is_demo=False,
    )
    await repo.log_audit(
        user_id=user.id,
        workspace_id=workspace.id,
        event_type="workspace_created",
        metadata={"workspace_type": workspace.workspace_type, "year": workspace.year},
    )
    return workspace


@router.post("/demo/{preset}/reset", response_model=DemoResetResponse)
async def reset_demo(
    preset: DemoPreset,
    user: CurrentUserDep,
    repo: RepoDep,
    settings: SettingsDep,
) -> DemoResetResponse:
    """Restore a seeded demo workspace to its initial state."""
    if not settings.auth_demo_mode:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo reset is disabled when AUTH_DEMO_MODE is false.",
        )

    workspace, files, events, insights = await reset_demo_workspace(
        repo=repo,
        settings=settings,
        preset=preset,
        owner_user_id=user.id,
    )
    await repo.log_audit(
        user_id=user.id,
        workspace_id=workspace.id,
        event_type="demo_reset",
        metadata={"preset": preset, "event_count": len(events)},
    )
    return DemoResetResponse(
        workspace=workspace,
        files=files,
        events=events,
        insights=insights,
    )


@router.get("/{workspace_id}/state", response_model=WorkspaceStateResponse)
async def get_workspace_state(
    workspace_id: str,
    user: CurrentUserDep,
    repo: RepoDep,
) -> WorkspaceStateResponse:
    """Return full workspace state including files, events, coverage, insights, and history."""
    workspace = await get_owned_workspace(workspace_id, user, repo)
    files = await repo.list_files(workspace.id)
    events = await repo.list_events(workspace.id)
    coverage = build_coverage_report(workspace.id, workspace.year, events)
    insights = await repo.list_insights(workspace.id)
    overrides = await repo.list_overrides(workspace.id)
    qa_messages = await repo.list_qa_messages(workspace.id)
    plan = await repo.get_latest_plan(workspace.id)
    stories = await repo.list_stories(workspace.id)

    return WorkspaceStateResponse(
        workspace=workspace,
        files=files,
        events=events,
        coverage=coverage,
        insights=insights,
        overrides=overrides,
        qa_messages=qa_messages,
        plan=plan,
        stories=stories,
    )
