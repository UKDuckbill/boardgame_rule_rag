from app.graph.base import RetrievedContext
from app.schemas.qa import AnswerPayload


class JudgeValidator:
    """Verifies exception coverage, citation grounding, and analogy guardrails."""

    def __init__(self, similarity_threshold: float = 0.72) -> None:
        self.similarity_threshold = similarity_threshold

    def validate(
        self,
        answer: AnswerPayload,
        context: RetrievedContext,
    ) -> AnswerPayload:
        reasons: list[str] = []

        # 1. Forced-analogy guardrail
        if answer.structured.anchor is not None:
            sim = answer.structured.anchor_similarity
            if sim is None or sim < self.similarity_threshold:
                reasons.append(
                    f"forced_analogy: anchor similarity {sim} < {self.similarity_threshold}"
                )

        # 2. Exception coverage via grounded node attribution (paraphrase-tolerant)
        known_nodes = [
            *context.rule_chunks,
            *context.clarifying_rulings,
            *context.override_exceptions,
            *context.primary_nodes,
        ]
        used_ids = set(answer.used_node_ids)
        if known_nodes and not used_ids:
            reasons.append("missing_used_node_ids: answer must declare used_node_ids")
        for exc in context.override_exceptions:
            if exc.node_id not in used_ids:
                reasons.append(
                    f"missing_exception: '{exc.node_id}' ({exc.title}) not covered in used_node_ids"
                )

        # 3. Citation grounding (non-empty and cross-checked against retrieved context)
        if not answer.citations:
            reasons.append("missing_citation: no rulebook page or official FAQ citation attached")
        else:
            known_titles = {
                t for node in known_nodes for t in (node.title, node.localized_title("en")) if t
            }
            known_pages = {node.page_number for node in known_nodes if node.page_number is not None}
            for cite in answer.citations:
                if known_titles and cite.label not in known_titles:
                    reasons.append(
                        f"ungrounded_citation_label: '{cite.label}' not in retrieved context"
                    )
                if (
                    cite.page_number is not None
                    and known_pages
                    and cite.page_number not in known_pages
                ):
                    reasons.append(
                        f"ungrounded_citation_page: p.{cite.page_number} not in retrieved context"
                    )

        # 4. Structure integrity (Conclusion required; Anchor/Primary -> Delta ordering)
        conclusion_text = (answer.structured.conclusion or "").strip()
        mechanics_text = answer.structured.mechanics.strip()
        if not conclusion_text:
            reasons.append("empty_conclusion: conclusion cannot be empty")
        if answer.structured.anchor is not None:
            anchor_idx = answer.rendered_markdown.find(answer.structured.anchor)
            mech_idx = answer.rendered_markdown.find(mechanics_text) if mechanics_text else -1
            if anchor_idx == -1 or (mechanics_text and (mech_idx == -1 or anchor_idx > mech_idx)):
                reasons.append("structure_order: Anchor must precede Mechanics in rendered output")
        if answer.structured.delta is not None:
            primary_text = mechanics_text or conclusion_text
            primary_idx = answer.rendered_markdown.find(primary_text) if primary_text else -1
            delta_idx = answer.rendered_markdown.find(answer.structured.delta)
            if primary_idx == -1 or delta_idx == -1 or primary_idx > delta_idx:
                reasons.append("structure_order: Mechanics must precede Delta in rendered output")

        passed = len(reasons) == 0
        return answer.model_copy(
            update={
                "judge_passed": passed,
                "judge_reasons": reasons,
            }
        )
