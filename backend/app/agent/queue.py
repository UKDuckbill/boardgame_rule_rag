import contextlib
import json
import logging
import os
import re
import shutil
import tempfile
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Literal

from app.schemas.qa import AnswerPayload, FeedbackPayload, QueryPayload

logger = logging.getLogger(__name__)
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
ReviewKind = Literal["judge", "feedback", "worker"]
_REVIEW_SUFFIXES: dict[ReviewKind, str] = {
    "judge": ".judge.json",
    "feedback": ".feedback.json",
    "worker": ".worker.json",
}


def validate_safe_id(identifier: str, field_name: str = "query_id") -> str:
    """Reject path traversal or malformed identifiers before filesystem path construction."""
    if not _SAFE_ID_RE.fullmatch(identifier):
        raise ValueError(f"Invalid {field_name}: must match ^[A-Za-z0-9_-]{{1,128}}$")
    return identifier


def _safe_subdir_path(directory: Path, identifier: str, suffix: str = ".json") -> Path:
    validate_safe_id(identifier)
    base_dir = directory.resolve()
    target = (base_dir / f"{identifier}{suffix}").resolve()
    if not target.is_relative_to(base_dir):
        raise ValueError(f"Path traversal detected for identifier={identifier!r}")
    return target


def atomic_write_json(target_path: Path, data: str) -> Path:
    """Write JSON content to a unique temp file and atomically replace target_path."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target_path.stem}.",
        suffix=".tmp",
        dir=target_path.parent,
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(data)
        os.replace(tmp_path, target_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return target_path


class QueueInterface(ABC):
    """Queue abstraction allowing seamless swap from local FileQueue to Redis/Celery."""

    @abstractmethod
    def enqueue_query(self, payload: QueryPayload) -> Path:
        """Persist a new query atomically into the pending queue."""

    @abstractmethod
    def claim_inbox_query(self, query_id: str) -> tuple[QueryPayload, Path] | None:
        """Move query from inbox to processing atomically and return payload + path."""

    @abstractmethod
    def complete_query(self, answer: AnswerPayload) -> Path:
        """Persist validated answer to outbox and remove processing marker."""

    @abstractmethod
    def get_outbox_answer(self, query_id: str) -> AnswerPayload | None:
        """Load completed answer from outbox if available."""

    @abstractmethod
    def query_exists(self, query_id: str) -> bool:
        """Return True if query_id exists in inbox, processing, outbox, or archive."""

    @abstractmethod
    def quarantine_review(
        self,
        query_id: str,
        reason: str,
        answer: AnswerPayload | None = None,
        feedback: FeedbackPayload | None = None,
        kind: ReviewKind = "judge",
    ) -> Path:
        """Isolate Judge failures, worker errors, or negative feedback into review_queue/."""

    @abstractmethod
    def record_cache_candidate(self, query_id: str, feedback: FeedbackPayload) -> Path:
        """Record positive feedback signal for batch semantic cache promotion."""

    @abstractmethod
    def cleanup_old_files(self, retention_days: int = 7) -> int:
        """Remove archived/outbox artifacts older than retention_days."""


class FileQueueAdapter(QueueInterface):
    """Local PoC filesystem queue implementing inbox/ -> processing/ -> outbox/."""

    def __init__(self, queue_root: Path) -> None:
        self.queue_root = queue_root
        self.inbox_dir = queue_root / "inbox"
        self.processing_dir = queue_root / "processing"
        self.outbox_dir = queue_root / "outbox"
        self.review_dir = queue_root / "review_queue"
        self.cache_candidates_dir = queue_root / "cache_candidates"
        self.archive_dir = queue_root / "archive"
        self.ensure_directories()

    def ensure_directories(self) -> None:
        for directory in (
            self.inbox_dir,
            self.processing_dir,
            self.outbox_dir,
            self.review_dir,
            self.cache_candidates_dir,
            self.archive_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    def enqueue_query(self, payload: QueryPayload) -> Path:
        target = _safe_subdir_path(self.inbox_dir, payload.query_id)
        return atomic_write_json(target, payload.model_dump_json(indent=2))

    def list_inbox_ids(self) -> list[str]:
        return [
            p.stem for p in sorted(self.inbox_dir.glob("*.json")) if _SAFE_ID_RE.fullmatch(p.stem)
        ]

    def claim_inbox_query(self, query_id: str) -> tuple[QueryPayload, Path] | None:
        src = _safe_subdir_path(self.inbox_dir, query_id)
        dst = _safe_subdir_path(self.processing_dir, query_id)
        if not src.exists():
            return None
        try:
            os.replace(src, dst)
        except FileNotFoundError:
            return None
        try:
            payload = QueryPayload.model_validate_json(dst.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("Corrupted inbox query payload: %s", dst)
            corrupt_dst = _safe_subdir_path(self.review_dir, query_id, suffix=".corrupt.json")
            with contextlib.suppress(OSError):
                os.replace(dst, corrupt_dst)
            self.quarantine_review(
                query_id=query_id,
                reason=f"corrupted_inbox_payload: {type(exc).__name__}",
                kind="worker",
            )
            return None
        return payload, dst

    def complete_query(self, answer: AnswerPayload) -> Path:
        out_path = _safe_subdir_path(self.outbox_dir, answer.query_id)
        atomic_write_json(out_path, answer.model_dump_json(indent=2))

        proc_path = _safe_subdir_path(self.processing_dir, answer.query_id)
        if proc_path.exists():
            archive_path = _safe_subdir_path(
                self.archive_dir, answer.query_id, suffix=".query.json"
            )
            with contextlib.suppress(FileNotFoundError):
                os.replace(proc_path, archive_path)
        return out_path

    def get_outbox_answer(self, query_id: str) -> AnswerPayload | None:
        out_path = _safe_subdir_path(self.outbox_dir, query_id)
        if not out_path.exists():
            return None
        try:
            return AnswerPayload.model_validate_json(out_path.read_text(encoding="utf-8"))
        except Exception:
            logger.warning("Corrupted outbox answer payload: %s", out_path)
            return None

    def query_exists(self, query_id: str) -> bool:
        candidates = (
            _safe_subdir_path(self.inbox_dir, query_id),
            _safe_subdir_path(self.processing_dir, query_id),
            _safe_subdir_path(self.outbox_dir, query_id),
            _safe_subdir_path(self.archive_dir, query_id, suffix=".query.json"),
        )
        return any(path.exists() for path in candidates)

    def quarantine_review(
        self,
        query_id: str,
        reason: str,
        answer: AnswerPayload | None = None,
        feedback: FeedbackPayload | None = None,
        kind: ReviewKind = "judge",
    ) -> Path:
        record = {
            "query_id": query_id,
            "kind": kind,
            "reason": reason,
            "answer": answer.model_dump(mode="json") if answer else None,
            "feedback": feedback.model_dump(mode="json") if feedback else None,
        }
        suffix = _REVIEW_SUFFIXES[kind]
        target = _safe_subdir_path(self.review_dir, query_id, suffix=suffix)
        return atomic_write_json(target, json.dumps(record, ensure_ascii=False, indent=2))

    def record_cache_candidate(self, query_id: str, feedback: FeedbackPayload) -> Path:
        record = {
            "query_id": query_id,
            "feedback": feedback.model_dump(mode="json"),
        }
        target = _safe_subdir_path(self.cache_candidates_dir, query_id)
        return atomic_write_json(target, json.dumps(record, ensure_ascii=False, indent=2))

    def cleanup_old_files(self, retention_days: int = 7) -> int:
        cutoff = time.time() - (retention_days * 86400)
        removed = 0
        for directory in (self.outbox_dir, self.archive_dir):
            if not directory.exists():
                continue
            for item in directory.iterdir():
                if item.is_file() and item.stat().st_mtime < cutoff:
                    item.unlink()
                    removed += 1
                elif item.is_dir() and item.stat().st_mtime < cutoff:
                    shutil.rmtree(item)
                    removed += 1
        return removed
