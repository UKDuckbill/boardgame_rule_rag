from __future__ import annotations

import asyncio
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pymupdf
import pytest

from app.agent.judge import JudgeValidator
from app.agent.queue import atomic_write_json
from app.agent.retriever import LocalGraphRagSynthesizer
from app.agent.watcher import LocalUploadProcessor
from app.core.accounts import InMemoryAccountStore, QuotaExceededError
from app.core.config import Settings
from app.ingestion.run_pipeline import CheckpointPaths
from app.main import create_app
from app.schemas.qa import DensityMode, QueryPayload
from app.schemas.recipe import GameRecipe

REPO_DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def _make_settings(tmp_path: Path, *, ads_enabled: bool = False) -> Settings:
    data_dir = tmp_path / "data"
    shutil.copytree(REPO_DATA_DIR / "recipes", data_dir / "recipes")
    shutil.copytree(REPO_DATA_DIR / "ontology", data_dir / "ontology")
    return Settings(
        app_env="test",
        data_dir=data_dir,
        internal_api_token="test-secret-token",
        ads_enabled=ads_enabled,
        qa_stream_timeout_seconds=5,
    )


@pytest.mark.asyncio
async def test_me_tiers_ads_flag_and_guest_cache_vs_miss(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path, ads_enabled=True)
    app = create_app(settings=settings)
    container = app.state.container

    # Pre-seed an exact-match cached answer for Splendor
    q = QueryPayload(
        query_id="seed-q-1",
        created_at=datetime.now(UTC),
        game_id="splendor",
        player_count=2,
        edition="base",
        expansion_ids=[],
        slide_id="spl_act_1",
        linked_node_ids=["spl:mech:take_gems"],
        density_mode=DensityMode.DENSE,
        locale="ko",
        question="같은 색 보석 2개는 언제 가져갈 수 있나요?",
    )
    synth = LocalGraphRagSynthesizer(container.graph_repo)
    ctx = synth.retrieve(q)
    ans = JudgeValidator().validate(synth.synthesize(q, ctx), ctx)
    assert ans.judge_passed is True
    container.semantic_cache.put(q, ans)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1. Guest /me reflects guest limits (0/0) and ads=True when global flag is enabled
        guest_me = await client.get("/api/v1/me")
        assert guest_me.status_code == 200
        g_data = guest_me.json()
        assert g_data["authenticated"] is False
        assert g_data["tier"] == "guest"
        assert g_data["quota"]["qa_limit"] == 0
        assert g_data["ads"]["banner_enabled"] is True

        # 2. Guest synchronous cache hit SUCCEEDS immediately with 0 quota deducted
        hit_resp = await client.post(
            "/api/v1/qa/ask",
            json={
                "game_id": "splendor",
                "player_count": 2,
                "edition": "base",
                "expansion_ids": [],
                "slide_id": "spl_act_1",
                "linked_node_ids": ["spl:mech:take_gems"],
                "question": "같은색 보석 2개는언제 가져갈수 있나요?",
            },
        )
        assert hit_resp.status_code == 202
        hit_json = hit_resp.json()
        assert hit_json["status"] == "completed"
        assert hit_json["answer"] is not None
        assert hit_json["answer"]["cache_hit"] is True

        # 3. Guest cache miss MUST be rejected with 401 login_required
        miss_resp = await client.post(
            "/api/v1/qa/ask",
            json={
                "game_id": "splendor",
                "player_count": 2,
                "slide_id": "spl_act_1",
                "linked_node_ids": ["spl:mech:take_gems"],
                "question": "귀족 타일 여러 개를 한 턴에 받을 수 있나요?",
            },
        )
        assert miss_resp.status_code == 401
        assert miss_resp.json()["detail"]["code"] == "login_required"

        # 4. Member login unlocks 10 Q&A / 1 upload; supporter_2 removes ads and grants 40/3
        m_login = await client.post(
            "/api/v1/auth/dev-login",
            json={"email": "member@example.com", "display_name": "Member", "tier": "member"},
        )
        assert m_login.status_code == 200
        assert m_login.json()["quota"]["qa_limit"] == 10
        assert m_login.json()["quota"]["upload_limit"] == 1
        assert m_login.json()["ads"]["banner_enabled"] is True

        # Member cache hit consumes 0 quota
        member_hit = await client.post(
            "/api/v1/qa/ask",
            json={
                "game_id": "splendor",
                "player_count": 2,
                "slide_id": "spl_act_1",
                "linked_node_ids": ["spl:mech:take_gems"],
                "question": "같은 색 보석 2개는 언제 가져갈 수 있나요?",
            },
        )
        assert member_hit.status_code == 202
        assert member_hit.json()["status"] == "completed"
        me_after_hit = (await client.get("/api/v1/me")).json()
        assert me_after_hit["quota"]["qa_used"] == 0
        assert me_after_hit["quota"]["qa_remaining"] == 10

        s1_login = await client.post(
            "/api/v1/auth/dev-login",
            json={
                "email": "supporter1@example.com",
                "display_name": "Supporter1",
                "tier": "supporter_1",
            },
        )
        assert s1_login.status_code == 200
        assert s1_login.json()["quota"]["qa_limit"] == 25
        assert s1_login.json()["quota"]["upload_limit"] == 1
        assert s1_login.json()["ads"]["banner_enabled"] is False

        s2_login = await client.post(
            "/api/v1/auth/dev-login",
            json={
                "email": "supporter2@example.com",
                "display_name": "Supporter2",
                "tier": "supporter_2",
            },
        )
        assert s2_login.status_code == 200
        assert s2_login.json()["quota"]["qa_limit"] == 40
        assert s2_login.json()["quota"]["upload_limit"] == 3
        assert s2_login.json()["ads"]["banner_enabled"] is False
        assert s2_login.json()["ads"]["preroll_enabled"] is False


