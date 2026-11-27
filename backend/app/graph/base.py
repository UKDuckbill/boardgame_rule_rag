from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from app.schemas.graph import GameOntologyBundle, GraphNode
from app.schemas.qa import AnswerPayload, PlayedGameEntry, QueryPayload


@dataclass
class AnchorMatch:
    """Matched cross-game analogy anchor from user's played profile."""

    source_node: GraphNode
    anchor_node: GraphNode
    anchor_game_id: str
    similarity: float
    delta_note: str | None = None
    delta_note_en: str | None = None

    def localized_delta_note(self, locale: str = "ko") -> str | None:
        if locale == "en" and self.delta_note_en:
            return self.delta_note_en
        return self.delta_note


@dataclass
class RetrievedContext:
    """Grounded GraphRAG context returned for a specific query."""

    primary_nodes: list[GraphNode] = field(default_factory=list)
    override_exceptions: list[GraphNode] = field(default_factory=list)
    clarifying_rulings: list[GraphNode] = field(default_factory=list)
    rule_chunks: list[GraphNode] = field(default_factory=list)
    anchor_match: AnchorMatch | None = None
    component_notes: list[str] = field(default_factory=list)


class GraphRepository(ABC):
    """Abstract graph + hybrid retrieval interface (In-Memory PoC -> Postgres AGE+pgvector)."""

    @abstractmethod
    def load_bundle(self, bundle: GameOntologyBundle) -> None:
        """Load or replace a game's ontology nodes and edges."""

    def sync_bundle(self, bundle: GameOntologyBundle) -> dict[str, int]:
        """Incrementally sync a game's ontology bundle (upsert changed, remove orphans)."""
        self.load_bundle(bundle)
        return {
            "upserted_nodes": len(bundle.nodes),
            "skipped_unchanged": 0,
            "deleted_nodes": 0,
            "upserted_edges": len(bundle.edges),
        }

    def delete_game(self, game_id: str) -> dict[str, int]:
        """Delete all ontology nodes, edges, and caches belonging to `game_id`."""
        return {"deleted_nodes": 0, "deleted_edges": 0, "deleted_cache": 0}

    def export_game_bundle(self, game_id: str) -> GameOntologyBundle:
        """Return a GameOntologyBundle containing nodes & edges owned by `game_id`."""
        return GameOntologyBundle(game_id=game_id, nodes=[], edges=[])

    @abstractmethod
    def get_node(self, node_id: str) -> GraphNode | None:
        """Fetch a single node by ID."""

    @abstractmethod
    def retrieve_context(
        self,
        game_id: str,
        linked_node_ids: list[str],
        player_count: int,
        question: str,
        player_profile: list[PlayedGameEntry],
        similarity_threshold: float,
    ) -> RetrievedContext:
        """Execute 1-hop OVERRIDES/CLARIFIES priority lookup + keyword hybrid retrieval."""

    @abstractmethod
    def get_slide_anchors(
        self,
        game_id: str,
        node_ids: list[str],
        player_profile: list[PlayedGameEntry],
        similarity_threshold: float = 0.72,
    ) -> dict[str, AnchorMatch]:
        """Return the highest-priority SIMILAR_TO AnchorMatch per source node_id."""

    def record_feedback(
        self,
        query_id: str,
        game_id: str,
        rating: str,
        judge_passed: bool,
        comment: str | None = None,
    ) -> None:
        """Optional backend hook to persist feedback telemetry (default no-op)."""
        return None

    def upsert_semantic_cache(
        self,
        cache_id: str,
        query: QueryPayload,
        answer: AnswerPayload,
        question_norm: str,
        numeric_tokens: list[str],
    ) -> None:
        """Optional backend hook to persist validated semantic cache entry."""
        return None

    def load_semantic_cache_records(
        self,
        limit: int = 1000,
    ) -> list[tuple[QueryPayload, AnswerPayload]]:
        """Optional backend hook to reload persisted semantic cache entries."""
        return []

    def get_semantic_cache_record(
        self,
        cache_id: str,
    ) -> tuple[QueryPayload, AnswerPayload] | None:
        """Optional backend hook to load one persisted semantic cache entry by cache_id."""
        return None

    def increment_semantic_cache_hit(self, cache_id: str) -> None:
        """Optional backend hook to increment hit counter on cache hit."""
        return None

    def ping(self) -> bool:
        """Return True if the backing repository store is healthy."""
        return True
