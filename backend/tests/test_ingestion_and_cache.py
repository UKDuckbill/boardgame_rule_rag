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
from app.schemas.recipe import (
    BlendMode,
    ChapterId,
    ComponentMutation,
    GameComponentSpec,
    GameRecipe,
    NormalizedBBox,
    TableZone,
)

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
        graph_repo=repo,
        game_titles=titles,
    )
    cache.put(q_2p, ans)

    # Same question with only whitespace differences hits cache
    q_hit = q_2p.model_copy(
        update={"query_id": "cache-q2", "question": " 2인  보석토큰 4개씩\t놓나요? "}
    )
    hit = cache.lookup(q_hit)
    assert hit is not None
    assert hit.query_id == "cache-q2"
    assert hit.ai_disclosure.model_or_worker == "semantic-cache"
    assert hit.judge_passed is True

    # Any non-whitespace character difference misses: punctuation, wording, word order
    for idx, variant in enumerate(
        [
            "2인 보석 토큰 4개씩 놓나요",
            "2인 보석 토큰을 4개씩 놓나요?",
            "보석 토큰 2인 4개씩 놓나요?",
        ]
    ):
        miss = q_2p.model_copy(update={"query_id": f"cache-miss-{idx}", "question": variant})
        assert cache.lookup(miss) is None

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

    # X-2: Standalone follow-up questions CAN hit cache even with recent_history;
    # only history-dependent answers (structured.used_history=True) must never enter cache.
    q_standalone_followup = q_user_a.model_copy(
        update={
            "query_id": "cache-followup-hit",
            "question": q_user_a.question,
            "recent_history": [ChatTurn(role="user", content="이전 턴")],
        }
    )
    assert cache.lookup(q_standalone_followup) is not None

    q_multi = q_user_a.model_copy(
        update={
            "query_id": "cache-multi",
            "question": "3인 카드 구매 할인 세부 조건이 뭔가요?",
            "recent_history": [ChatTurn(role="user", content="이전 턴")],
        }
    )
    ans_hist_dep = ans_a.model_copy(
        update={
            "structured": ans_a.structured.model_copy(update={"used_history": True}),
        }
    )
    cache.put(q_multi, ans_hist_dep)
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
        pair_cache = TwoStageSemanticCache()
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

    reloaded_cache = TwoStageSemanticCache()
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
    cache = TwoStageSemanticCache()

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


def test_prompt_templates_valid_yaml_and_cover_ingestion_stages() -> None:
    import yaml

    prompts_dir = Path(__file__).resolve().parents[2] / "backend" / "prompts"
    expected_prompts = {
        "ingest_glossary.yaml",
        "ingest_catalog.yaml",
        "ingest_ontology.yaml",
        "ingest_recipe.yaml",
        "qa_anchor_answer.yaml",
        "qa_judge.yaml",
        "spatial_critic.yaml",
    }
    actual_names = {p.name for p in prompts_dir.glob("*.yaml")}
    assert expected_prompts.issubset(actual_names)

    for fname in sorted(expected_prompts):
        parsed = yaml.safe_load((prompts_dir / fname).read_text(encoding="utf-8"))
        assert isinstance(parsed, dict)
        assert parsed.get("version")
        assert parsed.get("name") == fname.removesuffix(".yaml")
        assert parsed.get("system_prompt") or parsed.get("checks")

    qa_prompt = yaml.safe_load((prompts_dir / "qa_anchor_answer.yaml").read_text(encoding="utf-8"))
    assert float(qa_prompt["version"]) >= 1.3
    assert "recent_history" in qa_prompt["system_prompt"]
    assert "forbidden_terms" in (prompts_dir / "ingest_glossary.yaml").read_text(encoding="utf-8")


def test_prompt_loader_renders_ingestion_templates() -> None:
    from app.ingestion.prompt_loader import load_prompt_template

    tpl = load_prompt_template("ingest_recipe")
    assert float(tpl.version) >= 1.2
    rendered = tpl.render(total_pages=24)
    assert "1..24" in rendered
    assert "{missing_key}" not in rendered


