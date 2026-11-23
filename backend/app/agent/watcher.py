import argparse
import asyncio
import fcntl
import logging
import os
import shlex
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
from watchdog.events import FileCreatedEvent, FileMovedEvent, FileSystemEventHandler
from watchdog.observers import Observer

from app.agent.cache import TwoStageSemanticCache
from app.agent.judge import JudgeValidator
from app.agent.queue import FileQueueAdapter
from app.agent.retriever import LocalGraphRagSynthesizer
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.core.recipes import RecipeCatalog
from app.graph.base import GraphRepository
from app.graph.factory import build_graph_repository
from app.schemas.qa import AnswerPayload, QueryPayload, StreamChunkPayload

logger = logging.getLogger(__name__)


def split_markdown_chunks(text: str, chunk_size: int = 48) -> list[str]:
    """Split markdown into natural progressive chunks for local SSE streaming simulation."""
    if not text:
        return []
    return [text[i : i + chunk_size] for i in range(0, len(text), chunk_size)]


class LocalQaProcessor:
    """Processes inbox queries using GraphRAG + Judge and streams results to FastAPI."""

    def __init__(
        self,
        settings: Settings,
        queue: FileQueueAdapter,
        graph_repo: GraphRepository,
        base_url: str = "http://127.0.0.1:8000",
        subagent_cmd: str | None = None,
        semantic_cache: TwoStageSemanticCache | None = None,
        allow_realtime_cache_put: bool | None = None,
        recipes: RecipeCatalog | None = None,
    ) -> None:
        self.settings = settings
        self.queue = queue
        catalog = recipes or RecipeCatalog(settings.recipes_dir)
        title_maps = catalog.title_maps_by_locale()
        self.synthesizer = LocalGraphRagSynthesizer(
            graph_repo=graph_repo,
            similarity_threshold=settings.similarity_analogy_threshold,
            game_titles=title_maps["ko"],
            game_titles_en=title_maps["en"],
        )
        self.judge = JudgeValidator(similarity_threshold=settings.similarity_analogy_threshold)
        self.base_url = base_url.rstrip("/")
        self.subagent_cmd = subagent_cmd
        self.allow_realtime_cache_put = (
            settings.allow_realtime_cache_put
            if allow_realtime_cache_put is None
            else allow_realtime_cache_put
        )
        self.semantic_cache = semantic_cache or TwoStageSemanticCache(
            graph_repo=graph_repo,
            game_titles=title_maps["ko"],
            game_titles_en=title_maps["en"],
            similarity_analogy_threshold=settings.similarity_analogy_threshold,
            judge=self.judge,
        )
        self._in_flight: set[str] = set()
        self.promoted_cache_path = settings.queue_dir / "promoted_cache.json"
        if semantic_cache is None and self.promoted_cache_path.is_file():
            loaded_count = self.semantic_cache.load_promoted_file(self.promoted_cache_path)
            if loaded_count:
                logger.info("Loaded %d promoted cache entries", loaded_count)

    async def process_query_id(self, query_id: str) -> AnswerPayload | None:
        if query_id in self._in_flight:
            return None
        self._in_flight.add(query_id)
        query: QueryPayload | None = None
        try:
            claimed = await asyncio.to_thread(self.queue.claim_inbox_query, query_id)
            if claimed is None:
                return None
            query, proc_path = claimed
            logger.info(
                "Claimed query %s (game=%s, players=%d)",
                query.query_id,
                query.game_id,
                query.player_count,
            )

            if self.subagent_cmd:
                # Optional external subagent hook (non-blocking exec without shell interpolation)
                argv = [
                    part.format(query_id=query.query_id, path=str(proc_path))
                    for part in shlex.split(self.subagent_cmd)
                ]
                logger.info("Invoking external subagent command for %s", query.query_id)
                proc = await asyncio.create_subprocess_exec(*argv)
                returncode = await proc.wait()
                if returncode != 0:
                    raise RuntimeError(f"Subagent command failed (exit={returncode}): {argv[0]}")
                return await asyncio.to_thread(self.queue.get_outbox_answer, query.query_id)

            cached_answer = self.semantic_cache.lookup(query)
            if cached_answer is not None:
                logger.info("Semantic cache hit for query %s", query.query_id)
                await asyncio.to_thread(self.queue.complete_query, cached_answer)
                await self._deliver_stream_best_effort(cached_answer)
                return cached_answer

            context = await asyncio.to_thread(self.synthesizer.retrieve, query)
            draft = self.synthesizer.synthesize(query, context)
            validated = self.judge.validate(draft, context)

            # Avoid poisoning cache before LLM-as-a-Judge & with multi-turn follow-up queries
            if (
                self.allow_realtime_cache_put
                and validated.judge_passed
                and not query.recent_history
            ):
                self.semantic_cache.put(query, validated)

            await asyncio.to_thread(self.queue.complete_query, validated)
            if not validated.judge_passed:
                await asyncio.to_thread(
                    self.queue.quarantine_review,
                    query.query_id,
                    "; ".join(validated.judge_reasons) or "judge_failed",
                    validated,
                    kind="judge",
                )

            await self._deliver_stream_best_effort(validated)
            return validated
        except Exception as exc:
            logger.exception("Processing failed for query %s", query_id)
            if query is not None:
                await asyncio.to_thread(
                    self.queue.quarantine_review,
                    query.query_id,
                    f"worker_error: {type(exc).__name__}: {exc}",
                    kind="worker",
                )
            raise
        finally:
            self._in_flight.discard(query_id)

    async def _deliver_stream_best_effort(self, answer: AnswerPayload) -> None:
        """Broadcast SSE chunks via internal API without losing durable outbox state on failure."""
        try:
            await self._stream_to_internal_api(answer)
        except httpx.HTTPError as exc:
            logger.warning(
                "Internal stream callback failed for completed query %s (outbox preserved): %s",
                answer.query_id,
                exc,
            )

    async def _stream_to_internal_api(self, answer: AnswerPayload) -> None:
        url = f"{self.base_url}/api/v1/internal/qa/{answer.query_id}/stream"
        headers = {"X-Internal-Token": self.settings.internal_api_token}
        chunks = split_markdown_chunks(answer.rendered_markdown)

        async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
            for seq, delta in enumerate(chunks):
                payload = StreamChunkPayload(
                    query_id=answer.query_id,
                    seq=seq,
                    delta=delta,
                    is_final=False,
                )
                resp = await client.post(url, json=payload.model_dump(mode="json"), headers=headers)
                resp.raise_for_status()
                await asyncio.sleep(0.02)

            final_payload = StreamChunkPayload(
                query_id=answer.query_id,
                seq=len(chunks),
                delta="",
                is_final=True,
                answer=answer,
            )
            resp = await client.post(
                url, json=final_payload.model_dump(mode="json"), headers=headers
            )
            resp.raise_for_status()

    async def drain_existing_inbox(self) -> int:
        processed = 0
        for query_id in self.queue.list_inbox_ids():
            result = await self.process_query_id(query_id)
            if result is not None:
                processed += 1
        return processed


