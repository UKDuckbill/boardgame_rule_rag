import os

import psycopg
import pytest

from app.core.config import Settings
from app.graph.postgres_repo import PostgresGraphRepository
from app.main import create_app
from app.schemas.qa import PlayedGameEntry, SkillLevel


def _postgres_available(dsn: str) -> bool:
    try:
        with psycopg.connect(dsn, connect_timeout=2) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1;")
        return True
    except Exception:
        return False


@pytest.mark.asyncio
async def test_postgres_idempotent_migrations_and_health_degraded_signal() -> None:
    import httpx

    from app.graph.migrations import ensure_postgres_schema, inspect_postgres_schema

    dsn = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/boardgame")
    if not _postgres_available(dsn):
        pytest.skip("PostgreSQL container is not reachable")

    # Applying migrations twice must succeed idempotently without errors
    ensure_postgres_schema(dsn)
    second_run = ensure_postgres_schema(dsn)
    assert second_run == []

    schema_ok, missing = inspect_postgres_schema(dsn)
    assert schema_ok is True
    assert missing == []

    app = create_app(
        settings=Settings(
            app_env="local",
            graph_backend="postgres",
            database_url=dsn,
        )
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        ok_health = (await client.get("/health")).json()
        assert ok_health["status"] == "ok"
        assert ok_health["schema_ok"] is True
        assert ok_health["cache_lookup_errors"] == 0

        # Non-zero cache lookup failures must degrade /health instead of hiding silently
        app.state.container.semantic_cache.lookup_errors = 2
        degraded_health = (await client.get("/health")).json()
        assert degraded_health["status"] == "degraded"
        assert degraded_health["cache_lookup_errors"] == 2


def test_postgres_hybrid_graphrag_and_app_factory() -> None:
    dsn = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/boardgame")
    if not _postgres_available(dsn):
        pytest.skip("PostgreSQL container is not reachable")

    settings = Settings(app_env="local", graph_backend="postgres", database_url=dsn)
    app = create_app(settings=settings)
    repo = app.state.container.graph_repo
    assert isinstance(repo, PostgresGraphRepository)

    ctx = repo.retrieve_context(
        game_id="gaia_project",
        linked_node_ids=["gp:mech:gaia_forming"],
        player_count=2,
        question="테라너스 종족 예외가 있나요?",
        player_profile=[
            PlayedGameEntry(
                game_id="age_of_innovation",
                title="혁신의 시대",
                skill_level=SkillLevel.MASTERED,
            )
        ],
        similarity_threshold=0.72,
    )
    assert any(n.node_id == "gp:exc:terrans_gaia_bowl2" for n in ctx.override_exceptions)
    assert ctx.anchor_match is not None
    assert ctx.anchor_match.anchor_game_id == "age_of_innovation"
    assert ctx.anchor_match.similarity >= 0.90

    repo.record_feedback(
        query_id="pg-test-fb-1",
        game_id="splendor",
        rating="up",
        judge_passed=True,
        comment="integration check",
    )
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("SELECT rating FROM public.qa_feedback_logs WHERE query_id = 'pg-test-fb-1';")
        row = cur.fetchone()
        assert row is not None and row[0] == "up"
        cur.execute("DELETE FROM public.qa_feedback_logs WHERE query_id = 'pg-test-fb-1';")
        conn.commit()


def test_postgres_retrieve_context_does_not_open_nested_connections(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dsn = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/boardgame")
    if not _postgres_available(dsn):
        pytest.skip("PostgreSQL container is not reachable")

    repo = PostgresGraphRepository(dsn)
    open_calls = 0
    orig_connect = psycopg.connect

    def _counting_connect(*args: object, **kwargs: object) -> object:
        nonlocal open_calls
        open_calls += 1
        return orig_connect(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(psycopg, "connect", _counting_connect)
    ctx = repo.retrieve_context(
        game_id="gaia_project",
        linked_node_ids=["gp:mech:gaia_forming"],
        player_count=2,
        question="테라너스 예외",
        player_profile=[
            PlayedGameEntry(
                game_id="age_of_innovation",
                title="혁신의 시대",
                skill_level=SkillLevel.MASTERED,
            )
        ],
        similarity_threshold=0.72,
    )
    assert ctx.anchor_match is not None
    assert open_calls == 1


def test_postgres_repo_cypher_escape_and_graph_name_guard() -> None:
    from app.graph.postgres_repo import _cypher_escape

    with pytest.raises(ValueError, match="Unsafe Apache AGE graph_name"):
        PostgresGraphRepository("postgresql://localhost/db", graph_name="bad; DROP TABLE")

    escaped = _cypher_escape(
        "note with 'quote', $$dollar$$, $age_cypher$tag$age_cypher$\nand \\slash"
    )
    assert "\\'" in escaped
    assert "$$" not in escaped
    assert "$age_cypher$" not in escaped
    assert "\n" not in escaped
    assert "\\\\" + "slash" in escaped


def test_postgres_pgvector_embeddings_and_persistent_semantic_cache() -> None:
    from datetime import UTC, datetime

    from app.agent.cache import TwoStageSemanticCache, make_cache_id, normalize_question
    from app.agent.judge import JudgeValidator
    from app.agent.retriever import LocalGraphRagSynthesizer
    from app.schemas.qa import QueryPayload

    dsn = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/boardgame")
    if not _postgres_available(dsn):
        pytest.skip("PostgreSQL container is not reachable")

    repo = PostgresGraphRepository(dsn)
    assert repo.ping() is True

    # Ensure pgvector embedding is generated and queried inside retrieve_context
    ctx_seed = repo.retrieve_context(
        game_id="splendor",
        linked_node_ids=["spl:mech:take_gems"],
        player_count=2,
        question="서로 다른 보석 3개 가져오는 액션",
        player_profile=[],
        similarity_threshold=0.72,
    )
    assert ctx_seed.primary_nodes

    query = QueryPayload(
        query_id="pg-cache-test-1",
        created_at=datetime.now(UTC),
        game_id="splendor",
        player_count=2,
        slide_id="spl_act_gems",
        linked_node_ids=["spl:mech:take_gems"],
        question="2인 보석 3개 가져가는 조건이 뭔가요?",
    )
    synth = LocalGraphRagSynthesizer(repo)
    judge = JudgeValidator()
    answer = judge.validate(synth.synthesize(query, ctx_seed), ctx_seed)
    assert answer.judge_passed is True

    cache_id = make_cache_id(query, normalize_question(query.question))
    try:
        writer_cache = TwoStageSemanticCache(graph_repo=repo)
        writer_cache.put(query, answer)

        # Fresh cache instance must hydrate entries from Postgres semantic_cache table
        reader_cache = TwoStageSemanticCache(graph_repo=repo)
        hit = reader_cache.lookup(query.model_copy(update={"query_id": "pg-cache-replay"}))
        assert hit is not None
        assert hit.query_id == "pg-cache-replay"

        with psycopg.connect(dsn) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT hit_count, embedding IS NOT NULL "
                "FROM public.semantic_cache WHERE cache_id = %s;",
                (cache_id,),
            )
            row = cur.fetchone()
            assert row is not None
            assert int(row[0]) >= 2
            assert row[1] is True
    finally:
        with psycopg.connect(dsn) as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM public.semantic_cache WHERE cache_id = %s;", (cache_id,))
            conn.commit()


def test_postgres_account_store_y4_played_games_and_reupload_quota_retry() -> None:
    from app.core.accounts import PostgresAccountStore
    from app.graph.migrations import ensure_postgres_schema

    dsn = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/boardgame")
    if not _postgres_available(dsn):
        pytest.skip("PostgreSQL container is not reachable")

    ensure_postgres_schema(dsn)
    store = PostgresAccountStore(dsn, settings=Settings(app_env="local", database_url=dsn))
    uid = "pg_int_test_user_y4"
    res_key = "pg_reupload_game_retry"
    try:
        store.upsert_user(user_id=uid, display_name="Y4 Tester", email="y4@pg.test", tier="member")
        saved = store.save_played_games(
            uid,
            [
                PlayedGameEntry(
                    game_id="bgg_355586",
                    title="아크 노바 (Ark Nova)",
                    skill_level=SkillLevel.MASTERED,
                    play_count=7,
                    bgg_id=355586,
                    original_name="Ark Nova",
                    in_catalog=False,
                )
            ],
        )
        assert len(saved) == 1
        loaded = store.get_played_games(uid)
        assert len(loaded) == 1
        assert loaded[0].title == "아크 노바 (Ark Nova)"
        assert loaded[0].bgg_id == 355586
        assert loaded[0].original_name == "Ark Nova"
        assert loaded[0].in_catalog is False

        # Re-upload retry on the same resource_id after refund must succeed (no UniqueViolation)
        r1 = store.reserve_quota(user_id=uid, kind="upload", resource_id=res_key)
        assert r1.status == "reserved"
        assert store.refund_reservation(kind="upload", resource_id=res_key) is True
        r2 = store.reserve_quota(user_id=uid, kind="upload", resource_id=res_key)
        assert r2.status == "reserved"
        assert r2.reservation_id != r1.reservation_id
    finally:
        with psycopg.connect(dsn) as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM public.users WHERE user_id = %s;", (uid,))
            conn.commit()


def test_postgres_graph_sync_export_orphan_prune_and_cache_invalidation() -> None:
    from datetime import UTC, datetime

    from app.agent.cache import TwoStageSemanticCache, make_cache_id, normalize_question
    from app.core.compliance import build_ai_disclosure
    from app.schemas.graph import EdgeType, GameOntologyBundle, GraphEdge, GraphNode, NodeType
    from app.schemas.qa import AnswerPayload, Citation, QueryPayload, StructuredAnswer

    dsn = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/boardgame")
    if not _postgres_available(dsn):
        pytest.skip("PostgreSQL container is not reachable")

    repo = PostgresGraphRepository(dsn)
    gid = "pg_test_bundle_p0"
    bundle = GameOntologyBundle(
        game_id=gid,
        nodes=[
            GraphNode(
                node_id=f"{gid}:mech:a",
                node_type=NodeType.GAME_MECHANIC,
                game_id=gid,
                title="테스트 메커니즘",
                description="테스트 설명",
            )
        ],
        edges=[
            # Dangling target must NOT materialize an SQL-less AGE vertex
            GraphEdge(
                source_id=f"{gid}:mech:a",
                target_id=f"{gid}:nonexistent_target",
                edge_type=EdgeType.DEPENDS_ON,
            )
        ],
    )
    q = QueryPayload(
        query_id="pg-inv-q1",
        created_at=datetime.now(UTC),
        game_id=gid,
        player_count=2,
        slide_id="s_test",
        linked_node_ids=[f"{gid}:mech:a"],
        question="테스트 캐시 무효화 질문?",
    )
    ans = AnswerPayload(
        query_id="pg-inv-q1",
        game_id=gid,
        player_count=2,
        structured=StructuredAnswer(
            conclusion="결론입니다.",
            mechanics="결론입니다.",
        ),
        rendered_markdown="**결론입니다.**",
        citations=[Citation(source_type="rulebook", label="p.1", page_number=1)],
        used_node_ids=[f"{gid}:mech:a"],
        judge_passed=True,
        ai_disclosure=build_ai_disclosure(locale="ko"),
    )
    cid = make_cache_id(q, normalize_question(q.question))
    try:
        repo.sync_bundle(bundle)
        assert repo.prune_age_orphans() == 0
        exported = repo.export_game_bundle(gid)
        assert len(exported.nodes) == 1
        assert exported.nodes[0].node_id == f"{gid}:mech:a"

        cache = TwoStageSemanticCache(graph_repo=repo)
        cache.put(q, ans)
        assert cache.invalidate_game(gid) >= 1
        # Must NOT resurrect from Postgres after invalidation
        assert cache.lookup(q.model_copy(update={"query_id": "pg-inv-q2"})) is None

        with psycopg.connect(dsn) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT indexname FROM pg_indexes "
                "WHERE schemaname = 'public' AND indexname LIKE '%_hnsw';"
            )
            hnsw = {str(r[0]) for r in cur.fetchall()}
            assert "idx_ontology_nodes_embedding_hnsw" in hnsw
            assert "idx_semantic_cache_embedding_hnsw" in hnsw
    finally:
        with psycopg.connect(dsn) as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM public.semantic_cache WHERE cache_id = %s;", (cid,))
            conn.commit()
        repo.delete_game(gid)
