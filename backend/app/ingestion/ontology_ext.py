from app.ingestion.pdf_parser import ParsedRulebook
from app.schemas.graph import EdgeType, GameOntologyBundle, GraphEdge, GraphNode, NodeType

_EXCEPTION_HINTS = (
    "exception",
    "note:",
    "important",
    "cannot",
    "never",
    "only if",
    "limit",
    "unless",
    "예외",
    "주의",
    "불가",
    "금지",
    "만 가능",
    "최대",
    "제외",
)
_RULING_HINTS = ("example:", "clarification", "faq", "예시", "판정", "참고")


def extract_ontology_candidates(
    game_id: str,
    prefix: str,
    parsed: ParsedRulebook,
) -> GameOntologyBundle:
    """Convert parsed rulebook text chunks & visual clues into normalized ontology candidates."""
    nodes: list[GraphNode] = []
    edges: list[GraphEdge] = []
    page_chunk_ids: dict[int, str] = {}

    for idx, chunk in enumerate(parsed.text_chunks):
        chunk_id = f"{prefix}:extracted_chunk:p{chunk.page_number}_{idx}"
        page_chunk_ids.setdefault(chunk.page_number, chunk_id)
        # Keep concise structural excerpt (no long verbatim rulebook dumps)
        excerpt = chunk.text[:180]
        metadata: dict[str, object] = {"bbox": chunk.bbox.model_dump(mode="json")}
        if chunk.chapter_hint is not None:
            metadata["chapter_hint"] = chunk.chapter_hint.value
        if chunk.is_toc:
            metadata["is_toc"] = True

        nodes.append(
            GraphNode(
                node_id=chunk_id,
                node_type=NodeType.RULE_CHUNK,
                game_id=game_id,
                title=f"{game_id} p.{chunk.page_number} 블록 #{idx + 1}",
                description=excerpt,
                player_counts=chunk.player_counts_hint,
                page_number=chunk.page_number,
                metadata=metadata,
            )
        )

        lower = chunk.text.lower()
        if chunk.is_toc:
            continue
        if any(hint in lower for hint in _EXCEPTION_HINTS):
            exc_id = f"{prefix}:extracted_exc:p{chunk.page_number}_{idx}"
            nodes.append(
                GraphNode(
                    node_id=exc_id,
                    node_type=NodeType.EXCEPTION_RULE,
                    game_id=game_id,
                    title=f"예외 후보 (p.{chunk.page_number})",
                    description=excerpt,
                    player_counts=chunk.player_counts_hint,
                    page_number=chunk.page_number,
                )
            )
            edges.append(
                GraphEdge(
                    source_id=exc_id,
                    target_id=chunk_id,
                    edge_type=EdgeType.GROUNDED_IN,
                    player_counts=chunk.player_counts_hint,
                )
            )
        elif any(hint in lower for hint in _RULING_HINTS):
            ruling_id = f"{prefix}:extracted_ruling:p{chunk.page_number}_{idx}"
            nodes.append(
                GraphNode(
                    node_id=ruling_id,
                    node_type=NodeType.RULING,
                    game_id=game_id,
                    title=f"보충 설명 후보 (p.{chunk.page_number})",
                    description=excerpt,
                    player_counts=chunk.player_counts_hint,
                    page_number=chunk.page_number,
                )
            )
            edges.append(
                GraphEdge(
                    source_id=ruling_id,
                    target_id=chunk_id,
                    edge_type=EdgeType.GROUNDED_IN,
                    player_counts=chunk.player_counts_hint,
                )
            )

    for g_idx, glossary in enumerate(parsed.glossary_entries[:12]):
        comp_id = f"{prefix}:extracted_comp:p{glossary.page_number}_{g_idx}"
        nodes.append(
            GraphNode(
                node_id=comp_id,
                node_type=NodeType.COMPONENT,
                game_id=game_id,
                title=glossary.label,
                description=glossary.description,
                page_number=glossary.page_number,
                metadata={"bbox": glossary.bbox.model_dump(mode="json")},
            )
        )
        anchor_chunk = page_chunk_ids.get(glossary.page_number)
        if anchor_chunk is not None:
            edges.append(
                GraphEdge(
                    source_id=comp_id,
                    target_id=anchor_chunk,
                    edge_type=EdgeType.GROUNDED_IN,
                )
            )

    return GameOntologyBundle(game_id=game_id, nodes=nodes, edges=edges)
