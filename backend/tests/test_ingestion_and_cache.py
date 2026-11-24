from datetime import UTC, datetime
from pathlib import Path

from app.agent.cache import TwoStageSemanticCache
from app.agent.judge import JudgeValidator
from app.agent.queue import FileQueueAdapter
from app.agent.retriever import LocalGraphRagSynthesizer
from app.feedback.promote_cache import run_batch_cache_promotion
from app.graph.memory_repo import InMemoryGraphRepository
from app.ingestion.pdf_parser import (
    RulebookPdfParser,
    _sort_blocks_reading_order,
    detect_chapter_hint,
    detect_player_counts,
)
from app.ingestion.run_pipeline import run_game_ingestion
from app.ingestion.spatial_ref import SpatialReflectionEngine
from app.ingestion.wikidata_etl import build_sparql_query
from app.schemas.qa import FeedbackPayload, QueryPayload
from app.schemas.recipe import BlendMode, ChapterId, GameRecipe, NormalizedBBox

RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw_rulebooks"
ONTOLOGY_DIR = Path(__file__).resolve().parents[2] / "data" / "ontology"


def test_real_splendor_pdf_ingestion_and_spatial_reflection(tmp_path: Path) -> None:
    splendor_pdf = RAW_DIR / "splendor_en.pdf"
    if not splendor_pdf.exists():
        return

    parsed = RulebookPdfParser().parse(splendor_pdf, max_pages=4)
    assert parsed.total_pages == 4
    assert len(parsed.text_chunks) > 5
    assert len(parsed.visual_regions) >= 1

    report = run_game_ingestion(
        game_id="splendor",
        pdf_path=splendor_pdf,
        som_dir=tmp_path / "som",
        max_pages=2,
    )
    assert report["total_pages"] == 4
    assert report["extracted_nodes"] > 0
    assert list((tmp_path / "som").glob("*.png"))


def test_spatial_reflection_merges_overlapping_and_rejects_degenerate_boxes() -> None:
    engine = SpatialReflectionEngine(max_retries=2, overlap_iou_threshold=0.35)
    candidates = [
        NormalizedBBox(page_index=1, x=0.10, y=0.20, w=0.30, h=0.20, blend_mode=BlendMode.MULTIPLY),
        NormalizedBBox(page_index=1, x=0.12, y=0.22, w=0.30, h=0.20, blend_mode=BlendMode.MULTIPLY),
        NormalizedBBox(page_index=1, x=0.01, y=0.01, w=0.95, h=0.95, blend_mode=BlendMode.NORMAL),
        NormalizedBBox(page_index=1, x=0.50, y=0.50, w=0.02, h=0.02, blend_mode=BlendMode.NORMAL),
    ]
    result = engine.refine_page_boxes(page_index=1, candidates=candidates)
    assert len(result.accepted) == 1
    assert len(result.rejected) == 2


