import argparse
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from app.agent.judge import JudgeValidator
from app.agent.queue import FileQueueAdapter, atomic_write_json, validate_safe_id
from app.agent.retriever import LocalGraphRagSynthesizer, render_answer_markdown
from app.core.compliance import build_ai_disclosure
from app.core.config import get_settings
from app.core.recipes import RecipeCatalog
from app.graph.factory import build_graph_repository
from app.schemas.qa import (
    AnswerPayload,
    Citation,
    QueryPayload,
    StreamChunkPayload,
    StructuredAnswer,
    sanitize_answer_for_client,
)

REVIEW_RETRY_WINDOW_SECONDS = 60


def inspect_pending_inbox() -> list[dict[str, object]]:
    """Return pending inbox queries and any active review retries with GraphRAG context."""
    settings = get_settings()
    queue = FileQueueAdapter(settings.queue_dir)
    repo = build_graph_repository(settings)
    catalog = RecipeCatalog(settings.recipes_dir, expansions_dir=settings.expansions_dir)
    title_maps = catalog.title_maps_by_locale()
    exp_title_maps = catalog.expansion_title_maps_by_locale()
    items: list[dict[str, object]] = []
    seen_qids: set[str] = set()
    for qid in queue.list_inbox_ids():
        seen_qids.add(qid)
        raw_path = queue.inbox_dir / f"{qid}.json"
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        synth = LocalGraphRagSynthesizer(
            repo,
            settings.similarity_analogy_threshold,
            game_titles=title_maps["ko"],
            game_titles_en=title_maps["en"],
            glossary_by_game=catalog.glossary_map(),
            expansion_patches_by_game=catalog.patches_map(),
            expansion_titles=exp_title_maps["ko"],
            expansion_titles_en=exp_title_maps["en"],
        )
        q_obj = QueryPayload.model_validate(raw)
        ctx = synth.retrieve(q_obj)
        items.append(
            {
                "status": "pending",
                "query": raw,
                "context": {
                    "primary_nodes": [n.model_dump(mode="json") for n in ctx.primary_nodes],
                    "override_exceptions": [
                        n.model_dump(mode="json") for n in ctx.override_exceptions
                    ],
                    "clarifying_rulings": [
                        n.model_dump(mode="json") for n in ctx.clarifying_rulings
                    ],
                    "rule_chunks": [n.model_dump(mode="json") for n in ctx.rule_chunks],
                    "anchor_match": (
                        {
                            "anchor_game_id": ctx.anchor_match.anchor_game_id,
                            "similarity": ctx.anchor_match.similarity,
                            "delta_note": ctx.anchor_match.delta_note,
                            "anchor_title": ctx.anchor_match.anchor_node.title,
                            "anchor_description": ctx.anchor_match.anchor_node.description,
                        }
                        if ctx.anchor_match
                        else None
                    ),
                },
            }
        )
    if queue.processing_dir.is_dir():
        for rev_path in sorted(queue.processing_dir.glob("*.review.json")):
            try:
                rev_data = json.loads(rev_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            qid = str(rev_data.get("query_id") or "")
            if not qid or qid in seen_qids:
                continue
            items.append(rev_data)
    return items


def _stream_answer_to_internal(
    *,
    query_id: str,
    validated: AnswerPayload,
    base_url: str,
    internal_token: str,
) -> None:
    url = f"{base_url.rstrip('/')}/api/v1/internal/qa/{query_id}/stream"
    headers = {"X-Internal-Token": internal_token}
    client_answer = sanitize_answer_for_client(validated)
    with httpx.Client(timeout=10.0, trust_env=False) as client:
        chunk_size = 64
        chunks = (
            [
                client_answer.rendered_markdown[i : i + chunk_size]
                for i in range(0, len(client_answer.rendered_markdown), chunk_size)
            ]
            if client_answer.judge_passed
            else []
        )
        for seq, text_delta in enumerate(chunks):
            client.post(
                url,
                json=StreamChunkPayload(
                    query_id=query_id, seq=seq, delta=text_delta, is_final=False
                ).model_dump(mode="json"),
                headers=headers,
            ).raise_for_status()
        client.post(
            url,
            json=StreamChunkPayload(
                query_id=query_id,
                seq=len(chunks),
                delta="",
                is_final=True,
                answer=client_answer,
            ).model_dump(mode="json"),
            headers=headers,
        ).raise_for_status()


def finalize_expired_reviews(
    base_url: str = "http://127.0.0.1:8000",
    *,
    now: datetime | None = None,
) -> list[str]:
    """Finalize any held 'review' queries past their 60s retry window and trigger refund."""
    settings = get_settings()
    queue = FileQueueAdapter(settings.queue_dir)
    if not queue.processing_dir.is_dir():
        return []
    current_time = now or datetime.now(UTC)
    finalized: list[str] = []
    for rev_path in sorted(queue.processing_dir.glob("*.review.json")):
        try:
            rev_data = json.loads(rev_path.read_text(encoding="utf-8"))
            deadline_raw = str(rev_data.get("retry_deadline") or "")
            deadline = datetime.fromisoformat(deadline_raw)
        except Exception:
            continue
        if current_time < deadline:
            continue
        qid = validate_safe_id(str(rev_data.get("query_id") or ""))
        failed_ans_raw = rev_data.get("last_answer")
        if isinstance(failed_ans_raw, dict):
            failed_ans = AnswerPayload.model_validate(failed_ans_raw)
        else:
            continue
        queue.complete_query(sanitize_answer_for_client(failed_ans))
        rev_path.unlink(missing_ok=True)
        _stream_answer_to_internal(
            query_id=qid,
            validated=failed_ans,
            base_url=base_url,
            internal_token=settings.internal_api_token,
        )
        finalized.append(qid)
    return finalized


def submit_subagent_answer(
    query_id: str,
    mechanics: str = "",
    anchor: str | None = None,
    anchor_game_id: str | None = None,
    anchor_similarity: float | None = None,
    delta: str | None = None,
    citations: list[dict[str, object]] | None = None,
    base_url: str = "http://127.0.0.1:8000",
    *,
    conclusion: str | None = None,
    other_count_notes: list[str] | None = None,
    used_history: bool = False,
    now: datetime | None = None,
) -> AnswerPayload:
    """Claim inbox query, run JudgeValidator, hold 60s for 1 retry on fail, else stream final."""
    settings = get_settings()
    safe_qid = validate_safe_id(query_id)
    queue = FileQueueAdapter(settings.queue_dir)
    repo = build_graph_repository(settings)
    claimed = queue.claim_inbox_query(safe_qid)
    if claimed is not None:
        query, _ = claimed
    else:
        proc_path = queue.processing_dir / f"{safe_qid}.json"
        if not proc_path.exists():
            raise FileNotFoundError(f"Query {safe_qid} not found in inbox or processing")
        query = QueryPayload.model_validate_json(proc_path.read_text(encoding="utf-8"))

    catalog = RecipeCatalog(settings.recipes_dir, expansions_dir=settings.expansions_dir)
    title_maps = catalog.title_maps_by_locale()
    exp_title_maps = catalog.expansion_title_maps_by_locale()
    synth = LocalGraphRagSynthesizer(
        repo,
        settings.similarity_analogy_threshold,
        game_titles=title_maps["ko"],
        game_titles_en=title_maps["en"],
        glossary_by_game=catalog.glossary_map(),
        expansion_patches_by_game=catalog.patches_map(),
        expansion_titles=exp_title_maps["ko"],
        expansion_titles_en=exp_title_maps["en"],
    )
    ctx = synth.retrieve(query)

    resolved_conclusion = (
        conclusion.strip()
        if conclusion is not None
        else (mechanics.splitlines()[0].strip() if mechanics.strip() else "")
    )
    resolved_notes = [n.strip() for n in (other_count_notes or []) if n and n.strip()]

    cite_objs = [Citation.model_validate(c) for c in (citations or [])]
    if not cite_objs:
        cite_objs = [
            Citation(
                source_type="rulebook",
                label=chunk.title,
                page_number=chunk.page_number,
                url=chunk.source_url,
            )
            for chunk in ctx.rule_chunks
        ]

    rendered = render_answer_markdown(
        player_count=query.player_count,
        anchor_text=anchor,
        mechanics_text=mechanics,
        delta_text=delta,
        citations=cite_objs,
        locale=query.locale,
        conclusion=resolved_conclusion,
        other_count_notes=resolved_notes,
    )

    draft = AnswerPayload(
        query_id=query_id,
        game_id=query.game_id,
        player_count=query.player_count,
        structured=StructuredAnswer(
            conclusion=resolved_conclusion or None,
            other_count_notes=resolved_notes,
            anchor=anchor,
            anchor_game_id=anchor_game_id,
            anchor_similarity=anchor_similarity,
            mechanics=mechanics,
            delta=delta,
            used_history=used_history,
        ),
        rendered_markdown=rendered,
        citations=cite_objs,
        used_node_ids=list(
            dict.fromkeys(
                n.node_id
                for n in (
                    ctx.primary_nodes
                    + ctx.override_exceptions
                    + ctx.clarifying_rulings
                    + ctx.rule_chunks
                )
            )
        ),
        judge_passed=False,
        judge_reasons=[],
        ai_disclosure=build_ai_disclosure(worker_name="antigravity-subagent"),
    )
    validated = JudgeValidator(settings.similarity_analogy_threshold).validate(draft, ctx)
    review_meta_path = queue.processing_dir / f"{safe_qid}.review.json"
    current_time = now or datetime.now(UTC)

    if not validated.judge_passed:
        queue.quarantine_review(
            query_id=query_id,
            reason="; ".join(validated.judge_reasons) or "judge_failed",
            answer=validated,
            kind="judge",
        )
        if not review_meta_path.is_file():
            review_record = {
                "status": "review",
                "attempt": 1,
                "query_id": safe_qid,
                "judge_reasons": validated.judge_reasons,
                "retry_deadline": (
                    current_time + timedelta(seconds=REVIEW_RETRY_WINDOW_SECONDS)
                ).isoformat(),
                "query": query.model_dump(mode="json"),
                "last_answer": validated.model_dump(mode="json"),
            }
            atomic_write_json(
                review_meta_path, json.dumps(review_record, ensure_ascii=False, indent=2)
            )
            return validated

    review_meta_path.unlink(missing_ok=True)
    client_answer = sanitize_answer_for_client(validated)
    queue.complete_query(client_answer)
    _stream_answer_to_internal(
        query_id=query_id,
        validated=validated,
        base_url=base_url,
        internal_token=settings.internal_api_token,
    )
    return validated


def main() -> None:
    parser = argparse.ArgumentParser(description="Antigravity Subagent Q&A queue helper")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("inspect", help="Print pending inbox queries with GraphRAG context")
    submit_p = sub.add_parser("submit", help="Submit subagent-crafted answer from JSON file")
    submit_p.add_argument("--json-file", type=Path, required=True)
    submit_p.add_argument("--base-url", default="http://127.0.0.1:8000")
    fin_p = sub.add_parser(
        "finalize-expired", help="Finalize expired review holds (>60s) and trigger refund"
    )
    fin_p.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()

    if args.cmd == "inspect":
        print(json.dumps(inspect_pending_inbox(), ensure_ascii=False, indent=2))
    elif args.cmd == "submit":
        data = json.loads(args.json_file.read_text(encoding="utf-8"))
        if "base_url" not in data:
            data["base_url"] = args.base_url
        res = submit_subagent_answer(**data)
        print(json.dumps({"query_id": res.query_id, "judge_passed": res.judge_passed}, indent=2))
    elif args.cmd == "finalize-expired":
        expired_ids = finalize_expired_reviews(base_url=args.base_url)
        print(json.dumps({"finalized_expired": expired_ids}, indent=2))


if __name__ == "__main__":
    main()