def test_atomic_quota_concurrency_and_kst_midnight_refund() -> None:
    store = InMemoryAccountStore()
    store.upsert_user(user_id="u1", display_name="User 1", tier="member")

    # Simulate 2026-11-26 23:59:59 KST (14:59:59 UTC)
    before_midnight = datetime(2026, 11, 26, 14, 59, 59, tzinfo=UTC)
    after_midnight = before_midnight + timedelta(seconds=10)

    # Reserve exact 10 capacity; 11th must fail atomically
    reserved_ids: list[str] = []
    for idx in range(10):
        res = store.reserve_quota(
            user_id="u1",
            kind="qa",
            resource_id=f"q-{idx}",
            now=before_midnight,
        )
        reserved_ids.append(res.resource_id)

    with pytest.raises(QuotaExceededError):
        store.reserve_quota(
            user_id="u1",
            kind="qa",
            resource_id="q-overflow",
            now=before_midnight,
        )

    # After KST midnight, failing q-0 refunds 2026-11-26 ONLY, keeping 2026-11-27 untouched at 0/10
    assert store.refund_reservation(kind="qa", resource_id="q-0") is True
    # Idempotent duplicate refund must not double-decrement
    assert store.refund_reservation(kind="qa", resource_id="q-0") is False

    day1_snapshot = store.build_me_response("u1", now=before_midnight)
    day2_snapshot = store.build_me_response("u1", now=after_midnight)
    assert day1_snapshot.quota.qa_used == 9
    assert day2_snapshot.quota.qa_used == 0
    assert day2_snapshot.quota.qa_remaining == 10


@pytest.mark.asyncio
async def test_concurrent_ask_enforces_exact_member_limit(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path / "race")
    settings = settings.model_copy(update={"rate_limit_qa_per_minute": 100})
    app = create_app(settings=settings)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        await client.post(
            "/api/v1/auth/dev-login",
            json={"email": "race@example.com", "display_name": "Racer", "tier": "member"},
        )

        async def _ask_one(idx: int) -> int:
            resp = await client.post(
                "/api/v1/qa/ask",
                json={
                    "game_id": "splendor",
                    "player_count": 2,
                    "slide_id": "spl_act_1",
                    "linked_node_ids": ["spl:mech:take_gems"],
                    "question": f"고유 질문 번호 {idx} 규칙이 어떻게 되나요?",
                },
            )
            return resp.status_code

        statuses = await asyncio.gather(*(_ask_one(i) for i in range(13)))
        assert statuses.count(202) == 10
        assert statuses.count(429) == 3

        # Failing one queued query via internal fail callback refunds 1 slot immediately
        inbox_files = sorted((settings.queue_dir / "inbox").glob("*.json"))
        failed_qid = inbox_files[0].stem
        fail_resp = await client.post(
            f"/api/v1/internal/qa/{failed_qid}/fail",
            headers={"X-Internal-Token": settings.internal_api_token},
        )
        assert fail_resp.status_code == 200
        assert (await client.get("/api/v1/me")).json()["quota"]["qa_remaining"] == 1


