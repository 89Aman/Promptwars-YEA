"""Year-Ahead Plan generation and editing route."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.analytics.profiler import build_coverage_report
from app.api.deps import (
    CurrentUserDep,
    RepoDep,
    SettingsDep,
    SynthesizerDep,
    get_owned_workspace,
    rate_limit_dependency,
)
from app.models.plan import YearAheadPlan, YearAheadPlanData

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["plan"])

_plan_rate_limit = rate_limit_dependency(max_requests=30, window_seconds=60)


class PlanRequest(BaseModel):
    """Payload to generate a new plan or save an edited YearAheadPlanData."""

    target_year: int = Field(default=2027, ge=2025, le=2100)
    plan: YearAheadPlanData | None = None


def _collect_linked_insight_ids(plan_data: YearAheadPlanData) -> list[str]:
    linked: list[str] = []
    seen: set[str] = set()
    for item_q in plan_data.quarterly_focus:
        for iid in item_q.linked_insight_ids:
            if iid not in seen:
                seen.add(iid)
                linked.append(iid)
    for item_h in plan_data.habit_rules:
        for iid in item_h.linked_insight_ids:
            if iid not in seen:
                seen.add(iid)
                linked.append(iid)
    for item_g in plan_data.guardrails:
        for iid in item_g.linked_insight_ids:
            if iid not in seen:
                seen.add(iid)
                linked.append(iid)
    return linked


@router.post(
    "/plan",
    response_model=YearAheadPlan,
    dependencies=[Depends(_plan_rate_limit)],
)
async def create_or_update_plan(
    workspace_id: str,
    payload: PlanRequest,
    user: CurrentUserDep,
    repo: RepoDep,
    settings: SettingsDep,
    synthesizer: SynthesizerDep,
) -> YearAheadPlan:
    """Generate a Year-Ahead Plan from confirmed insights or persist user edits."""
    workspace = await get_owned_workspace(workspace_id, user, repo)
    dataset_hash = await repo.compute_dataset_hash(workspace.id)

    if payload.plan is not None:
        plan_data = payload.plan
        event_type = "plan_updated"
        model_id: str | None = None
    else:
        events = await repo.list_events(workspace.id)
        insights = await repo.list_insights(workspace.id)
        overrides = await repo.list_overrides(workspace.id)
        coverage = build_coverage_report(workspace.id, workspace.year, events)
        plan_data = await synthesizer.generate_plan(
            workspace_id=workspace.id,
            target_year=payload.target_year,
            insights=insights,
            overrides=overrides,
            coverage=coverage,
            dataset_hash=dataset_hash,
        )
        event_type = "plan_generated"
        model_id = settings.model_garden_synthesis_model

    linked_ids = _collect_linked_insight_ids(plan_data)
    saved_plan = await repo.upsert_plan(
        workspace_id=workspace.id,
        target_year=payload.target_year,
        plan=plan_data,
        linked_insight_ids=linked_ids,
        dataset_hash=dataset_hash,
    )
    await repo.log_audit(
        user_id=user.id,
        workspace_id=workspace.id,
        event_type=event_type,
        model_id=model_id,
        metadata={
            "target_year": payload.target_year,
            "linked_insight_count": len(linked_ids),
        },
    )
    return saved_plan
