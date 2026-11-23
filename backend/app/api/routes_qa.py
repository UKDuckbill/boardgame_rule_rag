import asyncio
import json
import logging
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request, status
from fastapi import Path as ApiPath
from fastapi.responses import StreamingResponse

from app.api.dependencies import ContainerDep
from app.schemas.qa import (
    AnswerPayload,
    AskQuestionRequest,
    AskQuestionResponse,
    FeedbackPayload,
    FeedbackResponse,
    QueryPayload,
)

router = APIRouter(prefix="/api/v1/qa", tags=["qa"])
logger = logging.getLogger(__name__)
SafeQueryId = Annotated[str, ApiPath(pattern=r"^[A-Za-z0-9_-]{1,128}$")]


def _format_sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/ask", response_model=AskQuestionResponse, status_code=status.HTTP_202_ACCEPTED)
async def ask_question(
    request: Request,
    body: AskQuestionRequest,
    container: ContainerDep,
) -> AskQuestionResponse:
    """Enqueue structured Q&A request atomically into data/queue/inbox/."""
    client_host = request.client.host if request.client else "unknown"
    container.limiter.check_or_raise(
        key=f"qa:{client_host}",
        limit=container.settings.rate_limit_qa_per_minute,
    )
    recipe = container.recipes.get(body.game_id)
    if recipe is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown game_id='{body.game_id}'",
        )
    if body.player_count not in recipe.supported_player_counts:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Unsupported player_count={body.player_count} for game_id='{body.game_id}'. "
                f"Supported: {recipe.supported_player_counts}"
            ),
        )

    query_id = uuid.uuid4().hex
    payload = QueryPayload(
        query_id=query_id,
        created_at=datetime.now(UTC),
        game_id=body.game_id,
        player_count=body.player_count,
        slide_id=body.slide_id,
        linked_node_ids=body.linked_node_ids,
        density_mode=body.density_mode,
        locale=body.locale,
        player_profile=body.player_profile,
        question=body.question,
        recent_history=body.recent_history,
    )
    await asyncio.to_thread(container.queue.enqueue_query, payload)
    return AskQuestionResponse(
        query_id=query_id,
        status="queued",
        stream_url=f"/api/v1/qa/{query_id}/stream",
    )


@router.get("/{query_id}/stream")
async def stream_answer(
    query_id: SafeQueryId,
    container: ContainerDep,
) -> StreamingResponse:
    """Stream progressive Q&A chunks and final AnswerPayload via Server-Sent Events."""
    existing = container.broker.get_final_answer(query_id) or await asyncio.to_thread(
        container.queue.get_outbox_answer, query_id
    )
    if existing is not None:

        async def _completed_stream() -> AsyncGenerator[str, None]:
            yield _format_sse("complete", existing.model_dump(mode="json"))

        return StreamingResponse(_completed_stream(), media_type="text/event-stream")

    sub_queue = container.broker.subscribe(query_id)
    timeout_seconds = container.settings.qa_stream_timeout_seconds

    async def _event_generator() -> AsyncGenerator[str, None]:
        try:
            while True:
                try:
                    chunk = await asyncio.wait_for(sub_queue.get(), timeout=timeout_seconds)
                except TimeoutError:
                    yield _format_sse(
                        "timeout",
                        {
                            "query_id": query_id,
                            "detail": "Subagent/worker response timed out.",
                        },
                    )
                    break

                if chunk.is_final:
                    if chunk.answer is not None:
                        yield _format_sse("complete", chunk.answer.model_dump(mode="json"))
                    else:
                        yield _format_sse(
                            "timeout",
                            {
                                "query_id": query_id,
                                "detail": "Worker terminated stream without final answer payload.",
                            },
                        )
                    break
                yield _format_sse(
                    "chunk",
                    {
                        "query_id": chunk.query_id,
                        "seq": chunk.seq,
                        "delta": chunk.delta,
                    },
                )
        finally:
            container.broker.unsubscribe(query_id, sub_queue)

    return StreamingResponse(_event_generator(), media_type="text/event-stream")


@router.get("/{query_id}", response_model=AnswerPayload)
async def get_answer(
    query_id: SafeQueryId,
    container: ContainerDep,
) -> AnswerPayload:
    """Fetch finalized answer from memory broker or outbox/."""
    answer = container.broker.get_final_answer(query_id) or await asyncio.to_thread(
        container.queue.get_outbox_answer, query_id
    )
    if answer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Answer not yet available for query_id='{query_id}'",
        )
    return answer


@router.post("/{query_id}/feedback", response_model=FeedbackResponse)
async def submit_feedback(
    query_id: SafeQueryId,
    body: FeedbackPayload,
    container: ContainerDep,
) -> FeedbackResponse:
    """Record thumbs up/down feedback into cache_candidates/ or review_queue/."""
    answer = container.broker.get_final_answer(query_id) or await asyncio.to_thread(
        container.queue.get_outbox_answer, query_id
    )
    if answer is None and not await asyncio.to_thread(container.queue.query_exists, query_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown query_id='{query_id}'",
        )

    if body.rating == "down":
        await asyncio.to_thread(
            container.queue.quarantine_review,
            query_id,
            body.comment or "user_negative_feedback",
            answer,
            body,
            "feedback",
        )
        routed_to = "review_queue"
    else:
        await asyncio.to_thread(container.queue.record_cache_candidate, query_id, body)
        routed_to = "cache_candidate"

    if answer is not None:
        try:
            await asyncio.to_thread(
                container.graph_repo.record_feedback,
                query_id,
                answer.game_id,
                body.rating,
                answer.judge_passed,
                body.comment,
            )
        except Exception:
            # Keep filesystem feedback durability intact even if Postgres telemetry fails
            logger.warning("Failed to record Postgres feedback for query_id=%s", query_id)

    return FeedbackResponse(query_id=query_id, recorded=True, routed_to=routed_to)