@pytest.mark.asyncio
async def test_upload_duplicate_confirm_priority_queue_and_restart_recovery(
    tmp_path: Path,
) -> None:
    settings = _make_settings(tmp_path / "prio")
    app = create_app(settings=settings)
    transport = httpx.ASGITransport(app=app)

    doc = pymupdf.open()
    page = doc.new_page(width=600, height=400)
    page.insert_text((60, 80), "Splendor Deluxe Fan Edition Setup Rules")
    pdf_bytes = doc.tobytes()
    doc.close()

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1. Member uploads a title matching Splendor -> duplicate_confirm BEFORE quota deduction
        await client.post(
            "/api/v1/auth/dev-login",
            json={"email": "member@example.com", "display_name": "Member", "tier": "member"},
        )
        dup_resp = await client.post(
            "/api/v1/rulebooks/upload",
            content=pdf_bytes,
            headers={
                "Content-Type": "application/pdf",
                "X-Rulebook-Filename": "splendor_deluxe.pdf",
                "X-Title-Hint": "Splendor",
            },
        )
        assert dup_resp.status_code == 200
        assert dup_resp.json()["status"] == "duplicate_confirm"
        assert len(dup_resp.json()["duplicate_candidates"]) >= 1
        assert (await client.get("/api/v1/me")).json()["quota"]["upload_used"] == 0

        # Bypass duplicate via X-Allow-Duplicate: true -> queued at priority 0
        mem_up = await client.post(
            "/api/v1/rulebooks/upload",
            content=pdf_bytes,
            headers={
                "Content-Type": "application/pdf",
                "X-Rulebook-Filename": "member_euro_game.pdf",
                "X-Title-Hint": "Member Euro Game",
                "X-Allow-Duplicate": "true",
            },
        )
        assert mem_up.status_code == 200
        mem_gid = mem_up.json()["game_id"]

        # 2. Supporter 2 uploads slightly later -> receives priority 10 and jumps to position #1
        await client.post(
            "/api/v1/auth/dev-login",
            json={
                "email": "sup2@example.com",
                "display_name": "Sup2",
                "tier": "supporter_2",
            },
        )
        doc2 = pymupdf.open()
        p2 = doc2.new_page(width=600, height=400)
        p2.insert_text((60, 80), "Another Custom Euro Game Rules Setup")
        pdf2 = doc2.tobytes()
        doc2.close()

        sup_up = await client.post(
            "/api/v1/rulebooks/upload",
            content=pdf2,
            headers={
                "Content-Type": "application/pdf",
                "X-Rulebook-Filename": "supporter_euro_game.pdf",
                "X-Title-Hint": "Supporter Euro Game",
                "X-Allow-Duplicate": "true",
            },
        )
        assert sup_up.status_code == 200
        sup_gid = sup_up.json()["game_id"]

        upload_proc = LocalUploadProcessor(settings=settings)
        assert upload_proc.list_pending_upload_ids()[:2] == [sup_gid, mem_gid]

        # Non-admin uploader must NOT see queue_position/ETA (Y-1) and cannot read others' jobs
        sup_job_viewer = (await client.get(f"/api/v1/rulebooks/jobs/{sup_gid}")).json()
        assert sup_job_viewer["queue_position"] is None
        assert sup_job_viewer["estimated_wait_minutes"] is None
        assert (await client.get(f"/api/v1/rulebooks/jobs/{mem_gid}")).status_code == 403

        # Admin viewer in D2 sees exact priority queue rank & ETA
        app.state.container.settings = settings.model_copy(
            update={"admin_emails": ["admin@example.com"]}
        )
        await client.post(
            "/api/v1/auth/dev-login",
            json={
                "email": "admin@example.com",
                "display_name": "Admin",
                "tier": "supporter_2",
            },
        )
        sup_job = (await client.get(f"/api/v1/rulebooks/jobs/{sup_gid}")).json()
        mem_job = (await client.get(f"/api/v1/rulebooks/jobs/{mem_gid}")).json()
        assert sup_job["queue_position"] == 1
        assert sup_job["estimated_wait_minutes"] == 5
        assert mem_job["queue_position"] == 2
        assert mem_job["estimated_wait_minutes"] == 10

        # Restore supporter session before calibrating sup_gid
        await client.post(
            "/api/v1/auth/dev-login",
            json={
                "email": "sup2@example.com",
                "display_name": "Sup2",
                "tier": "supporter_2",
            },
        )

        # 3. Calibrate supporter upload, then restart app -> must still be registered in /games
        paths = CheckpointPaths.for_game(settings.queue_dir / "uploads" / sup_gid, sup_gid)
        calibrated = GameRecipe.model_validate_json(
            paths.recipe_solved_path.read_text(encoding="utf-8")
        ).model_copy(update={"recipe_version": "1.0.0"})
        atomic_write_json(paths.recipe_solved_path, calibrated.model_dump_json(indent=2))
        await client.post(
            f"/api/v1/internal/rulebooks/{sup_gid}/complete",
            headers={"X-Internal-Token": settings.internal_api_token},
        )

    restarted_app = create_app(settings=settings)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=restarted_app), base_url="http://testserver"
    ) as restarted_client:
        rec = await restarted_client.get(f"/api/v1/recipes/{sup_gid}")
        assert rec.status_code == 200
        assert rec.json()["recipe_version"] == "1.0.0"


