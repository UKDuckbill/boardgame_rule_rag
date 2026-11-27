import hashlib
import json
import logging
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from app.agent.judge import JudgeValidator
from app.agent.retriever import (
    anchor_delta_prefix,
    format_anchor_text,
    format_condition_labels,
    render_answer_markdown,
)
from app.core.compliance import build_ai_disclosure
from app.graph.base import GraphRepository
from app.schemas.qa import AnswerPayload, DensityMode, Locale, QueryPayload

logger = logging.getLogger(__name__)

_NUM_RE = re.compile(r"\d+")
_ANCHOR_DELTA_PREFIXES = (
    "- **앵커 게임과의 차이점**:",
    "- **Difference from Anchor**:",
)
_PHASE_KEYWORDS = (
    "세팅",
    "setup",
    "라운드",
    "round",
    "액션",
    "action",
    "정리",
    "cleanup",
    "종료",
    "end",
    "폭발",
    "가이아",
    "파워",
    "예약",
    "시작",
    "start",
    "begin",
    "끝",
    "반납",
    "return",
    "획득",
    "gain",
    "버려",
    "버림",
    "버리",
    "discard",
    "턴",
    "turn",
    "충전",
    "charge",
    "소각",
    "burn",
    "방문",
    "예외",
    "exception",
    "pass",
    "패스",
)
_NEGATION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("neg:없", re.compile(r"없")),
    ("neg:않", re.compile(r"않")),
    ("neg:못", re.compile(r"(?:^|\s)못")),
    ("neg:안", re.compile(r"(?:^|\s)안\s*(?:되|돼|됨|해|할|받|가|내|놓|쓰|줄)")),
    ("neg:불가", re.compile(r"불가")),
    ("neg:금지", re.compile(r"금지")),
    ("neg:en_not", re.compile(r"\b(?:not|never|cannot|can't|won't|without|unable|forbidden)\b")),
)


_WHITESPACE_RE = re.compile(r"\s+")


def normalize_question(text: str) -> str:
    """Exact-match cache key text: NFC-normalize and drop every whitespace character.

    Nothing else is changed (case, punctuation and all other characters must match), so a
    cached answer is reused only for the very same question typed with different spacing.
    """
    return _WHITESPACE_RE.sub("", unicodedata.normalize("NFC", text))


def extract_guard_tokens(text: str) -> tuple[set[str], set[str]]:
    numbers = set(_NUM_RE.findall(text))
    lower = text.lower()
    phases = {kw for kw in _PHASE_KEYWORDS if kw in lower}
    for tag, pattern in _NEGATION_PATTERNS:
        if pattern.search(lower):
            phases.add(tag)
    return numbers, phases