def test_two_stage_semantic_cache_guards_numbers_and_player_count() -> None:
    from app.core.recipes import RecipeCatalog
    from app.schemas.graph import EdgeType, GameOntologyBundle, GraphEdge
    from app.schemas.qa import ChatTurn, PlayedGameEntry, SkillLevel

    repo = InMemoryGraphRepository.from_directory(ONTOLOGY_DIR)
    repo.load_bundle(
        GameOntologyBundle(
            game_id="splendor",
            nodes=[],
            edges=[
                GraphEdge(
                    source_id="spl:mech:purchase_card",
                    target_id="gp:mech:power_bowls",
                    edge_type=EdgeType.SIMILAR_TO,
                    similarity=0.88,
                    delta_note=(
                        "가이아 프로젝트 파워 엔진과 달리 스플렌더는 카드 보석 할인으로 "
                        "비용을 줄입니다."
                    ),
                )
            ],
        )
    )
    titles = RecipeCatalog(RAW_DIR.parent / "recipes").title_map()
    synth = LocalGraphRagSynthesizer(repo, game_titles=titles)
    judge = JudgeValidator()

    q_2p = QueryPayload(
        query_id="cache-q1",
        created_at=datetime.now(UTC),
        game_id="splendor",
        player_count=2,
        slide_id="spl_setup_gems_2p",
        linked_node_ids=["spl:setup:gems_2p"],
        question="2인 보석 토큰 4개씩 놓나요?",
    )
    ctx = synth.retrieve(q_2p)
    ans = judge.validate(synth.synthesize(q_2p, ctx), ctx)
    assert ans.judge_passed is True

    cache = TwoStageSemanticCache(
        similarity_threshold=0.95,
        graph_repo=repo,
        game_titles=titles,
    )
    cache.put(q_2p, ans)

    # Near-identical question with same player_count & numbers hits cache
    q_hit = q_2p.model_copy(
        update={"query_id": "cache-q2", "question": "2인  보석 토큰 4개씩 놓나요"}
    )
    hit = cache.lookup(q_hit)
    assert hit is not None
    assert hit.query_id == "cache-q2"
    assert hit.ai_disclosure.model_or_worker == "semantic-cache"
    assert hit.judge_passed is True

    # Different number ("5개" vs "4개") must NOT hit cache
    q_num_diff = q_2p.model_copy(
        update={"query_id": "cache-q3", "question": "2인 보석 토큰 5개씩 놓나요?"}
    )
    assert cache.lookup(q_num_diff) is None

    # Different player_count (3 vs 2) must NOT hit cache
    q_count_diff = q_2p.model_copy(update={"query_id": "cache-q4", "player_count": 3})
    assert cache.lookup(q_count_diff) is None

    # Cross-profile sharing: User A (Century) puts -> User B (Gaia) hits same fact with OWN Anchor
    q_user_a = QueryPayload(
        query_id="cache-user-a",
        created_at=datetime.now(UTC),
        game_id="splendor",
        player_count=3,
        slide_id="spl_act_purchase",
        linked_node_ids=["spl:mech:purchase_card"],
        player_profile=[
            PlayedGameEntry(
                game_id="century_spice_road",
                title="센추리: 향신료의 길",
                skill_level=SkillLevel.MASTERED,
                play_count=5,
            )
        ],
        question="3인 카드 구매 할인은 어떻게 적용되나요?",
    )
    ctx_a = synth.retrieve(q_user_a)
    ans_a = judge.validate(synth.synthesize(q_user_a, ctx_a), ctx_a)
    assert ans_a.judge_passed is True
    assert ans_a.structured.anchor_game_id == "century_spice_road"
    cache.put(q_user_a, ans_a)

    q_user_b = q_user_a.model_copy(
        update={
            "query_id": "cache-user-b",
            "player_profile": [
                PlayedGameEntry(
                    game_id="gaia_project",
                    title="가이아 프로젝트",
                    skill_level=SkillLevel.MASTERED,
                    play_count=4,
                )
            ],
        }
    )
    hit_b = cache.lookup(q_user_b)
    assert hit_b is not None
    assert hit_b.structured.anchor_game_id == "gaia_project"
    assert "가이아 프로젝트" in (hit_b.structured.anchor or "")
    assert "센추리" not in (hit_b.structured.anchor or "")
    assert hit_b.judge_passed is True
    assert hit_b.ai_disclosure.model_or_worker == "semantic-cache"
    assert hit_b.ai_disclosure.generated_at >= ans_a.ai_disclosure.generated_at

    # Multi-turn follow-up queries must skip both lookup and put inside cache.py
    q_multi = q_user_a.model_copy(
        update={
            "query_id": "cache-multi",
            "question": "3인 카드 구매 할인 세부 조건이 뭔가요?",
            "recent_history": [ChatTurn(role="user", content="이전 턴")],
        }
    )
    cache.put(q_multi, ans_a)
    assert cache.lookup(q_multi) is None
    assert cache.lookup(q_user_a.model_copy(update={"question": q_multi.question})) is None

    # Regression set (>=10 pairs): differing negation, phase, action, or numbers must MISS
    mismatched_pairs = [
        ("2인 보석 4개 가져갈 수 있나요?", "2인 보석 4개 가져갈 수 없나요?"),
        ("턴 시작 시 큐브를 버리나요?", "턴 종료 시 큐브를 버리나요?"),
        ("라운드 종료 시 정산하나요?", "턴 종료 시 정산하나요?"),
        ("카드를 획득할 수 있나요?", "카드를 반납해야 하나요?"),
        ("보석 3개를 가져가나요?", "보석 2개를 가져가나요?"),
        ("파워를 충전하나요?", "파워를 소각하나요?"),
        ("행동이 가능하나요?", "행동이 불가한가요?"),
        ("교환해도 되나요?", "교환하면 안 되나요?"),
        ("규칙을 적용하지 않나요?", "규칙을 적용하나요?"),
        ("토큰을 못 받나요?", "토큰을 받나요?"),
        ("추가 이동이 허용되나요?", "추가 이동이 금지되나요?"),
    ]
    for idx, (q_base_text, q_diff_text) in enumerate(mismatched_pairs):
        pair_cache = TwoStageSemanticCache(similarity_threshold=0.80)
        q_base = q_2p.model_copy(update={"query_id": f"pair-a-{idx}", "question": q_base_text})
        q_diff = q_2p.model_copy(update={"query_id": f"pair-b-{idx}", "question": q_diff_text})
        pair_cache.put(q_base, ans)
        assert pair_cache.lookup(q_diff) is None, f"False cache hit: {q_base_text} vs {q_diff_text}"