def test_production_guardrails_reject_default_secrets() -> None:
    with pytest.raises(ValueError, match="AUTH_SESSION_SECRET"):
        Settings(
            app_env="production",
            internal_api_token="strong-prod-internal-token-12345",
        )


@pytest.mark.asyncio
async def test_server_configurable_quotas_update_tiers_and_me_and_no_fe_hardcoding(
    tmp_path: Path,
) -> None:
    custom = _make_settings(tmp_path / "custom_tiers").model_copy(
        update={
            "quota_member_qa": 17,
            "quota_member_upload": 4,
            "quota_supporter_1_qa": 33,
            "quota_supporter_1_upload": 2,
            "quota_supporter_2_qa": 77,
            "quota_supporter_2_upload": 9,
        }
    )
    app = create_app(settings=custom)
    async with httpx.ASGITransport(app=app) as _:
        pass
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        tiers_resp = await client.get("/api/v1/tiers")
        assert tiers_resp.status_code == 200
        tiers_by_id = {row["tier"]: row for row in tiers_resp.json()["tiers"]}
        assert tiers_by_id["member"]["qa_limit"] == 17
        assert tiers_by_id["member"]["upload_limit"] == 4
        assert tiers_by_id["supporter_1"]["qa_limit"] == 33
        assert tiers_by_id["supporter_2"]["qa_limit"] == 77
        assert tiers_by_id["supporter_2"]["upload_limit"] == 9

        me_resp = await client.post(
            "/api/v1/auth/dev-login",
            json={"email": "cfg@example.com", "display_name": "Cfg", "tier": "member"},
        )
        assert me_resp.status_code == 200
        assert me_resp.json()["quota"]["qa_limit"] == 17
        assert me_resp.json()["quota"]["upload_limit"] == 4

    # Guardrail: frontend tier screens and messages must never hardcode quota numbers
    fe_root = Path(__file__).resolve().parents[2] / "frontend" / "src"
    checked_files = [
        fe_root / "app" / "login" / "page.tsx",
        fe_root / "app" / "support" / "page.tsx",
        fe_root / "app" / "limit-gate" / "page.tsx",
        fe_root / "lib" / "messages.ts",
    ]
    forbidden = (
        "하루 5회",
        "하루 5번",
        "하루 3회",
        "하루 10회",
        "하루 25회",
        "하루 40회",
        "25 new Q&As",
        "40 new Q&As",
        "5 rulebook uploads",
        "10 rulebook uploads",
    )
    for file_path in checked_files:
        text = file_path.read_text(encoding="utf-8")
        for needle in forbidden:
            assert needle not in text, f"Found hardcoded quota string {needle!r} in {file_path}"


