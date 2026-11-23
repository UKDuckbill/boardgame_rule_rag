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


@pytest.mark.asyncio
async def test_ask_stream_and_internal_callback_e2e(tmp_path: Path) -> None:
    settings = _make_isolated_settings(tmp_path)
    app = create_app(settings=settings)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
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
async def test_games_catalog_recipe_filter_and_recommend_endpoints(tmp_path: Path) -> None:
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

        rec_resp = await client.post(
            "/api/v1/games/recommend",
            json={"played_game_ids": ["orleans"], "limit": 2},
        )
        assert rec_resp.status_code == 200
        recs = rec_resp.json()
        assert len(recs) >= 1
        assert recs[0]["game_id"] == "quacks_of_quedlinburg"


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
            structured=StructuredAnswer(mechanics="동작 설명"),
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

        rec_resp = await client.post(
            "/api/v1/games/recommend",
            json={
                "played_game_ids": ["splendor"],
                "exclude_game_ids": ["century_spice_road"],
                "limit": 3,
            },
        )
        assert rec_resp.status_code == 200
        rec_ids = [item["game_id"] for item in rec_resp.json()]
        assert "century_spice_road" not in rec_ids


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

    q1 = QueryPayload(
        query_id="q-poison-1",
        created_at=datetime.now(UTC),
        game_id="splendor",
        player_count=2,
        slide_id="spl_act_1",
        linked_node_ids=["spl:mech:take_gems"],
        question="같은 색 보석 2개 가져가는 조건이 뭔가요?",
        recent_history=[ChatTurn(role="user", content="이전 질문")],
    )
    q_repo.enqueue_query(q1)
    ans1 = await proc_default.process_query_id("q-poison-1")
    assert ans1 is not None and ans1.judge_passed is True
    assert stream_mock.await_count == 1
    assert proc_default.semantic_cache.lookup(q1) is None

    # Even with allow_realtime_cache_put=True, multi-turn queries must NOT be cached
    proc_rt = LocalQaProcessor(
        settings=settings, queue=q_repo, graph_repo=repo, allow_realtime_cache_put=True
    )
    rt_mock = AsyncMock(return_value=None)
    monkeypatch.setattr(proc_rt, "_stream_to_internal_api", rt_mock)
    q2 = q1.model_copy(update={"query_id": "q-poison-2"})
    q_repo.enqueue_query(q2)
    await proc_rt.process_query_id("q-poison-2")
    assert proc_rt.semantic_cache.lookup(q2) is None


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
async def test_bilingual_recommend_and_ask_endpoints(tmp_path: Path) -> None:
    settings = _make_isolated_settings(tmp_path)
    app = create_app(settings=settings)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        rec_resp = await client.post(
            "/api/v1/games/recommend",
            json={
                "played_game_ids": ["splendor"],
                "exclude_game_ids": ["splendor"],
                "locale": "en",
                "limit": 3,
            },
        )
        assert rec_resp.status_code == 200
        recs = rec_resp.json()
        assert isinstance(recs, list) and len(recs) >= 1
        assert all(item["game_id"] != "splendor" for item in recs)
        assert all(
            isinstance(item["reason_en"], str) and len(item["reason_en"]) > 0 for item in recs
        )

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
