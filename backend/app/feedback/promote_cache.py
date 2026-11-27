import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from app.agent.cache import (
    extract_guard_tokens,
    make_cache_id,
    normalize_question,
    strip_anchor_for_cache,
)
from app.agent.queue import atomic_write_json
from app.graph.base import GraphRepository
from app.schemas.qa import AnswerPayload, QueryPayload


@dataclass
class PromotionReport:
    """Summary of batch semantic cache promotion flywheel."""

    scanned_answers: int
    promoted_query_ids: list[str]
    skipped_unjudged: int
    skipped_negative: int


def run_batch_cache_promotion(
    queue_root: Path,
    promoted_cache_path: Path | None = None,
    min_repeat_count: int = 2,
    graph_repo: GraphRepository | None = None,
) -> PromotionReport:
    """Promote only judge_passed answers with positive feedback or >=2 repeats."""
    outbox_dir = queue_root / "outbox"
    archive_dir = queue_root / "archive"
    candidates_dir = queue_root / "cache_candidates"
    review_dir = queue_root / "review_queue"

    positive_ids = (
        {p.stem for p in candidates_dir.glob("*.json")} if candidates_dir.exists() else set()
    )
    rejected_ids = (
        {p.name.split(".", 1)[0] for p in review_dir.glob("*.json")}
        if review_dir.exists()
        else set()
    )

    question_counts: Counter[tuple[object, ...]] = Counter()
    queries_by_id: dict[str, QueryPayload] = {}
    if archive_dir.exists():
        for q_path in archive_dir.glob("*.query.json"):
            query = QueryPayload.model_validate_json(q_path.read_text(encoding="utf-8"))
            queries_by_id[query.query_id] = query
            key = (
                query.game_id,
                query.edition,
                tuple(sorted({exp for exp in query.expansion_ids if exp})),
                query.player_count,
                query.density_mode.value,
                query.locale,
                normalize_question(query.question),
            )
            question_counts[key] += 1

    promoted_records: list[dict[str, object]] = []
    promoted_ids: list[str] = []
    scanned = 0
    skipped_unjudged = 0
    skipped_negative = 0

    if outbox_dir.exists():
        for ans_path in sorted(outbox_dir.glob("*.json")):
            scanned += 1
            answer = AnswerPayload.model_validate_json(ans_path.read_text(encoding="utf-8"))
            if answer.query_id in rejected_ids:
                skipped_negative += 1
                continue
            if not answer.judge_passed:
                skipped_unjudged += 1
                continue

            query = queries_by_id.get(answer.query_id)
            if query is not None and query.recent_history:
                continue
            repeat_count = 0
            if query is not None:
                key = (
                    query.game_id,
                    query.edition,
                    tuple(sorted({exp for exp in query.expansion_ids if exp})),
                    query.player_count,
                    query.density_mode.value,
                    query.locale,
                    normalize_question(query.question),
                )
                repeat_count = question_counts[key]

            if answer.query_id in positive_ids or repeat_count >= min_repeat_count:
                canonical_answer = strip_anchor_for_cache(answer)
                canonical_query = (
                    query.model_copy(update={"player_profile": [], "recent_history": []})
                    if query is not None
                    else None
                )
                promoted_ids.append(answer.query_id)
                promoted_records.append(
                    {
                        "query_id": answer.query_id,
                        "game_id": answer.game_id,
                        "player_count": answer.player_count,
                        "question": canonical_query.question if canonical_query else "",
                        "query": canonical_query.model_dump(mode="json")
                        if canonical_query
                        else None,
                        "answer": canonical_answer.model_dump(mode="json"),
                    }
                )
                if graph_repo is not None and canonical_query is not None:
                    q_norm = normalize_question(canonical_query.question)
                    numbers, _ = extract_guard_tokens(q_norm)
                    graph_repo.upsert_semantic_cache(
                        cache_id=make_cache_id(canonical_query, q_norm),
                        query=canonical_query,
                        answer=canonical_answer,
                        question_norm=q_norm,
                        numeric_tokens=sorted(numbers),
                    )

    if promoted_cache_path is not None:
        atomic_write_json(
            promoted_cache_path,
            json.dumps(promoted_records, ensure_ascii=False, indent=2),
        )

    return PromotionReport(
        scanned_answers=scanned,
        promoted_query_ids=promoted_ids,
        skipped_unjudged=skipped_unjudged,
        skipped_negative=skipped_negative,
    )
