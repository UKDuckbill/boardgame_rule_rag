import asyncio
import json
import logging
import re
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi import Path as ApiPath
from fastapi.responses import StreamingResponse

from app.api.dependencies import ContainerDep, OptionalUserDep
from app.core.accounts import QuotaExceededError
from app.schemas.auth import UserProfile
from app.schemas.qa import (
    AnswerPayload,
    AskQuestionRequest,
    AskQuestionResponse,
    FeedbackPayload,
    FeedbackResponse,
    QueryPayload,
    sanitize_answer_for_client,
)

router = APIRouter(prefix="/api/v1/qa", tags=["qa"])
logger = logging.getLogger(__name__)
SafeQueryId = Annotated[str, ApiPath(pattern=r"^[A-Za-z0-9_-]{1,128}$")]

_FOLLOWUP_PLAYER_MOD_RE = re.compile(
    r"^\s*(?:그러면|그럼|혹시|만약)?\s*(\d+)\s*(?:인|명)(?:\s*(?:일\s*때|에서|이면|이라면|경우))?(?:\s*(?:은|는|도))?\s*\??\s*$"
)
_FOLLOWUP_EXP_MOD_RE = re.compile(
    r"^\s*(?:그러면|그럼|혹시|만약)?\s*확장(?:판)?(?:\s*을|\s*를|\s*도)?\s*(?:넣으면|포함하면|추가하면|쓰면)(?:\s*(?:어떻게|달라지나요|바뀌나요))?\s*\??\s*$"
)


def _rewrite_followup_query(payload: QueryPayload) -> QueryPayload | None:
    """Detect condition-changing follow-up phrasing and rebuild standalone lookup key."""
    prior_user = next(
        (t.content.strip() for t in reversed(payload.recent_history) if t.role == "user"),
        "",
    )
    if not prior_user:
        return None
    m_player = _FOLLOWUP_PLAYER_MOD_RE.match(payload.question)
    if m_player:
        target_pc = int(m_player.group(1))
        if 1 <= target_pc <= 12:
            return payload.model_copy(
                update={
                    "question": prior_user,
                    "player_count": target_pc,
                    "recent_history": [],
                }
            )
    if _FOLLOWUP_EXP_MOD_RE.match(payload.question) and payload.expansion_ids:
        return payload.model_copy(
            update={
                "question": prior_user,
                "recent_history": [],
            }
        )
    return None


