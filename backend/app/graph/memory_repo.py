import json
import re
from pathlib import Path

import networkx as nx

from app.graph.base import (
    AnchorMatch,
    GraphRepository,
    RecommendationResult,
    RetrievedContext,
)
from app.schemas.graph import EdgeType, GameOntologyBundle, GraphEdge, GraphNode, NodeType
from app.schemas.qa import PlayedGameEntry, SkillLevel

_TOKEN_RE = re.compile(r"[0-9A-Za-z가-힣]+")


def _tokenize(text: str) -> set[str]:
    return {tok.lower() for tok in _TOKEN_RE.findall(text) if len(tok) >= 2}


def _applies_to_player_count(node: GraphNode, player_count: int) -> bool:
    return node.player_counts is None or player_count in node.player_counts


class InMemoryGraphRepository(GraphRepository):
    """NetworkX-backed local GraphRepository loaded from data/ontology/*.json."""

    def __init__(self) -> None:
        self._graph = nx.MultiDiGraph()
        self._nodes: dict[str, GraphNode] = {}
        self._game_canonical_map: dict[str, set[str]] = {}

    @classmethod
    def from_directory(cls, ontology_dir: Path) -> "InMemoryGraphRepository":
        """Load all *.json ontology bundles from directory."""
        repo = cls()
        if ontology_dir.exists():
            for path in sorted(ontology_dir.glob("*.json")):
                raw = json.loads(path.read_text(encoding="utf-8"))
                bundle = GameOntologyBundle.model_validate(raw)
                repo.load_bundle(bundle)
        return repo

    def load_bundle(self, bundle: GameOntologyBundle) -> None:
        canonical_ids = self._game_canonical_map.setdefault(bundle.game_id, set())
        for node in bundle.nodes:
            self._nodes[node.node_id] = node
            self._graph.add_node(node.node_id, node=node)
            if node.canonical_mechanic_id:
                canonical_ids.add(node.canonical_mechanic_id)

        for edge in bundle.edges:
            self._graph.add_edge(
                edge.source_id,
                edge.target_id,
                key=edge.edge_type.value,
                edge=edge,
            )

    def get_node(self, node_id: str) -> GraphNode | None:
        return self._nodes.get(node_id)

    def retrieve_context(
        self,
        game_id: str,
        linked_node_ids: list[str],
        player_count: int,
        question: str,
        player_profile: list[PlayedGameEntry],
        similarity_threshold: float,
    ) -> RetrievedContext:
        primary_nodes: list[GraphNode] = []
        override_exceptions: list[GraphNode] = []
        clarifying_rulings: list[GraphNode] = []
        rule_chunks: list[GraphNode] = []
        seen_ids: set[str] = set()

        def _add_unique(bucket: list[GraphNode], node: GraphNode) -> None:
            if node.node_id not in seen_ids:
                seen_ids.add(node.node_id)
                bucket.append(node)

        for nid in linked_node_ids:
            node = self._nodes.get(nid)
            if node and node.game_id == game_id and _applies_to_player_count(node, player_count):
                _add_unique(primary_nodes, node)

        # 1-hop traversal from linked nodes (both incoming OVERRIDES/CLARIFIES and outgoing)
        for nid in linked_node_ids:
            if nid not in self._graph:
                continue
            for src, _, _, data in self._graph.in_edges(nid, keys=True, data=True):
                edge: GraphEdge = data["edge"]
                if edge.player_counts is not None and player_count not in edge.player_counts:
                    continue
                src_node = self._nodes.get(src)
                if not src_node or not _applies_to_player_count(src_node, player_count):
                    continue
                if edge.edge_type == EdgeType.OVERRIDES:
                    _add_unique(override_exceptions, src_node)
                elif edge.edge_type == EdgeType.CLARIFIES:
                    _add_unique(clarifying_rulings, src_node)

            for _, dst, _, data in self._graph.out_edges(nid, keys=True, data=True):
                edge = data["edge"]
                if edge.player_counts is not None and player_count not in edge.player_counts:
                    continue
                dst_node = self._nodes.get(dst)
                if not dst_node or not _applies_to_player_count(dst_node, player_count):
                    continue
                if edge.edge_type == EdgeType.GROUNDED_IN:
                    _add_unique(rule_chunks, dst_node)
                elif edge.edge_type == EdgeType.DEPENDS_ON:
                    _add_unique(primary_nodes, dst_node)

        # Hybrid keyword search within the same game for question-matched chunks/exceptions
        q_tokens = _tokenize(question)
        scored_nodes: list[tuple[int, GraphNode]] = []
        for node in self._nodes.values():
            if node.game_id != game_id or not _applies_to_player_count(node, player_count):
                continue
            haystack = _tokenize(
                f"{node.title} {node.description} {node.title_en or ''} {node.description_en or ''}"
            )
            overlap = len(q_tokens & haystack)
            if overlap > 0:
                scored_nodes.append((overlap, node))

        scored_nodes.sort(key=lambda item: item[0], reverse=True)
        for _, node in scored_nodes[:5]:
            if node.node_type == NodeType.EXCEPTION_RULE:
                _add_unique(override_exceptions, node)
            elif node.node_type == NodeType.RULING:
                _add_unique(clarifying_rulings, node)
            elif node.node_type == NodeType.RULE_CHUNK:
                _add_unique(rule_chunks, node)
            else:
                _add_unique(primary_nodes, node)

        # Ensure any retrieved primary/override node also pulls its grounded RuleChunk
        for node in list(primary_nodes) + list(override_exceptions) + list(clarifying_rulings):
            if node.node_id not in self._graph:
                continue
            for _, dst, _, data in self._graph.out_edges(node.node_id, keys=True, data=True):
                if data["edge"].edge_type == EdgeType.GROUNDED_IN:
                    dst_node = self._nodes.get(dst)
                    if dst_node and _applies_to_player_count(dst_node, player_count):
                        _add_unique(rule_chunks, dst_node)

        anchor_match = self._find_best_anchor(
            game_id=game_id,
            candidate_source_ids=linked_node_ids + [n.node_id for n in primary_nodes],
            player_profile=player_profile,
            similarity_threshold=similarity_threshold,
        )

        return RetrievedContext(
            primary_nodes=primary_nodes,
            override_exceptions=override_exceptions,
            clarifying_rulings=clarifying_rulings,
            rule_chunks=rule_chunks,
            anchor_match=anchor_match,
        )

    def get_slide_anchors(
        self,
        game_id: str,
        node_ids: list[str],
        player_profile: list[PlayedGameEntry],
        similarity_threshold: float = 0.72,
    ) -> dict[str, AnchorMatch]:
        """Resolve best SIMILAR_TO anchor per node_id matching player_profile."""
        return self._collect_node_anchors(
            game_id=game_id,
            candidate_source_ids=node_ids,
            player_profile=player_profile,
            similarity_threshold=similarity_threshold,
        )

    def _find_best_anchor(
        self,
        game_id: str,
        candidate_source_ids: list[str],
        player_profile: list[PlayedGameEntry],
        similarity_threshold: float,
    ) -> AnchorMatch | None:
        matches = self._collect_node_anchors(
            game_id=game_id,
            candidate_source_ids=candidate_source_ids,
            player_profile=player_profile,
            similarity_threshold=similarity_threshold,
        )
        if not matches:
            return None
        profile_by_game = {entry.game_id: entry for entry in player_profile}
        best_match: AnchorMatch | None = None
        best_rank: tuple[int, float] = (-1, -1.0)
        for match in matches.values():
            entry = profile_by_game.get(match.anchor_game_id)
            skill_weight = 2 if entry and entry.skill_level == SkillLevel.MASTERED else 1
            rank = (skill_weight, match.similarity)
            if rank > best_rank:
                best_rank = rank
                best_match = match
        return best_match

    def _collect_node_anchors(
        self,
        game_id: str,
        candidate_source_ids: list[str],
        player_profile: list[PlayedGameEntry],
        similarity_threshold: float,
    ) -> dict[str, AnchorMatch]:
        if not player_profile or not candidate_source_ids:
            return {}

        profile_by_game = {entry.game_id: entry for entry in player_profile}
        by_source: dict[str, AnchorMatch] = {}
        best_ranks: dict[str, tuple[int, float]] = {}

        for nid in dict.fromkeys(candidate_source_ids):
            if nid not in self._graph:
                continue
            src_node = self._nodes.get(nid)
            if not src_node or src_node.game_id != game_id:
                continue

            for _, dst, _, data in self._graph.out_edges(nid, keys=True, data=True):
                edge: GraphEdge = data["edge"]
                if edge.edge_type != EdgeType.SIMILAR_TO:
                    continue
                sim = edge.similarity or 0.0
                if sim < similarity_threshold:
                    continue
                dst_node = self._nodes.get(dst)
                if not dst_node or not dst_node.game_id:
                    continue
                profile_entry = profile_by_game.get(dst_node.game_id)
                if not profile_entry:
                    continue

                # Prefer MASTERED ("잘 앎") over PLAYED ("해봄"), then higher similarity
                skill_weight = 2 if profile_entry.skill_level == SkillLevel.MASTERED else 1
                rank = (skill_weight, sim)
                prev_rank = best_ranks.get(nid, (-1, -1.0))
                if rank > prev_rank:
                    best_ranks[nid] = rank
                    by_source[nid] = AnchorMatch(
                        source_node=src_node,
                        anchor_node=dst_node,
                        anchor_game_id=dst_node.game_id,
                        similarity=sim,
                        delta_note=edge.delta_note,
                        delta_note_en=edge.delta_note_en,
                    )

        return by_source

    def recommend_games(
        self,
        played_game_ids: list[str],
        candidate_game_ids: list[str] | None = None,
        limit: int = 3,
    ) -> list[RecommendationResult]:
        played_set = set(played_game_ids)
        played_mechanics: set[str] = set()
        for gid in played_set:
            played_mechanics |= self._game_canonical_map.get(gid, set())

        if not played_mechanics:
            return []

        targets = (
            set(candidate_game_ids)
            if candidate_game_ids is not None
            else set(self._game_canonical_map.keys())
        )
        results: list[RecommendationResult] = []
        for gid in sorted(targets - played_set):
            cand_mechanics = self._game_canonical_map.get(gid, set())
            shared = sorted(played_mechanics & cand_mechanics)
            if not shared:
                continue
            union_size = len(played_mechanics | cand_mechanics)
            jaccard = round(len(shared) / max(1, union_size), 3)
            shared_titles = [
                self._nodes[mid].title if mid in self._nodes else mid for mid in shared
            ]
            shared_titles_en = [
                self._nodes[mid].localized_title("en") if mid in self._nodes else mid
                for mid in shared
            ]
            results.append(
                RecommendationResult(
                    game_id=gid,
                    score=jaccard,
                    shared_canonical_mechanics=shared,
                    reason_ko=(
                        f"기존에 플레이하신 게임과 공통 핵심 메커니즘"
                        f"({', '.join(shared_titles)})을 공유합니다."
                    ),
                    reason_en=(
                        f"Shares core mechanics ({', '.join(shared_titles_en)}) "
                        "with games you have played."
                    ),
                )
            )

        results.sort(key=lambda r: r.score, reverse=True)
        return results[:limit]
