import argparse
import asyncio
import fcntl
import json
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
from app.agent.llm_client import AnthropicLlmClient
from app.agent.queue import FileQueueAdapter, atomic_write_json, validate_safe_id
from app.agent.retriever import LocalGraphRagSynthesizer
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.core.recipes import RecipeCatalog
from app.graph.base import GraphRepository
from app.graph.factory import build_graph_repository
from app.schemas.qa import (
    AnswerPayload,
    QueryPayload,
    StreamChunkPayload,
    sanitize_answer_for_client,
)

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
        llm_client: AnthropicLlmClient | None = None,
    ) -> None:
        self.settings = settings
        self.queue = queue
        self.llm_client = llm_client or AnthropicLlmClient(settings=settings)
        catalog = recipes or RecipeCatalog(
            settings.recipes_dir, expansions_dir=settings.expansions_dir
        )
        title_maps = catalog.title_maps_by_locale()
        exp_title_maps = catalog.expansion_title_maps_by_locale()
        self.synthesizer = LocalGraphRagSynthesizer(
            graph_repo=graph_repo,
            similarity_threshold=settings.similarity_analogy_threshold,
            game_titles=title_maps["ko"],
            game_titles_en=title_maps["en"],
            glossary_by_game=catalog.glossary_map(),
            expansion_patches_by_game=catalog.patches_map(),
            expansion_titles=exp_title_maps["ko"],
            expansion_titles_en=exp_title_maps["en"],
            recipes_by_game={r.game_id: r for r in catalog.list_recipes()},
        )
        self.judge = JudgeValidator(similarity_threshold=settings.similarity_analogy_threshold)
        self.base_url = base_url.rstrip("/")
        self.subagent_cmd = subagent_cmd
        self.allow_realtime_cache_put = (
            settings.allow_realtime_cache_put
            if allow_realtime_cache_put is None
            else allow_realtime_cache_put
        )
        if semantic_cache is None:
            semantic_cache = TwoStageSemanticCache(
                graph_repo=graph_repo,
                game_titles=title_maps["ko"],
                game_titles_en=title_maps["en"],
                expansion_titles=exp_title_maps["ko"],
                expansion_titles_en=exp_title_maps["en"],
                similarity_analogy_threshold=settings.similarity_analogy_threshold,
                judge=self.judge,
            )
            self._owns_cache = True
        else:
            self._owns_cache = False
        self.semantic_cache = semantic_cache
        self._in_flight: set[str] = set()
        self.promoted_cache_path = settings.queue_dir / "promoted_cache.json"
        if self._owns_cache and self.promoted_cache_path.is_file():
            loaded_count = self.semantic_cache.load_promoted_file(self.promoted_cache_path)
            if loaded_count:
                logger.info("Loaded %d promoted cache entries", loaded_count)

    def _sync_dynamic_game(self, game_id: str) -> None:
        """Load dynamically uploaded recipes on demand so watcher stays in sync with FastAPI."""
        if game_id in self.synthesizer.game_titles:
            return
        candidates = [
            self.settings.recipes_dir / f"{game_id}.json",
            self.settings.queue_dir / "uploads" / game_id / f"{game_id}.stage5_recipe_solved.json",
        ]
        from app.schemas.recipe import GameRecipe

        for path in candidates:
            if not path.is_file():
                continue
            try:
                recipe = GameRecipe.model_validate_json(path.read_text(encoding="utf-8"))
            except Exception as exc:
                logger.warning("Failed to reload dynamic recipe %s: %s", path.name, exc)
                continue
            self.synthesizer.game_titles[recipe.game_id] = recipe.title_ko
            self.synthesizer.game_titles_en[recipe.game_id] = recipe.title_en
            self.synthesizer.recipes_by_game[recipe.game_id] = recipe
            if recipe.glossary:
                self.synthesizer.glossary_by_game[recipe.game_id] = list(recipe.glossary)
            self.semantic_cache.game_titles[recipe.game_id] = recipe.title_ko
            self.semantic_cache.game_titles_en[recipe.game_id] = recipe.title_en
            break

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
            self._sync_dynamic_game(query.game_id)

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

            cached_answer = await asyncio.to_thread(self.semantic_cache.lookup, query)
            if cached_answer is not None:
                logger.info("Semantic cache hit for query %s", query.query_id)
                await asyncio.to_thread(self.queue.complete_query, cached_answer)
                await self._deliver_stream_best_effort(cached_answer)
                return cached_answer

            context = await asyncio.to_thread(self.synthesizer.retrieve, query)
            if self.llm_client.enabled and not self.subagent_cmd:
                validated = await self.llm_client.generate_qa_answer(
                    query=query,
                    context=context,
                    synthesizer=self.synthesizer,
                    judge=self.judge,
                )
            else:
                draft = await asyncio.to_thread(self.synthesizer.synthesize, query, context)
                validated = self.judge.validate(draft, context)

            # Cache verified answers (including resolved follow-ups with concrete context)
            if self.allow_realtime_cache_put and validated.judge_passed:
                resolved_q = (validated.structured.resolved_question or "").strip()
                if not validated.structured.used_history:
                    await asyncio.to_thread(self.semantic_cache.put, query, validated)
                elif resolved_q:
                    canonical_q = query.model_copy(
                        update={"question": resolved_q, "recent_history": []}
                    )
                    await asyncio.to_thread(self.semantic_cache.put, canonical_q, validated)

            client_answer = sanitize_answer_for_client(validated)
            await asyncio.to_thread(self.queue.complete_query, client_answer)
            if not validated.judge_passed:
                await asyncio.to_thread(
                    self.queue.quarantine_review,
                    query.query_id,
                    "; ".join(validated.judge_reasons) or "judge_failed",
                    validated,
                    kind="judge",
                )
                await self._notify_fail_best_effort(query.query_id, judge_fail=True)

            await self._deliver_stream_best_effort(client_answer)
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
                await self._notify_fail_best_effort(query.query_id, judge_fail=False)
            raise
        finally:
            self._in_flight.discard(query_id)

    async def _notify_fail_best_effort(
        self,
        query_id: str,
        *,
        judge_fail: bool = False,
    ) -> None:
        url = f"{self.base_url}/api/v1/internal/qa/{query_id}/fail"
        headers = {"X-Internal-Token": self.settings.internal_api_token}
        try:
            async with httpx.AsyncClient(timeout=5.0, trust_env=False) as client:
                await client.post(url, json={"judge_fail": judge_fail}, headers=headers)
        except httpx.HTTPError:
            logger.debug("Internal failure callback skipped for query %s", query_id)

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
        client_answer = sanitize_answer_for_client(answer)
        chunks = (
            split_markdown_chunks(client_answer.rendered_markdown)
            if client_answer.judge_passed
            else []
        )

        async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
            for seq, delta in enumerate(chunks):
                payload = StreamChunkPayload(
                    query_id=client_answer.query_id,
                    seq=seq,
                    delta=delta,
                    is_final=False,
                )
                resp = await client.post(url, json=payload.model_dump(mode="json"), headers=headers)
                resp.raise_for_status()
                await asyncio.sleep(0.02)

            final_payload = StreamChunkPayload(
                query_id=client_answer.query_id,
                seq=len(chunks),
                delta="",
                is_final=True,
                answer=client_answer,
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


class LocalUploadProcessor:
    """Watches data/queue/uploads/ and triggers external/local subagent calibration commands."""

    def __init__(
        self,
        settings: Settings,
        base_url: str = "http://127.0.0.1:8000",
        ingest_subagent_cmd: str | None = None,
        max_attempts: int = 2,
    ) -> None:
        self.settings = settings
        self.base_url = base_url.rstrip("/")
        self.ingest_subagent_cmd = (
            ingest_subagent_cmd if ingest_subagent_cmd is not None else settings.ingest_subagent_cmd
        )
        self.max_attempts = max(1, max_attempts)
        self.uploads_dir = settings.queue_dir / "uploads"
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        self._in_flight: set[str] = set()
        self._upload_sem = asyncio.Semaphore(1)

    def list_pending_upload_ids(self) -> list[str]:
        """Return awaiting game_ids ordered by priority DESC then FIFO created_at ASC."""
        if not self.uploads_dir.exists():
            return []
        ranked: list[tuple[int, float, str]] = []
        for folder in sorted(self.uploads_dir.iterdir()):
            if not folder.is_dir():
                continue
            job_path = folder / f"{folder.name}.job.json"
            if not job_path.is_file():
                continue
            try:
                data = json.loads(job_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                logger.warning("Skipping unreadable upload job %s: %s", job_path.name, exc)
                continue
            if data.get("status") == "awaiting_subagent":
                priority = int(data.get("priority") or 0)
                created_at = float(data.get("created_at") or folder.stat().st_mtime)
                ranked.append((-priority, created_at, folder.name))
        ranked.sort()
        return [item[2] for item in ranked]

    async def process_upload_job(self, game_id: str) -> bool:
        """Dispatch an awaiting upload job to `ingest_subagent_cmd` and notify FastAPI."""
        safe_id = validate_safe_id(game_id, field_name="game_id")
        if safe_id in self._in_flight:
            return False

        folder = self.uploads_dir / safe_id
        job_path = folder / f"{safe_id}.job.json"
        if not job_path.is_file():
            return False

        try:
            job_data = json.loads(await asyncio.to_thread(job_path.read_text, "utf-8"))
        except Exception:
            return False
        if job_data.get("status") != "awaiting_subagent":
            return False

        if not self.ingest_subagent_cmd:
            logger.info(
                "Upload job %s awaiting calibration (set --ingest-subagent-cmd to auto-run)",
                safe_id,
            )
            return False

        self._in_flight.add(safe_id)
        try:
            async with self._upload_sem:
                attempts = int(job_data.get("attempts") or 0) + 1
                if attempts > self.max_attempts:
                    job_data["status"] = "failed"
                    job_data["last_error"] = job_data.get("last_error") or "max_attempts_exceeded"
                    await asyncio.to_thread(
                        atomic_write_json,
                        job_path,
                        json.dumps(job_data, ensure_ascii=False, indent=2),
                    )
                    await self._notify_fail_best_effort(safe_id)
                    return False

                job_data["status"] = "calibrating"
                job_data["attempts"] = attempts
                await asyncio.to_thread(
                    atomic_write_json,
                    job_path,
                    json.dumps(job_data, ensure_ascii=False, indent=2),
                )
                progress_path = folder / f"{safe_id}.progress.json"
                if not progress_path.is_file():
                    now_ts = time.time()
                    await asyncio.to_thread(
                        atomic_write_json,
                        progress_path,
                        json.dumps(
                            {
                                "stage": "running_subagent",
                                "message_ko": "서브에이전트 프로세스 시작 중...",
                                "message_en": "Starting subagent calibration process...",
                                "started_at": now_ts,
                                "updated_at": now_ts,
                                "last_events": ["[watcher] Dispatched calibration worker"],
                            },
                            ensure_ascii=False,
                            indent=2,
                        ),
                    )
                argv = [
                    part.format(
                        game_id=safe_id,
                        folder=str(folder),
                        pdf_path=str(folder / f"{safe_id}.pdf"),
                        job_path=str(job_path),
                        ontology_path=str(folder / f"{safe_id}.stage3_ontology.json"),
                        recipe_raw_path=str(folder / f"{safe_id}.stage4_recipe_raw.json"),
                    )
                    for part in shlex.split(self.ingest_subagent_cmd)
                ]
                logger.info("Invoking ingest subagent for upload %s: %s", safe_id, argv[0])
                proc = await asyncio.create_subprocess_exec(*argv)
                returncode = await proc.wait()

                refreshed = json.loads(await asyncio.to_thread(job_path.read_text, "utf-8"))
                if returncode != 0 or refreshed.get("status") != "calibrated":
                    terminal = attempts >= self.max_attempts
                    refreshed["status"] = "failed" if terminal else "awaiting_subagent"
                    refreshed["attempts"] = attempts
                    refreshed["last_error"] = f"ingest_subagent_exit:{returncode}"
                    await asyncio.to_thread(
                        atomic_write_json,
                        job_path,
                        json.dumps(refreshed, ensure_ascii=False, indent=2),
                    )
                    logger.warning(
                        "Ingest subagent did not calibrate %s cleanly (exit=%d, attempt=%d/%d)",
                        safe_id,
                        returncode,
                        attempts,
                        self.max_attempts,
                    )
                    if terminal:
                        await self._notify_fail_best_effort(safe_id)
                    return False

                await self._notify_complete_best_effort(safe_id)
                return True
        except Exception as exc:
            logger.exception("Upload calibration failed for %s", safe_id)
            attempts = int(job_data.get("attempts") or 0)
            terminal = attempts >= self.max_attempts
            job_data["status"] = "failed" if terminal else "awaiting_subagent"
            job_data["attempts"] = attempts
            job_data["last_error"] = f"{type(exc).__name__}: {exc}"
            await asyncio.to_thread(
                atomic_write_json,
                job_path,
                json.dumps(job_data, ensure_ascii=False, indent=2),
            )
            if terminal:
                await self._notify_fail_best_effort(safe_id)
            return False
        finally:
            self._in_flight.discard(safe_id)

    async def _notify_complete_best_effort(self, game_id: str) -> None:
        url = f"{self.base_url}/api/v1/internal/rulebooks/{game_id}/complete"
        headers = {"X-Internal-Token": self.settings.internal_api_token}
        try:
            async with httpx.AsyncClient(timeout=5.0, trust_env=False) as client:
                resp = await client.post(url, headers=headers)
                resp.raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning("Internal upload completion notify failed for %s: %s", game_id, exc)

    async def _notify_fail_best_effort(self, game_id: str) -> None:
        url = f"{self.base_url}/api/v1/internal/rulebooks/{game_id}/fail"
        headers = {"X-Internal-Token": self.settings.internal_api_token}
        try:
            async with httpx.AsyncClient(timeout=5.0, trust_env=False) as client:
                resp = await client.post(url, headers=headers)
                resp.raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning("Internal upload fail notify failed for %s: %s", game_id, exc)

    async def drain_existing_uploads(self) -> int:
        completed = 0
        for gid in self.list_pending_upload_ids():
            if await self.process_upload_job(gid):
                completed += 1
        return completed


class _UploadsEventHandler(FileSystemEventHandler):
    def __init__(
        self,
        loop: asyncio.AbstractEventLoop,
        processor: LocalUploadProcessor,
    ) -> None:
        self.loop = loop
        self.processor = processor

    def _schedule_if_job(self, path_str: str) -> None:
        path = Path(path_str)
        if not path.name.endswith(".job.json"):
            return
        game_id = path.name[: -len(".job.json")]
        future = asyncio.run_coroutine_threadsafe(
            self.processor.process_upload_job(game_id), self.loop
        )
        future.add_done_callback(_InboxEventHandler._log_future_error)

    def on_created(self, event: FileCreatedEvent) -> None:  # type: ignore[override]
        if not event.is_directory:
            self._schedule_if_job(str(event.src_path))

    def on_moved(self, event: FileMovedEvent) -> None:  # type: ignore[override]
        if not event.is_directory:
            self._schedule_if_job(str(event.dest_path))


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


async def watch_forever(
    base_url: str,
    subagent_cmd: str | None = None,
    ingest_subagent_cmd: str | None = None,
) -> None:
    """Run watchdog observer over inbox/ and uploads/ until interrupted."""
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
        upload_processor = LocalUploadProcessor(
            settings=settings,
            base_url=base_url,
            ingest_subagent_cmd=ingest_subagent_cmd,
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
        upload_handler = _UploadsEventHandler(loop=loop, processor=upload_processor)
        observer = Observer()
        observer.schedule(handler, str(queue.inbox_dir), recursive=False)
        observer.schedule(upload_handler, str(upload_processor.uploads_dir), recursive=True)
        observer.start()
        logger.info(
            "Watching inbox (%s) and uploads (%s)", queue.inbox_dir, upload_processor.uploads_dir
        )

        # Drain awaiting upload jobs concurrently so long-running PDF ingestion
        # never blocks incoming Q&A inbox events or watcher startup.
        upload_drain_task = asyncio.create_task(upload_processor.drain_existing_uploads())

        def _on_drain_done(task: asyncio.Task[int]) -> None:
            if task.cancelled():
                return
            exc = task.exception()
            if exc is not None:
                logger.exception("Startup upload drain failed", exc_info=exc)
                return
            completed = task.result()
            if completed:
                logger.info("Calibrated %d pending upload jobs on startup", completed)

        upload_drain_task.add_done_callback(_on_drain_done)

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
            if not upload_drain_task.done():
                upload_drain_task.cancel()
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
        "--ingest-subagent-cmd",
        default=None,
        help="Optional command template run per uploaded PDF, e.g. 'python run_agy.py {game_id}'",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Process current inbox and upload jobs once and exit.",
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
        upload_processor = LocalUploadProcessor(
            settings=settings,
            base_url=args.base_url,
            ingest_subagent_cmd=args.ingest_subagent_cmd,
        )
        queue.cleanup_old_files(settings.queue_archive_retention_days)
        start = time.perf_counter()
        count = asyncio.run(processor.drain_existing_inbox())
        upload_count = asyncio.run(upload_processor.drain_existing_uploads())
        logger.info(
            "Processed %d queries and %d uploads in %.2fs",
            count,
            upload_count,
            time.perf_counter() - start,
        )
    else:
        try:
            asyncio.run(
                watch_forever(
                    base_url=args.base_url,
                    subagent_cmd=args.subagent_cmd,
                    ingest_subagent_cmd=args.ingest_subagent_cmd,
                )
            )
        except KeyboardInterrupt:
            logger.info("Watcher stopped by user.")


if __name__ == "__main__":
    main()