def test_batch_cache_promotion_respects_judge_and_feedback(tmp_path: Path) -> None:
    queue = FileQueueAdapter(tmp_path / "queue")
    repo = InMemoryGraphRepository.from_directory(ONTOLOGY_DIR)
    synth = LocalGraphRagSynthesizer(repo)
    judge = JudgeValidator()

    q1 = QueryPayload(
        query_id="promo-ok",
        created_at=datetime.now(UTC),
        game_id="splendor",
        player_count=2,
        slide_id="spl_act_gems",
        linked_node_ids=["spl:mech:take_gems"],
        question="같은 색 보석 2개 조건이 뭐죠?",
    )
    queue.enqueue_query(q1)
    queue.claim_inbox_query("promo-ok")
    ans1 = judge.validate(synth.synthesize(q1, synth.retrieve(q1)), synth.retrieve(q1))
    queue.complete_query(ans1)
    queue.record_cache_candidate("promo-ok", FeedbackPayload(rating="up"))

    q2 = q1.model_copy(update={"query_id": "promo-down"})
    queue.enqueue_query(q2)
    queue.claim_inbox_query("promo-down")
    ans2 = ans1.model_copy(update={"query_id": "promo-down"})
    queue.complete_query(ans2)
    queue.quarantine_review("promo-down", reason="wrong", answer=ans2)

    out_file = tmp_path / "promoted.json"
    report = run_batch_cache_promotion(queue.queue_root, promoted_cache_path=out_file)
    assert report.promoted_query_ids == ["promo-ok"]
    assert report.skipped_negative == 1
    assert out_file.exists()

    reloaded_cache = TwoStageSemanticCache(similarity_threshold=0.95)
    assert reloaded_cache.load_promoted_file(out_file) == 1
    assert reloaded_cache.lookup(q1.model_copy(update={"query_id": "replay-1"})) is not None
    # Different density_mode must NOT falsely reuse cached answer
    assert (
        reloaded_cache.lookup(
            q1.model_copy(update={"query_id": "replay-2", "density_mode": "concise"})
        )
        is None
    )


def test_wikidata_sparql_query_includes_p2339() -> None:
    sparql = build_sparql_query([148228, 220308])
    assert "wdt:P2339" in sparql
    assert "148228" in sparql
    assert "220308" in sparql


def test_multicolumn_reading_order_hints_and_draft_scaffolding(tmp_path: Path) -> None:
    raw_blocks = [
        (320.0, 60.0, 560.0, 110.0, "Right column step 1", 0, 0),
        (20.0, 120.0, 260.0, 180.0, "Left column setup body", 1, 0),
        (20.0, 60.0, 260.0, 110.0, "Left column header", 2, 0),
    ]
    ordered = _sort_blocks_reading_order(raw_blocks, page_width=600.0)
    assert ordered[0][4] == "Left column header"
    assert ordered[1][4] == "Left column setup body"
    assert ordered[2][4] == "Right column step 1"

    assert detect_chapter_hint("Game Setup and Token Placement") == ChapterId.SETUP
    assert detect_chapter_hint("기본 개념 1. 권능 순환") == ChapterId.CORE_CONCEPTS
    assert detect_chapter_hint("게임 종료 점수 계산") == ChapterId.END_GAME
    assert detect_player_counts("Setup for 2-4 players") == [2, 3, 4]
    assert detect_player_counts("3인 전용 예외") == [3]

    splendor_pdf = RAW_DIR / "splendor_en.pdf"
    if splendor_pdf.exists():
        draft_dir = tmp_path / "drafts"
        report = run_game_ingestion(
            game_id="splendor_draft",
            pdf_path=splendor_pdf,
            max_pages=2,
            draft_dir=draft_dir,
            title_en="Splendor Draft",
        )
        assert report["emitted_drafts"]
        draft_recipe_path = draft_dir / "splendor_draft.recipe.draft.json"
        assert draft_recipe_path.is_file()
        loaded_draft = GameRecipe.model_validate_json(draft_recipe_path.read_text(encoding="utf-8"))
        assert len(loaded_draft.chapters) == 6


