from app.ingestion.pdf_parser import ParsedRulebook
from app.schemas.graph import EdgeType, GameOntologyBundle, GraphEdge, GraphNode, NodeType

_EXCEPTION_HINTS = ("exception", "note:", "important", "cannot", "never", "only if", "limit")


def extract_ontology_candidates(
    game_id: str,
    prefix: str,
    parsed: ParsedRulebook,
) -> GameOntologyBundle:
    """Convert parsed rulebook text chunks & visual clues into normalized ontology candidates."""
    nodes: list[GraphNode] = []
    edges: list[GraphEdge] = []

    seen_pages: set[int] = set()
    for idx, chunk in enumerate(parsed.text_chunks):
        chunk_id = f"{prefix}:extracted_chunk:p{chunk.page_number}_{idx}"
        # Keep concise structural excerpt (no long verbatim rulebook dumps)
        excerpt = chunk.text[:180]
        nodes.append(
            GraphNode(
                node_id=chunk_id,
                node_type=NodeType.RULE_CHUNK,
                game_id=game_id,
                title=f"{game_id} p.{chunk.page_number} 블록 #{idx + 1}",
                description=excerpt,
                page_number=chunk.page_number,
                metadata={"bbox": chunk.bbox.model_dump(mode="json")},
            )
        )

        lower = chunk.text.lower()
        if any(hint in lower for hint in _EXCEPTION_HINTS):
            exc_id = f"{prefix}:extracted_exc:p{chunk.page_number}_{idx}"
            nodes.append(
                GraphNode(
                    node_id=exc_id,
                    node_type=NodeType.EXCEPTION_RULE,
                    game_id=game_id,
                    title=f"예외 후보 (p.{chunk.page_number})",
                    description=excerpt,
                    page_number=chunk.page_number,
                )
            )
            edges.append(
                GraphEdge(
                    source_id=exc_id,
                    target_id=chunk_id,
                    edge_type=EdgeType.GROUNDED_IN,
                )
            )
        seen_pages.add(chunk.page_number)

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

    return GameOntologyBundle(game_id=game_id, nodes=nodes, edges=edges)
