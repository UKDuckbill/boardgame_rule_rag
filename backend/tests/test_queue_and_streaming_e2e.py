import asyncio
import json
import os
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from app.agent.judge import JudgeValidator
from app.agent.queue import FileQueueAdapter
from app.agent.retriever import LocalGraphRagSynthesizer
from app.agent.watcher import split_markdown_chunks
from app.core.config import Settings
from app.graph.memory_repo import InMemoryGraphRepository
from app.main import create_app
from app.schemas.qa import FeedbackPayload, QueryPayload, StreamChunkPayload

REPO_DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def _make_isolated_settings(tmp_path: Path) -> Settings:
    data_dir = tmp_path / "data"
    shutil.copytree(REPO_DATA_DIR / "recipes", data_dir / "recipes")
    shutil.copytree(REPO_DATA_DIR / "ontology", data_dir / "ontology")
    return Settings(
        app_env="test",
        data_dir=data_dir,
        internal_api_token="test-secret-token",
        qa_stream_timeout_seconds=5,
    )


def test_file_queue_atomic_lifecycle_and_cleanup(tmp_path: Path) -> None:
    queue = FileQueueAdapter(tmp_path / "queue")
    query = QueryPayload(
        query_id="q-lifecycle-1",
        created_at=datetime.now(UTC),
        game_id="splendor",
        player_count=2,
        slide_id="spl_setup_gems_2p",
        linked_node_ids=["spl:setup:gems_2p"],
        question="2인 보석 개수 몇 개인가요?",
    )
    inbox_path = queue.enqueue_query(query)
    assert inbox_path.exists()
    assert not inbox_path.with_suffix(".tmp").exists()

    claimed = queue.claim_inbox_query("q-lifecycle-1")
    assert claimed is not None
    assert not inbox_path.exists()
    assert (queue.processing_dir / "q-lifecycle-1.json").exists()

    repo = InMemoryGraphRepository.from_directory(REPO_DATA_DIR / "ontology")
    synth = LocalGraphRagSynthesizer(repo)
    ctx = synth.retrieve(query)
    ans = JudgeValidator().validate(synth.synthesize(query, ctx), ctx)

    out_path = queue.complete_query(ans)
    assert out_path.exists()
    assert not (queue.processing_dir / "q-lifecycle-1.json").exists()
    assert (queue.archive_dir / "q-lifecycle-1.query.json").exists()

    # Age the outbox file by 10 days and verify 7-day cleanup removes it
    old_time = time.time() - (10 * 86400)
    os.utime(out_path, (old_time, old_time))
    removed = queue.cleanup_old_files(retention_days=7)
    assert removed >= 1
    assert not out_path.exists()


async def _dev_login(client: httpx.AsyncClient, tier: str = "supporter_2") -> None:
    resp = await client.post(
        "/api/v1/auth/dev-login",
        json={"email": f"{tier}@test.local", "display_name": "Test Player", "tier": tier},
    )
    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_ask_stream_and_internal_callback_e2e(tmp_path: Path) -> None:
    settings = _make_isolated_settings(tmp_path)
    app = create_app(settings=settings)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        await _dev_login(client)
        # 1. Ask question -> persisted into inbox/
        ask_resp = await client.post(
            "/api/v1/qa/ask",
            json={
                "game_id": "gaia_project",
                "player_count": 2,
                "slide_id": "gp_rf_1",
                "linked_node_ids": ["gp:mech:gaia_forming"],
                "density_mode": "dense",
                "player_profile": [
                    {
                        "game_id": "age_of_innovation",
                        "title": "혁신의 시대",
                        "skill_level": "mastered",
                        "play_count": 4,
                    }
                ],
                "question": "테라너스 종족도 가이아 구역 파워가 1번 그릇으로 돌아가나요?",
            },
        )
        assert ask_resp.status_code == 202
        query_id = ask_resp.json()["query_id"]

        inbox_file = settings.queue_dir / "inbox" / f"{query_id}.json"
        assert inbox_file.exists()

        # 2. Unauthorized internal callback must be rejected
        bad_cb = await client.post(
            f"/api/v1/internal/qa/{query_id}/stream",
            json={"query_id": query_id, "seq": 0, "delta": "hi", "is_final": False},
            headers={"X-Internal-Token": "wrong-token"},
        )
        assert bad_cb.status_code == 401

        # 3. Simulate watcher/subagent claiming inbox, synthesizing answer, and streaming chunks
        container = app.state.container
        claimed = container.queue.claim_inbox_query(query_id)
        assert claimed is not None
        query_obj, _ = claimed

        synth = LocalGraphRagSynthesizer(container.graph_repo)
        ctx = synth.retrieve(query_obj)
        answer = JudgeValidator().validate(synth.synthesize(query_obj, ctx), ctx)
        assert answer.judge_passed is True
        container.queue.complete_query(answer)

        chunks = split_markdown_chunks(answer.rendered_markdown, chunk_size=80)
        headers = {"X-Internal-Token": settings.internal_api_token}
        for seq, delta in enumerate(chunks):
            chunk_payload = StreamChunkPayload(
                query_id=query_id,
                seq=seq,
                delta=delta,
                is_final=False,
            )
            r = await client.post(
                f"/api/v1/internal/qa/{query_id}/stream",
                json=chunk_payload.model_dump(mode="json"),
                headers=headers,
            )
            assert r.status_code == 200

        final_payload = StreamChunkPayload(
            query_id=query_id,
            seq=len(chunks),
            delta="",
            is_final=True,
            answer=answer,
        )
        r_final = await client.post(
            f"/api/v1/internal/qa/{query_id}/stream",
            json=final_payload.model_dump(mode="json"),
            headers=headers,
        )
        assert r_final.status_code == 200

        # 4. SSE endpoint returns completed payload and outbox file exists
        async with client.stream("GET", f"/api/v1/qa/{query_id}/stream") as sse_resp:
            assert sse_resp.status_code == 200
            body = (await sse_resp.aread()).decode("utf-8")
            assert "event: complete" in body
            assert "테라너스" in body

        assert (settings.queue_dir / "outbox" / f"{query_id}.json").exists()

        # 5. Feedback routing
        fb_down = await client.post(
            f"/api/v1/qa/{query_id}/feedback",
            json=FeedbackPayload(rating="down", comment="예시 추가 요청").model_dump(),
        )
        assert fb_down.status_code == 200
        assert fb_down.json()["routed_to"] == "review_queue"
        review_record = json.loads(
            (settings.queue_dir / "review_queue" / f"{query_id}.feedback.json").read_text(
                encoding="utf-8"
            )
        )
        assert review_record["reason"] == "예시 추가 요청"
        assert review_record["kind"] == "feedback"


