"""Synthesis and interactive insight challenge/reshape routes."""

from fastapi import APIRouter, Depends, HTTPException, status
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
from app.models.analysis import Insight, OverrideAction, SynthesisResult, UserOverride

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["analyze"])

_ai_rate_limit = rate_limit_dependency(max_requests=30, window_seconds=60)


class SynthesizeRequest(BaseModel):
    """Options for running grounded Year-in-Review synthesis."""

    force: bool = False


class ChallengeInsightRequest(BaseModel):
    """User override submission for challenging, dismissing, or restoring an insight."""

    action: OverrideAction
    user_feedback: str = Field(default="", max_length=2000)


class ChallengeInsightResponse(BaseModel):
    """Updated insight and persisted UserOverride audit record."""

    insight: Insight
    override: UserOverride


@router.post(
    "/synthesize",
    response_model=SynthesisResult,
    dependencies=[Depends(_ai_rate_limit)],
)
async def synthesize_workspace(
    workspace_id: str,
    payload: SynthesizeRequest,
    user: CurrentUserDep,
    repo: RepoDep,
    settings: SettingsDep,
    synthesizer: SynthesizerDep,
) -> SynthesisResult:
    """Run grounded Gemini 3.5 synthesis (serves cached results when dataset_hash matches)."""
    workspace = await get_owned_workspace(workspace_id, user, repo)
    events = await repo.list_events(workspace.id)
    if not events:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Workspace has no timeline events to synthesize.",
        )

    dataset_hash = await repo.compute_dataset_hash(workspace.id)
    existing_insights = await repo.list_insights(workspace.id)
    coverage = build_coverage_report(workspace.id, workspace.year, events)

    if (
        not payload.force
        and existing_insights
        and workspace.dataset_hash == dataset_hash
        and all(ins.dataset_hash == dataset_hash for ins in existing_insights)
    ):
        summary = (
            f"Cached analysis across {coverage.rollups.total_events} events "
            f"({len(coverage.low_coverage_months)} low-coverage months)."
        )
        return SynthesisResult(
            workspace_id=workspace.id,
            dataset_hash=dataset_hash,
            cached=True,
            insights=existing_insights,
            coverage_summary=summary,
            verification_warnings=[],
        )

    overrides = await repo.list_overrides(workspace.id)
    insights, coverage_summary, warnings = await synthesizer.synthesize(
        workspace_id=workspace.id,
        events=events,
        coverage=coverage,
        overrides=overrides,
        dataset_hash=dataset_hash,
    )
    saved_insights = await repo.replace_insights(workspace.id, insights, dataset_hash)
    await repo.update_dataset_hash(workspace.id, dataset_hash)
    await repo.log_audit(
        user_id=user.id,
        workspace_id=workspace.id,
        event_type="synthesize",
        model_id=settings.model_garden_synthesis_model,
        metadata={
            "insight_count": len(saved_insights),
            "warning_count": len(warnings),
            "force": payload.force,
        },
    )
    return SynthesisResult(
        workspace_id=workspace.id,
        dataset_hash=dataset_hash,
        cached=False,
        insights=saved_insights,
        coverage_summary=coverage_summary,
        verification_warnings=warnings,
    )


@router.post(
    "/insights/{insight_id}/challenge",
    response_model=ChallengeInsightResponse,
    dependencies=[Depends(_ai_rate_limit)],
)
async def challenge_insight(
    workspace_id: str,
    insight_id: str,
    payload: ChallengeInsightRequest,
    user: CurrentUserDep,
    repo: RepoDep,
    settings: SettingsDep,
    synthesizer: SynthesizerDep,
) -> ChallengeInsightResponse:
    """Apply a reshape, dismiss, or restore override to a synthesized insight."""
    workspace = await get_owned_workspace(workspace_id, user, repo)
    insight = await repo.get_insight(workspace.id, insight_id)
    if insight is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Insight not found.",
        )

    events = await repo.list_events(workspace.id)
    feedback = payload.user_feedback.strip()

    updated_insight: Insight | None
    if payload.action == "reshape":
        if not feedback:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Please provide corrective feedback when reshaping an insight.",
            )
        prelim_hash = await repo.compute_dataset_hash(workspace.id)
        reshaped = await synthesizer.reshape_insight(
            insight=insight,
            user_feedback=feedback,
            events=events,
            dataset_hash=prelim_hash,
        )
        updated_insight = await repo.update_insight(
            workspace.id,
            insight.id,
            title=reshaped.title,
            claim=reshaped.claim,
            original_claim=reshaped.original_claim,
            confidence=reshaped.confidence,
            thin_evidence_note=reshaped.thin_evidence_note,
            status=reshaped.status,
            citations=reshaped.citations,
            dataset_hash=reshaped.dataset_hash,
        )
    elif payload.action == "dismiss":
        updated_insight = await repo.update_insight(
            workspace.id,
            insight.id,
            status="dismissed",
        )
    else:  # restore
        restored_claim = insight.original_claim if insight.original_claim else insight.claim
        updated_insight = await repo.update_insight(
            workspace.id,
            insight.id,
            claim=restored_claim,
            status="active",
        )

    if updated_insight is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Insight not found.",
        )

    override = await repo.create_override(
        workspace_id=workspace.id,
        insight_id=insight.id,
        action=payload.action,
        user_feedback=feedback or f"Action: {payload.action}",
    )

    new_hash = await repo.compute_dataset_hash(workspace.id)
    await repo.update_dataset_hash(workspace.id, new_hash)
    await repo.log_audit(
        user_id=user.id,
        workspace_id=workspace.id,
        event_type="override_applied",
        model_id=settings.model_garden_synthesis_model if payload.action == "reshape" else None,
        metadata={"insight_id": insight.id, "action": payload.action},
    )
    return ChallengeInsightResponse(insight=updated_insight, override=override)
