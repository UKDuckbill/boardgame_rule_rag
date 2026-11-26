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

        # 4. Member login unlocks 5 Q&A / 3 uploads; supporter_2 removes ads and grants 40/10
        m_login = await client.post(
            "/api/v1/auth/dev-login",
            json={"email": "member@example.com", "display_name": "Member", "tier": "member"},
        )
        assert m_login.status_code == 200
        assert m_login.json()["quota"]["qa_limit"] == 5
        assert m_login.json()["quota"]["upload_limit"] == 3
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
        assert me_after_hit["quota"]["qa_remaining"] == 5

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
        assert s2_login.json()["quota"]["upload_limit"] == 10
        assert s2_login.json()["ads"]["banner_enabled"] is False
        assert s2_login.json()["ads"]["preroll_enabled"] is False


def test_atomic_quota_concurrency_and_kst_midnight_refund() -> None:
    store = InMemoryAccountStore()
    store.upsert_user(user_id="u1", display_name="User 1", tier="member")

    # Simulate 2026-11-26 23:59:59 KST (14:59:59 UTC)
    before_midnight = datetime(2026, 11, 26, 14, 59, 59, tzinfo=UTC)
    after_midnight = before_midnight + timedelta(seconds=10)

    # Reserve exact 5 capacity; 6th must fail atomically
    reserved_ids: list[str] = []
    for idx in range(5):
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

    # After KST midnight, failing q-0 refunds 2026-11-26 ONLY, keeping 2026-11-27 untouched at 0/5
    assert store.refund_reservation(kind="qa", resource_id="q-0") is True
    # Idempotent duplicate refund must not double-decrement
    assert store.refund_reservation(kind="qa", resource_id="q-0") is False

    day1_snapshot = store.build_me_response("u1", now=before_midnight)
    day2_snapshot = store.build_me_response("u1", now=after_midnight)
    assert day1_snapshot.quota.qa_used == 4
    assert day2_snapshot.quota.qa_used == 0
    assert day2_snapshot.quota.qa_remaining == 5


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

        statuses = await asyncio.gather(*(_ask_one(i) for i in range(8)))
        assert statuses.count(202) == 5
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

        sup_job = (await client.get(f"/api/v1/rulebooks/jobs/{sup_gid}")).json()
        mem_job = (await client.get(f"/api/v1/rulebooks/jobs/{mem_gid}")).json()
        assert sup_job["queue_position"] == 1
        assert sup_job["estimated_wait_minutes"] == 5
        assert mem_job["queue_position"] == 2
        assert mem_job["estimated_wait_minutes"] == 10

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