@pytest.mark.asyncio
async def test_x1_judge_fail_refund_daily_cap_and_no_sse_body(tmp_path: Path) -> None:
    from app.agent.queue import FileQueueAdapter
    from app.core.compliance import build_ai_disclosure
    from app.schemas.qa import AnswerPayload, StructuredAnswer

    settings = _make_settings(tmp_path / "x1_judge").model_copy(
        update={"qa_judge_fail_refund_daily_cap": 2}
    )
    app = create_app(settings=settings)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        await client.post(
            "/api/v1/auth/dev-login",
            json={"email": "x1@example.com", "display_name": "JudgeCap", "tier": "member"},
        )
        # Ask 3 questions and fail all 3 with judge_fail=True -> first 2 refund, 3rd stays deducted
        for idx in range(3):
            ask = await client.post(
                "/api/v1/qa/ask",
                json={
                    "game_id": "splendor",
                    "player_count": 2,
                    "slide_id": "spl_act_1",
                    "linked_node_ids": ["spl:mech:take_gems"],
                    "question": f"judge cap test {idx}",
                },
            )
            assert ask.status_code == 202
            qid = ask.json()["query_id"]

            # Simulate failed answer persisted in review/ + streamed via internal callback
            bad_answer = AnswerPayload(
                query_id=qid,
                game_id="splendor",
                player_count=2,
                structured=StructuredAnswer(
                    conclusion="잘못된 할루시네이션 결론",
                    mechanics="잘못된 본문",
                ),
                rendered_markdown="잘못된 마크다운",
                citations=[],
                used_node_ids=["spl:mech:take_gems"],
                judge_passed=False,
                judge_reasons=["fake_citation"],
                ai_disclosure=build_ai_disclosure(worker_name="test-worker"),
            )
            queue = FileQueueAdapter(settings.queue_dir)
            queue.quarantine_review(qid, "fake_citation", bad_answer, kind="judge")

            stream_post = await client.post(
                f"/api/v1/internal/qa/{qid}/stream",
                json={
                    "query_id": qid,
                    "seq": 0,
                    "delta": "",
                    "is_final": True,
                    "answer": bad_answer.model_dump(mode="json"),
                },
                headers={"X-Internal-Token": settings.internal_api_token},
            )
            assert stream_post.status_code == 200

            # Client SSE/GET must NEVER receive the failed answer body; D3 keeps full debug body
            sse = await client.get(f"/api/v1/qa/{qid}/stream")
            assert sse.status_code == 200
            assert "잘못된 할루시네이션 결론" not in sse.text
            assert "잘못된 마크다운" not in sse.text
            assert '"judge_passed": false' in sse.text

            review_file = settings.queue_dir / "review_queue" / f"{qid}.judge.json"
            assert review_file.is_file()
            assert "잘못된 할루시네이션 결론" in review_file.read_text(encoding="utf-8")

        me = (await client.get("/api/v1/me")).json()
        # 3 failures with daily cap=2 -> 2 refunded, 1 counted against daily qa_used
        assert me["quota"]["qa_used"] == 1


@pytest.mark.asyncio
async def test_x2_recent_history_still_checks_semantic_cache_and_tracks_used_history(
    tmp_path: Path,
) -> None:
    from app.agent.cache import TwoStageSemanticCache
    from app.agent.queue import FileQueueAdapter
    from app.schemas.qa import ChatTurn

    settings = _make_settings(tmp_path / "x2_cache")
    app = create_app(settings=settings)
    container = app.state.container
    cache: TwoStageSemanticCache = container.semantic_cache
    q_cached = QueryPayload(
        query_id="seed-q",
        created_at=datetime.now(UTC),
        game_id="splendor",
        player_count=2,
        slide_id="spl_act_1",
        linked_node_ids=["spl:mech:take_gems"],
        question="귀족 타일 조건이 어떻게 되나요?",
    )
    synth = LocalGraphRagSynthesizer(container.graph_repo)
    ctx = synth.retrieve(q_cached)
    ans_cached = JudgeValidator().validate(synth.synthesize(q_cached, ctx), ctx)
    assert ans_cached.judge_passed is True
    assert ans_cached.structured.used_history is False
    cache.put(q_cached, ans_cached)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # Guest sends a follow-up question WITH recent_history -> cache lookup STILL hits!
        guest_ask = await client.post(
            "/api/v1/qa/ask",
            json={
                "game_id": "splendor",
                "player_count": 2,
                "slide_id": "spl_act_1",
                "linked_node_ids": ["spl:mech:take_gems"],
                "question": "귀족 타일 조건이 어떻게 되나요?",
                "recent_history": [{"role": "user", "content": "이전에 보석 3개 물어봤어요"}],
            },
        )
        assert guest_ask.status_code == 202
        body = guest_ask.json()
        assert body["status"] == "completed"
        assert body["answer"]["cache_hit"] is True

        # Context-dependent answer (used_history=True) must NOT be stored in cache
        q_dep = QueryPayload(
            query_id="dep-q",
            created_at=datetime.now(UTC),
            game_id="splendor",
            player_count=2,
            slide_id="spl_act_1",
            linked_node_ids=["spl:mech:take_gems"],
            question="그럼 방금 말한 것도 1장만 받나요?",
            recent_history=[ChatTurn(role="user", content="귀족 타일 질문")],
        )
        ans_dep = ans_cached.model_copy(
            update={
                "query_id": "dep-q",
                "structured": ans_cached.structured.model_copy(update={"used_history": True}),
            }
        )
        FileQueueAdapter(settings.queue_dir).enqueue_query(q_dep)
        cache.put(q_dep, ans_dep)
        assert cache.lookup(q_dep) is None


