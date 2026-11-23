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
    repo = InMemoryGraphRepository.from_directory(ONTOLOGY_DIR)
    synth = LocalGraphRagSynthesizer(repo)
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

    cache = TwoStageSemanticCache(similarity_threshold=0.95)
    cache.put(q_2p, ans)

    # Near-identical question with same player_count & numbers hits cache
    q_hit = q_2p.model_copy(
        update={"query_id": "cache-q2", "question": "2인  보석 토큰 4개씩 놓나요"}
    )
    hit = cache.lookup(q_hit)
    assert hit is not None
    assert hit.query_id == "cache-q2"

    # Different number ("5개" vs "4개") must NOT hit cache
    q_num_diff = q_2p.model_copy(
        update={"query_id": "cache-q3", "question": "2인 보석 토큰 5개씩 놓나요?"}
    )
    assert cache.lookup(q_num_diff) is None

    # Different player_count (3 vs 2) must NOT hit cache
    q_count_diff = q_2p.model_copy(update={"query_id": "cache-q4", "player_count": 3})
    assert cache.lookup(q_count_diff) is None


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
