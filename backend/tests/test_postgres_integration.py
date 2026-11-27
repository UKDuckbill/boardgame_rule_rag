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