class _InboxEventHandler(FileSystemEventHandler):
    def __init__(self, loop: asyncio.AbstractEventLoop, processor: LocalQaProcessor) -> None:
        self.loop = loop
        self.processor = processor

    def _schedule_if_json(self, path_str: str) -> None:
        path = Path(path_str)
        if path.suffix != ".json":
            return
        query_id = path.stem
        future = asyncio.run_coroutine_threadsafe(
            self.processor.process_query_id(query_id), self.loop
        )
        future.add_done_callback(self._log_future_error)

    @staticmethod
    def _log_future_error(future: object) -> None:
        from concurrent.futures import Future

        if isinstance(future, Future):
            try:
                future.result()
            except Exception:
                logger.exception("Unhandled error in scheduled watcher query task")

    def on_created(self, event: FileCreatedEvent) -> None:  # type: ignore[override]
        if not event.is_directory:
            self._schedule_if_json(str(event.src_path))

    def on_moved(self, event: FileMovedEvent) -> None:  # type: ignore[override]
        if not event.is_directory:
            self._schedule_if_json(str(event.dest_path))


@contextmanager
def acquire_watcher_lock(queue_root: Path) -> Iterator[Path]:
    """Ensure only one watcher instance processes a given data/queue directory."""
    queue_root.mkdir(parents=True, exist_ok=True)
    lock_path = queue_root / ".watcher.lock"
    handle = lock_path.open("a+", encoding="utf-8")
    try:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError(
                f"Another watcher instance is already holding lock: {lock_path}"
            ) from exc
        handle.seek(0)
        handle.truncate()
        handle.write(f"{os.getpid()}\n")
        handle.flush()
        yield lock_path
    finally:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