@pytest.mark.asyncio
async def test_dev_reset_qa_clears_accounts_uploads_queues_and_fails_closed_non_local(
    tmp_path: Path,
) -> None:
    local_settings = _make_settings(tmp_path / "reset_local").model_copy(
        update={"app_env": "local"}
    )
    app = create_app(settings=local_settings)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        login = await client.post(
            "/api/v1/auth/dev-login",
            json={"email": "qa@example.com", "display_name": "QA", "tier": "member"},
        )
        assert login.status_code == 200
        assert (await client.get("/api/v1/me")).json()["authenticated"] is True

        # Create sample PDF upload, played game, and queue file
        doc = pymupdf.open()
        page = doc.new_page(width=400, height=500)
        page.insert_text((40, 60), "Boardgame QA Rulebook Sample Page Setup Actions.")
        pdf_bytes = doc.tobytes()
        doc.close()

        up = await client.post(
            "/api/v1/rulebooks/upload",
            content=pdf_bytes,
            headers={
                "Content-Type": "application/pdf",
                "X-Rulebook-Filename": "qa_reset_game.pdf",
                "X-Title-Hint": "QA Reset Game",
                "X-Allow-Duplicate": "true",
            },
        )
        assert up.status_code == 200
        gid = up.json()["game_id"]
        assert (local_settings.queue_dir / "uploads" / gid).is_dir()

        (local_settings.queue_dir / "inbox" / "dummy.json").write_text("{}", encoding="utf-8")

        reset_resp = await client.post("/api/v1/dev/reset-qa")
        assert reset_resp.status_code == 200
        report = reset_resp.json()
        assert report["reset"] is True
        assert gid in report["purged_upload_games"]
        assert report["curated_recipes_loaded"] >= 6
        assert not (local_settings.queue_dir / "uploads" / gid).exists()
        assert not (local_settings.queue_dir / "inbox" / "dummy.json").exists()
        assert (local_settings.recipes_dir / "splendor.json").is_file()

        # User session and account must be cleared
        me_after = await client.get("/api/v1/me")
        assert me_after.status_code == 200
        assert me_after.json()["authenticated"] is False

    # Non-local environments must fail closed with 404
    prod_like = _make_settings(tmp_path / "reset_prod").model_copy(
        update={
            "app_env": "production",
            "internal_api_token": "prod-strong-internal-token-12345",
            "auth_session_secret": "prod-strong-session-secret-12345",
        }
    )
    prod_app = create_app(settings=prod_like)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=prod_app), base_url="http://testserver"
    ) as client:
        denied = await client.post("/api/v1/dev/reset-qa")
        assert denied.status_code == 404


@pytest.mark.asyncio
async def test_p0_security_fail_closed_oauth_state_and_cross_site_csrf(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="AUTH_SESSION_SECRET"):
        Settings(
            app_env="staging",
            internal_api_token="strong-staging-internal-token-12345",
        )

    staging = Settings(
        app_env="staging",
        data_dir=tmp_path / "staging_sec",
        internal_api_token="strong-staging-internal-token-12345",
        auth_session_secret="strong-staging-session-secret-12345",
        google_oauth_client_id="client-id",
        google_oauth_client_secret="client-secret",
        auth_session_cookie_samesite="none",
        cors_origins=["https://app.example.com"],
    )
    app = create_app(settings=staging)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://api.example.com"
    ) as client:
        dev_denied = await client.post(
            "/api/v1/auth/dev-login",
            json={"email": "admin@example.com", "display_name": "Admin", "tier": "supporter_2"},
        )
        assert dev_denied.status_code == 404

        cb_missing = await client.get("/api/v1/auth/google/callback?code=abc")
        assert cb_missing.status_code == 400

        client.cookies.set(staging.auth_session_cookie_name, "dummy")
        csrf_denied = await client.put(
            "/api/v1/me/played-games",
            json={"games": []},
        )
        assert csrf_denied.status_code == 403
