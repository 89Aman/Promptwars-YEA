"""SSE streaming Q&A route backed by deterministic BM25 retrieval."""

import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.ai.verifier import verify_qa_citations
from app.analytics.profiler import build_coverage_report
from app.analytics.retriever import retrieve_relevant_events
from app.api.deps import (
    CurrentUserDep,
    RepoDep,
    SettingsDep,
    SynthesizerDep,
    get_owned_workspace,
    rate_limit_dependency,
)

router = APIRouter(prefix="/workspaces/{workspace_id}/qa", tags=["qa"])

_qa_rate_limit = rate_limit_dependency(max_requests=40, window_seconds=60)


class QARequest(BaseModel):
    """User question payload for streaming timeline Q&A."""

    question: str = Field(min_length=1, max_length=2000)


def _sse_frame(payload: dict[str, object]) -> str:
    return f"data: {json.dumps(payload)}\n\n"


@router.post("/stream", dependencies=[Depends(_qa_rate_limit)])
async def stream_qa(
    workspace_id: str,
    payload: QARequest,
    user: CurrentUserDep,
    repo: RepoDep,
    settings: SettingsDep,
    synthesizer: SynthesizerDep,
) -> StreamingResponse:
    """Stream grounded Q&A response over SSE with retrieval, token, done, and error events."""
    workspace = await get_owned_workspace(workspace_id, user, repo)
    question = payload.question.strip()
    if not question:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Question cannot be empty.",
        )

    events = await repo.list_events(workspace.id)
    coverage = build_coverage_report(workspace.id, workspace.year, events)
    retrieved_events, thin_evidence = retrieve_relevant_events(question, events, top_k=18)

    await repo.add_qa_message(
        workspace_id=workspace.id,
        role="user",
        content=question,
        cited_event_ids=[],
        thin_evidence=False,
    )

    async def event_generator() -> AsyncIterator[str]:
        yield _sse_frame(
            {
                "type": "retrieval",
                "event_ids": [ev.short_id for ev in retrieved_events],
                "events": [
                    {
                        "id": ev.id,
                        "short_id": ev.short_id,
                        "event_date": ev.event_date,
                        "title": ev.title,
                        "source_type": ev.source_type,
                    }
                    for ev in retrieved_events
                ],
                "thin_evidence": thin_evidence,
            }
        )

        chunks: list[str] = []
        try:
            async for chunk in synthesizer.stream_qa(
                question=question,
                retrieved_events=retrieved_events,
                coverage=coverage,
                thin_evidence=thin_evidence,
            ):
                chunks.append(chunk)
                yield _sse_frame({"type": "token", "text": chunk})

            raw_answer = "".join(chunks)
            cleaned_answer, verified_short_ids = verify_qa_citations(raw_answer, events)
            saved_msg = await repo.add_qa_message(
                workspace_id=workspace.id,
                role="assistant",
                content=cleaned_answer,
                cited_event_ids=verified_short_ids,
                thin_evidence=thin_evidence,
            )
            await repo.log_audit(
                user_id=user.id,
                workspace_id=workspace.id,
                event_type="qa_stream",
                model_id=settings.model_garden_qa_model,
                metadata={
                    "retrieved_count": len(retrieved_events),
                    "cited_count": len(verified_short_ids),
                    "thin_evidence": thin_evidence,
                },
            )
            yield _sse_frame(
                {
                    "type": "done",
                    "message": saved_msg.model_dump(),
                    "cited_event_ids": verified_short_ids,
                    "thin_evidence": thin_evidence,
                }
            )
        except Exception as exc:
            yield _sse_frame({"type": "error", "detail": str(exc)})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