async def watch_forever(base_url: str, subagent_cmd: str | None = None) -> None:
    """Run watchdog observer over data/queue/inbox/ until interrupted."""
    settings = get_settings()
    queue = FileQueueAdapter(settings.queue_dir)
    graph_repo = build_graph_repository(settings)
    with acquire_watcher_lock(settings.queue_dir):
        processor = LocalQaProcessor(
            settings=settings,
            queue=queue,
            graph_repo=graph_repo,
            base_url=base_url,
            subagent_cmd=subagent_cmd,
        )

        cleaned = await asyncio.to_thread(
            queue.cleanup_old_files, settings.queue_archive_retention_days
        )
        if cleaned:
            logger.info("Startup cleanup removed %d expired queue files", cleaned)

        drained = await processor.drain_existing_inbox()
        logger.info("Drained %d pending inbox queries on startup", drained)

        loop = asyncio.get_running_loop()
        handler = _InboxEventHandler(loop=loop, processor=processor)
        observer = Observer()
        observer.schedule(handler, str(queue.inbox_dir), recursive=False)
        observer.start()
        logger.info("Watching inbox directory: %s", queue.inbox_dir)

        stop_event = asyncio.Event()
        try:
            while not stop_event.is_set():
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=86400.0)
                except TimeoutError:
                    daily_cleaned = await asyncio.to_thread(
                        queue.cleanup_old_files, settings.queue_archive_retention_days
                    )
                    if daily_cleaned:
                        logger.info(
                            "Periodic cleanup removed %d expired queue files", daily_cleaned
                        )
        finally:
            observer.stop()
            observer.join(timeout=5.0)


def main() -> None:
    configure_logging()
    parser = argparse.ArgumentParser(description="Watch data/queue/inbox for local Q&A tasks.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="FastAPI base URL")
    parser.add_argument(
        "--subagent-cmd",
        default=None,
        help="Optional command template run per query, e.g. 'runner --file {path}'",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Process current inbox files once and exit.",
    )
    args = parser.parse_args()

    if args.once:
        settings = get_settings()
        queue = FileQueueAdapter(settings.queue_dir)
        graph_repo = build_graph_repository(settings)
        processor = LocalQaProcessor(
            settings=settings,
            queue=queue,
            graph_repo=graph_repo,
            base_url=args.base_url,
            subagent_cmd=args.subagent_cmd,
        )
        queue.cleanup_old_files(settings.queue_archive_retention_days)
        start = time.perf_counter()
        count = asyncio.run(processor.drain_existing_inbox())
        logger.info("Processed %d queries in %.2fs", count, time.perf_counter() - start)
    else:
        try:
            asyncio.run(watch_forever(base_url=args.base_url, subagent_cmd=args.subagent_cmd))
        except KeyboardInterrupt:
            logger.info("Watcher stopped by user.")


if __name__ == "__main__":
    main()