def test_layout_solver_prevents_overlaps_across_all_player_counts_and_asymmetry() -> None:
    from app.ingestion.layout_solver import (
        _from_center,
        _rect_iou,
        _reserved_seat_rects,
        _seat_zone_rects,
        solve_recipe_layout,
    )
    from app.schemas.recipe import (
        AsymmetryLevel,
        CanvasPlacement,
        ChapterSlide,
        FactionSpec,
        FallbackIconSpec,
        OfficialPdfInfo,
        OverlayRef,
        SlideStep,
        TableLayer,
    )

    def _ref(
        ref_id: str,
        zone: TableZone,
        layer: TableLayer,
        persist: bool,
    ) -> OverlayRef:
        return OverlayRef(
            ref_id=ref_id,
            component_id=f"asym:comp:{ref_id}",
            label=ref_id,
            source_bbox=NormalizedBBox(
                page_index=0, x=0.1, y=0.1, w=0.3, h=0.25, blend_mode=BlendMode.MULTIPLY
            ),
            placement=CanvasPlacement(
                x=0.5,
                y=0.5,
                scale=1.0,
                highlight=True,
                zone=zone,
                layer=layer,
                persist=persist,
            ),
            fallback_icon=FallbackIconSpec(
                shape="board" if layer == TableLayer.BOARD else "tile",
                color_hex="#0F766E",
                short_label=ref_id[:8],
            ),
        )

    chapters = [
        ChapterSlide(
            chapter_id=ch_id,
            title=ch_id.value,
            summary=ch_id.value,
            steps=[
                SlideStep(
                    step_id=f"{ch_id.value}_1",
                    title=ch_id.value,
                    subtitle_dense="설명",
                    subtitle_concise="요약",
                    overlay_refs=[_ref("main_map", TableZone.CENTER, TableLayer.BOARD, True)],
                )
            ],
        )
        for ch_id in ChapterId
    ]
    chapters[1] = ChapterSlide(
        chapter_id=ChapterId.SETUP,
        title="2. 게임 세팅",
        summary="비대칭 세팅",
        steps=[
            SlideStep(
                step_id="setup_shared",
                title="공용 지도 & 공급처",
                subtitle_dense="공용 지도와 공급처 보드를 놓습니다.",
                subtitle_concise="공용 보드",
                overlay_refs=[
                    _ref("main_map", TableZone.CENTER, TableLayer.BOARD, True),
                    _ref("supply_tray", TableZone.SUPPLY, TableLayer.ZONE, True),
                    _ref("transient_rule", TableZone.CENTER, TableLayer.PIECE, False),
                ],
            ),
            SlideStep(
                step_id="setup_factions",
                title="세력별 개인 보드",
                subtitle_dense="1~4번 좌석에 세력 보드를 놓습니다.",
                subtitle_concise="세력 보드",
                overlay_refs=[
                    _ref("cat_board", TableZone.PLAYER_1, TableLayer.BOARD, True),
                    _ref("bird_board", TableZone.PLAYER_2, TableLayer.BOARD, True),
                    _ref("wood_board", TableZone.PLAYER_3, TableLayer.BOARD, True),
                    _ref("vaga_board", TableZone.PLAYER_4, TableLayer.BOARD, True),
                ],
            ),
        ],
    )
    recipe = GameRecipe(
        game_id="test_asym_layout",
        slug="test-asym-layout",
        title_ko="레이아웃 테스트",
        title_en="Layout Test",
        bgg_id=2,
        supported_player_counts=[2, 3, 4],
        weight=3.5,
        asymmetry_level=AsymmetryLevel.ASYMMETRIC,
        factions=[
            FactionSpec(faction_id="cats", name="고양이"),
            FactionSpec(faction_id="birds", name="이어리"),
        ],
        canonical_mechanics=["cm:area_control"],
        tagline_ko="테스트",
        official_pdf=OfficialPdfInfo(publisher="Test", reference_filename="t.pdf", total_pages=8),
        chapters=chapters,
    )

    solved = solve_recipe_layout(recipe)
    assert solved.chapters[1].steps[0].camera_focus is not None

    for pc in solved.supported_player_counts:
        rects = list(_reserved_seat_rects([pc]))
        for ch in solved.chapters:
            for st in ch.steps:
                for ref in st.overlay_refs:
                    if not ref.placement.persist:
                        continue
                    if ref.placement.zone in {TableZone.CENTER, TableZone.SUPPLY}:
                        w = ref.placement.w or 0.14
                        h = ref.placement.h or 0.18
                        if not any(
                            r == _from_center(ref.placement.x, ref.placement.y, w, h) for r in rects
                        ):
                            rects.append(_from_center(ref.placement.x, ref.placement.y, w, h))
                    elif ref.placement.zone.value.startswith("player_"):
                        rects.extend(_seat_zone_rects(ref.placement.zone, [pc]))

        # Deduplicate seat_zone_rects added once; verify pairwise IoU <= 0.01
        unique_rects = list(dict.fromkeys(rects))
        for i in range(len(unique_rects)):
            for j in range(i + 1, len(unique_rects)):
                assert _rect_iou(unique_rects[i], unique_rects[j]) <= 0.01


