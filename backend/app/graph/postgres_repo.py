import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg

from app.graph.base import (
    AnchorMatch,
    GraphRepository,
    RecommendationResult,
    RetrievedContext,
)
from app.graph.embeddings import EmbeddingProvider, LocalFeatureEmbedder, format_pgvector
from app.schemas.graph import EdgeType, GameOntologyBundle, GraphNode, NodeType
from app.schemas.qa import AnswerPayload, PlayedGameEntry, QueryPayload, SkillLevel

_TOKEN_RE = re.compile(r"[0-9A-Za-z가-힣]+")
_SAFE_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
_CYPHER_TAG = "$age_cypher$"


def _cypher_escape(value: str) -> str:
    """Escape backslashes, quotes, newlines, and PostgreSQL dollar-quote markers for AGE."""
    return (
        value.replace("\\", "\\\\")
        .replace("'", "\\'")
        .replace("\r", " ")
        .replace("\n", " ")
        .replace(_CYPHER_TAG, "$ age_cypher $")
        .replace("$$", "$ $")
    )


def _tokenize(text: str) -> set[str]:
    return {tok.lower() for tok in _TOKEN_RE.findall(text) if len(tok) >= 2}


class PostgresGraphRepository(GraphRepository):
    """PostgreSQL + pgvector + Apache AGE GraphRepository implementation."""

    def __init__(
        self,
        dsn: str,
        graph_name: str = "boardgame_graph",
        embedder: EmbeddingProvider | None = None,
    ) -> None:
        if not _SAFE_IDENT_RE.fullmatch(graph_name):
            raise ValueError(f"Unsafe Apache AGE graph_name: {graph_name!r}")
        self.dsn = dsn
        self.graph_name = graph_name
        self.embedder = embedder or LocalFeatureEmbedder()

    def _exec_cypher(
        self,
        cur: psycopg.Cursor[Any],
        cypher_body: str,
        columns: str,
    ) -> list[tuple[Any, ...]]:
        # Apache AGE cypher() cannot take bound $1 SQL params inside dollar-quoted Cypher strings.
        # All dynamic literals are escaped via _cypher_escape and graph_name is identifier-checked.
        sql = (
            f"SELECT * FROM cypher('{self.graph_name}', "  # noqa: S608
            f"{_CYPHER_TAG}\n{cypher_body}\n{_CYPHER_TAG}) AS ({columns});"
        )
        cur.execute(sql)
        return cur.fetchall()

    @contextmanager
    def _connection(self) -> Iterator[psycopg.Connection[Any]]:
        conn = psycopg.connect(self.dsn, connect_timeout=5)
        try:
            with conn.cursor() as cur:
                cur.execute("LOAD 'age';")
                cur.execute('SET search_path = ag_catalog, "$user", public;')
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def load_bundle(self, bundle: GameOntologyBundle) -> None:
        with self._connection() as conn, conn.cursor() as cur:
            for node in bundle.nodes:
                merged_meta = dict(node.metadata)
                if node.title_en:
                    merged_meta["title_en"] = node.title_en
                if node.description_en:
                    merged_meta["description_en"] = node.description_en
                emb_text = (
                    f"{node.title} {node.description} "
                    f"{node.title_en or ''} {node.description_en or ''}"
                )
                emb_vec = format_pgvector(self.embedder.embed(emb_text))
                cur.execute(
                    """
                    INSERT INTO public.ontology_nodes (
                        node_id, node_type, game_id, title, description,
                        canonical_mechanic_id, player_counts, page_number,
                        source_url, metadata, embedding
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::vector)
                    ON CONFLICT (node_id) DO UPDATE SET
                        node_type = EXCLUDED.node_type,
                        game_id = EXCLUDED.game_id,
                        title = EXCLUDED.title,
                        description = EXCLUDED.description,
                        canonical_mechanic_id = EXCLUDED.canonical_mechanic_id,
                        player_counts = EXCLUDED.player_counts,
                        page_number = EXCLUDED.page_number,
                        source_url = EXCLUDED.source_url,
                        metadata = EXCLUDED.metadata,
                        embedding = EXCLUDED.embedding;
                    """,
                    (
                        node.node_id,
                        node.node_type.value,
                        node.game_id,
                        node.title,
                        node.description,
                        node.canonical_mechanic_id,
                        node.player_counts,
                        node.page_number,
                        node.source_url,
                        json.dumps(merged_meta, ensure_ascii=False),
                        emb_vec,
                    ),
                )
                nid = _cypher_escape(node.node_id)
                gid = _cypher_escape(node.game_id or "")
                ntype = _cypher_escape(node.node_type.value)
                cm = _cypher_escape(node.canonical_mechanic_id or "")
                self._exec_cypher(
                    cur,
                    f"MERGE (n:OntologyNode {{node_id: '{nid}'}}) RETURN n",
                    "n agtype",
                )
                self._exec_cypher(
                    cur,
                    f"""
                    MATCH (n:OntologyNode {{node_id: '{nid}'}})
                    SET n.game_id = '{gid}', n.node_type = '{ntype}', n.canonical_id = '{cm}'
                    RETURN n
                    """,
                    "n agtype",
                )

            for edge in bundle.edges:
                src = _cypher_escape(edge.source_id)
                dst = _cypher_escape(edge.target_id)
                rel = edge.edge_type.value
                sim = float(edge.similarity if edge.similarity is not None else 0.0)
                delta = _cypher_escape(edge.delta_note or "")
                delta_en = _cypher_escape(edge.delta_note_en or "")
                self._exec_cypher(
                    cur,
                    f"""
                    MERGE (a:OntologyNode {{node_id: '{src}'}})
                    MERGE (b:OntologyNode {{node_id: '{dst}'}})
                    RETURN a, b
                    """,
                    "a agtype, b agtype",
                )
                self._exec_cypher(
                    cur,
                    f"""
                    MATCH (a:OntologyNode {{node_id: '{src}'}})
                          -[r:{rel}]->(b:OntologyNode {{node_id: '{dst}'}})
                    DELETE r
                    """,
                    "r agtype",
                )
                self._exec_cypher(
                    cur,
                    f"""
                    MATCH (a:OntologyNode {{node_id: '{src}'}}),
                          (b:OntologyNode {{node_id: '{dst}'}})
                    CREATE (a)-[r:{rel} {{
                        similarity: {sim},
                        delta_note: '{delta}',
                        delta_note_en: '{delta_en}'
                    }}]->(b)
                    RETURN r
                    """,
                    "r agtype",
                )

    def _fetch_nodes_map(
        self,
        cur: psycopg.Cursor[Any],
        node_ids: list[str],
    ) -> dict[str, GraphNode]:
        if not node_ids:
            return {}
        cur.execute(
            """
            SELECT node_id, node_type, game_id, title, description,
                   canonical_mechanic_id, player_counts, page_number, source_url, metadata
            FROM public.ontology_nodes
            WHERE node_id = ANY(%s);
            """,
            (list(dict.fromkeys(node_ids)),),
        )
        return {row[0]: self._row_to_node(row) for row in cur.fetchall()}

    def get_node(self, node_id: str) -> GraphNode | None:
        with self._connection() as conn, conn.cursor() as cur:
            return self._fetch_nodes_map(cur, [node_id]).get(node_id)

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

        def _add(bucket: list[GraphNode], node: GraphNode) -> None:
            if node.player_counts is not None and player_count not in node.player_counts:
                return
            if node.node_id not in seen_ids:
                seen_ids.add(node.node_id)
                bucket.append(node)

        with self._connection() as conn, conn.cursor() as cur:
            if linked_node_ids:
                cur.execute(
                    """
                    SELECT node_id, node_type, game_id, title, description,
                           canonical_mechanic_id, player_counts, page_number, source_url, metadata
                    FROM public.ontology_nodes
                    WHERE node_id = ANY(%s) AND game_id = %s;
                    """,
                    (linked_node_ids, game_id),
                )
                for row in cur.fetchall():
                    _add(primary_nodes, self._row_to_node(row))

                for nid in linked_node_ids:
                    esc_id = _cypher_escape(nid)
                    for edge_type, bucket in (
                        (EdgeType.OVERRIDES.value, override_exceptions),
                        (EdgeType.CLARIFIES.value, clarifying_rulings),
                    ):
                        rows = self._exec_cypher(
                            cur,
                            f"""
                            MATCH (src:OntologyNode)-[:{edge_type}]->
                                  (t:OntologyNode {{node_id: '{esc_id}'}})
                            RETURN src.node_id
                            """,
                            "node_id agtype",
                        )
                        neighbor_ids = [str(r[0]).strip('"') for r in rows]
                        if neighbor_ids:
                            cur.execute(
                                """
                                SELECT node_id, node_type, game_id, title, description,
                                       canonical_mechanic_id, player_counts, page_number,
                                       source_url, metadata
                                FROM public.ontology_nodes
                                WHERE node_id = ANY(%s);
                                """,
                                (neighbor_ids,),
                            )
                            for nrow in cur.fetchall():
                                _add(bucket, self._row_to_node(nrow))

                    dep_rows = self._exec_cypher(
                        cur,
                        f"""
                        MATCH (s:OntologyNode {{node_id: '{esc_id}'}})
                              -[:DEPENDS_ON]->(d:OntologyNode)
                        RETURN d.node_id
                        """,
                        "node_id agtype",
                    )
                    dep_ids = [str(r[0]).strip('"') for r in dep_rows]
                    if dep_ids:
                        cur.execute(
                            """
                            SELECT node_id, node_type, game_id, title, description,
                                   canonical_mechanic_id, player_counts, page_number,
                                   source_url, metadata
                            FROM public.ontology_nodes
                            WHERE node_id = ANY(%s);
                            """,
                            (dep_ids,),
                        )
                        for drow in cur.fetchall():
                            _add(primary_nodes, self._row_to_node(drow))

            # Hybrid lexical + pgvector cosine ranking over game nodes
            q_vec = format_pgvector(self.embedder.embed(question))
            cur.execute(
                """
                SELECT node_id, node_type, game_id, title, description,
                       canonical_mechanic_id, player_counts, page_number, source_url, metadata,
                       CASE WHEN embedding IS NOT NULL
                            THEN 1.0 - (embedding <=> %s::vector)
                            ELSE 0.0
                       END AS vec_sim
                FROM public.ontology_nodes
                WHERE game_id = %s;
                """,
                (q_vec, game_id),
            )
            q_tokens = _tokenize(question)
            scored: list[tuple[float, GraphNode]] = []
            for row in cur.fetchall():
                node = self._row_to_node(row[:10])
                vec_sim = float(row[10] or 0.0)
                overlap = len(q_tokens & _tokenize(f"{node.title} {node.description}"))
                if overlap > 0 or vec_sim >= 0.25:
                    scored.append((overlap * 0.4 + vec_sim, node))
            scored.sort(key=lambda x: x[0], reverse=True)
            for _, node in scored[:5]:
                if node.node_type == NodeType.EXCEPTION_RULE:
                    _add(override_exceptions, node)
                elif node.node_type == NodeType.RULING:
                    _add(clarifying_rulings, node)
                elif node.node_type == NodeType.RULE_CHUNK:
                    _add(rule_chunks, node)
                else:
                    _add(primary_nodes, node)

            # Grounded RuleChunks for retrieved nodes
            seed_ids = [
                n.node_id for n in (primary_nodes + override_exceptions + clarifying_rulings)
            ]
            for sid in seed_ids:
                esc_sid = _cypher_escape(sid)
                chunk_rows = self._exec_cypher(
                    cur,
                    f"""
                    MATCH (a:OntologyNode {{node_id: '{esc_sid}'}})
                          -[:GROUNDED_IN]->(c:OntologyNode)
                    RETURN c.node_id
                    """,
                    "node_id agtype",
                )
                chunk_ids = [str(r[0]).strip('"') for r in chunk_rows]
                if chunk_ids:
                    cur.execute(
                        """
                        SELECT node_id, node_type, game_id, title, description,
                               canonical_mechanic_id, player_counts, page_number,
                               source_url, metadata
                        FROM public.ontology_nodes
                        WHERE node_id = ANY(%s);
                        """,
                        (chunk_ids,),
                    )
                    for crow in cur.fetchall():
                        _add(rule_chunks, self._row_to_node(crow))

            anchor_match = self._find_best_anchor(
                cur=cur,
                candidate_ids=list(dict.fromkeys(linked_node_ids + seed_ids)),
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
        if not player_profile or not node_ids:
            return {}
        with self._connection() as conn, conn.cursor() as cur:
            return self._collect_node_anchors(
                cur=cur,
                candidate_ids=list(dict.fromkeys(node_ids)),
                player_profile=player_profile,
                similarity_threshold=similarity_threshold,
            )

    def _find_best_anchor(
        self,
        cur: psycopg.Cursor[Any],
        candidate_ids: list[str],
        player_profile: list[PlayedGameEntry],
        similarity_threshold: float,
    ) -> AnchorMatch | None:
        matches = self._collect_node_anchors(
            cur=cur,
            candidate_ids=candidate_ids,
            player_profile=player_profile,
            similarity_threshold=similarity_threshold,
        )
        if not matches:
            return None
        profile_map = {p.game_id: p for p in player_profile}
        best: AnchorMatch | None = None
        best_rank: tuple[int, float] = (-1, -1.0)
        for match in matches.values():
            profile_entry = profile_map.get(match.anchor_game_id)
            skill_w = 2 if profile_entry and profile_entry.skill_level == SkillLevel.MASTERED else 1
            rank = (skill_w, match.similarity)
            if rank > best_rank:
                best_rank = rank
                best = match
        return best

    def _collect_node_anchors(
        self,
        cur: psycopg.Cursor[Any],
        candidate_ids: list[str],
        player_profile: list[PlayedGameEntry],
        similarity_threshold: float,
    ) -> dict[str, AnchorMatch]:
        if not player_profile or not candidate_ids:
            return {}
        profile_map = {p.game_id: p for p in player_profile}
        matched_edges: list[tuple[str, str, float, str | None, str | None]] = []

        for nid in candidate_ids:
            esc = _cypher_escape(nid)
            rows = self._exec_cypher(
                cur,
                f"""
                MATCH (s:OntologyNode {{node_id: '{esc}'}})-[r:SIMILAR_TO]->(t:OntologyNode)
                RETURN t.node_id, r.similarity, r.delta_note, r.delta_note_en
                """,
                "target_id agtype, sim agtype, delta_note agtype, delta_note_en agtype",
            )
            for target_raw, sim_raw, delta_raw, delta_en_raw in rows:
                if target_raw is None or sim_raw is None:
                    continue
                try:
                    sim = float(str(sim_raw))
                except ValueError:
                    continue
                if sim < similarity_threshold:
                    continue
                target_id = str(target_raw).strip('"')
                delta = (str(delta_raw).strip('"') if delta_raw is not None else None) or None
                delta_en = (
                    str(delta_en_raw).strip('"') if delta_en_raw is not None else None
                ) or None
                matched_edges.append((nid, target_id, sim, delta, delta_en))

        if not matched_edges:
            return {}

        # Batch-load all endpoint nodes on the existing cursor to avoid nested DB connections
        endpoint_ids = [item[0] for item in matched_edges] + [item[1] for item in matched_edges]
        nodes_map = self._fetch_nodes_map(cur, endpoint_ids)

        by_source: dict[str, AnchorMatch] = {}
        best_ranks: dict[str, tuple[int, float]] = {}
        for nid, target_id, sim, delta, delta_en in matched_edges:
            target_node = nodes_map.get(target_id)
            src_node = nodes_map.get(nid)
            if not target_node or not src_node or not target_node.game_id:
                continue
            profile_entry = profile_map.get(target_node.game_id)
            if not profile_entry:
                continue
            skill_w = 2 if profile_entry.skill_level == SkillLevel.MASTERED else 1
            rank = (skill_w, sim)
            if rank > best_ranks.get(nid, (-1, -1.0)):
                best_ranks[nid] = rank
                by_source[nid] = AnchorMatch(
                    source_node=src_node,
                    anchor_node=target_node,
                    anchor_game_id=target_node.game_id,
                    similarity=sim,
                    delta_note=delta,
                    delta_note_en=delta_en,
                )
        return by_source

    def recommend_games(
        self,
        played_game_ids: list[str],
        candidate_game_ids: list[str] | None = None,
        limit: int = 3,
    ) -> list[RecommendationResult]:
        if not played_game_ids:
            return []
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT DISTINCT canonical_mechanic_id
                FROM public.ontology_nodes
                WHERE game_id = ANY(%s) AND canonical_mechanic_id IS NOT NULL;
                """,
                (played_game_ids,),
            )
            played_mechs = {r[0] for r in cur.fetchall()}
            if not played_mechs:
                return []

            cur.execute(
                """
                SELECT game_id, ARRAY_AGG(DISTINCT canonical_mechanic_id)
                FROM public.ontology_nodes
                WHERE game_id IS NOT NULL
                  AND game_id <> ALL(%s)
                  AND canonical_mechanic_id IS NOT NULL
                GROUP BY game_id;
                """,
                (played_game_ids,),
            )
            rows_by_game = cur.fetchall()
            cur.execute(
                """
                SELECT node_id, title, metadata
                FROM public.ontology_nodes
                WHERE node_type = 'CanonicalMechanic';
                """
            )
            cm_rows = cur.fetchall()
            cm_titles: dict[str, str] = {r[0]: r[1] for r in cm_rows}
            cm_titles_en: dict[str, str] = {
                r[0]: str((r[2] or {}).get("title_en") or r[1]) for r in cm_rows
            }

            results: list[RecommendationResult] = []
            for cand_game_id, cand_mechs in rows_by_game:
                if candidate_game_ids is not None and cand_game_id not in candidate_game_ids:
                    continue
                cand_set = set(cand_mechs or [])
                shared = sorted(played_mechs & cand_set)
                if not shared:
                    continue
                score = round(len(shared) / max(1, len(played_mechs | cand_set)), 3)
                shared_titles = [cm_titles.get(mid, mid) for mid in shared]
                shared_titles_en = [cm_titles_en.get(mid, mid) for mid in shared]
                results.append(
                    RecommendationResult(
                        game_id=cand_game_id,
                        score=score,
                        shared_canonical_mechanics=shared,
                        reason_ko=(
                            "기존에 플레이하신 게임과 공통 핵심 메커니즘"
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

    def record_feedback(
        self,
        query_id: str,
        game_id: str,
        rating: str,
        judge_passed: bool,
        comment: str | None = None,
    ) -> None:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.qa_feedback_logs (
                    query_id, game_id, rating, judge_passed, comment
                )
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (query_id) DO UPDATE SET
                    rating = EXCLUDED.rating,
                    judge_passed = EXCLUDED.judge_passed,
                    comment = EXCLUDED.comment;
                """,
                (query_id, game_id, rating, judge_passed, comment),
            )

    def upsert_semantic_cache(
        self,
        cache_id: str,
        query: QueryPayload,
        answer: AnswerPayload,
        question_norm: str,
        numeric_tokens: list[str],
    ) -> None:
        emb_vec = format_pgvector(self.embedder.embed(question_norm))
        payload_doc = {
            **answer.model_dump(mode="json"),
            "_cached_query": query.model_dump(mode="json"),
        }
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.semantic_cache (
                    cache_id, game_id, player_count, linked_node_ids,
                    question_norm, numeric_tokens, answer_json, embedding
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s::vector)
                ON CONFLICT (cache_id) DO UPDATE SET
                    linked_node_ids = EXCLUDED.linked_node_ids,
                    numeric_tokens = EXCLUDED.numeric_tokens,
                    answer_json = EXCLUDED.answer_json,
                    embedding = EXCLUDED.embedding;
                """,
                (
                    cache_id,
                    query.game_id,
                    query.player_count,
                    query.linked_node_ids,
                    question_norm,
                    numeric_tokens,
                    json.dumps(payload_doc, ensure_ascii=False),
                    emb_vec,
                ),
            )

    def load_semantic_cache_records(
        self,
        limit: int = 1000,
    ) -> list[tuple[QueryPayload, AnswerPayload]]:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT cache_id, game_id, player_count, linked_node_ids,
                       question_norm, answer_json
                FROM public.semantic_cache
                ORDER BY hit_count DESC, created_at DESC
                LIMIT %s;
                """,
                (limit,),
            )
            rows = cur.fetchall()

        records: list[tuple[QueryPayload, AnswerPayload]] = []
        for row in rows:
            raw_doc = row[5] if isinstance(row[5], dict) else json.loads(row[5])
            if not isinstance(raw_doc, dict):
                continue
            cached_query_raw = raw_doc.get("_cached_query")
            clean_ans_doc = {k: v for k, v in raw_doc.items() if k != "_cached_query"}
            answer = AnswerPayload.model_validate(clean_ans_doc)
            if isinstance(cached_query_raw, dict):
                query = QueryPayload.model_validate(cached_query_raw)
            else:
                query = QueryPayload(
                    query_id=answer.query_id,
                    created_at=answer.ai_disclosure.generated_at,
                    game_id=row[1],
                    player_count=row[2],
                    slide_id="db_cached",
                    linked_node_ids=list(row[3] or []),
                    question=str(row[4]),
                )
            records.append((query, answer))
        return records

    def increment_semantic_cache_hit(self, cache_id: str) -> None:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE public.semantic_cache
                SET hit_count = hit_count + 1
                WHERE cache_id = %s;
                """,
                (cache_id,),
            )

    def ping(self) -> bool:
        try:
            with self._connection() as conn, conn.cursor() as cur:
                cur.execute("SELECT 1;")
                row = cur.fetchone()
                return row is not None and row[0] == 1
        except Exception:
            return False

    @staticmethod
    def _row_to_node(row: tuple[Any, ...]) -> GraphNode:
        meta = row[9] or {}
        title_en = meta.get("title_en") if isinstance(meta.get("title_en"), str) else None
        desc_en = (
            meta.get("description_en") if isinstance(meta.get("description_en"), str) else None
        )
        return GraphNode(
            node_id=row[0],
            node_type=NodeType(row[1]),
            game_id=row[2],
            title=row[3],
            title_en=title_en,
            description=row[4],
            description_en=desc_en,
            canonical_mechanic_id=row[5],
            player_counts=row[6],
            page_number=row[7],
            source_url=row[8],
            metadata=meta,
        )
