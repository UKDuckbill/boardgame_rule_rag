import hashlib
import json
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

from app.agent.judge import JudgeValidator
from app.agent.retriever import (
    anchor_delta_prefix,
    format_anchor_text,
    render_answer_markdown,
)
from app.core.compliance import build_ai_disclosure
from app.graph.base import GraphRepository
from app.graph.embeddings import EmbeddingProvider, LocalFeatureEmbedder, cosine_similarity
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


def normalize_question(text: str) -> str:
    cleaned = " ".join(text.strip().lower().split())
    return cleaned.rstrip("?.!")


def extract_guard_tokens(text: str) -> tuple[set[str], set[str]]:
    numbers = set(_NUM_RE.findall(text))
    lower = text.lower()
    phases = {kw for kw in _PHASE_KEYWORDS if kw in lower}
    for tag, pattern in _NEGATION_PATTERNS:
        if pattern.search(lower):
            phases.add(tag)
    return numbers, phases


def make_cache_id(query: QueryPayload, question_norm: str) -> str:
    """Build deterministic user-agnostic primary key partitioned by query locale."""
    linked = ",".join(sorted(query.linked_node_ids))
    raw = (
        f"{query.game_id}|{query.player_count}|{query.density_mode.value}|"
        f"{query.locale}|{linked}|{question_norm}"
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
    numbers: set[str]
    phases: set[str]
    answer: AnswerPayload
    embedding: list[float] = field(default_factory=list)
    density_mode: DensityMode = DensityMode.DENSE
    locale: Locale = "ko"


class TwoStageSemanticCache:
    """Stage 1: Fact Pre-filter + Similarity -> Stage 2: Guard -> Per-user Anchor + Judge."""

    def __init__(
        self,
        similarity_threshold: float = 0.95,
        max_entries: int = 1000,
        graph_repo: GraphRepository | None = None,
        embedder: EmbeddingProvider | None = None,
        game_titles: Mapping[str, str] | None = None,
        game_titles_en: Mapping[str, str] | None = None,
        similarity_analogy_threshold: float = 0.72,
        judge: JudgeValidator | None = None,
    ) -> None:
        self.similarity_threshold = similarity_threshold
        self.max_entries = max_entries
        self.graph_repo = graph_repo
        self.embedder = embedder or LocalFeatureEmbedder()
        self.game_titles: dict[str, str] = dict(game_titles) if game_titles is not None else {}
        self.game_titles_en: dict[str, str] = (
            dict(game_titles_en) if game_titles_en is not None else {}
        )
        self.similarity_analogy_threshold = similarity_analogy_threshold
        self.judge = judge or JudgeValidator(similarity_threshold=similarity_analogy_threshold)
        self._entries: list[CacheEntry] = []
        if self.graph_repo is not None:
            self.load_from_repository()

    def load_from_repository(self) -> int:
        """Hydrate in-memory cache from backing GraphRepository store (e.g. Postgres)."""
        if self.graph_repo is None:
            return 0
        try:
            records = self.graph_repo.load_semantic_cache_records(limit=self.max_entries)
        except Exception:
            logger.warning("Failed to load semantic cache records from repository")
            return 0
        loaded = 0
        for query, answer in records:
            if self._put_memory(query, answer) is not None:
                loaded += 1
        return loaded

    def _put_memory(self, query: QueryPayload, answer: AnswerPayload) -> CacheEntry | None:
        if not answer.judge_passed or query.recent_history:
            return None
        canonical_answer = strip_anchor_for_cache(answer)
        canonical_query = query.model_copy(update={"player_profile": [], "recent_history": []})
        q_norm = normalize_question(canonical_query.question)
        numbers, phases = extract_guard_tokens(q_norm)
        linked = frozenset(canonical_query.linked_node_ids)
        cache_id = make_cache_id(canonical_query, q_norm)

        self._entries = [e for e in self._entries if e.cache_id != cache_id]
        entry = CacheEntry(
            cache_id=cache_id,
            game_id=canonical_query.game_id,
            player_count=canonical_query.player_count,
            linked_node_ids=linked,
            question_norm=q_norm,
            numbers=numbers,
            phases=phases,
            answer=canonical_answer,
            embedding=self.embedder.embed(q_norm),
            density_mode=canonical_query.density_mode,
            locale=canonical_query.locale,
        )
        self._entries.append(entry)
        if len(self._entries) > self.max_entries:
            self._entries = self._entries[-self.max_entries :]
        return entry

    def put(self, query: QueryPayload, answer: AnswerPayload) -> None:
        entry = self._put_memory(query, answer)
        if entry is not None and self.graph_repo is not None:
            canonical_query = query.model_copy(update={"player_profile": [], "recent_history": []})
            try:
                self.graph_repo.upsert_semantic_cache(
                    cache_id=entry.cache_id,
                    query=canonical_query,
                    answer=entry.answer,
                    question_norm=entry.question_norm,
                    numeric_tokens=sorted(entry.numbers),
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
        if self.graph_repo is None:
            return fact.model_copy(update={"query_id": query.query_id, "ai_disclosure": disclosure})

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
        if query.recent_history:
            return None

        q_norm = normalize_question(query.question)
        q_numbers, q_phases = extract_guard_tokens(q_norm)
        q_nodes = frozenset(query.linked_node_ids)
        q_vec = self.embedder.embed(q_norm)

        best_score = 0.0
        best_entry: CacheEntry | None = None

        for entry in self._entries:
            # Stage 1: User-agnostic fact pre-filter (game + players + density + locale + nodes)
            if (
                entry.game_id != query.game_id
                or entry.player_count != query.player_count
                or entry.density_mode != query.density_mode
                or entry.locale != query.locale
            ):
                continue
            if entry.linked_node_ids and q_nodes and not (entry.linked_node_ids & q_nodes):
                continue

            seq_sim = SequenceMatcher(None, q_norm, entry.question_norm).ratio()
            vec_sim = cosine_similarity(q_vec, entry.embedding)
            sim = max(seq_sim, vec_sim)
            if sim < self.similarity_threshold:
                continue

            # Stage 2: Strict numeric & phase/negation guard cross-check
            if q_numbers != entry.numbers or q_phases != entry.phases:
                continue

            if sim > best_score:
                best_score = sim
                best_entry = entry

        if best_entry is None:
            return None

        personalized = self._personalize_hit(query, best_entry.answer)
        if personalized is None:
            return None

        if self.graph_repo is not None:
            try:
                self.graph_repo.increment_semantic_cache_hit(best_entry.cache_id)
            except Exception:
                logger.warning("Failed to increment cache hit count for %s", best_entry.cache_id)
        return personalized
