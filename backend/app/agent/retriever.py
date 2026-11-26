import re
from collections.abc import Mapping, Sequence

from app.core.compliance import build_ai_disclosure
from app.graph.base import AnchorMatch, GraphRepository, RetrievedContext
from app.schemas.graph import GraphNode, NodeType
from app.schemas.qa import (
    AnswerPayload,
    Citation,
    DensityMode,
    Locale,
    QueryPayload,
    StructuredAnswer,
)
from app.schemas.recipe import GlossaryTerm

_Q_TOKEN_RE = re.compile(r"[0-9A-Za-z가-힣]+")


def anchor_delta_prefix(locale: Locale = "ko") -> str:
    return "- **Difference from Anchor**:" if locale == "en" else "- **앵커 게임과의 차이점**:"


def format_anchor_text(
    match: AnchorMatch,
    game_titles: Mapping[str, str],
    locale: Locale = "ko",
) -> str:
    """Format cross-game SIMILAR_TO anchor sentence for user's prior game."""
    anchor_title = game_titles.get(match.anchor_game_id, match.anchor_game_id)
    node_title = match.anchor_node.localized_title(locale)
    node_desc = match.anchor_node.localized_description(locale)
    if locale == "en":
        return (
            f"Connects to **{anchor_title}**'s '{node_title}' mechanic "
            f"(similarity {match.similarity:.0%}). {node_desc}"
        )
    return (
        f"기존에 경험하신 **{anchor_title}**의 '{node_title}' 감각과 "
        f"연결됩니다(유사도 {match.similarity:.0%}). {node_desc}"
    )


def render_answer_markdown(
    player_count: int,
    anchor_text: str | None,
    mechanics_text: str,
    delta_text: str | None,
    citations: list[Citation],
    locale: Locale = "ko",
) -> str:
    """Render standardized Anchor -> Mechanics -> Delta -> Citations markdown."""
    sections: list[str] = []
    if locale == "en":
        if anchor_text:
            sections.append(f"### Analogy (Anchor)\n{anchor_text}")
        sections.append(f"### Core Mechanics ({player_count}P Rules)\n{mechanics_text}")
        if delta_text:
            sections.append(f"### Differences & Exceptions (Delta)\n{delta_text}")
        if citations:
            cite_lines = [
                f"- {c.label}" + (f" (p.{c.page_number})" if c.page_number else "")
                for c in citations
            ]
            sections.append("### Sources\n" + "\n".join(cite_lines))
        return "\n\n".join(sections)

    if anchor_text:
        sections.append(f"### 비유 (Anchor)\n{anchor_text}")
    sections.append(f"### 정석 동작 (Mechanics · {player_count}인 기준)\n{mechanics_text}")
    if delta_text:
        sections.append(f"### 차이점 및 예외 규칙 (Delta)\n{delta_text}")
    if citations:
        cite_lines = [
            f"- {c.label}" + (f" (p.{c.page_number})" if c.page_number else "") for c in citations
        ]
        sections.append("### 출처\n" + "\n".join(cite_lines))
    return "\n\n".join(sections)


def _q_tokens(text: str) -> set[str]:
    return {t.lower() for t in _Q_TOKEN_RE.findall(text) if len(t) >= 2}


def _scope_tag(node: GraphNode, kind_label: str, locale: Locale = "ko") -> str:
    if node.player_counts:
        if locale == "en":
            joined = "·".join(str(pc) for pc in node.player_counts)
            return f"[{joined}P/{kind_label}]"
        joined = "·".join(str(pc) for pc in node.player_counts)
        return f"[{joined}인/{kind_label}]"
    return f"[{kind_label}]"


def _build_contextual_question(query: QueryPayload) -> tuple[str, str]:
    """Combine current question with recent user-turn topics for multi-turn follow-ups."""
    prior_user_turns = [
        turn.content.strip()
        for turn in query.recent_history
        if turn.role == "user" and turn.content.strip()
    ][-2:]
    history_hint = " ".join(prior_user_turns)
    if not history_hint:
        return query.question, ""
    return f"{query.question} {history_hint}".strip(), history_hint


def _pick_direct_node(
    question: str,
    context: RetrievedContext,
    history_hint: str = "",
) -> GraphNode | None:
    candidates = [
        *context.override_exceptions,
        *context.clarifying_rulings,
        *context.primary_nodes,
        *context.rule_chunks,
    ]
    if not candidates:
        return None
    q_toks = _q_tokens(question)
    h_toks = _q_tokens(history_hint) - q_toks if history_hint else set()
    q_nums = set(re.findall(r"\d+", question))
    best: GraphNode | None = None
    best_score = 0
    for idx, node in enumerate(candidates):
        haystack = (
            f"{node.title} {node.description} {node.title_en or ''} {node.description_en or ''}"
        )
        n_toks = _q_tokens(haystack)
        n_nums = set(re.findall(r"\d+", haystack))
        overlap = len(q_toks & n_toks) * 3 + len(h_toks & n_toks) + len(q_nums & n_nums) * 4
        if overlap > best_score:
            best_score = overlap
            best = node
        elif overlap == best_score and best is None and idx == 0:
            best = node
    return best if best_score > 0 else candidates[0]