def _format_sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/ask", response_model=AskQuestionResponse, status_code=status.HTTP_202_ACCEPTED)
async def ask_question(
    request: Request,
    body: AskQuestionRequest,
    container: ContainerDep,
    user: OptionalUserDep,
) -> AskQuestionResponse:
    """Resolve synchronous exact-match cache hit first; enqueue miss with KST quota."""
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
    supported_counts = set(recipe.supported_player_counts)
    clean_expansions = sorted({exp.strip() for exp in body.expansion_ids if exp and exp.strip()})
    if clean_expansions:
        patches = container.recipes.list_patches(body.game_id)
        for exp_id in clean_expansions:
            patch = patches.get(exp_id)
            if patch is not None:
                if patch.status == "pending":
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail={
                            "code": "expansion_pending",
                            "game_id": body.game_id,
                            "expansion_id": exp_id,
                        },
                    )
                supported_counts.update(patch.player_counts_added)
    if body.player_count not in supported_counts:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Unsupported player_count={body.player_count} for game_id='{body.game_id}'. "
                f"Supported: {sorted(supported_counts)}"
            ),
        )

    query_id = uuid.uuid4().hex
    payload = QueryPayload(
        query_id=query_id,
        created_at=datetime.now(UTC),
        game_id=body.game_id,
        edition=body.edition,
        expansion_ids=clean_expansions,
        player_count=body.player_count,
        slide_id=body.slide_id,
        linked_node_ids=body.linked_node_ids,
        density_mode=body.density_mode,
        locale=body.locale,
        player_profile=body.player_profile,
        question=body.question,
        recent_history=body.recent_history,
    )

    # 1. Exact-match cache lookup (and condition-modified follow-up rewrite) BEFORE quota check.
    if container.semantic_cache is not None:
        cached = await asyncio.to_thread(container.semantic_cache.lookup, payload)
        if cached is not None:
            await container.broker.publish_complete(cached)
            return AskQuestionResponse(
                query_id=query_id,
                status="completed",
                stream_url=f"/api/v1/qa/{query_id}/stream",
                answer=cached,
            )
        rewritten = _rewrite_followup_query(payload)
        if rewritten is not None:
            followup_cached = await asyncio.to_thread(container.semantic_cache.lookup, rewritten)
            if followup_cached is not None:
                followup_cached = followup_cached.model_copy(
                    update={"cache_source": "followup_regex"}
                )
                await container.broker.publish_complete(followup_cached)
                return AskQuestionResponse(
                    query_id=query_id,
                    status="completed",
                    stream_url=f"/api/v1/qa/{query_id}/stream",
                    answer=followup_cached,
                )

    # 2. Cache miss: block guests and reserve KST quota atomically for authenticated users.
    if not isinstance(user, UserProfile):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "login_required",
                "message": "새 질문(AI 답변 생성)은 구글 로그인 후 이용할 수 있습니다.",
                "message_en": "Please sign in with Google to ask new questions.",
            },
        )

    try:
        await asyncio.to_thread(
            container.accounts.reserve_quota,
            user_id=user.user_id,
            kind="qa",
            resource_id=query_id,
        )
    except QuotaExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": "daily_quota_exceeded",
                "kind": "qa",
                "limit": exc.limit,
                "kst_date": exc.kst_date.isoformat(),
                "message": f"오늘 질문 횟수({exc.limit}회)를 모두 사용했어요.",
                "message_en": f"Daily Q&A limit ({exc.limit}) reached.",
            },
        ) from exc

    try:
        await asyncio.to_thread(container.queue.enqueue_query, payload)
    except Exception:
        await asyncio.to_thread(
            container.accounts.refund_reservation,
            kind="qa",
            resource_id=query_id,
        )
        raise

    return AskQuestionResponse(
        query_id=query_id,
        status="queued",
        stream_url=f"/api/v1/qa/{query_id}/stream",
    )


@router.get("/cached")
async def list_matching_cached_answers(
    container: ContainerDep,
    game_id: str = Query(min_length=1, max_length=64),
    player_count: int = Query(ge=1, le=12),
    edition: str = Query(default="base", max_length=64),
    expansion_ids: str = Query(default=""),
    slide_id: str | None = Query(default=None, max_length=128),
    locale: str = Query(default="ko", pattern="^(ko|en)$"),
    limit: int = Query(default=5, ge=1, le=20),
) -> list[dict[str, object]]:
    """Return pre-answered exact-condition cached Q&As (optionally prioritized by slide_id)."""
    if container.semantic_cache is None:
        return []
    exp_list = [e.strip() for e in expansion_ids.split(",") if e.strip()]
    return container.semantic_cache.list_matching(
        game_id=game_id,
        player_count=player_count,
        edition=edition,
        expansion_ids=exp_list,
        slide_id=slide_id,
        locale=locale,  # type: ignore[arg-type]
        limit=limit,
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
        safe_existing = sanitize_answer_for_client(existing)

        async def _completed_stream() -> AsyncGenerator[str, None]:
            yield _format_sse("complete", safe_existing.model_dump(mode="json"))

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
                        yield _format_sse(
                            "complete",
                            sanitize_answer_for_client(chunk.answer).model_dump(mode="json"),
                        )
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
    return sanitize_answer_for_client(answer)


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
        if answer is not None and container.semantic_cache is not None:
            await asyncio.to_thread(container.semantic_cache.invalidate_by_answer, answer)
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