def test_semantic_cache_locale_isolation_and_english_negation() -> None:
    repo = InMemoryGraphRepository.from_directory(ONTOLOGY_DIR)
    synth = LocalGraphRagSynthesizer(repo)
    judge = JudgeValidator()
    cache = TwoStageSemanticCache(similarity_threshold=0.88)

    q_ko = QueryPayload(
        query_id="q-cache-ko",
        created_at=datetime.now(UTC),
        game_id="splendor",
        player_count=2,
        slide_id="spl_act_1",
        linked_node_ids=["spl:mech:take_gems"],
        locale="ko",
        question="Can I take 2 gems of the same color?",
    )
    ctx_ko = synth.retrieve(q_ko)
    ans_ko = judge.validate(synth.synthesize(q_ko, ctx_ko), ctx_ko)
    cache.put(q_ko, ans_ko)

    # Identical English question text with different locale must NOT cross-hit Korean entry
    q_en = q_ko.model_copy(update={"query_id": "q-cache-en", "locale": "en"})
    assert cache.lookup(q_en) is None

    # Store English entry and verify exact English lookup hits
    ctx_en = synth.retrieve(q_en)
    ans_en = judge.validate(synth.synthesize(q_en, ctx_en), ctx_en)
    cache.put(q_en, ans_en)
    assert cache.lookup(q_en.model_copy(update={"query_id": "q-cache-en-2"})) is not None

    # English polarity change must fail Stage-2 verification even if cosine similarity is high
    q_en_neg = q_en.model_copy(
        update={
            "query_id": "q-cache-en-neg",
            "question": "Can I not take 2 gems of the same color?",
        }
    )
    assert cache.lookup(q_en_neg) is None


def test_detect_grid_sub_crops_is_layout_and_background_agnostic() -> None:
    """Verify SpatialReflectionEngine.detect_grid_sub_crops slices grids across rulebooks."""
    import tempfile

    import pymupdf
    from PIL import Image, ImageDraw

    from app.ingestion.spatial_ref import SpatialReflectionEngine

    with tempfile.TemporaryDirectory() as tmp:
        pdf_path = Path(tmp) / "synthetic_grid.pdf"
        img = Image.new("RGB", (600, 400), (240, 236, 224))
        draw = ImageDraw.Draw(img)
        for row in range(2):
            for col in range(3):
                if row == 1 and col == 2:
                    continue  # 5 tiles in a 3x2 grid
                x0 = 60 + col * 165
                y0 = 60 + row * 145
                draw.rectangle([(x0, y0), (x0 + 130, y0 + 100)], fill=(37, 99, 235))
        img_bytes = pdf_path.with_suffix(".png")
        img.save(img_bytes)
        doc = pymupdf.open()
        page = doc.new_page(width=600, height=400)
        page.insert_image(page.rect, filename=str(img_bytes))
        doc.save(pdf_path)
        doc.close()

        detected = SpatialReflectionEngine.detect_grid_sub_crops(
            pdf_path,
            NormalizedBBox(
                page_index=0, x=0.05, y=0.08, w=0.90, h=0.84, blend_mode=BlendMode.NORMAL
            ),
        )
        assert len(detected) == 5
        limited = SpatialReflectionEngine.detect_grid_sub_crops(
            pdf_path,
            NormalizedBBox(
                page_index=0, x=0.05, y=0.08, w=0.90, h=0.84, blend_mode=BlendMode.NORMAL
            ),
            limit=3,
        )
        assert len(limited) == 3

    aoi_pdf = RAW_DIR / "age_of_innovation_en.pdf"
    if aoi_pdf.exists():
        aoi_innovs = SpatialReflectionEngine.detect_grid_sub_crops(
            aoi_pdf,
            NormalizedBBox(
                page_index=2, x=0.055, y=0.035, w=0.395, h=0.145, blend_mode=BlendMode.NORMAL
            ),
            limit=6,
        )
        assert len(aoi_innovs) == 6

    cen_pdf = RAW_DIR / "century_spice_road_en.pdf"
    if cen_pdf.exists():
        cen_cards = SpatialReflectionEngine.detect_grid_sub_crops(
            cen_pdf,
            NormalizedBBox(
                page_index=0, x=0.245, y=0.395, w=0.510, h=0.100, blend_mode=BlendMode.NORMAL
            ),
        )
        assert len(cen_cards) == 6
