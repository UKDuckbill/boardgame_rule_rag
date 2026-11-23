from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi import Path as ApiPath

from app.api.dependencies import ContainerDep, verify_internal_token
from app.schemas.qa import AnswerPayload, InternalAck, StreamChunkPayload

router = APIRouter(
    prefix="/api/v1/internal/qa",
    tags=["internal"],
    dependencies=[Depends(verify_internal_token)],
)
SafeQueryId = Annotated[str, ApiPath(pattern=r"^[A-Za-z0-9_-]{1,128}$")]


@router.post("/{query_id}/stream", response_model=InternalAck)
async def push_internal_stream_chunk(
    query_id: SafeQueryId,
    body: StreamChunkPayload,
    container: ContainerDep,
) -> InternalAck:
    """Receive progressive chunk or terminal AnswerPayload from local watcher/subagent."""
    if body.query_id != query_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Path query_id does not match payload query_id",
        )
    if body.is_final and body.answer is not None:
        container.queue.complete_query(body.answer)
        if not body.answer.judge_passed:
            container.queue.quarantine_review(
                query_id=query_id,
                reason="; ".join(body.answer.judge_reasons) or "judge_failed",
                answer=body.answer,
            )
    await container.broker.publish_chunk(body)
    return InternalAck(ok=True, query_id=query_id, is_final=body.is_final)


@router.post("/{query_id}/complete", response_model=InternalAck)
async def complete_internal_query(
    query_id: SafeQueryId,
    body: AnswerPayload,
    container: ContainerDep,
) -> InternalAck:
    """Single-shot completion callback for subagents that write outbox directly."""
    if body.query_id != query_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Path query_id does not match payload query_id",
        )
    container.queue.complete_query(body)
    if not body.judge_passed:
        container.queue.quarantine_review(
            query_id=query_id,
            reason="; ".join(body.judge_reasons) or "judge_failed",
            answer=body,
        )
    await container.broker.publish_complete(body)
    return InternalAck(ok=True, query_id=query_id, is_final=True)
