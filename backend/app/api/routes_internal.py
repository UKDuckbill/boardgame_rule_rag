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
    """Broadcast progressive chunk or terminal AnswerPayload to connected SSE listeners."""
    if body.query_id != query_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Path query_id does not match payload query_id",
        )
    await container.broker.publish_chunk(body)
    return InternalAck(ok=True, query_id=query_id, is_final=body.is_final)


@router.post("/{query_id}/complete", response_model=InternalAck)
async def complete_internal_query(
    query_id: SafeQueryId,
    body: AnswerPayload,
    container: ContainerDep,
) -> InternalAck:
    """Broadcast terminal AnswerPayload after worker commits queue outbox state."""
    if body.query_id != query_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Path query_id does not match payload query_id",
        )
    await container.broker.publish_complete(body)
    return InternalAck(ok=True, query_id=query_id, is_final=True)