@pytest.mark.asyncio
async def test_live_concurrent_sse_chunk_streaming(tmp_path: Path) -> None:
    settings = _make_isolated_settings(tmp_path)
    app = create_app(settings=settings)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        await _dev_login(client)
        ask_resp = await client.post(
            "/api/v1/qa/ask",
            json={
                "game_id": "orleans",
                "player_count": 2,
                "slide_id": "orl_act_1",
                "linked_node_ids": ["orl:mech:bag_draw"],
                "question": "개인 시장이 꽉 차면 더 뽑을 수 있나요?",
            },
        )
        assert ask_resp.status_code == 202
        query_id = ask_resp.json()["query_id"]

        async def _producer() -> None:
            await asyncio.sleep(0.05)
            container = app.state.container
            claimed = container.queue.claim_inbox_query(query_id)
            assert claimed is not None
            query_obj, _ = claimed
            synth = LocalGraphRagSynthesizer(container.graph_repo)
            ctx = synth.retrieve(query_obj)
            answer = JudgeValidator().validate(synth.synthesize(query_obj, ctx), ctx)

            headers = {"X-Internal-Token": settings.internal_api_token}
            chunks = split_markdown_chunks(answer.rendered_markdown, chunk_size=60)
            for seq, delta in enumerate(chunks):
                await client.post(
                    f"/api/v1/internal/qa/{query_id}/stream",
                    json=StreamChunkPayload(
                        query_id=query_id, seq=seq, delta=delta, is_final=False
                    ).model_dump(mode="json"),
                    headers=headers,
                )
            await client.post(
                f"/api/v1/internal/qa/{query_id}/stream",
                json=StreamChunkPayload(
                    query_id=query_id, seq=len(chunks), delta="", is_final=True, answer=answer
                ).model_dump(mode="json"),
                headers=headers,
            )

        producer_task = asyncio.create_task(_producer())
        received_events: list[str] = []
        async with client.stream("GET", f"/api/v1/qa/{query_id}/stream") as sse_resp:
            assert sse_resp.status_code == 200
            async for line in sse_resp.aiter_lines():
                if line.startswith("event: "):
                    received_events.append(line.removeprefix("event: ").strip())
        await producer_task

        assert "chunk" in received_events
        assert received_events[-1] == "complete"


@pytest.mark.asyncio
async def test_games_catalog_and_recipe_filter_endpoints(tmp_path: Path) -> None:
    settings = _make_isolated_settings(tmp_path)
    app = create_app(settings=settings)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        health = await client.get("/health")
        assert health.status_code == 200
        assert health.json()["recipes_loaded"] == 6

        games = await client.get("/api/v1/games")
        assert games.status_code == 200
        assert len(games.json()) == 6

        recipe_2p = await client.get("/api/v1/recipes/splendor", params={"player_count": 2})
        assert recipe_2p.status_code == 200
        setup_chapter = next(c for c in recipe_2p.json()["chapters"] if c["chapter_id"] == "setup")
        step_ids = [s["step_id"] for s in setup_chapter["steps"]]
        assert "spl_setup_gems_2p" in step_ids
        assert "spl_setup_gems_4p" not in step_ids

        # The game recommendation feature was removed (2026-11-26).
        removed = await client.post("/api/v1/games/recommend", json={"played_game_ids": []})
        assert removed.status_code in (404, 405)


@pytest.mark.asyncio
async def test_dev_rulebook_endpoint_only_enabled_in_local_env(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    shutil.copytree(REPO_DATA_DIR / "recipes", data_dir / "recipes")
    shutil.copytree(REPO_DATA_DIR / "ontology", data_dir / "ontology")
    raw_dir = data_dir / "raw_rulebooks"
    raw_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / "splendor_en.pdf").write_bytes(b"%PDF-1.4\n%test\n")

    local_app = create_app(Settings(app_env="local", data_dir=data_dir))
    prod_app = create_app(
        Settings(
            app_env="production",
            data_dir=data_dir,
            internal_api_token="prod-secret-token",
            auth_session_secret="prod-session-secret",
        )
    )

    # Default Settings must fail closed outside local env when default token is left untouched
    with pytest.raises(ValueError, match="INTERNAL_API_TOKEN"):
        Settings(_env_file=None)
    with pytest.raises(ValueError, match="INTERNAL_API_TOKEN"):
        Settings(_env_file=None, app_env="production")
    with pytest.raises(ValueError, match="FORWARDED_ALLOW_IPS"):
        Settings(_env_file=None, app_env="local", forwarded_allow_ips="*")

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=local_app), base_url="http://testserver"
    ) as client:
        ok_resp = await client.get("/api/v1/dev/rulebooks/splendor")
        assert ok_resp.status_code == 200
        assert ok_resp.headers["content-type"].startswith("application/pdf")

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=prod_app), base_url="http://testserver"
    ) as client:
        blocked = await client.get("/api/v1/dev/rulebooks/splendor")
        assert blocked.status_code == 404

    # Defense-in-depth: dev routers stay 404 even if mounted on non-local app
    from app.api.routes_dev import recipes_router as dev_recipes_router
    from app.api.routes_dev import router as dev_router

    prod_app.include_router(dev_router)
    prod_app.include_router(dev_recipes_router)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=prod_app), base_url="http://testserver"
    ) as client:
        rb_blocked = await client.get("/api/v1/dev/rulebooks/splendor")
        assert rb_blocked.status_code == 404
        sample = prod_app.state.container.recipes.get("splendor")
        assert sample is not None
        rec_blocked = await client.put(
            "/api/v1/dev/recipes/splendor",
            json=sample.model_dump(mode="json"),
        )
        assert rec_blocked.status_code == 404


