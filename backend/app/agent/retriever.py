import re
from collections.abc import Mapping, Sequence

from app.core.compliance import build_ai_disclosure
from app.graph.base import AnchorMatch, GraphRepository, RetrievedContext
from app.schemas.graph import EdgeType, GraphNode, NodeType
from app.schemas.qa import (
    AnswerPayload,
    Citation,
    DensityMode,
    Locale,
    QueryPayload,
    StructuredAnswer,
)
from app.schemas.recipe import ExpansionPatch, GameRecipe, GlossaryTerm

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
    *,
    conclusion: str | None = None,
    other_count_notes: Sequence[str] = (),
) -> str:
    """Render conclusion-first grounded answer without fixed '정석 동작' headings."""
    del player_count
    sections: list[str] = []
    clean_conclusion = (conclusion or "").strip()
    if clean_conclusion:
        sections.append(clean_conclusion)
    clean_notes = [note.strip() for note in other_count_notes if note and note.strip()]
    if clean_notes:
        sections.append("\n".join(f"- {note}" for note in clean_notes))
    if anchor_text and anchor_text.strip():
        sections.append(anchor_text.strip())
    if mechanics_text and mechanics_text.strip():
        sections.append(mechanics_text.strip())
    if delta_text and delta_text.strip():
        sections.append(delta_text.strip())
    if citations:
        if locale == "en":
            cite_lines = [
                f"- {c.label}" + (f" (Rulebook p.{c.page_number})" if c.page_number else "")
                for c in citations
            ]
        else:
            cite_lines = [
                f"- {c.label}" + (f" (룰북 {c.page_number}쪽)" if c.page_number else "")
                for c in citations
            ]
        sections.append("\n".join(cite_lines))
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
    expansion_titles: Mapping[str, str] | None = None,
    expansion_titles_en: Mapping[str, str] | None = None,
) -> tuple[str, str]:
    """Build deterministic condition tags displayed on every Q&A answer card."""
    raw_edition = (edition or "").strip()
    clean_edition = "" if raw_edition.lower() in {"", "base", "default"} else raw_edition
    clean_expansions = sorted({exp.strip() for exp in (expansion_ids or []) if exp and exp.strip()})
    exp_count = len(clean_expansions)

    resolved_ko = (
        [
            expansion_titles[e]
            for e in clean_expansions
            if expansion_titles and e in expansion_titles
        ]
        if expansion_titles
        else []
    )
    resolved_en = (
        [
            expansion_titles_en[e]
            for e in clean_expansions
            if expansion_titles_en and e in expansion_titles_en
        ]
        if expansion_titles_en
        else []
    )

    if exp_count and len(resolved_ko) == exp_count:
        exp_ko = ", ".join(resolved_ko)
        exp_en = ", ".join(resolved_en) if len(resolved_en) == exp_count else exp_ko
        if clean_edition:
            ko = f"{player_count}인 · {clean_edition} · {exp_ko} 적용"
            en = f"{player_count}P · {clean_edition} · {exp_en}"
        else:
            ko = f"{player_count}인 · {exp_ko} 적용"
            en = f"{player_count}P · {exp_en}"
        return ko, en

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
        expansion_patches_by_game: Mapping[str, Mapping[str, ExpansionPatch]] | None = None,
        expansion_titles: Mapping[str, Mapping[str, str]] | None = None,
        expansion_titles_en: Mapping[str, Mapping[str, str]] | None = None,
        recipes_by_game: Mapping[str, GameRecipe] | None = None,
    ) -> None:
        self.graph_repo = graph_repo
        self.similarity_threshold = similarity_threshold
        self.game_titles: dict[str, str] = dict(game_titles) if game_titles is not None else {}
        self.game_titles_en: dict[str, str] = (
            dict(game_titles_en) if game_titles_en is not None else {}
        )
        self.recipes_by_game: dict[str, GameRecipe] = (
            dict(recipes_by_game) if recipes_by_game is not None else {}
        )
        self.glossary_by_game: dict[str, list[GlossaryTerm]] = (
            {gid: list(terms) for gid, terms in glossary_by_game.items()}
            if glossary_by_game is not None
            else {}
        )
        self.expansion_patches_by_game: dict[str, dict[str, ExpansionPatch]] = (
            {gid: dict(pmap) for gid, pmap in expansion_patches_by_game.items()}
            if expansion_patches_by_game is not None
            else {}
        )
        self.expansion_titles: dict[str, dict[str, str]] = (
            {gid: dict(tmap) for gid, tmap in expansion_titles.items()}
            if expansion_titles is not None
            else {}
        )
        self.expansion_titles_en: dict[str, dict[str, str]] = (
            {gid: dict(tmap) for gid, tmap in expansion_titles_en.items()}
            if expansion_titles_en is not None
            else {}
        )

    def _active_patches(self, game_id: str, expansion_ids: Sequence[str]) -> list[ExpansionPatch]:
        if not expansion_ids:
            return []
        patches = self.expansion_patches_by_game.get(game_id) or {}
        found = [patches[eid] for eid in expansion_ids if eid in patches]
        return sorted(found, key=lambda p: (p.merge_priority, p.expansion_id))

    def _expand_glossary_aliases(
        self,
        game_id: str,
        text: str,
        expansion_ids: Sequence[str] = (),
    ) -> str:
        """Append canonical ko/en terms when queries use foreign or deprecated aliases."""
        terms = list(self.glossary_by_game.get(game_id) or [])
        for patch in self._active_patches(game_id, expansion_ids):
            terms.extend(patch.glossary_added)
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

    def _extract_component_notes(self, query: QueryPayload) -> list[str]:
        """Collect anatomy zone notes and icon legend definitions for the query/slide."""
        recipe = self.recipes_by_game.get(query.game_id)
        if recipe is None:
            return []
        notes: list[str] = []
        locale = query.locale
        focus_cids: list[str] = []
        for ch in recipe.chapters:
            for st in ch.steps:
                if st.step_id == query.slide_id:
                    if st.scene and st.scene.focus_component_ids:
                        focus_cids.extend(st.scene.focus_component_ids)
                    for mut in st.mutations:
                        if mut.target_component_id:
                            focus_cids.append(mut.target_component_id)
                    break

        comp_map = {c.component_id: c for c in recipe.components}
        ordered_cids = list(dict.fromkeys([*focus_cids, *recipe.component_layouts.keys()]))
        for cid in ordered_cids:
            layout = recipe.component_layouts.get(cid)
            if layout is None:
                continue
            comp = comp_map.get(cid)
            c_label = (
                (comp.label_en if locale == "en" and comp.label_en else comp.label)
                if comp is not None
                else cid
            )
            for zone in layout.zones:
                z_label = zone.label_en if locale == "en" and zone.label_en else zone.label
                z_note = zone.note_en if locale == "en" and zone.note_en else zone.note
                if z_note and z_note.strip():
                    notes.append(f"[ANATOMY] {c_label} · {z_label}: {z_note.strip()}")
                if len(notes) >= 6:
                    break
            if len(notes) >= 6:
                break

        for entry in recipe.icon_legend[:6]:
            e_label = entry.label_en if locale == "en" and entry.label_en else entry.label
            e_meaning = entry.meaning_en if locale == "en" and entry.meaning_en else entry.meaning
            if e_meaning and e_meaning.strip():
                notes.append(f"[ICON] {e_label}: {e_meaning.strip()}")
        return notes[:10]

    def retrieve(self, query: QueryPayload) -> RetrievedContext:
        contextual_question, _ = _build_contextual_question(query)
        normalized_question = self._expand_glossary_aliases(
            query.game_id, contextual_question, query.expansion_ids
        )
        ctx = self.graph_repo.retrieve_context(
            game_id=query.game_id,
            linked_node_ids=query.linked_node_ids,
            player_count=query.player_count,
            question=normalized_question,
            player_profile=query.player_profile,
            similarity_threshold=self.similarity_threshold,
        )
        component_notes = self._extract_component_notes(query)
        patches = self._active_patches(query.game_id, query.expansion_ids)
        if not patches:
            if not component_notes:
                return ctx
            return RetrievedContext(
                primary_nodes=ctx.primary_nodes,
                override_exceptions=ctx.override_exceptions,
                clarifying_rulings=ctx.clarifying_rulings,
                rule_chunks=ctx.rule_chunks,
                anchor_match=ctx.anchor_match,
                component_notes=component_notes,
            )

        removed_ids = {nid for patch in patches for nid in patch.ontology.nodes_removed}
        primary = [n for n in ctx.primary_nodes if n.node_id not in removed_ids]
        overrides = [n for n in ctx.override_exceptions if n.node_id not in removed_ids]
        rulings = [n for n in ctx.clarifying_rulings if n.node_id not in removed_ids]
        chunks = [n for n in ctx.rule_chunks if n.node_id not in removed_ids]
        seen = {n.node_id for n in (primary + overrides + rulings + chunks)}

        def _add(bucket: list[GraphNode], node: GraphNode) -> None:
            if node.node_id not in seen:
                seen.add(node.node_id)
                bucket.append(node)

        exp_nodes: dict[str, GraphNode] = {}
        for patch in patches:
            for node in patch.ontology.nodes_added:
                if (
                    node.player_counts is None
                    or query.player_count in node.player_counts
                ) and node.node_id not in removed_ids:
                    exp_nodes[node.node_id] = node

        q_toks = _q_tokens(normalized_question)
        linked_set = set(query.linked_node_ids)
        for nid, node in exp_nodes.items():
            title_desc = (
                f"{node.title} {node.description} {node.title_en or ''} {node.description_en or ''}"
            )
            if nid in linked_set or (q_toks & _q_tokens(title_desc)):
                if node.node_type == NodeType.EXCEPTION_RULE:
                    _add(overrides, node)
                elif node.node_type == NodeType.RULING:
                    _add(rulings, node)
                elif node.node_type == NodeType.RULE_CHUNK:
                    _add(chunks, node)
                else:
                    _add(primary, node)

        anchor_ids = {n.node_id for n in primary} | linked_set
        for patch in patches:
            for edge in patch.ontology.edges_added:
                if edge.player_counts is not None and query.player_count not in edge.player_counts:
                    continue
                if edge.edge_type == EdgeType.GROUNDED_IN and edge.source_id in seen:
                    tgt = exp_nodes.get(edge.target_id) or self.graph_repo.get_node(edge.target_id)
                    if tgt is not None:
                        _add(chunks, tgt)
                elif edge.edge_type == EdgeType.OVERRIDES and (
                    edge.target_id in anchor_ids or edge.source_id in seen
                ):
                    src = exp_nodes.get(edge.source_id) or self.graph_repo.get_node(edge.source_id)
                    if src is not None:
                        _add(overrides, src)
                elif edge.edge_type == EdgeType.CLARIFIES and (
                    edge.target_id in anchor_ids or edge.source_id in seen
                ):
                    src = exp_nodes.get(edge.source_id) or self.graph_repo.get_node(edge.source_id)
                    if src is not None:
                        _add(rulings, src)

        return RetrievedContext(
            primary_nodes=primary,
            override_exceptions=overrides,
            clarifying_rulings=rulings,
            rule_chunks=chunks,
            anchor_match=ctx.anchor_match,
            component_notes=component_notes,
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
        normalized_question = self._expand_glossary_aliases(
            query.game_id, query.question, query.expansion_ids
        )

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

        conclusion_text = (
            lead_node.localized_description(locale).strip()
            if lead_node is not None and lead_node.localized_description(locale).strip()
            else mechanics_parts[0]
        )
        other_count_notes: list[str] = []
        for node in [*context.override_exceptions, *context.clarifying_rulings]:
            if node.player_counts and query.player_count not in node.player_counts:
                counts_str = "·".join(str(pc) for pc in node.player_counts)
                suffix = f"{counts_str}P" if locale == "en" else f"{counts_str}인"
                other_count_notes.append(f"{suffix}: {node.localized_title(locale)}")

        rendered_markdown = render_answer_markdown(
            player_count=query.player_count,
            anchor_text=anchor_text,
            mechanics_text=mechanics_text,
            delta_text=delta_text,
            citations=citations,
            locale=locale,
            conclusion=conclusion_text,
            other_count_notes=other_count_notes,
        )

        clean_expansions = sorted({exp for exp in query.expansion_ids if exp})
        condition_ko, condition_en = format_condition_labels(
            query.player_count,
            query.edition,
            clean_expansions,
            expansion_titles=self.expansion_titles.get(query.game_id),
            expansion_titles_en=self.expansion_titles_en.get(query.game_id),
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
                conclusion=conclusion_text,
                other_count_notes=other_count_notes,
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
