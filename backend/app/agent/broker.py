import asyncio
from collections import OrderedDict, defaultdict

from app.schemas.qa import AnswerPayload, StreamChunkPayload


class QaStreamBroker:
    """In-memory asyncio broker bridging internal worker callbacks to client SSE streams."""

    def __init__(self, max_cached_queries: int = 500, max_chunks_per_query: int = 512) -> None:
        self._max_cached_queries = max_cached_queries
        self._max_chunks_per_query = max_chunks_per_query
        self._subscribers: dict[str, list[asyncio.Queue[StreamChunkPayload]]] = defaultdict(list)
        self._history: OrderedDict[str, list[StreamChunkPayload]] = OrderedDict()
        self._final_answers: OrderedDict[str, AnswerPayload] = OrderedDict()

    def _touch_and_prune(self, query_id: str) -> None:
        self._history.move_to_end(query_id, last=True)
        while len(self._history) > self._max_cached_queries:
            oldest_qid, _ = self._history.popitem(last=False)
            if oldest_qid not in self._subscribers:
                self._final_answers.pop(oldest_qid, None)
        while len(self._final_answers) > self._max_cached_queries:
            oldest_final_qid, _ = self._final_answers.popitem(last=False)
            if oldest_final_qid not in self._subscribers:
                self._history.pop(oldest_final_qid, None)

    def subscribe(self, query_id: str) -> asyncio.Queue[StreamChunkPayload]:
        queue: asyncio.Queue[StreamChunkPayload] = asyncio.Queue()
        # Replay any already-received chunks so early-completing workers are never missed
        for past_chunk in self._history.get(query_id, []):
            queue.put_nowait(past_chunk)
        self._subscribers[query_id].append(queue)
        return queue

    def unsubscribe(self, query_id: str, queue: asyncio.Queue[StreamChunkPayload]) -> None:
        subscribers = self._subscribers.get(query_id)
        if subscribers and queue in subscribers:
            subscribers.remove(queue)
            if not subscribers:
                self._subscribers.pop(query_id, None)

    async def publish_chunk(self, chunk: StreamChunkPayload) -> None:
        """Broadcast a streaming delta or final answer chunk to all active listeners."""
        bucket = self._history.setdefault(chunk.query_id, [])
        if len(bucket) < self._max_chunks_per_query or chunk.is_final:
            bucket.append(chunk)
        if chunk.is_final and chunk.answer is not None:
            self._final_answers[chunk.query_id] = chunk.answer
            self._final_answers.move_to_end(chunk.query_id, last=True)
        self._touch_and_prune(chunk.query_id)
        for queue in list(self._subscribers.get(chunk.query_id, [])):
            await queue.put(chunk)

    async def publish_complete(self, answer: AnswerPayload) -> StreamChunkPayload:
        """Convenience helper converting a single final AnswerPayload into a terminal chunk."""
        existing_seq = len(self._history.get(answer.query_id, []))
        chunk = StreamChunkPayload(
            query_id=answer.query_id,
            seq=existing_seq,
            delta="",
            is_final=True,
            answer=answer,
        )
        await self.publish_chunk(chunk)
        return chunk

    def get_final_answer(self, query_id: str) -> AnswerPayload | None:
        return self._final_answers.get(query_id)

    def clear(self) -> int:
        """Clear cached streaming history and terminal answers (QA/dev reset helper)."""
        cleared = max(len(self._history), len(self._final_answers))
        self._history.clear()
        self._final_answers.clear()
        return cleared