def test_file_queue_and_broker_hardening(tmp_path: Path) -> None:
    from app.agent.broker import QaStreamBroker
    from app.core.compliance import build_ai_disclosure
    from app.schemas.qa import AnswerPayload, StructuredAnswer

    queue = FileQueueAdapter(tmp_path / "queue")
    with pytest.raises(ValueError, match="Invalid query_id"):
        queue.get_outbox_answer("../escape")
    with pytest.raises(ValueError, match="Invalid query_id"):
        queue.quarantine_review("bad/id", reason="test")

    broker = QaStreamBroker(max_cached_queries=2)
    for idx in range(3):
        ans = AnswerPayload(
            query_id=f"q_{idx}",
            game_id="splendor",
            player_count=2,
            structured=StructuredAnswer(conclusion="동작 설명", mechanics="동작 설명"),
            rendered_markdown="동작 설명",
            judge_passed=True,
            ai_disclosure=build_ai_disclosure(worker_name="test"),
        )
        asyncio.run(broker.publish_complete(ans))

    assert broker.get_final_answer("q_0") is None
    assert broker.get_final_answer("q_1") is not None
    assert broker.get_final_answer("q_2") is not None


@pytest.mark.asyncio
async def test_api_rejects_path_traversal_identifiers(tmp_path: Path) -> None:
    settings = _make_isolated_settings(tmp_path)
    settings.app_env = "local"
    app = create_app(settings=settings)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        for url in (
            "/api/v1/qa/..escape/stream",
            "/api/v1/dev/rulebooks/..escape",
            "/api/v1/recipes/..escape",
        ):
            resp = await client.get(url)
            assert resp.status_code == 422

        missing_fb = await client.post(
            "/api/v1/qa/nonexistent-query-123/feedback",
            json={"rating": "up"},
        )
        assert missing_fb.status_code == 404


@pytest.mark.asyncio
async def test_watcher_subagent_cmd_runs_nonblocking_without_shell(tmp_path: Path) -> None:
    import sys

    from app.agent.watcher import LocalQaProcessor

    settings = _make_isolated_settings(tmp_path)
    queue = FileQueueAdapter(settings.queue_dir)
    repo = InMemoryGraphRepository.from_directory(settings.ontology_dir)

    script = tmp_path / "stub_agent.py"
    script.write_text(
        "import json, pathlib, sys\n"
        "qid, p = sys.argv[1], pathlib.Path(sys.argv[2])\n"
        "q = json.loads(p.read_text(encoding='utf-8'))\n"
        "ans = {\n"
        "  'query_id': qid,\n"
        "  'game_id': q['game_id'],\n"
        "  'player_count': q['player_count'],\n"
        "  'structured': {'mechanics': '테스트'},\n"
        "  'rendered_markdown': '테스트',\n"
        "  'judge_passed': True,\n"
        "  'ai_disclosure': {\n"
        "    'generated_by_ai': True,\n"
        "    'notice_ko': 'AI 생성 안내',\n"
        "    'generated_at': '2026-11-23T00:00:00Z',\n"
        "    'model_or_worker': 'stub',\n"
        "  },\n"
        "}\n"
        "out = p.parent.parent / 'outbox' / f'{qid}.json'\n"
        "out.write_text(json.dumps(ans, ensure_ascii=False), encoding='utf-8')\n",
        encoding="utf-8",
    )
    query = QueryPayload(
        query_id="q-subagent-1",
        created_at=datetime.now(UTC),
        game_id="splendor",
        player_count=2,
        slide_id="spl_setup_gems_2p",
        question="테스트?",
    )
    queue.enqueue_query(query)
    processor = LocalQaProcessor(
        settings=settings,
        queue=queue,
        graph_repo=repo,
        subagent_cmd=f"{sys.executable} {script} {{query_id}} {{path}}",
    )
    result = await processor.process_query_id("q-subagent-1")
    assert result is not None
    assert result.query_id == "q-subagent-1"