def make_cache_id(query: QueryPayload, question_norm: str) -> str:
    """Build deterministic user-agnostic key across edition, expansions, and locale."""
    linked = ",".join(sorted(query.linked_node_ids))
    expansions = ",".join(sorted({exp for exp in query.expansion_ids if exp}))
    edition = (query.edition or "base").strip() or "base"
    raw = (
        f"{query.game_id}|{edition}|{expansions}|{query.player_count}|"
        f"{DensityMode(query.density_mode).value}|{query.locale}|{linked}|{question_norm}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def strip_anchor_for_cache(answer: AnswerPayload) -> AnswerPayload:
    """Strip user-specific Anchor analogy and anchor delta note before caching facts."""
    delta_lines = [
        line
        for line in (answer.structured.delta or "").splitlines()
        if not any(line.strip().startswith(prefix) for prefix in _ANCHOR_DELTA_PREFIXES)
    ]
    clean_delta = "\n".join(delta_lines).strip() or None
    clean_structured = answer.structured.model_copy(
        update={
            "anchor": None,
            "anchor_game_id": None,
            "anchor_similarity": None,
            "delta": clean_delta,
        }
    )
    rendered = render_answer_markdown(
        player_count=answer.player_count,
        anchor_text=None,
        mechanics_text=clean_structured.mechanics,
        delta_text=clean_delta,
        citations=answer.citations,
        locale=answer.ai_disclosure.locale,
        conclusion=clean_structured.conclusion,
        other_count_notes=clean_structured.other_count_notes,
    )
    return answer.model_copy(
        update={
            "structured": clean_structured,
            "rendered_markdown": rendered,
        }
    )


@dataclass
class CacheEntry:
    """Cached canonical fact Q&A item indexed by pre-filter context and guard tokens."""

    cache_id: str
    game_id: str
    player_count: int
    linked_node_ids: frozenset[str]
    question_norm: str
    question: str
    numbers: set[str]
    phases: set[str]
    answer: AnswerPayload
    density_mode: DensityMode = DensityMode.DENSE
    locale: Locale = "ko"
    edition: str = "base"
    expansion_ids: tuple[str, ...] = ()
    slide_id: str = "overview"
    hit_count: int = 0
    cache_source: str = "exact"


class TwoStageSemanticCache:
    """Exact-question answer cache -> per-user Anchor + Judge.

    A hit requires the same game, player count, density, locale, linked scene nodes and the
    same question text after removing whitespace (see `normalize_question`). No similarity
    matching is done, so differently worded questions always go to the answer pipeline.
    """

    def __init__(
        self,
        max_entries: int = 1000,
        graph_repo: GraphRepository | None = None,
        game_titles: Mapping[str, str] | None = None,
        game_titles_en: Mapping[str, str] | None = None,
        expansion_titles: Mapping[str, Mapping[str, str]] | None = None,
        expansion_titles_en: Mapping[str, Mapping[str, str]] | None = None,
        similarity_analogy_threshold: float = 0.72,
        judge: JudgeValidator | None = None,
    ) -> None:
        self.max_entries = max_entries
        self.graph_repo = graph_repo
        self.game_titles: dict[str, str] = dict(game_titles) if game_titles is not None else {}
        self.game_titles_en: dict[str, str] = (
            dict(game_titles_en) if game_titles_en is not None else {}
        )
        self.expansion_titles: dict[str, dict[str, str]] = (
            {gid: dict(m) for gid, m in expansion_titles.items()}
            if expansion_titles is not None
            else {}
        )
        self.expansion_titles_en: dict[str, dict[str, str]] = (
            {gid: dict(m) for gid, m in expansion_titles_en.items()}
            if expansion_titles_en is not None
            else {}
        )
        self.similarity_analogy_threshold = similarity_analogy_threshold
        self.judge = judge or JudgeValidator(similarity_threshold=similarity_analogy_threshold)
        self._entries: dict[str, CacheEntry] = {}
        self.lookup_errors: int = 0
        self.last_error: str | None = None
        if self.graph_repo is not None:
            self.load_from_repository()

    def load_from_repository(self) -> int:
        """Hydrate in-memory cache from backing GraphRepository store (e.g. Postgres)."""
        if self.graph_repo is None:
            return 0
        try:
            records = self.graph_repo.load_semantic_cache_entries(limit=self.max_entries)
        except Exception as exc:
            self.lookup_errors += 1
            self.last_error = f"load_semantic_cache_records: {type(exc).__name__}: {exc}"
            logger.error("Failed to load semantic cache records from repository: %s", exc)
            return 0
        loaded = 0
        for query, answer, hit_count, cache_source in records:
            if (
                self._put_memory(
                    query,
                    answer,
                    initial_hit_count=hit_count,
                    cache_source_override=cache_source,
                )
                is not None
            ):
                loaded += 1
        return loaded

    def _put_memory(
        self,
        query: QueryPayload,
        answer: AnswerPayload,
        *,
        initial_hit_count: int = 0,
        cache_source_override: str | None = None,
    ) -> CacheEntry | None:
        if not answer.judge_passed:
            return None
        resolved_q = (answer.structured.resolved_question or "").strip()
        if answer.structured.used_history and not resolved_q:
            return None
        is_resolved_followup = bool(answer.structured.used_history and resolved_q)
        target_question = resolved_q if is_resolved_followup else query.question
        source_tag = cache_source_override or (
            "resolved_followup" if is_resolved_followup else "exact"
        )
        canonical_answer = strip_anchor_for_cache(answer)
        canonical_query = query.model_copy(
            update={"question": target_question, "player_profile": [], "recent_history": []}
        )
        q_norm = normalize_question(canonical_query.question)
        numbers, phases = extract_guard_tokens(q_norm)
        linked = frozenset(canonical_query.linked_node_ids)
        cache_id = make_cache_id(canonical_query, q_norm)

        self._entries.pop(cache_id, None)
        normalized_expansions = tuple(sorted({exp for exp in canonical_query.expansion_ids if exp}))
        entry = CacheEntry(
            cache_id=cache_id,
            game_id=canonical_query.game_id,
            player_count=canonical_query.player_count,
            linked_node_ids=linked,
            question_norm=q_norm,
            question=canonical_query.question,
            numbers=numbers,
            phases=phases,
            answer=canonical_answer,
            density_mode=canonical_query.density_mode,
            locale=canonical_query.locale,
            edition=(canonical_query.edition or "base").strip() or "base",
            expansion_ids=normalized_expansions,
            slide_id=canonical_query.slide_id,
            hit_count=max(0, int(initial_hit_count)),
            cache_source=source_tag,
        )
        self._entries[cache_id] = entry
        while len(self._entries) > self.max_entries:
            del self._entries[next(iter(self._entries))]
        return entry

    def put(self, query: QueryPayload, answer: AnswerPayload) -> None:
        entry = self._put_memory(query, answer)
        if entry is not None and self.graph_repo is not None:
            canonical_query = query.model_copy(
                update={"question": entry.question, "player_profile": [], "recent_history": []}
            )
            try:
                self.graph_repo.upsert_semantic_cache(
                    cache_id=entry.cache_id,
                    query=canonical_query,
                    answer=entry.answer,
                    question_norm=entry.question_norm,
                    numeric_tokens=sorted(entry.numbers),
                    slide_id=entry.slide_id,
                    resolved_question=answer.structured.resolved_question,
                    cache_source=entry.cache_source,
                )
            except Exception:
                logger.warning("Failed to persist semantic cache entry %s", entry.cache_id)

    def load_promoted_file(self, promoted_path: Path) -> int:
        """Load promoted cache records generated by run_batch_cache_promotion."""
        if not promoted_path.is_file():
            return 0
        try:
            records = json.loads(promoted_path.read_text(encoding="utf-8"))
        except Exception:
            logger.warning("Failed to parse promoted cache file: %s", promoted_path)
            return 0

        loaded = 0
        for rec in records if isinstance(records, list) else []:
            try:
                answer = AnswerPayload.model_validate(rec["answer"])
                if not answer.judge_passed:
                    continue
                if isinstance(rec.get("query"), dict):
                    query = QueryPayload.model_validate(rec["query"])
                else:
                    question = str(rec.get("question") or "").strip()
                    if not question:
                        continue
                    query = QueryPayload(
                        query_id=answer.query_id,
                        created_at=answer.ai_disclosure.generated_at,
                        game_id=answer.game_id,
                        player_count=answer.player_count,
                        slide_id="promoted",
                        locale=answer.ai_disclosure.locale,
                        question=question,
                    )
                if self._put_memory(query, answer) is not None:
                    loaded += 1
            except Exception:
                logger.warning("Skipping malformed promoted cache record in %s", promoted_path)
                continue
        return loaded

    def _personalize_hit(self, query: QueryPayload, fact: AnswerPayload) -> AnswerPayload | None:
        locale: Locale = query.locale
        disclosure = build_ai_disclosure(worker_name="semantic-cache", locale=locale)
        clean_expansions = sorted({exp for exp in query.expansion_ids if exp})
        condition_ko, condition_en = format_condition_labels(
            query.player_count,
            query.edition,
            clean_expansions,
            expansion_titles=self.expansion_titles.get(query.game_id),
            expansion_titles_en=self.expansion_titles_en.get(query.game_id),
        )
        condition_updates = {
            "edition": query.edition,
            "expansion_ids": clean_expansions,
            "condition_label_ko": condition_ko,
            "condition_label_en": condition_en,
            "cache_hit": True,
        }
        if self.graph_repo is None:
            return fact.model_copy(
                update={
                    "query_id": query.query_id,
                    "ai_disclosure": disclosure,
                    **condition_updates,
                }
            )

        node_scope = query.linked_node_ids or fact.used_node_ids
        ctx = self.graph_repo.retrieve_context(
            game_id=query.game_id,
            linked_node_ids=node_scope,
            player_count=query.player_count,
            question=query.question,
            player_profile=query.player_profile,
            similarity_threshold=self.similarity_analogy_threshold,
        )

        title_lookup = (
            self.game_titles_en if locale == "en" and self.game_titles_en else self.game_titles
        )
        anchor_text: str | None = None
        anchor_game_id: str | None = None
        anchor_similarity: float | None = None
        delta_parts: list[str] = []

        if ctx.anchor_match is not None:
            anchor_text = format_anchor_text(ctx.anchor_match, title_lookup, locale=locale)
            anchor_game_id = ctx.anchor_match.anchor_game_id
            anchor_similarity = ctx.anchor_match.similarity
            delta_note = ctx.anchor_match.localized_delta_note(locale)
            if delta_note:
                delta_parts.append(f"{anchor_delta_prefix(locale)} {delta_note}")
        if fact.structured.delta:
            delta_parts.append(fact.structured.delta)

        delta_text = "\n".join(delta_parts) if delta_parts else None
        rendered = render_answer_markdown(
            player_count=query.player_count,
            anchor_text=anchor_text,
            mechanics_text=fact.structured.mechanics,
            delta_text=delta_text,
            citations=fact.citations,
            locale=locale,
            conclusion=fact.structured.conclusion,
            other_count_notes=fact.structured.other_count_notes,
        )
        candidate = fact.model_copy(
            update={
                "query_id": query.query_id,
                "structured": fact.structured.model_copy(
                    update={
                        "anchor": anchor_text,
                        "anchor_game_id": anchor_game_id,
                        "anchor_similarity": anchor_similarity,
                        "delta": delta_text,
                    }
                ),
                "rendered_markdown": rendered,
                "ai_disclosure": disclosure,
                **condition_updates,
            }
        )
        validated = self.judge.validate(candidate, ctx)
        if not validated.judge_passed:
            logger.warning(
                "Cached answer failed post-personalization Judge: %s",
                validated.judge_reasons,
            )
            return None
        return validated

    def lookup(self, query: QueryPayload) -> AnswerPayload | None:
        q_norm = normalize_question(query.question)
        cache_id = make_cache_id(query, q_norm)
        best_entry = self._entries.get(cache_id)
        if best_entry is None and self.graph_repo is not None:
            try:
                loaded = self.graph_repo.get_semantic_cache_record(cache_id)
                if loaded is not None:
                    best_entry = self._put_memory(loaded[0], loaded[1])
            except Exception as exc:
                self.lookup_errors += 1
                self.last_error = f"get_semantic_cache_record: {type(exc).__name__}: {exc}"
                logger.error("Direct semantic cache lookup failed for %s: %s", cache_id, exc)
        if best_entry is None:
            return None

        # Re-retrieve context with the stored wording: the texts are equal apart from
        # whitespace, and lexical retrieval should not depend on the user's spacing.
        personalized = self._personalize_hit(
            query.model_copy(update={"question": best_entry.question}), best_entry.answer
        )
        if personalized is None:
            return None

        best_entry.hit_count += 1
        personalized = personalized.model_copy(update={"cache_source": best_entry.cache_source})

        if self.graph_repo is not None:
            try:
                self.graph_repo.increment_semantic_cache_hit(best_entry.cache_id)
            except Exception:
                logger.warning("Failed to increment cache hit count for %s", best_entry.cache_id)
        return personalized

    def invalidate_game(self, game_id: str, expansion_id: str | None = None) -> int:
        """Remove cached entries matching game_id (and optional expansion_id) in memory & DB."""
        removed = 0
        for cid in list(self._entries):
            entry = self._entries[cid]
            if entry.game_id != game_id:
                continue
            if expansion_id is not None and expansion_id not in entry.expansion_ids:
                continue
            del self._entries[cid]
            removed += 1
        if self.graph_repo is not None:
            try:
                db_removed = self.graph_repo.delete_semantic_cache(
                    game_id, expansion_id=expansion_id
                )
                removed = max(removed, db_removed)
            except Exception:
                logger.warning("Failed to delete semantic cache in repo for game_id=%s", game_id)
        return removed

    def invalidate_by_answer(self, answer: AnswerPayload) -> int:
        """Remove cached entry matching a negatively-reviewed AnswerPayload."""
        removed = 0
        for cid in list(self._entries):
            entry = self._entries[cid]
            if entry.game_id == answer.game_id and entry.answer.query_id == answer.query_id:
                del self._entries[cid]
                removed += 1
                if self.graph_repo is not None:
                    try:
                        self.graph_repo.delete_semantic_cache_by_cache_id(cid)
                    except Exception:
                        logger.warning("Failed to delete semantic cache entry %s", cid)
        return removed

    def list_matching(
        self,
        *,
        game_id: str,
        player_count: int,
        edition: str = "base",
        expansion_ids: list[str] | None = None,
        slide_id: str | None = None,
        locale: Locale = "ko",
        limit: int = 5,
    ) -> list[dict[str, object]]:
        """List verified cached Q&As matching condition, prioritizing current scene & top hits."""
        if self.graph_repo is not None:
            try:
                for q, a, hit_count, cache_source in self.graph_repo.load_semantic_cache_entries(
                    limit=self.max_entries
                ):
                    if q.game_id != game_id:
                        continue
                    self._put_memory(
                        q,
                        a,
                        initial_hit_count=hit_count,
                        cache_source_override=cache_source,
                    )
            except Exception:
                logger.warning("Failed to refresh semantic cache recommendations from repository")
        clean_exps = tuple(
            sorted({exp.strip() for exp in (expansion_ids or []) if exp and exp.strip()})
        )
        clean_edition = (edition or "base").strip() or "base"
        filtered = [
            entry
            for entry in reversed(list(self._entries.values()))
            if (
                entry.game_id == game_id
                and entry.player_count == player_count
                and entry.edition == clean_edition
                and entry.expansion_ids == clean_exps
                and entry.locale == locale
            )
        ]
        if slide_id:
            filtered.sort(key=lambda e: (e.slide_id == slide_id, e.hit_count), reverse=True)
        else:
            filtered.sort(key=lambda e: e.hit_count, reverse=True)

        matches: list[dict[str, object]] = []
        for entry in filtered[: max(1, limit)]:
            matches.append(
                {
                    "question": entry.question,
                    "slide_id": entry.slide_id,
                    "hit_count": entry.hit_count,
                    "answer": entry.answer.model_dump(mode="json"),
                }
            )
        return matches
