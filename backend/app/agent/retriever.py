from app.core.compliance import build_ai_disclosure
from app.graph.base import GraphRepository, RetrievedContext
from app.schemas.graph import GraphNode, NodeType
from app.schemas.qa import (
    AnswerPayload,
    Citation,
    DensityMode,
    QueryPayload,
    StructuredAnswer,
)

GAME_TITLE_KO: dict[str, str] = {
    "splendor": "스플렌더",
    "century_spice_road": "센추리: 향신료의 길",
    "orleans": "오를레앙",
    "quacks_of_quedlinburg": "돌팔이 약장수",
    "age_of_innovation": "혁신의 시대",
    "gaia_project": "가이아 프로젝트",
}


class LocalGraphRagSynthesizer:
    """Builds grounded Anchor->Mechanics->Delta answers from GraphRepository context."""

    def __init__(self, graph_repo: GraphRepository, similarity_threshold: float = 0.72) -> None:
        self.graph_repo = graph_repo
        self.similarity_threshold = similarity_threshold

    def retrieve(self, query: QueryPayload) -> RetrievedContext:
        return self.graph_repo.retrieve_context(
            game_id=query.game_id,
            linked_node_ids=query.linked_node_ids,
            player_count=query.player_count,
            question=query.question,
            player_profile=query.player_profile,
            similarity_threshold=self.similarity_threshold,
        )

    def synthesize(
        self,
        query: QueryPayload,
        context: RetrievedContext,
        worker_name: str = "local-subagent-graphrag",
    ) -> AnswerPayload:
        anchor_text: str | None = None
        anchor_game_id: str | None = None
        anchor_similarity: float | None = None

        if context.anchor_match is not None:
            match = context.anchor_match
            anchor_title = GAME_TITLE_KO.get(match.anchor_game_id, match.anchor_game_id)
            anchor_text = (
                f"기존에 경험하신 **{anchor_title}**의 '{match.anchor_node.title}' 감각과 "
                f"연결됩니다(유사도 {match.similarity:.0%}). {match.anchor_node.description}"
            )
            anchor_game_id = match.anchor_game_id
            anchor_similarity = match.similarity

        mechanics_parts: list[str] = []
        if query.density_mode == DensityMode.DENSE:
            for node in context.primary_nodes:
                mechanics_parts.append(f"- **{node.title}**: {node.description}")
            for chunk in context.rule_chunks[:3]:
                if chunk.node_id not in {n.node_id for n in context.primary_nodes}:
                    mechanics_parts.append(
                        f"- (근거 p.{chunk.page_number or '?'}) {chunk.description}"
                    )
        else:
            # Concise mode prioritizes primary action summary & key numeric rule chunks
            top_nodes = context.primary_nodes[:2] or context.rule_chunks[:2]
            for node in top_nodes:
                mechanics_parts.append(f"- **{node.title}**: {node.description}")

        if not mechanics_parts:
            mechanics_parts.append(
                f"{query.player_count}인 기준 '{query.slide_id}' 슬라이드에 연결된 "
                "세부 온톨로지 노드가 부족하여 기본 룰북 확인이 필요합니다."
            )

        mechanics_text = "\n".join(mechanics_parts)

        delta_parts: list[str] = []
        if context.anchor_match and context.anchor_match.delta_note:
            delta_parts.append(f"- **앵커 게임과의 차이점**: {context.anchor_match.delta_note}")
        for exc in context.override_exceptions:
            delta_parts.append(
                f"- **[{query.player_count}인/예외 규칙] {exc.title}**: {exc.description}"
            )
        for ruling in context.clarifying_rulings:
            delta_parts.append(f"- **[공식 FAQ/재정] {ruling.title}**: {ruling.description}")

        delta_text = "\n".join(delta_parts) if delta_parts else None

        citations = self._build_citations(context)
        used_node_ids = [
            n.node_id
            for n in (
                context.primary_nodes
                + context.override_exceptions
                + context.clarifying_rulings
                + context.rule_chunks
            )
        ]

        sections: list[str] = []
        if anchor_text:
            sections.append(f"### 비유 (Anchor)\n{anchor_text}")
        sections.append(
            f"### 정석 동작 (Mechanics · {query.player_count}인 기준)\n{mechanics_text}"
        )
        if delta_text:
            sections.append(f"### 차이점 및 예외 규칙 (Delta)\n{delta_text}")
        if citations:
            cite_lines = [
                f"- {c.label}" + (f" (p.{c.page_number})" if c.page_number else "")
                for c in citations
            ]
            sections.append("### 출처\n" + "\n".join(cite_lines))

        rendered_markdown = "\n\n".join(sections)

        return AnswerPayload(
            query_id=query.query_id,
            game_id=query.game_id,
            player_count=query.player_count,
            structured=StructuredAnswer(
                anchor=anchor_text,
                anchor_game_id=anchor_game_id,
                anchor_similarity=anchor_similarity,
                mechanics=mechanics_text,
                delta=delta_text,
            ),
            rendered_markdown=rendered_markdown,
            citations=citations,
            used_node_ids=list(dict.fromkeys(used_node_ids)),
            judge_passed=False,
            judge_reasons=[],
            ai_disclosure=build_ai_disclosure(worker_name=worker_name),
        )

    def _build_citations(self, context: RetrievedContext) -> list[Citation]:
        citations: list[Citation] = []
        seen: set[tuple[str, int | None]] = set()

        def _append(source_type: str, node: GraphNode) -> None:
            key = (node.title, node.page_number)
            if key in seen:
                return
            seen.add(key)
            citations.append(
                Citation(
                    source_type=source_type,  # type: ignore[arg-type]
                    label=node.title,
                    page_number=node.page_number,
                    url=node.source_url,
                )
            )

        for chunk in context.rule_chunks:
            _append("rulebook", chunk)
        for ruling in context.clarifying_rulings:
            source_type = "official_faq" if ruling.source_url else "ruling"
            _append(source_type, ruling)
        for exc in context.override_exceptions:
            if exc.page_number is not None:
                _append("rulebook", exc)

        # Fallback to primary node page numbers if no explicit RuleChunk was linked
        if not citations:
            for node in context.primary_nodes:
                if node.node_type == NodeType.RULE_CHUNK or node.page_number is not None:
                    _append("rulebook", node)

        return citations
