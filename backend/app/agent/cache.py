import hashlib
import json
import logging
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

from app.graph.base import GraphRepository
from app.graph.embeddings import EmbeddingProvider, LocalFeatureEmbedder, cosine_similarity
from app.schemas.qa import AnswerPayload, DensityMode, QueryPayload

logger = logging.getLogger(__name__)

_NUM_RE = re.compile(r"\d+")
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
)


def normalize_question(text: str) -> str:
    cleaned = " ".join(text.strip().lower().split())
    return cleaned.rstrip("?.!")


def extract_guard_tokens(text: str) -> tuple[set[str], set[str]]:
    numbers = set(_NUM_RE.findall(text))
    lower = text.lower()
    phases = {kw for kw in _PHASE_KEYWORDS if kw in lower}
    return numbers, phases


def make_cache_id(query: QueryPayload, question_norm: str) -> str:
    """Build deterministic primary key for persisted two-stage semantic cache entries."""
    linked = ",".join(sorted(query.linked_node_ids))
    profile = ",".join(sorted(p.game_id for p in query.player_profile))
    raw = (
        f"{query.game_id}|{query.player_count}|{query.density_mode.value}|"
        f"{profile}|{linked}|{question_norm}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


@dataclass
class CacheEntry:
    """Cached Q&A item indexed by pre-filter context and guard tokens."""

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
    profile_games: frozenset[str] = field(default_factory=frozenset)


class TwoStageSemanticCache:
    """Stage 1: Context Pre-filter + Similarity (>=0.95) -> Stage 2: Number/Phase Verifier."""

    def __init__(
        self,
        similarity_threshold: float = 0.95,
        max_entries: int = 1000,
        graph_repo: GraphRepository | None = None,
        embedder: EmbeddingProvider | None = None,
    ) -> None:
        self.similarity_threshold = similarity_threshold
        self.max_entries = max_entries
        self.graph_repo = graph_repo
        self.embedder = embedder or LocalFeatureEmbedder()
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
            self._put_memory(query, answer)
            loaded += 1
        return loaded

    def _put_memory(self, query: QueryPayload, answer: AnswerPayload) -> CacheEntry | None:
        if not answer.judge_passed:
            return None
        q_norm = normalize_question(query.question)
        numbers, phases = extract_guard_tokens(q_norm)
        linked = frozenset(query.linked_node_ids)
        profile_games = frozenset(p.game_id for p in query.player_profile)
        cache_id = make_cache_id(query, q_norm)

        self._entries = [e for e in self._entries if e.cache_id != cache_id]
        entry = CacheEntry(
            cache_id=cache_id,
            game_id=query.game_id,
            player_count=query.player_count,
            linked_node_ids=linked,
            question_norm=q_norm,
            numbers=numbers,
            phases=phases,
            answer=answer,
            embedding=self.embedder.embed(q_norm),
            density_mode=query.density_mode,
            profile_games=profile_games,
        )
        self._entries.append(entry)
        if len(self._entries) > self.max_entries:
            self._entries = self._entries[-self.max_entries :]
        return entry

    def put(self, query: QueryPayload, answer: AnswerPayload) -> None:
        entry = self._put_memory(query, answer)
        if entry is not None and self.graph_repo is not None:
            try:
                self.graph_repo.upsert_semantic_cache(
                    cache_id=entry.cache_id,
                    query=query,
                    answer=answer,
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
                        question=question,
                    )
                self._put_memory(query, answer)
                loaded += 1
            except Exception:
                logger.warning("Skipping malformed promoted cache record in %s", promoted_path)
                continue
        return loaded

    def lookup(self, query: QueryPayload) -> AnswerPayload | None:
        q_norm = normalize_question(query.question)
        q_numbers, q_phases = extract_guard_tokens(q_norm)
        q_nodes = frozenset(query.linked_node_ids)
        q_profile = frozenset(p.game_id for p in query.player_profile)
        q_vec = self.embedder.embed(q_norm)

        best_score = 0.0
        best_entry: CacheEntry | None = None

        for entry in self._entries:
            # Stage 1: Exact context pre-filter (density + profile + game + players + nodes)
            if (
                entry.game_id != query.game_id
                or entry.player_count != query.player_count
                or entry.density_mode != query.density_mode
                or entry.profile_games != q_profile
            ):
                continue
            if entry.linked_node_ids and q_nodes and not (entry.linked_node_ids & q_nodes):
                continue

            seq_sim = SequenceMatcher(None, q_norm, entry.question_norm).ratio()
            vec_sim = cosine_similarity(q_vec, entry.embedding)
            sim = max(seq_sim, vec_sim)
            if sim < self.similarity_threshold:
                continue

            # Stage 2: Strict numeric & phase keyword cross-check
            if q_numbers != entry.numbers or q_phases != entry.phases:
                continue

            if sim > best_score:
                best_score = sim
                best_entry = entry

        if best_entry is None:
            return None
        if self.graph_repo is not None:
            try:
                self.graph_repo.increment_semantic_cache_hit(best_entry.cache_id)
            except Exception:
                logger.warning("Failed to increment cache hit count for %s", best_entry.cache_id)
        return best_entry.answer.model_copy(update={"query_id": query.query_id})