def format_condition_labels(
    player_count: int,
    edition: str | None = None,
    expansion_ids: Sequence[str] | None = None,
) -> tuple[str, str]:
    """Build deterministic condition tags displayed on every Q&A answer card."""
    raw_edition = (edition or "").strip()
    clean_edition = "" if raw_edition.lower() in {"", "base", "default"} else raw_edition
    clean_expansions = sorted({exp.strip() for exp in (expansion_ids or []) if exp and exp.strip()})
    exp_count = len(clean_expansions)

    if clean_edition and exp_count:
        ko = f"{player_count}인 · {clean_edition} · 확장 {exp_count}종 포함"
        en_suffix = "expansion" if exp_count == 1 else "expansions"
        en = f"{player_count}P · {clean_edition} · +{exp_count} {en_suffix}"
    elif clean_edition:
        ko = f"{player_count}인 · {clean_edition} 기준"
        en = f"{player_count}P · {clean_edition}"
    elif exp_count:
        ko = f"{player_count}인 · 확장 {exp_count}종 포함"
        en_suffix = "expansion" if exp_count == 1 else "expansions"
        en = f"{player_count}P · +{exp_count} {en_suffix}"
    else:
        ko = f"{player_count}인 · 기본판 기준"
        en = f"{player_count}P · Base game"
    return ko, en