def test_atomic_write_json_is_thread_safe_under_contention(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    from app.agent.queue import atomic_write_json

    target = tmp_path / "contended.json"
    with ThreadPoolExecutor(max_workers=12) as pool:
        futures = [pool.submit(atomic_write_json, target, f'{{"seq": {i}}}') for i in range(60)]
        for fut in futures:
            fut.result()

    parsed = json.loads(target.read_text(encoding="utf-8"))
    assert "seq" in parsed


@pytest.mark.asyncio
async def test_ask_rejects_unsupported_player_count_and_oversized_arrays(tmp_path: Path) -> None:
    settings = _make_isolated_settings(tmp_path)
    app = create_app(settings=settings)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        bad_players = await client.post(
            "/api/v1/qa/ask",
            json={
                "game_id": "gaia_project",
                "player_count": 12,
                "slide_id": "gp_ov_1",
                "question": "12인 가능한가요?",
            },
        )
        assert bad_players.status_code == 400

        too_many_nodes = await client.post(
            "/api/v1/qa/ask",
            json={
                "game_id": "splendor",
                "player_count": 2,
                "slide_id": "spl_ov_1",
                "linked_node_ids": [f"n:{i}" for i in range(33)],
                "question": "테스트?",
            },
        )
        assert too_many_nodes.status_code == 422

        # Final chunk with answer=None must close stream cleanly instead of hanging
        await client.post(
            "/api/v1/internal/qa/q-empty-final/stream",
            json={"query_id": "q-empty-final", "seq": 0, "delta": "", "is_final": True},
            headers={"X-Internal-Token": settings.internal_api_token},
        )
        async with client.stream("GET", "/api/v1/qa/q-empty-final/stream") as sse_resp:
            assert sse_resp.status_code == 200
            body = (await sse_resp.aread()).decode("utf-8")
            assert "event: timeout" in body


@pytest.mark.asyncio
async def test_dev_recipe_save_rate_limiter_and_health_telemetry(tmp_path: Path) -> None:
    # 1. Production env must NOT expose /api/v1/dev/recipes/{game_id}
    prod_settings = _make_isolated_settings(tmp_path / "prod")
    prod_app = create_app(settings=prod_settings)
    prod_transport = httpx.ASGITransport(app=prod_app)

    async with httpx.AsyncClient(transport=prod_transport, base_url="http://testserver") as client:
        sample = prod_app.state.container.recipes.get("splendor")
        assert sample is not None
        blocked = await client.put(
            "/api/v1/dev/recipes/splendor",
            json=sample.model_dump(mode="json"),
        )
        assert blocked.status_code == 404

    # 2. Local env saves atomically, reloads catalog, and enforces rate limiter + /health counts
    local_settings = _make_isolated_settings(tmp_path / "local").model_copy(
        update={"app_env": "local", "rate_limit_qa_per_minute": 2}
    )
    local_app = create_app(settings=local_settings)
    local_transport = httpx.ASGITransport(app=local_app)

    async with httpx.AsyncClient(transport=local_transport, base_url="http://testserver") as client:
        orig = local_app.state.container.recipes.get("splendor")
        assert orig is not None
        updated = orig.model_copy(update={"recipe_version": "1.2.3-hitl"})

        mismatch = await client.put(
            "/api/v1/dev/recipes/orleans",
            json=updated.model_dump(mode="json"),
        )
        assert mismatch.status_code == 400

        saved = await client.put(
            "/api/v1/dev/recipes/splendor",
            json=updated.model_dump(mode="json"),
        )
        assert saved.status_code == 200
        assert saved.json()["recipe_version"] == "1.2.3-hitl"
        reloaded = local_app.state.container.recipes.get("splendor")
        assert reloaded is not None and reloaded.recipe_version == "1.2.3-hitl"

        await _dev_login(client)
        for idx in range(2):
            ok_qa = await client.post(
                "/api/v1/qa/ask",
                json={
                    "game_id": "splendor",
                    "player_count": 2,
                    "slide_id": "spl_ov_1",
                    "question": f"질문 {idx}",
                },
            )
            assert ok_qa.status_code == 202

        limited = await client.post(
            "/api/v1/qa/ask",
            json={
                "game_id": "splendor",
                "player_count": 2,
                "slide_id": "spl_ov_1",
                "question": "초과 질문",
            },
        )
        assert limited.status_code == 429
        assert "Retry-After" in limited.headers

        health = await client.get("/health")
        assert health.status_code == 200
        hdata = health.json()
        assert hdata["db_ok"] is True
        assert hdata["queue_counts"]["inbox"] == 2


def test_watcher_instance_lock_prevents_duplicate_workers(tmp_path: Path) -> None:
    from app.agent.watcher import acquire_watcher_lock

    with (
        acquire_watcher_lock(tmp_path),
        pytest.raises(RuntimeError, match="Another watcher instance"),
        acquire_watcher_lock(tmp_path),
    ):
        pass


@pytest.mark.asyncio
async def test_corrupt_inbox_quarantined_and_watcher_cache_poisoning_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unittest.mock import AsyncMock

    from app.agent.watcher import LocalQaProcessor
    from app.schemas.qa import ChatTurn

    # 1. Corrupted JSON in inbox must move cleanly out of processing/ into review_queue/
    queue = FileQueueAdapter(tmp_path / "queue")
    bad_inbox = queue.inbox_dir / "bad_payload_1.json"
    bad_inbox.write_text("{broken json", encoding="utf-8")

    assert queue.claim_inbox_query("bad_payload_1") is None
    assert not (queue.processing_dir / "bad_payload_1.json").exists()
    assert (queue.review_dir / "bad_payload_1.corrupt.json").exists()
    assert (queue.review_dir / "bad_payload_1.worker.json").exists()

    # 2. Watcher must not pollute semantic_cache by default, nor cache multi-turn queries
    settings = _make_isolated_settings(tmp_path / "wtest")
    repo = InMemoryGraphRepository.from_directory(settings.ontology_dir)
    q_repo = FileQueueAdapter(settings.queue_dir)
    proc_default = LocalQaProcessor(settings=settings, queue=q_repo, graph_repo=repo)
    stream_mock = AsyncMock(return_value=None)
    monkeypatch.setattr(proc_default, "_stream_to_internal_api", stream_mock)

    # Pre-seed standalone follow-up test: used_history=False caches with recent_history present,
    # whereas used_history=True must never pollute semantic cache (X-2).
    q_hist_dep = QueryPayload(
        query_id="q-hist-dep-1",
        created_at=datetime.now(UTC),
        game_id="splendor",
        player_count=2,
        slide_id="spl_act_1",
        linked_node_ids=["spl:mech:take_gems"],
        question="그럼 그 토큰 2개 말고 다른 색 3개는요?",
        recent_history=[ChatTurn(role="user", content="이전 질문")],
    )
    ctx_hist = repo.retrieve_context(
        game_id="splendor",
        linked_node_ids=["spl:mech:take_gems"],
        player_count=2,
        question=q_hist_dep.question,
        player_profile=[],
        similarity_threshold=settings.similarity_analogy_threshold,
    )
    hist_answer = proc_default.synthesizer.synthesize(q_hist_dep, ctx_hist)
    hist_answer = proc_default.judge.validate(
        hist_answer.model_copy(
            update={
                "structured": hist_answer.structured.model_copy(update={"used_history": True}),
            }
        ),
        ctx_hist,
    )
    proc_default.semantic_cache.put(q_hist_dep, hist_answer)
    assert proc_default.semantic_cache.lookup(q_hist_dep) is None

    # Standalone question with recent_history (used_history=False) caches in realtime mode
    proc_rt = LocalQaProcessor(
        settings=settings, queue=q_repo, graph_repo=repo, allow_realtime_cache_put=True
    )
    rt_mock = AsyncMock(return_value=None)
    monkeypatch.setattr(proc_rt, "_stream_to_internal_api", rt_mock)
    q2 = QueryPayload(
        query_id="q-poison-2",
        created_at=datetime.now(UTC),
        game_id="splendor",
        player_count=2,
        slide_id="spl_act_1",
        linked_node_ids=["spl:mech:take_gems"],
        question="같은 색 보석 2개 가져가는 조건이 뭔가요?",
        recent_history=[ChatTurn(role="user", content="이전 질문")],
    )
    q_repo.enqueue_query(q2)
    await proc_rt.process_query_id("q-poison-2")
    assert proc_rt.semantic_cache.lookup(q2) is not None


@pytest.mark.asyncio
async def test_worker_persists_outbox_when_callback_down_and_separates_review_suffixes(
    tmp_path: Path,
) -> None:
    from app.agent.watcher import LocalQaProcessor

    # 1. Worker must persist outbox/ and clear processing/ even if callback server is unreachable
    settings = _make_isolated_settings(tmp_path / "offline_cb")
    repo = InMemoryGraphRepository.from_directory(settings.ontology_dir)
    queue = FileQueueAdapter(settings.queue_dir)
    proc = LocalQaProcessor(
        settings=settings,
        queue=queue,
        graph_repo=repo,
        base_url="http://127.0.0.1:9",
    )

    q_offline = QueryPayload(
        query_id="q-offline-cb-1",
        created_at=datetime.now(UTC),
        game_id="splendor",
        player_count=2,
        slide_id="spl_act_1",
        linked_node_ids=["spl:mech:take_gems"],
        question="같은 색 보석 2개 가져가는 조건이 뭔가요?",
    )
    queue.enqueue_query(q_offline)
    ans = await proc.process_query_id("q-offline-cb-1")
    assert ans is not None and ans.judge_passed is True
    assert (queue.outbox_dir / "q-offline-cb-1.json").is_file()
    assert not (queue.processing_dir / "q-offline-cb-1.json").exists()
    assert (queue.archive_dir / "q-offline-cb-1.query.json").is_file()

    # 2. Separate .judge.json and .feedback.json suffixes; duplicate calls of same kind keep 1 file
    queue.quarantine_review("q-dup-1", reason="missing_citation", answer=ans, kind="judge")
    queue.quarantine_review("q-dup-1", reason="missing_citation_retry", answer=ans, kind="judge")
    queue.quarantine_review(
        "q-dup-1",
        reason="user_downvote",
        answer=ans,
        feedback=FeedbackPayload(rating="down", comment="불친절함"),
        kind="feedback",
    )
    review_files = sorted(p.name for p in queue.review_dir.glob("q-dup-1*.json"))
    assert review_files == ["q-dup-1.feedback.json", "q-dup-1.judge.json"]


@pytest.mark.asyncio
async def test_bilingual_ask_and_anchor_endpoints(tmp_path: Path) -> None:
    settings = _make_isolated_settings(tmp_path)
    app = create_app(settings=settings)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        await _dev_login(client)
        ask_resp = await client.post(
            "/api/v1/qa/ask",
            json={
                "game_id": "splendor",
                "player_count": 2,
                "slide_id": "spl_act_1",
                "linked_node_ids": ["spl:mech:take_gems"],
                "locale": "en",
                "question": "Can I take 2 identical gems when only 3 remain?",
            },
        )
        assert ask_resp.status_code == 202
        qid = ask_resp.json()["query_id"]
        queued = json.loads(
            (settings.queue_dir / "inbox" / f"{qid}.json").read_text(encoding="utf-8")
        )
        assert queued["locale"] == "en"

        # Inline SlideViewer anchor resolution endpoint (/api/v1/games/anchors)
        anchors_ko = await client.post(
            "/api/v1/games/anchors",
            json={
                "game_id": "age_of_innovation",
                "node_ids": [
                    "aoi:mech:power_bowls",
                    "aoi:mech:terraform_build",
                    "aoi:setup:map_23p",
                ],
                "player_profile": [
                    {
                        "game_id": "gaia_project",
                        "title": "가이아 프로젝트",
                        "skill_level": "mastered",
                        "play_count": 5,
                    }
                ],
                "locale": "ko",
            },
        )
        assert anchors_ko.status_code == 200
        anchors_ko_data = anchors_ko.json()
        assert "aoi:mech:power_bowls" in anchors_ko_data
        assert "aoi:mech:terraform_build" in anchors_ko_data
        assert "aoi:setup:map_23p" in anchors_ko_data
        assert anchors_ko_data["aoi:mech:power_bowls"]["anchor_game_title"] == "가이아 프로젝트"

        anchors_en = await client.post(
            "/api/v1/games/anchors",
            json={
                "game_id": "age_of_innovation",
                "node_ids": ["aoi:mech:power_bowls", "aoi:mech:terraform_build"],
                "player_profile": [
                    {
                        "game_id": "gaia_project",
                        "title": "Gaia Project",
                        "skill_level": "played",
                        "play_count": 2,
                    }
                ],
                "locale": "en",
            },
        )
        assert anchors_en.status_code == 200
        anchors_en_data = anchors_en.json()
        assert anchors_en_data["aoi:mech:power_bowls"]["anchor_game_title"] == "Gaia Project"
        assert "Gaia Project" in (anchors_en_data["aoi:mech:power_bowls"]["delta_note"] or "")


@pytest.mark.asyncio
async def test_rulebook_resolve_hit_and_upload_ingest_lifecycle(tmp_path: Path) -> None:
    import httpx
    import pymupdf

    settings = _make_isolated_settings(tmp_path / "rb_upload")
    app = create_app(settings)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        await _dev_login(client)
        # 1. Existing pre-built game hits immediately (estimated_wait_seconds == 0)
        hit = await client.post(
            "/api/v1/rulebooks/resolve",
            json={"filename": "splendor_en.pdf", "total_pages": 4},
        )
        assert hit.status_code == 200
        hit_data = hit.json()
        assert hit_data["matched"] is True
        assert hit_data["game_id"] == "splendor"
        assert hit_data["estimated_wait_seconds"] == 0

        # 2. Unknown PDF misses -> triggers ad-wait generation (~30s)
        miss = await client.post(
            "/api/v1/rulebooks/resolve",
            json={"filename": "brand_new_euro.pdf", "total_pages": 12},
        )
        assert miss.status_code == 200
        assert miss.json()["matched"] is False
        assert miss.json()["estimated_wait_seconds"] > 0

        # 3. Upload valid PDF -> creates awaiting_subagent job (no 0.1.0-draft in live catalog)
        doc = pymupdf.open()
        page = doc.new_page(width=600, height=400)
        page.insert_text((60, 80), "Brand New Euro Setup: place the central market board.")
        pdf_bytes = doc.tobytes()
        doc.close()

        upload_resp = await client.post(
            "/api/v1/rulebooks/upload",
            content=pdf_bytes,
            headers={
                "Content-Type": "application/pdf",
                "X-Rulebook-Filename": "brand_new_euro_en.pdf",
                "X-Title-Hint": "Brand New Euro",
            },
        )
        assert upload_resp.status_code == 200, upload_resp.text
        uploaded = upload_resp.json()
        assert uploaded["cache_hit"] is False
        assert uploaded["status"] == "awaiting_subagent"
        new_gid = uploaded["game_id"]

        # Uncalibrated draft must not appear in live /api/v1/recipes yet
        pre_rec_resp = await client.get(f"/api/v1/recipes/{new_gid}")
        assert pre_rec_resp.status_code == 404

        job_resp = await client.get(f"/api/v1/rulebooks/jobs/{new_gid}")
        assert job_resp.status_code == 200
        job_json = job_resp.json()
        assert job_json["status"] == "awaiting_subagent"
        assert job_json["progress"] is not None
        assert job_json["progress"]["elapsed_seconds"] >= 0.0

        jobs_list_resp = await client.get("/api/v1/rulebooks/jobs")
        assert jobs_list_resp.status_code == 200
        jobs_list = jobs_list_resp.json()
        assert any(item["game_id"] == new_gid for item in jobs_list)

        # Simulate subagent calibration completing on disk + calling internal callback
        from app.agent.queue import atomic_write_json
        from app.ingestion.run_pipeline import CheckpointPaths
        from app.schemas.recipe import GameRecipe

        upload_dir = settings.queue_dir / "uploads" / new_gid
        paths = CheckpointPaths.for_game(upload_dir, new_gid)
        calibrated_recipe = GameRecipe.model_validate_json(
            paths.recipe_solved_path.read_text(encoding="utf-8")
        ).model_copy(update={"recipe_version": "2.0.0"})
        atomic_write_json(paths.recipe_solved_path, calibrated_recipe.model_dump_json(indent=2))

        complete_resp = await client.post(
            f"/api/v1/internal/rulebooks/{new_gid}/complete",
            headers={"X-Internal-Token": settings.internal_api_token},
        )
        assert complete_resp.status_code == 200, complete_resp.text
        assert complete_resp.json()["status"] == "calibrated"

        # Calibrated recipe must now serve GET /api/v1/recipes/{game_id} & jobs/{game_id}
        rec_resp = await client.get(f"/api/v1/recipes/{new_gid}")
        assert rec_resp.status_code == 200
        assert len(rec_resp.json()["chapters"]) == 6
        assert rec_resp.json()["recipe_version"] == "2.0.0"

        job_done_resp = await client.get(f"/api/v1/rulebooks/jobs/{new_gid}")
        assert job_done_resp.status_code == 200
        assert job_done_resp.json()["status"] == "calibrated"

        # Curated recipes must be protected from runtime deletion
        prot_resp = await client.delete("/api/v1/rulebooks/splendor")
        assert prot_resp.status_code == 400

        # Dynamically uploaded test game can be deleted completely (catalog + ontology + dir)
        del_resp = await client.delete(f"/api/v1/rulebooks/{new_gid}")
        assert del_resp.status_code == 200, del_resp.text
        del_data = del_resp.json()
        assert del_data["deleted"] is True
        assert del_data["removed_upload_dir"] is True

        gone_resp = await client.get(f"/api/v1/recipes/{new_gid}")
        assert gone_resp.status_code == 404


@pytest.mark.asyncio
async def test_upload_watcher_triggers_subagent_cmd_and_notifies_completion(tmp_path: Path) -> None:
    import json
    import sys

    from app.agent.queue import atomic_write_json
    from app.agent.watcher import LocalUploadProcessor

    settings = _make_isolated_settings(tmp_path / "upload_watch")
    gid = "sample_watch_1234abcd"
    upload_dir = settings.queue_dir / "uploads" / gid
    upload_dir.mkdir(parents=True, exist_ok=True)
    job_path = upload_dir / f"{gid}.job.json"
    atomic_write_json(
        job_path,
        json.dumps({"game_id": gid, "slug": "sample-watch", "status": "awaiting_subagent"}),
    )

    helper_script = tmp_path / "fake_ingest.py"
    helper_script.write_text(
        "\n".join(
            [
                "import json, sys",
                "from pathlib import Path",
                "jp = Path(sys.argv[1])",
                "d = json.loads(jp.read_text(encoding='utf-8'))",
                "d['status'] = 'calibrated'",
                "d['verification_passed'] = True",
                "jp.write_text(json.dumps(d), encoding='utf-8')",
            ]
        ),
        encoding="utf-8",
    )

    processor = LocalUploadProcessor(
        settings=settings,
        base_url="http://127.0.0.1:1",
        ingest_subagent_cmd=f"{sys.executable} {helper_script} {{job_path}}",
    )
    done_count = await processor.drain_existing_uploads()
    assert done_count == 1
    assert json.loads(job_path.read_text(encoding="utf-8"))["status"] == "calibrated"
    assert processor.list_pending_upload_ids() == []


def test_p0_6_subagent_qa_review_hold_retry_and_timeout_refund(
    tmp_path: Path, monkeypatch: object
) -> None:
    from datetime import UTC, datetime, timedelta

    from app.agent.queue import FileQueueAdapter
    from app.core.config import get_settings
    from app.schemas.qa import QueryPayload
    from scripts import subagent_qa_helper

    mp = monkeypatch  # type: ignore[assignment]
    data_dir = tmp_path / "p06_data"
    (data_dir / "recipes").mkdir(parents=True)
    (data_dir / "ontology").mkdir(parents=True)
    for src in (Path(__file__).resolve().parents[2] / "data" / "recipes").glob("*.json"):
        (data_dir / "recipes" / src.name).write_text(
            src.read_text(encoding="utf-8"), encoding="utf-8"
        )
    for src in (Path(__file__).resolve().parents[2] / "data" / "ontology").glob("*.json"):
        (data_dir / "ontology" / src.name).write_text(
            src.read_text(encoding="utf-8"), encoding="utf-8"
        )

    mp.setenv("APP_ENV", "local")
    mp.setenv("DATA_DIR", str(data_dir))
    get_settings.cache_clear()
    try:
        queue = FileQueueAdapter(data_dir / "queue")
        now = datetime.now(UTC)

        # Case 1: 1st fail enters 'review' hold (no stream final), 2nd attempt succeeds within 60s
        q1 = QueryPayload(
            query_id="p06_retry_ok",
            created_at=now,
            game_id="quacks_of_quedlinburg",
            player_count=3,
            slide_id="qck_act_1",
            linked_node_ids=["qck:mech:pot_draw"],
            question="흰 칩 8이면 폭발하나요?",
        )
        queue.enqueue_query(q1)

        posted: list[dict[str, object]] = []

        def fake_stream(**kwargs: object) -> None:
            posted.append(dict(kwargs))

        mp.setattr(subagent_qa_helper, "_stream_answer_to_internal", fake_stream)
        first = subagent_qa_helper.submit_subagent_answer(
            query_id="p06_retry_ok",
            conclusion="",
            mechanics="",
            now=now,
        )
        assert first.judge_passed is False
        assert posted == []
        assert (queue.processing_dir / "p06_retry_ok.review.json").is_file()
        assert queue.get_outbox_answer("p06_retry_ok") is None

        second = subagent_qa_helper.submit_subagent_answer(
            query_id="p06_retry_ok",
            conclusion="하얀 칩 합계가 7을 넘으면 솥이 폭발하며 플라스크를 쓸 수 없습니다.",
            now=now + timedelta(seconds=15),
        )
        assert second.judge_passed is True
        assert len(posted) == 1
        assert not (queue.processing_dir / "p06_retry_ok.review.json").exists()
        assert queue.get_outbox_answer("p06_retry_ok") is not None

        # Case 2: Held query expires past 60s -> finalize_expired_reviews streams terminal fail
        q2 = QueryPayload(
            query_id="p06_expire",
            created_at=now,
            game_id="quacks_of_quedlinburg",
            player_count=3,
            slide_id="qck_act_1",
            linked_node_ids=["qck:mech:pot_draw"],
            question="만료 테스트",
        )
        queue.enqueue_query(q2)
        subagent_qa_helper.submit_subagent_answer(
            query_id="p06_expire",
            conclusion="",
            mechanics="",
            now=now,
        )
        assert subagent_qa_helper.finalize_expired_reviews(now=now + timedelta(seconds=30)) == []
        expired = subagent_qa_helper.finalize_expired_reviews(now=now + timedelta(seconds=61))
        assert expired == ["p06_expire"]
        assert len(posted) == 2
        assert posted[1]["validated"].judge_passed is False  # type: ignore[attr-defined]
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_p0_4_upload_error_codes_and_no_quota_deduction(tmp_path: Path) -> None:
    import pymupdf

    settings = _make_isolated_settings(tmp_path / "p04_uploads")
    app = create_app(settings=settings)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        await client.post(
            "/api/v1/auth/dev-login",
            json={"email": "u1@example.com", "display_name": "테스터", "tier": "member"},
        )
        # 1. Invalid / empty-text PDF -> INVALID_FILE + 0 quota deducted
        doc = pymupdf.open()
        doc.new_page(width=200, height=200)
        no_text_pdf = doc.tobytes()
        doc.close()

        bad_resp = await client.post(
            "/api/v1/rulebooks/upload",
            content=no_text_pdf,
            headers={"X-Rulebook-Filename": "scan_only.pdf"},
        )
        assert bad_resp.status_code == 400
        assert bad_resp.json()["detail"]["code"] == "INVALID_FILE"
        assert bad_resp.json()["detail"]["reason"] == "no_text"
        me_after_invalid = (await client.get("/api/v1/me")).json()
        assert me_after_invalid["quota"]["upload_used"] == 0

        # 2. Valid PDF uses 1 quota, 2nd distinct PDF returns QUOTA_EXCEEDED
        doc_ok = pymupdf.open()
        p = doc_ok.new_page(width=300, height=300)
        p.insert_text((30, 50), "GAME SETUP: Place cards and tokens in the center of the table.")
        ok_pdf1 = doc_ok.tobytes()
        doc_ok.close()

        doc_ok2 = pymupdf.open()
        p2 = doc_ok2.new_page(width=300, height=300)
        p2.insert_text((30, 50), "ANOTHER BOARDGAME: Setup each player board and 4 resources.")
        ok_pdf2 = doc_ok2.tobytes()
        doc_ok2.close()

        r1 = await client.post(
            "/api/v1/rulebooks/upload",
            content=ok_pdf1,
            headers={"X-Rulebook-Filename": "game_alpha.pdf"},
        )
        assert r1.status_code == 200
        r2 = await client.post(
            "/api/v1/rulebooks/upload",
            content=ok_pdf2,
            headers={"X-Rulebook-Filename": "game_beta.pdf"},
        )
        assert r2.status_code == 429
        assert r2.json()["detail"]["code"] == "QUOTA_EXCEEDED"

        # 3. S-1 & S-2: UTF-8 encoded filename/title works; delete requires owner/admin
        from urllib.parse import quote

        alpha_gid = r1.json()["game_id"]
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as anon:
            assert (await anon.get("/api/v1/rulebooks/jobs")).json() == []
            assert (await anon.delete(f"/api/v1/rulebooks/{alpha_gid}")).status_code == 401
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as other:
            await other.post(
                "/api/v1/auth/dev-login",
                json={"email": "other@example.com", "display_name": "다른사람", "tier": "member"},
            )
            assert (await other.delete(f"/api/v1/rulebooks/{alpha_gid}")).status_code == 403
            r_ko = await other.post(
                "/api/v1/rulebooks/upload",
                content=ok_pdf2,
                headers={
                    "X-Rulebook-Filename": quote("한글_룰북_테스트.pdf"),
                    "X-Title-Hint": quote("월드 오더 한글판"),
                },
            )
            assert r_ko.status_code == 200
            assert r_ko.json()["title_en"] == "월드 오더 한글판"


@pytest.mark.asyncio
async def test_p0_upload_watcher_bounded_retries_and_fail_callback(tmp_path: Path) -> None:
    import sys

    from app.agent.watcher import LocalUploadProcessor

    data_dir = tmp_path / "data"
    settings = Settings(
        app_env="test", data_dir=data_dir, internal_api_token="test-internal-secret"
    )
    failing_cmd = f"{sys.executable} -c 'import sys; sys.exit(2)'"
    processor = LocalUploadProcessor(
        settings=settings,
        ingest_subagent_cmd=failing_cmd,
        max_attempts=2,
    )
    fail_calls: list[str] = []

    async def _mock_fail(game_id: str) -> None:
        fail_calls.append(game_id)

    processor._notify_fail_best_effort = _mock_fail  # type: ignore[method-assign]

    gid = "retry_cap_test"
    folder = processor.uploads_dir / gid
    folder.mkdir(parents=True, exist_ok=True)
    job_path = folder / f"{gid}.job.json"
    job_path.write_text(
        json.dumps({"game_id": gid, "status": "awaiting_subagent", "attempts": 0}),
        encoding="utf-8",
    )

    assert await processor.process_upload_job(gid) is False
    job1 = json.loads(job_path.read_text(encoding="utf-8"))
    assert job1["status"] == "awaiting_subagent"
    assert job1["attempts"] == 1
    assert fail_calls == []

    assert await processor.process_upload_job(gid) is False
    job2 = json.loads(job_path.read_text(encoding="utf-8"))
    assert job2["status"] == "failed"
    assert job2["attempts"] == 2
    assert fail_calls == [gid]

    # Once terminal failed, further invocations exit immediately without looping
    assert await processor.process_upload_job(gid) is False
