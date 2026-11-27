import asyncio
from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, status
from fastapi import Path as ApiPath
from pydantic import BaseModel

from app.agent.queue import validate_safe_id
from app.api.dependencies import ContainerDep, verify_internal_token
from app.api.routes_rulebooks import promote_calibrated_upload
from app.schemas.qa import (
    AnswerPayload,
    InternalAck,
    StreamChunkPayload,
    sanitize_answer_for_client,
)
from app.schemas.recipe import RulebookJobStatusResponse

router = APIRouter(
    prefix="/api/v1/internal/qa",
    tags=["internal"],
    dependencies=[Depends(verify_internal_token)],
)
rulebooks_internal_router = APIRouter(
    prefix="/api/v1/internal/rulebooks",
    tags=["internal"],
    dependencies=[Depends(verify_internal_token)],
)
SafeQueryId = Annotated[str, ApiPath(pattern=r"^[A-Za-z0-9_-]{1,128}$")]


class InternalFailRequest(BaseModel):
    """Optional metadata identifying Judge rejection vs generic worker failure."""

    judge_fail: bool = False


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
    publish_body = body
    if body.is_final and body.answer is not None:
        safe_answer = sanitize_answer_for_client(body.answer)
        if safe_answer is not body.answer:
            publish_body = body.model_copy(update={"answer": safe_answer, "delta": ""})
        if body.answer.judge_passed:
            await asyncio.to_thread(
                container.accounts.commit_reservation,
                kind="qa",
                resource_id=query_id,
            )
        else:
            await asyncio.to_thread(
                container.accounts.refund_reservation,
                kind="qa",
                resource_id=query_id,
                judge_fail=True,
            )
    await container.broker.publish_chunk(publish_body)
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
    if body.judge_passed:
        await asyncio.to_thread(
            container.accounts.commit_reservation,
            kind="qa",
            resource_id=query_id,
        )
    else:
        await asyncio.to_thread(
            container.accounts.refund_reservation,
            kind="qa",
            resource_id=query_id,
            judge_fail=True,
        )
    await container.broker.publish_complete(sanitize_answer_for_client(body))
    return InternalAck(ok=True, query_id=query_id, is_final=True)


@router.post("/{query_id}/fail", response_model=InternalAck)
async def fail_internal_query(
    query_id: SafeQueryId,
    container: ContainerDep,
    body: Annotated[InternalFailRequest | None, Body()] = None,
) -> InternalAck:
    """Refund reserved KST daily quota when worker processing errors out."""
    await asyncio.to_thread(
        container.accounts.refund_reservation,
        kind="qa",
        resource_id=query_id,
        judge_fail=bool(body and body.judge_fail),
    )
    return InternalAck(ok=True, query_id=query_id, is_final=True)


@rulebooks_internal_router.post("/{game_id}/complete", response_model=RulebookJobStatusResponse)
async def complete_internal_rulebook_calibration(
    game_id: SafeQueryId,
    container: ContainerDep,
) -> RulebookJobStatusResponse:
    """Hot-load a subagent-calibrated upload recipe + ontology into live app state."""
    safe_id = validate_safe_id(game_id, field_name="game_id")
    res = await promote_calibrated_upload(container, safe_id)
    if res.status == "not_found":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No upload job found for game_id='{safe_id}'",
        )
    if res.status == "calibrated":
        await asyncio.to_thread(
            container.accounts.commit_reservation,
            kind="upload",
            resource_id=safe_id,
        )
    return res


@rulebooks_internal_router.post("/{game_id}/fail")
async def fail_internal_rulebook_upload(
    game_id: SafeQueryId,
    container: ContainerDep,
) -> dict[str, object]:
    """Refund reserved daily upload quota when ingestion fails or non-rulebook is rejected."""
    safe_id = validate_safe_id(game_id, field_name="game_id")
    refunded = await asyncio.to_thread(
        container.accounts.refund_reservation,
        kind="upload",
        resource_id=safe_id,
    )
    return {"ok": True, "game_id": safe_id, "refunded": refunded}