def test_checkpoint_pipeline_end_to_end_with_sub_crops_and_verification(tmp_path: Path) -> None:
    import json

    import pymupdf
    from PIL import Image, ImageDraw

    from app.ingestion.run_pipeline import CheckpointPaths, run_checkpoint_pipeline
    from app.schemas.recipe import (
        CanvasPlacement,
        ChapterSlide,
        FallbackIconSpec,
        OfficialPdfInfo,
        OverlayRef,
        SlideStep,
        TableLayer,
    )

    # Create a real single-page PDF with 4 colored tiles arranged in a 2x2 grid
    pdf_path = tmp_path / "mini_game_en.pdf"
    img = Image.new("RGB", (600, 400), (245, 240, 232))
    draw = ImageDraw.Draw(img)
    for row in range(2):
        for col in range(2):
            x0 = 60 + col * 140
            y0 = 60 + row * 110
            draw.rectangle([x0, y0, x0 + 90, y0 + 75], fill=(30 + col * 80, 110, 150))
    png_path = tmp_path / "page.png"
    img.save(png_path)
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=400)
    page.insert_image(page.rect, filename=str(png_path))
    doc.save(pdf_path)
    doc.close()

    stage_dir = tmp_path / "stages"
    paths = CheckpointPaths.for_game(stage_dir, "mini_game")
    grid_bbox = NormalizedBBox(
        page_index=0, x=0.05, y=0.08, w=0.55, h=0.70, blend_mode=BlendMode.NORMAL
    )
    paths.stage_dir.mkdir(parents=True, exist_ok=True)
    paths.catalog_path.write_text(
        json.dumps(
            {
                "catalog": [
                    {
                        "ref_id": "min_tiles",
                        "source_bbox": grid_bbox.model_dump(mode="json"),
                        "is_n_of_m": True,
                        "grid_limit": 3,
                        "sub_crop_cols": 3,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    raw_recipe = GameRecipe(
        game_id="mini_game",
        slug="mini-game",
        title_ko="미니 게임",
        title_en="Mini Game",
        bgg_id=99,
        supported_player_counts=[2, 4],
        weight=2.0,
        canonical_mechanics=["cm:set_collection"],
        tagline_ko="테스트",
        official_pdf=OfficialPdfInfo(
            publisher="Test", reference_filename="mini_game_en.pdf", total_pages=1
        ),
        components=[
            GameComponentSpec(
                component_id="min:comp:tiles",
                label="보너스 타일",
                label_en="Bonus Tiles",
                kind="tile",
                role="supply",
                default_zone=TableZone.CENTER,
                quantity=3,
                ref_id="min_tiles",
            )
        ],
        chapters=[
            ChapterSlide(
                chapter_id=ch_id,
                title=ch_id.value,
                summary=ch_id.value,
                steps=[
                    SlideStep(
                        step_id=f"min_{ch_id.value}",
                        title=ch_id.value,
                        subtitle_dense="상세 설명",
                        subtitle_concise="요약 설명",
                        mutations=(
                            [
                                ComponentMutation(
                                    verb="place",
                                    target_component_id="min:comp:tiles",
                                    to_zone=TableZone.CENTER,
                                    amount=3,
                                )
                            ]
                            if ch_id == ChapterId.SETUP
                            else []
                        ),
                        overlay_refs=[
                            OverlayRef(
                                ref_id="min_tiles",
                                component_id="min:comp:tiles",
                                label="보너스 타일",
                                source_bbox=grid_bbox,
                                placement=CanvasPlacement(
                                    x=0.5,
                                    y=0.5,
                                    scale=1.0,
                                    highlight=True,
                                    zone=TableZone.CENTER,
                                    layer=TableLayer.PIECE,
                                    persist=True,
                                ),
                                fallback_icon=FallbackIconSpec(
                                    shape="tile",
                                    color_hex="#0F766E",
                                    short_label="타일",
                                ),
                            )
                        ],
                        rulebook_page=1,
                    )
                ],
            )
            for ch_id in ChapterId
        ],
    )
    paths.recipe_raw_path.write_text(raw_recipe.model_dump_json(indent=2), encoding="utf-8")

    report = run_checkpoint_pipeline("mini_game", pdf_path, stage_dir)
    assert report["verification_passed"] is True, report["verification_errors"]

    solved = GameRecipe.model_validate_json(paths.recipe_solved_path.read_text(encoding="utf-8"))
    tiles_ref = solved.chapters[0].steps[0].overlay_refs[0]
    assert len(tiles_ref.sub_crops) == 3
    assert tiles_ref.sub_crop_cols == 3


def test_glossary_consistency_gate_blocks_forbidden_mistranslations() -> None:
    from app.ingestion.run_pipeline import find_glossary_violations
    from app.schemas.graph import GameOntologyBundle
    from app.schemas.recipe import GlossaryTerm

    recipes_dir = RAW_DIR.parent / "recipes"
    aoi = GameRecipe.model_validate_json(
        (recipes_dir / "age_of_innovation.json").read_text(encoding="utf-8")
    )
    repo = InMemoryGraphRepository.from_directory(ONTOLOGY_DIR)
    aoi_nodes = [n for n in repo._nodes.values() if n.game_id == "age_of_innovation"]
    bundle = GameOntologyBundle(game_id="age_of_innovation", nodes=aoi_nodes, edges=[])

    # Real curated recipe + ontology must have zero forbidden mistranslation leaks
    assert find_glossary_violations(aoi, bundle) == []

    leaky = aoi.model_copy(
        update={
            "glossary": [
                GlossaryTerm(
                    term_id="aoi:term:planning_display",
                    source_term="Planning Display",
                    source_language="en",
                    term_ko="설계판",
                    term_en="Planning Display",
                    forbidden_terms=["기획 보드"],
                )
            ],
            "chapters": [
                aoi.chapters[0].model_copy(
                    update={
                        "steps": [
                            aoi.chapters[0]
                            .steps[0]
                            .model_copy(update={"subtitle_dense": "기획 보드를 가져옵니다."})
                        ]
                    }
                ),
                *aoi.chapters[1:],
            ],
        }
    )
    violations = find_glossary_violations(leaky, bundle)
    assert any("기획 보드" in msg for msg in violations)


def test_sync_bundle_incremental_pruning_and_delete_game() -> None:
    from app.schemas.graph import EdgeType, GameOntologyBundle, GraphEdge, GraphNode, NodeType

    repo = InMemoryGraphRepository()
    n1 = GraphNode(
        node_id="tst:chunk:1",
        node_type=NodeType.RULE_CHUNK,
        game_id="test_sync",
        title="규칙 1",
        description="초기 설명 A",
        page_number=1,
    )
    n_orphan = GraphNode(
        node_id="tst:chunk:orphan",
        node_type=NodeType.RULE_CHUNK,
        game_id="test_sync",
        title="옛 규칙",
        description="재파싱 후 사라질 노드",
        page_number=2,
    )
    m1 = GraphNode(
        node_id="tst:mech:1",
        node_type=NodeType.GAME_MECHANIC,
        game_id="test_sync",
        title="핵심 행동",
        description="액션 설명",
        canonical_mechanic_id="cm:hand_management",
        page_number=1,
    )
    b1 = GameOntologyBundle(
        game_id="test_sync",
        nodes=[n1, n_orphan, m1],
        edges=[
            GraphEdge(
                source_id="tst:mech:1", target_id="tst:chunk:1", edge_type=EdgeType.GROUNDED_IN
            ),
            GraphEdge(
                source_id="tst:mech:1", target_id="tst:chunk:orphan", edge_type=EdgeType.GROUNDED_IN
            ),
        ],
    )
    res1 = repo.sync_bundle(b1)
    assert res1["upserted_nodes"] == 3
    assert repo.get_node("tst:chunk:orphan") is not None

    # Second sync: keep n1 unchanged, modify m1, drop n_orphan
    m1_updated = m1.model_copy(update={"description": "수정된 액션 설명"})
    b2 = GameOntologyBundle(
        game_id="test_sync",
        nodes=[n1, m1_updated],
        edges=[
            GraphEdge(
                source_id="tst:mech:1", target_id="tst:chunk:1", edge_type=EdgeType.GROUNDED_IN
            )
        ],
    )
    res2 = repo.sync_bundle(b2)
    assert res2["skipped_unchanged"] == 1
    assert res2["upserted_nodes"] == 1
    assert res2["deleted_nodes"] == 1
    assert repo.get_node("tst:chunk:orphan") is None
    assert repo.get_node("tst:mech:1").description == "수정된 액션 설명"  # type: ignore[union-attr]

    del_res = repo.delete_game("test_sync")
    assert del_res["deleted_nodes"] == 2
    assert repo.get_node("tst:chunk:1") is None
    assert repo.get_node("tst:mech:1") is None


def test_toc_filter_component_clustering_and_draft_all_chapter_overlays(tmp_path: Path) -> None:
    import pymupdf
    from PIL import Image, ImageDraw

    from app.ingestion.pdf_parser import is_toc_or_header_text
    from app.ingestion.run_pipeline import CheckpointPaths, run_checkpoint_pipeline

    assert is_toc_or_header_text("2 WORLD ORDER • TABLE OF CONTENTS") is True
    assert is_toc_or_header_text("ACTION PHASE 12 Actions 12 Trade 13 Invest 14") is True
    assert is_toc_or_header_text("Place the central map on the table.") is False

    # Build a synthetic 2-page PDF: p.1 TOC, p.2 real text + clustered component grid + full-page bg
    pdf_path = tmp_path / "Sample_Game_-_Rulebook_v1.0.pdf"
    doc = pymupdf.open()
    p1 = doc.new_page(width=600, height=400)
    p1.insert_text((40, 60), "2 SAMPLE • TABLE OF CONTENTS\nGAME SETUP 4 ACTION PHASE 6 GAME END 8")

    p2 = doc.new_page(width=600, height=400)
    p2.insert_text(
        (40, 40),
        "GAME SETUP: Place the central board and give each player 5 Coins and 2 Action cards.",
    )
    # Create an image with clustered small icons on clean cream background
    img = Image.new("RGB", (300, 180), (245, 240, 230))
    draw = ImageDraw.Draw(img)
    for col in range(3):
        draw.rectangle([20 + col * 85, 30, 75 + col * 85, 130], fill=(40 + col * 60, 110, 160))
    icon_path = tmp_path / "icons.png"
    img.save(icon_path)
    p2.insert_image(pymupdf.Rect(50, 90, 350, 270), filename=str(icon_path))
    doc.save(pdf_path)
    doc.close()

    stage_dir = tmp_path / "stages"
    report = run_checkpoint_pipeline(
        "sample_game",
        pdf_path,
        stage_dir,
        title_en="Sample_Game_-_Rulebook_v1.0",
    )
    assert report["verification_passed"] is True, report["verification_errors"]

    solved = GameRecipe.model_validate_json(
        CheckpointPaths.for_game(stage_dir, "sample_game").recipe_solved_path.read_text(
            encoding="utf-8"
        )
    )
    assert solved.title_en == "Sample Game"
    assert solved.official_pdf.total_pages == 2
    for ch in solved.chapters:
        for st in ch.steps:
            assert "TABLE OF CONTENTS" not in st.subtitle_dense


def test_detective_coa_crop_page_matching_banner_filter_and_modes(tmp_path: Path) -> None:
    """Verify P0-1 (±1 page crop matching + IMPORTANT banner filtering) & P1-4 modes."""
    detective_pdf = RAW_DIR / "DetectiveCOA_Rulebook.pdf"
    if not detective_pdf.exists():
        return

    from app.ingestion.run_pipeline import CheckpointPaths, run_checkpoint_pipeline

    parsed = RulebookPdfParser().parse(detective_pdf, max_pages=12)
    assert any(m.min_players == 1 for m in parsed.modes), "Missing 1P solo/sleuth mode"
    assert any(m.min_players == 2 for m in parsed.modes), "Missing 2P head-to-head mode"

    from app.ingestion.pdf_parser import _rect_intersection_ratio

    # Verify IMPORTANT warning banners & tiny corner decorations do not enter visual regions
    for vr in parsed.visual_regions:
        page_texts = [
            chunk.text
            for chunk in parsed.text_chunks
            if chunk.page_number == vr.page_index + 1
            and _rect_intersection_ratio(chunk.bbox, vr.bbox) >= 0.20
        ]
        assert not any(t.upper().startswith("IMPORTANT") for t in page_texts), (
            f"IMPORTANT banner leaked into visual region on p.{vr.page_index + 1}"
        )
        assert vr.bbox.w >= 0.05 and vr.bbox.h >= 0.05

    stage_dir = tmp_path / "detective_stages"
    report = run_checkpoint_pipeline(
        "detective_coa_test",
        detective_pdf,
        stage_dir,
        max_pages=12,
        title_en="Detective City of Angels",
    )
    assert report["verification_passed"] is True, report["verification_errors"]

    solved = GameRecipe.model_validate_json(
        CheckpointPaths.for_game(stage_dir, "detective_coa_test").recipe_solved_path.read_text(
            encoding="utf-8"
        )
    )
    assert 1 in solved.supported_player_counts
    assert 2 in solved.supported_player_counts
    assert any(m.min_players == 1 for m in solved.modes)
    for ch in solved.chapters:
        for st in ch.steps:
            for ref in st.overlay_refs:
                assert ref.placement.count_badge != "검수 필요"
                if st.rulebook_page is not None:
                    crop_page = ref.source_bbox.page_index + 1
                    assert abs(crop_page - st.rulebook_page) <= 1, (
                        f"Crop p.{crop_page} bled onto step {st.step_id} (p.{st.rulebook_page})"
                    )
