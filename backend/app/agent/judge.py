from app.graph.base import RetrievedContext
from app.schemas.qa import AnswerPayload


class JudgeValidator:
    """Verifies exception coverage, rulebook citation grounding, and analogy guardrails."""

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

        # 2. Exception coverage (every applicable OVERRIDES node must be reflected)
        combined_text = f"{answer.structured.mechanics}\n{answer.structured.delta or ''}"
        for exc in context.override_exceptions:
            if exc.title not in combined_text:
                reasons.append(f"missing_exception: '{exc.title}' not reflected in answer")

        # 3. Citation grounding
        if not answer.citations:
            reasons.append("missing_citation: no rulebook page or official FAQ citation attached")

        # 4. Structure integrity (Anchor before Mechanics when present)
        if not answer.structured.mechanics.strip():
            reasons.append("empty_mechanics: mechanics section cannot be empty")
        if answer.structured.anchor is not None:
            anchor_idx = answer.rendered_markdown.find(answer.structured.anchor)
            mech_idx = answer.rendered_markdown.find(answer.structured.mechanics)
            if anchor_idx == -1 or mech_idx == -1 or anchor_idx > mech_idx:
                reasons.append("structure_order: Anchor must precede Mechanics in rendered output")
        if answer.structured.delta is not None:
            mech_idx = answer.rendered_markdown.find(answer.structured.mechanics)
            delta_idx = answer.rendered_markdown.find(answer.structured.delta)
            if mech_idx == -1 or delta_idx == -1 or mech_idx > delta_idx:
                reasons.append("structure_order: Mechanics must precede Delta in rendered output")

        passed = len(reasons) == 0
        return answer.model_copy(
            update={
                "judge_passed": passed,
                "judge_reasons": reasons,
            }
        )
