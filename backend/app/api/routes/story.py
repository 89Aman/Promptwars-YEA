"""Privacy-gated shareable story generation route."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import (
    CurrentUserDep,
    RepoDep,
    SettingsDep,
    SynthesizerDep,
    get_owned_workspace,
    rate_limit_dependency,
)
from app.models.story import ShareableStory, StoryTone

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["story"])

_story_rate_limit = rate_limit_dependency(max_requests=25, window_seconds=60)


class StoryRequest(BaseModel):
    """Tone selection for generating a privacy-filtered shareable story."""

    tone: StoryTone = "personal"


@router.post(
    "/story",
    response_model=ShareableStory,
    dependencies=[Depends(_story_rate_limit)],
)
async def generate_story(
    workspace_id: str,
    payload: StoryRequest,
    user: CurrentUserDep,
    repo: RepoDep,
    settings: SettingsDep,
    synthesizer: SynthesizerDep,
) -> ShareableStory:
    """Run deterministic Privacy Gate and generate a redacted shareable story."""
    workspace = await get_owned_workspace(workspace_id, user, repo)
    files = await repo.list_files(workspace.id)
    events = await repo.list_events(workspace.id)
    insights = await repo.list_insights(workspace.id)
    private_file_ids = {f.id for f in files if f.is_private}

    title, markdown_body, privacy_audit = await synthesizer.generate_story(
        tone=payload.tone,
        year=workspace.year,
        events=events,
        insights=insights,
        private_keywords=workspace.private_keywords,
        private_file_ids=private_file_ids,
    )
    saved_story = await repo.add_story(
        workspace_id=workspace.id,
        tone=payload.tone,
        title=title,
        markdown_body=markdown_body,
        privacy_audit=privacy_audit,
    )
    await repo.log_audit(
        user_id=user.id,
        workspace_id=workspace.id,
        event_type="story_export",
        model_id=settings.model_garden_synthesis_model,
        metadata={
            "tone": payload.tone,
            "excluded_events": privacy_audit.excluded_events,
            "excluded_insights": privacy_audit.excluded_insights,
            "leaks_detected": privacy_audit.leaks_detected,
        },
    )
    return saved_story