class LocalGraphRagSynthesizer:
    """Builds grounded Anchor->Mechanics->Delta answers from GraphRepository context."""

    def __init__(
        self,
        graph_repo: GraphRepository,
        similarity_threshold: float = 0.72,
        game_titles: Mapping[str, str] | None = None,
        game_titles_en: Mapping[str, str] | None = None,
        glossary_by_game: Mapping[str, Sequence[GlossaryTerm]] | None = None,
    ) -> None:
        self.graph_repo = graph_repo
        self.similarity_threshold = similarity_threshold
        self.game_titles: dict[str, str] = dict(game_titles) if game_titles is not None else {}
        self.game_titles_en: dict[str, str] = (
            dict(game_titles_en) if game_titles_en is not None else {}
        )
        self.glossary_by_game: dict[str, list[GlossaryTerm]] = (
            {gid: list(terms) for gid, terms in glossary_by_game.items()}
            if glossary_by_game is not None
            else {}
        )

    def _expand_glossary_aliases(self, game_id: str, text: str) -> str:
        """Append canonical ko/en terms when queries use foreign or deprecated aliases."""
        terms = self.glossary_by_game.get(game_id)
        if not terms:
            return text
        lower = text.lower()
        expansions: list[str] = []
        for term in terms:
            triggers = [
                term.source_term,
                term.term_ko,
                term.term_en,
                *term.search_aliases,
                *term.forbidden_terms,
            ]
            if any(t and t.lower() in lower for t in triggers):
                expansions.extend([term.term_ko, term.term_en, term.source_term])
        if not expansions:
            return text
        unique_extra = " ".join(dict.fromkeys(tok for tok in expansions if tok))
        return f"{text} {unique_extra}".strip()

    def retrieve(self, query: QueryPayload) -> RetrievedContext:
        contextual_question, _ = _build_contextual_question(query)
        normalized_question = self._expand_glossary_aliases(query.game_id, contextual_question)
        return self.graph_repo.retrieve_context(
            game_id=query.game_id,
            linked_node_ids=query.linked_node_ids,
            player_count=query.player_count,
            question=normalized_question,
            player_profile=query.player_profile,
            similarity_threshold=self.similarity_threshold,
        )

    def synthesize(
        self,
        query: QueryPayload,
        context: RetrievedContext,
        worker_name: str = "local-subagent-graphrag",
    ) -> AnswerPayload:
        locale: Locale = query.locale
        title_lookup = (
            self.game_titles_en if locale == "en" and self.game_titles_en else self.game_titles
        )
        _, history_hint = _build_contextual_question(query)
        normalized_question = self._expand_glossary_aliases(query.game_id, query.question)

        anchor_text: str | None = None
        anchor_game_id: str | None = None
        anchor_similarity: float | None = None

        if context.anchor_match is not None:
            match = context.anchor_match
            anchor_text = format_anchor_text(match, title_lookup, locale=locale)
            anchor_game_id = match.anchor_game_id
            anchor_similarity = match.similarity

        mechanics_parts: list[str] = []
        lead_node = _pick_direct_node(normalized_question, context, history_hint=history_hint)
        exc_label = "Exception" if locale == "en" else "예외 규칙"
        ruling_label = "Official FAQ/Ruling" if locale == "en" else "공식 FAQ/재정"
        summary_word = "Summary" if locale == "en" else "핵심 요약"

        if lead_node is not None:
            lead_title = lead_node.localized_title(locale)
            lead_desc = lead_node.localized_description(locale)
            if lead_node.node_type == NodeType.EXCEPTION_RULE:
                lead_prefix = (
                    f"{summary_word} · {_scope_tag(lead_node, exc_label, locale)} {lead_title}"
                )
            elif lead_node.node_type == NodeType.RULING:
                lead_prefix = (
                    f"{summary_word} · {_scope_tag(lead_node, ruling_label, locale)} {lead_title}"
                )
            else:
                lead_prefix = f"{summary_word} ({lead_title})"
            mechanics_parts.append(f"- **{lead_prefix}**: {lead_desc}")
        lead_id = lead_node.node_id if lead_node is not None else None

        if query.density_mode == DensityMode.DENSE:
            for node in context.primary_nodes:
                if node.node_id != lead_id:
                    n_title = node.localized_title(locale)
                    n_desc = node.localized_description(locale)
                    mechanics_parts.append(f"- **{n_title}**: {n_desc}")
            for chunk in context.rule_chunks[:3]:
                if chunk.node_id != lead_id and chunk.node_id not in {
                    n.node_id for n in context.primary_nodes
                }:
                    ref_word = "Ref" if locale == "en" else "근거"
                    c_desc = chunk.localized_description(locale)
                    mechanics_parts.append(f"- ({ref_word} p.{chunk.page_number or '?'}) {c_desc}")
        else:
            top_nodes = context.primary_nodes[:2] or context.rule_chunks[:2]
            for node in top_nodes:
                if node.node_id != lead_id:
                    n_title = node.localized_title(locale)
                    n_desc = node.localized_description(locale)
                    mechanics_parts.append(f"- **{n_title}**: {n_desc}")

        if not mechanics_parts:
            if locale == "en":
                mechanics_parts.append(
                    f"Insufficient ontology nodes linked to slide '{query.slide_id}' "
                    f"for {query.player_count}P; please check the official rulebook."
                )
            else:
                mechanics_parts.append(
                    f"{query.player_count}인 기준 '{query.slide_id}' 슬라이드에 연결된 "
                    "세부 온톨로지 노드가 부족하여 기본 룰북 확인이 필요합니다."
                )

        mechanics_text = "\n".join(mechanics_parts)

        delta_parts: list[str] = []
        if context.anchor_match:
            delta_note = context.anchor_match.localized_delta_note(locale)
            if delta_note:
                delta_parts.append(f"{anchor_delta_prefix(locale)} {delta_note}")
        for exc in context.override_exceptions:
            if exc.node_id == lead_id:
                continue
            tag = _scope_tag(exc, exc_label, locale)
            delta_parts.append(
                f"- **{tag} {exc.localized_title(locale)}**: {exc.localized_description(locale)}"
            )
        for ruling in context.clarifying_rulings:
            if ruling.node_id == lead_id:
                continue
            tag = _scope_tag(ruling, ruling_label, locale)
            r_title = ruling.localized_title(locale)
            r_desc = ruling.localized_description(locale)
            delta_parts.append(f"- **{tag} {r_title}**: {r_desc}")

        delta_text = "\n".join(delta_parts) if delta_parts else None

        citations = self._build_citations(context, locale=locale)
        used_node_ids = [
            n.node_id
            for n in (
                context.primary_nodes
                + context.override_exceptions
                + context.clarifying_rulings
                + context.rule_chunks
            )
        ]

        rendered_markdown = render_answer_markdown(
            player_count=query.player_count,
            anchor_text=anchor_text,
            mechanics_text=mechanics_text,
            delta_text=delta_text,
            citations=citations,
            locale=locale,
        )

        clean_expansions = sorted({exp for exp in query.expansion_ids if exp})
        condition_ko, condition_en = format_condition_labels(
            query.player_count,
            query.edition,
            clean_expansions,
        )

        return AnswerPayload(
            query_id=query.query_id,
            game_id=query.game_id,
            player_count=query.player_count,
            edition=query.edition,
            expansion_ids=clean_expansions,
            condition_label_ko=condition_ko,
            condition_label_en=condition_en,
            cache_hit=False,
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
            ai_disclosure=build_ai_disclosure(worker_name=worker_name, locale=locale),
        )

    def _build_citations(self, context: RetrievedContext, locale: Locale = "ko") -> list[Citation]:
        citations: list[Citation] = []
        seen: set[tuple[str, int | None]] = set()

        def _append(source_type: str, node: GraphNode) -> None:
            label = node.localized_title(locale)
            key = (label, node.page_number)
            if key in seen:
                return
            seen.add(key)
            citations.append(
                Citation(
                    source_type=source_type,  # type: ignore[arg-type]
                    label=label,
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
