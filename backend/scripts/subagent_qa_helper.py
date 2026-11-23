import argparse
import json
from pathlib import Path

import httpx

from app.agent.judge import JudgeValidator
from app.agent.queue import FileQueueAdapter, validate_safe_id
from app.agent.retriever import LocalGraphRagSynthesizer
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
)


def inspect_pending_inbox() -> list[dict[str, object]]:
    """Return pending query payloads from data/queue/inbox/ for subagent inspection."""
    settings = get_settings()
    queue = FileQueueAdapter(settings.queue_dir)
    repo = build_graph_repository(settings)
    title_maps = RecipeCatalog(settings.recipes_dir).title_maps_by_locale()
    items: list[dict[str, object]] = []
    for qid in queue.list_inbox_ids():
        raw_path = queue.inbox_dir / f"{qid}.json"
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        synth = LocalGraphRagSynthesizer(
            repo,
            settings.similarity_analogy_threshold,
            game_titles=title_maps["ko"],
            game_titles_en=title_maps["en"],
        )
        q_obj = QueryPayload.model_validate(raw)
        ctx = synth.retrieve(q_obj)
        items.append(
            {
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
    return items


def submit_subagent_answer(
    query_id: str,
    mechanics: str,
    anchor: str | None = None,
    anchor_game_id: str | None = None,
    anchor_similarity: float | None = None,
    delta: str | None = None,
    citations: list[dict[str, object]] | None = None,
    base_url: str = "http://127.0.0.1:8000",
) -> AnswerPayload:
    """Claim inbox query, run JudgeValidator, write outbox, and stream to internal API."""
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

    catalog = RecipeCatalog(settings.recipes_dir)
    title_maps = catalog.title_maps_by_locale()
    synth = LocalGraphRagSynthesizer(
        repo,
        settings.similarity_analogy_threshold,
        game_titles=title_maps["ko"],
        game_titles_en=title_maps["en"],
    )
    ctx = synth.retrieve(query)

    sections: list[str] = []
    if anchor:
        sections.append(f"### 비유 (Anchor)\n{anchor}")
    sections.append(f"### 정석 동작 (Mechanics · {query.player_count}인 기준)\n{mechanics}")
    if delta:
        sections.append(f"### 차이점 및 예외 규칙 (Delta)\n{delta}")
    rendered = "\n\n".join(sections)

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

    draft = AnswerPayload(
        query_id=query_id,
        game_id=query.game_id,
        player_count=query.player_count,
        structured=StructuredAnswer(
            anchor=anchor,
            anchor_game_id=anchor_game_id,
            anchor_similarity=anchor_similarity,
            mechanics=mechanics,
            delta=delta,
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
    queue.complete_query(validated)
    if not validated.judge_passed:
        queue.quarantine_review(
            query_id=query_id,
            reason="; ".join(validated.judge_reasons) or "judge_failed",
            answer=validated,
            kind="judge",
        )

    url = f"{base_url.rstrip('/')}/api/v1/internal/qa/{query_id}/stream"
    headers = {"X-Internal-Token": settings.internal_api_token}
    with httpx.Client(timeout=10.0, trust_env=False) as client:
        chunk_size = 64
        chunks = [
            validated.rendered_markdown[i : i + chunk_size]
            for i in range(0, len(validated.rendered_markdown), chunk_size)
        ]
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
                answer=validated,
            ).model_dump(mode="json"),
            headers=headers,
        ).raise_for_status()
    return validated


def main() -> None:
    parser = argparse.ArgumentParser(description="Antigravity Subagent Q&A queue helper")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("inspect", help="Print pending inbox queries with GraphRAG context")
    submit_p = sub.add_parser("submit", help="Submit subagent-crafted answer from JSON file")
    submit_p.add_argument("--json-file", type=Path, required=True)
    submit_p.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()

    if args.cmd == "inspect":
        print(json.dumps(inspect_pending_inbox(), ensure_ascii=False, indent=2))
    elif args.cmd == "submit":
        data = json.loads(args.json_file.read_text(encoding="utf-8"))
        if "base_url" not in data:
            data["base_url"] = args.base_url
        res = submit_subagent_answer(**data)
        print(json.dumps({"query_id": res.query_id, "judge_passed": res.judge_passed}, indent=2))


if __name__ == "__main__":
    main()
