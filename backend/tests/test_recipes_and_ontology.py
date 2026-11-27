from pathlib import Path

import pytest

from app.api.dependencies import RecipeCatalog
from app.graph.memory_repo import InMemoryGraphRepository
from app.ingestion.spatial_ref import compute_iou
from app.schemas.graph import EdgeType, NodeType
from app.schemas.recipe import (
    AsymmetryLevel,
    BlendMode,
    ChapterId,
    ChapterSlide,
    FactionSpec,
    GameRecipe,
    OfficialPdfInfo,
    OverlayRef,
    SlideStep,
)

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
PILOT_GAME_IDS = {
    "splendor",
    "century_spice_road",
    "orleans",
    "quacks_of_quedlinburg",
    "age_of_innovation",
    "gaia_project",
}


def test_all_recipes_valid_and_include_pilot_games() -> None:
    catalog = RecipeCatalog(DATA_DIR / "recipes")
    recipes = catalog.list_recipes()
    loaded_ids = {r.game_id for r in recipes}
    assert PILOT_GAME_IDS.issubset(loaded_ids)

    expected_chapters = [
        ChapterId.OVERVIEW,
        ChapterId.SETUP,
        ChapterId.CORE_CONCEPTS,
        ChapterId.ROUND_FLOW,
        ChapterId.CORE_ACTIONS,
        ChapterId.END_GAME,
    ]
    for recipe in recipes:
        assert (DATA_DIR / "recipes" / f"{recipe.game_id}.json").exists()
        assert [c.chapter_id for c in recipe.chapters] == expected_chapters
        assert recipe.player_aid is not None, f"{recipe.game_id} missing player_aid summary"
        assert len(recipe.player_aid.turn_checklist) >= 1
        assert recipe.player_aid.goal_and_scoring.strip()
        assert len(recipe.player_aid.resource_economy) >= 1
        for chapter in recipe.chapters:
            assert len(chapter.steps) >= 1
            for step in chapter.steps:
                assert step.subtitle_dense.strip()
                assert step.subtitle_concise.strip()


def test_all_recipe_linked_nodes_exist_and_grounded() -> None:
    catalog = RecipeCatalog(DATA_DIR / "recipes")
    repo = InMemoryGraphRepository.from_directory(DATA_DIR / "ontology")

    for recipe in catalog.list_recipes():
        for cm_id in recipe.canonical_mechanics:
            cm_node = repo.get_node(cm_id)
            assert cm_node is not None and cm_node.node_type == NodeType.CANONICAL_MECHANIC, (
                f"Missing canonical mechanic node {cm_id} referenced by {recipe.game_id}"
            )
        for chapter in recipe.chapters:
            for step in chapter.steps:
                for node_id in step.linked_node_ids:
                    node = repo.get_node(node_id)
                    assert node is not None, f"Missing ontology node {node_id} in {recipe.game_id}"
                    if node.node_type in {
                        NodeType.GAME_MECHANIC,
                        NodeType.SETUP_STEP,
                        NodeType.EXCEPTION_RULE,
                        NodeType.RULING,
                    }:
                        has_grounding = any(
                            data["edge"].edge_type == EdgeType.GROUNDED_IN
                            for _, _, _, data in repo._graph.out_edges(
                                node_id, keys=True, data=True
                            )
                        )
                        assert has_grounding or node.page_number is not None, (
                            f"Node {node_id} lacks RuleChunk GROUNDED_IN or page_number"
                        )

    for _, _, _, data in repo._graph.edges(keys=True, data=True):
        edge = data["edge"]
        if edge.edge_type == EdgeType.SIMILAR_TO:
            assert edge.similarity is not None and edge.similarity >= 0.72, (
                f"Curated SIMILAR_TO edge {edge.source_id}->{edge.target_id} below 0.72"
            )


def test_player_count_filtering_for_setup_steps() -> None:
    catalog = RecipeCatalog(DATA_DIR / "recipes")
    splendor = catalog.get("splendor")
    assert splendor is not None

    filtered_2p = splendor.filter_for_player_count(2)
    setup_2p = next(c for c in filtered_2p.chapters if c.chapter_id == ChapterId.SETUP)
    step_ids_2p = [s.step_id for s in setup_2p.steps]
    assert "spl_setup_gems_2p" in step_ids_2p
    assert "spl_setup_gems_4p" not in step_ids_2p

    gaia = catalog.get("gaia_project")
    assert gaia is not None
    with pytest.raises(ValueError):
        gaia.filter_for_player_count(5)


def test_overlay_bboxes_match_real_rulebooks_when_present() -> None:
    import pymupdf
    from PIL import Image

    raw_dir = DATA_DIR / "raw_rulebooks"
    if not raw_dir.exists():
        pytest.skip("No local raw_rulebooks/ PDFs available in environment")

    catalog = RecipeCatalog(DATA_DIR / "recipes")
    for recipe in catalog.list_recipes():
        pdf_path = raw_dir / f"{recipe.game_id}_en.pdf"
        if not pdf_path.exists():
            continue
        doc = pymupdf.open(pdf_path)
        try:
            for ch in recipe.chapters:
                for step in ch.steps:
                    for ref in step.overlay_refs:
                        boxes = [ref.source_bbox, *ref.sub_crops]
                        for b_idx, bb in enumerate(boxes):
                            assert 0 <= bb.page_index < len(doc), (
                                f"{recipe.game_id}/{ref.ref_id}[{b_idx}]: "
                                f"page_index={bb.page_index}"
                            )
                            assert bb.x + bb.w <= 1.001 and bb.y + bb.h <= 1.001
                            pix = doc[bb.page_index].get_pixmap(dpi=96)
                            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                            x0, y0 = int(bb.x * img.width), int(bb.y * img.height)
                            x1 = min(img.width, max(x0 + 1, int((bb.x + bb.w) * img.width)))
                            y1 = min(img.height, max(y0 + 1, int((bb.y + bb.h) * img.height)))
                            crop = img.crop((x0, y0, x1, y1)).convert("L")
                            pixels = list(crop.get_flattened_data())
                            non_white = sum(1 for p in pixels if p < 242) / max(1, len(pixels))
                            assert non_white >= 0.05, (
                                f"{recipe.game_id}/{ref.ref_id}[{b_idx}] looks blank "
                                f"(nw={non_white:.2f})"
                            )
        finally:
            doc.close()


def test_source_bboxes_do_not_collide() -> None:
    """Enforce source_bbox page bounds and pairwise IoU <= 0.35 (UI layout tested in TS)."""
    catalog = RecipeCatalog(DATA_DIR / "recipes")
    for recipe in catalog.list_recipes():
        for pc in recipe.supported_player_counts:
            filtered = recipe.filter_for_player_count(pc)
            by_page: dict[int, list[OverlayRef]] = {}

            for ch in filtered.chapters:
                for step in ch.steps:
                    for ref in step.overlay_refs:
                        by_page.setdefault(ref.source_bbox.page_index, []).append(ref)

            # Spatial Critic rule: distinct components on same page must not overlap > 0.35 IoU
            for refs_on_page in by_page.values():
                for i in range(len(refs_on_page)):
                    for j in range(i + 1, len(refs_on_page)):
                        if (
                            refs_on_page[i].ref_id == refs_on_page[j].ref_id
                            or refs_on_page[i].component_id == refs_on_page[j].component_id
                        ):
                            continue
                        iou = compute_iou(refs_on_page[i].source_bbox, refs_on_page[j].source_bbox)
                        assert iou <= 0.35, (
                            f"{recipe.game_id} ({pc}P) source_bbox overlap {iou:.3f} between "
                            f"{refs_on_page[i].ref_id} and {refs_on_page[j].ref_id}"
                        )


def test_rulebook_page_numbers_within_reference_pdf() -> None:
    """Enforce rulebook_page and ontology node page_number <= official_pdf.total_pages."""
    catalog = RecipeCatalog(DATA_DIR / "recipes")
    repo = InMemoryGraphRepository.from_directory(DATA_DIR / "ontology")
    raw_dir = DATA_DIR / "raw_rulebooks"

    for recipe in catalog.list_recipes():
        assert recipe.official_pdf.reference_filename, (
            f"{recipe.game_id} lacks official_pdf.reference_filename"
        )
        total_pages = recipe.official_pdf.total_pages
        assert total_pages is not None and total_pages >= 1, (
            f"{recipe.game_id} lacks official_pdf.total_pages"
        )

        if raw_dir.exists():
            pdf_path = raw_dir / recipe.official_pdf.reference_filename
            if pdf_path.exists():
                import pymupdf

                with pymupdf.open(pdf_path) as doc:
                    assert len(doc) == total_pages, (
                        f"{recipe.game_id}: metadata total_pages={total_pages} "
                        f"!= PDF page count {len(doc)}"
                    )

        for ch in recipe.chapters:
            for st in ch.steps:
                if st.rulebook_page is not None:
                    assert st.rulebook_page <= total_pages, (
                        f"{recipe.game_id}/{st.step_id}: rulebook_page={st.rulebook_page} "
                        f"> total_pages={total_pages}"
                    )

    for node in repo._nodes.values():
        if not node.game_id or node.page_number is None:
            continue
        recipe = catalog.get(node.game_id)
        if recipe is not None and recipe.official_pdf.total_pages is not None:
            assert node.page_number <= recipe.official_pdf.total_pages, (
                f"{node.game_id}/{node.node_id}: page_number={node.page_number} "
                f"> total_pages={recipe.official_pdf.total_pages}"
            )


def _major_version(version_str: str) -> int:
    head = version_str.split(".", 1)[0]
    return int(head) if head.isdigit() else 1


def test_v2_detailed_recipes_bilingual_and_overlay_completeness() -> None:
    """Enforce bilingual ko/en fields and per-chapter visual overlays on v2+ detailed recipes."""
    catalog = RecipeCatalog(DATA_DIR / "recipes")
    repo = InMemoryGraphRepository.from_directory(DATA_DIR / "ontology")
    v2_recipes = [r for r in catalog.list_recipes() if _major_version(r.recipe_version) >= 2]
    assert any(r.game_id == "age_of_innovation" for r in v2_recipes)

    for recipe in v2_recipes:
        assert recipe.tagline_en and recipe.tagline_en.strip(), (
            f"{recipe.game_id}: missing tagline_en"
        )
        assert recipe.official_pdf.notes_en and recipe.official_pdf.notes_en.strip(), (
            f"{recipe.game_id}: missing official_pdf.notes_en"
        )
        assert recipe.player_aid is not None
        assert len(recipe.player_aid.turn_checklist_en) >= 1, (
            f"{recipe.game_id}: missing player_aid.turn_checklist_en"
        )
        assert recipe.player_aid.goal_and_scoring_en, (
            f"{recipe.game_id}: missing player_aid.goal_and_scoring_en"
        )

        for ch in recipe.chapters:
            assert ch.title_en and ch.title_en.strip(), (
                f"{recipe.game_id}/{ch.chapter_id}: missing title_en"
            )
            assert ch.summary_en and ch.summary_en.strip(), (
                f"{recipe.game_id}/{ch.chapter_id}: missing summary_en"
            )
            chapter_overlays = sum(len(st.overlay_refs) for st in ch.steps)
            assert chapter_overlays >= 1, (
                f"{recipe.game_id}/{ch.chapter_id}: missing overlay_ref for crop view"
            )

            for st in ch.steps:
                assert st.title_en and st.title_en.strip(), (
                    f"{recipe.game_id}/{st.step_id}: missing title_en"
                )
                assert st.subtitle_dense_en and st.subtitle_dense_en.strip(), (
                    f"{recipe.game_id}/{st.step_id}: missing subtitle_dense_en"
                )
                assert st.subtitle_concise_en and st.subtitle_concise_en.strip(), (
                    f"{recipe.game_id}/{st.step_id}: missing subtitle_concise_en"
                )
                for ref in st.overlay_refs:
                    assert ref.label_en and ref.label_en.strip(), (
                        f"{recipe.game_id}/{st.step_id}/{ref.ref_id}: missing label_en"
                    )
                    assert (
                        ref.fallback_icon.short_label_en
                        and ref.fallback_icon.short_label_en.strip()
                    ), f"{recipe.game_id}/{st.step_id}/{ref.ref_id}: missing short_label_en"
                for arrow in st.action_arrows:
                    assert arrow.label_en and arrow.label_en.strip(), (
                        f"{recipe.game_id}/{st.step_id}: action_arrow missing label_en"
                    )

        for node in repo._nodes.values():
            if node.game_id == recipe.game_id:
                assert node.title_en and node.title_en.strip(), f"{node.node_id}: missing title_en"
                assert node.description_en and node.description_en.strip(), (
                    f"{node.node_id}: missing description_en"
                )


def test_canonical_mechanics_expanded_and_bilingual() -> None:
    repo = InMemoryGraphRepository.from_directory(DATA_DIR / "ontology")
    canonical = [
        node for node in repo._nodes.values() if node.node_type == NodeType.CANONICAL_MECHANIC
    ]
    assert len(canonical) >= 30
    for node in canonical:
        assert node.node_id.startswith("cm:")
        assert node.title.strip()
        assert node.title_en and node.title_en.strip(), f"{node.node_id}: missing title_en"
        assert node.description.strip()
        assert node.description_en and node.description_en.strip(), (
            f"{node.node_id}: missing description_en"
        )


def test_asymmetric_faction_filtering_on_recipe() -> None:
    catalog = RecipeCatalog(DATA_DIR / "recipes")
    aoi = catalog.get("age_of_innovation")
    assert aoi is not None
    assert aoi.asymmetry_level == AsymmetryLevel.VARIABLE_POWERS

    base_chapters = [
        ChapterSlide(
            chapter_id=ch_id,
            title=ch_id.value,
            summary=ch_id.value,
            steps=[
                SlideStep(
                    step_id=f"{ch_id.value}_shared",
                    title="공통",
                    subtitle_dense="공통 설명",
                    subtitle_concise="공통",
                )
            ],
        )
        for ch_id in ChapterId
    ]
    base_chapters[1] = ChapterSlide(
        chapter_id=ChapterId.SETUP,
        title="2. 게임 세팅",
        summary="비대칭 세팅",
        steps=[
            SlideStep(
                step_id="setup_shared_map",
                title="공용 지도",
                subtitle_dense="공용 지도 세팅",
                subtitle_concise="공용",
            ),
            SlideStep(
                step_id="setup_cats",
                title="고양이 세팅",
                factions=["marquise"],
                subtitle_dense="고양이 세력 개인 세팅",
                subtitle_concise="고양이",
            ),
            SlideStep(
                step_id="setup_birds",
                title="이어리 세팅",
                factions=["eyrie"],
                subtitle_dense="이어리 세력 개인 세팅",
                subtitle_concise="이어리",
            ),
        ],
    )
    asym_recipe = GameRecipe(
        game_id="test_asym",
        slug="test-asym",
        title_ko="테스트 비대칭",
        title_en="Test Asymmetric",
        bgg_id=1,
        supported_player_counts=[2, 4],
        weight=3.8,
        asymmetry_level=AsymmetryLevel.ASYMMETRIC,
        factions=[
            FactionSpec(faction_id="marquise", name="고양이"),
            FactionSpec(faction_id="eyrie", name="이어리"),
        ],
        canonical_mechanics=["cm:variable_player_powers", "cm:area_control"],
        tagline_ko="테스트",
        official_pdf=OfficialPdfInfo(publisher="Test", reference_filename="x.pdf", total_pages=10),
        chapters=base_chapters,
    )
    filtered = asym_recipe.filter_for_player_count(4, faction_id="marquise")
    setup_steps = next(c for c in filtered.chapters if c.chapter_id == ChapterId.SETUP).steps
    assert [s.step_id for s in setup_steps] == ["setup_shared_map", "setup_cats"]

    with pytest.raises(ValueError):
        asym_recipe.filter_for_player_count(4, faction_id="unknown_faction")
    assert BlendMode.MULTIPLY.value == "multiply"


def test_ready_expansions_have_content_and_splendor_action_targets_match() -> None:
    catalog = RecipeCatalog(DATA_DIR / "recipes")
    for recipe in catalog.list_recipes():
        linked_all = {
            nid
            for ch in recipe.chapters
            for st in ch.steps
            for nid in st.linked_node_ids
        }
        for exp in recipe.expansions:
            if exp.status == "ready":
                has_content = any(exp.expansion_id in nid for nid in linked_all)
                assert has_content, (
                    f"{recipe.game_id}: expansion {exp.expansion_id!r} marked ready with no content"
                )

    splendor = catalog.get("splendor")
    assert splendor is not None
    actions = next(c for c in splendor.chapters if c.chapter_id == ChapterId.CORE_ACTIONS)
    gems_step = next(s for s in actions.steps if s.step_id == "spl_act_gems")
    comp_ids = {r.component_id for r in gems_step.overlay_refs}
    assert "spl:comp:gem_tokens" in comp_ids
    assert "spl:comp:gold_tokens" not in comp_ids
    for step in actions.steps:
        for arrow in step.action_arrows:
            assert arrow.label_en and arrow.label_en != "1 Turn Action / Refill", (
                f"{step.step_id}: placeholder action_arrow label_en must describe actual action"
            )


def test_all_curated_recipes_pass_p0_1_and_verification_gates() -> None:
    from app.ingestion.run_pipeline import (
        audit_recipe_completeness,
        verify_recipe_and_ontology,
    )
    from app.schemas.graph import GameOntologyBundle

    catalog = RecipeCatalog(DATA_DIR / "recipes")
    for recipe in catalog.list_recipes():
        assert recipe.components, f"{recipe.game_id}: curated recipe must define components[]"
        ontology = GameOntologyBundle.model_validate_json(
            (DATA_DIR / "ontology" / f"{recipe.game_id}.json").read_text(encoding="utf-8")
        )
        errors = verify_recipe_and_ontology(recipe, ontology)
        warnings = audit_recipe_completeness(recipe, ontology)
        assert errors == [], f"{recipe.game_id} failed verification: {errors}"
        assert warnings == [], f"{recipe.game_id} completeness warnings: {warnings}"


def test_qa3_schema_contracts_and_verification_rules() -> None:
    from pydantic import ValidationError

    from app.ingestion.run_pipeline import (
        audit_recipe_completeness,
        verify_recipe_and_ontology,
    )
    from app.schemas.graph import GameOntologyBundle
    from app.schemas.recipe import (
        ActionVariant,
        ComponentLayout,
        ComponentMutation,
        ComponentZone,
        GameComponentSpec,
        ReviewNote,
        StepScene,
    )

    with pytest.raises(ValidationError):
        ComponentMutation(
            verb="gain",
            target_component_id="spl:comp:gem_tokens",
            amount="two gems",  # type: ignore[arg-type]
        )

    base_chapters = [
        ChapterSlide(
            chapter_id=cid,
            title=cid.value,
            summary="summary",
            steps=[
                SlideStep(
                    step_id=f"s_{cid.value}",
                    title=cid.value,
                    subtitle_dense="2인: 4개 배치 / 3인: 5개 배치"
                    if cid == ChapterId.SETUP
                    else "토큰 {qty:missing:comp}개를 얻습니다.",
                    subtitle_concise="간략 자막",
                    diagram_scope="standalone"
                    if cid == ChapterId.CORE_CONCEPTS
                    else "cumulative",
                    scene=(
                        StepScene(type="action_flow", focus_component_ids=["t:comp:marker"])
                        if cid == ChapterId.CORE_ACTIONS
                        else None
                    ),
                    action_variants=(
                        [ActionVariant(label="선택 A", mutation_indexes=[9])]
                        if cid == ChapterId.CORE_ACTIONS
                        else []
                    ),
                    mutations=(
                        [
                            ComponentMutation(
                                verb="place",
                                target_component_id="t:comp:marker",
                                to_component_id="t:comp:board",
                                to_zone_id="missing_zone",
                                variant_id="missing_var",
                            )
                        ]
                        if cid == ChapterId.SETUP
                        else []
                    ),
                )
            ],
        )
        for cid in ChapterId
    ]
    recipe = GameRecipe(
        game_id="test_qa3",
        slug="test-qa3",
        title_ko="테스트",
        title_en="Test QA3",
        bgg_id=999,
        supported_player_counts=[2, 3],
        asymmetry_level=AsymmetryLevel.VARIABLE_POWERS,
        factions=[],
        canonical_mechanics=[],
        tagline_ko="테스트",
        official_pdf=OfficialPdfInfo(publisher="Test", reference_filename="t.pdf", total_pages=8),
        components=[
            GameComponentSpec(
                component_id="t:comp:board",
                label="메인 보드",
                kind="board",
                role="main_board",
                has_anatomy=True,
            ),
            GameComponentSpec(
                component_id="t:comp:marker",
                label="마커",
                kind="marker",
                role="track_marker",
            ),
        ],
        component_layouts={
            "t:comp:board": ComponentLayout(
                component_id="t:comp:board",
                anatomy_class="board",
                shape="board",
                zones=[
                    ComponentZone(
                        zone_id="round_track",
                        label="라운드 트랙",
                        short="라운드",
                        role="track",
                        rect=[0.1, 0.1, 0.8, 0.2],
                        icon_ids=["unknown_icon"],
                    )
                ],
            )
        },
        chapters=base_chapters,
        review_notes=[
            ReviewNote(
                step_id="s_setup",
                component_id="t:comp:board",
                zone_id="round_track",
                page_number=2,
                reason="check zone",
            )
        ],
        recipe_version="0.9.0",
    )
    ontology = GameOntologyBundle(
        game_id="test_qa3",
        nodes=[],
        edges=[],
        review_notes=[ReviewNote(node_id="t:node:1", page_number=3, reason="confirmed")],
    )
    errors = verify_recipe_and_ontology(recipe, ontology)
    warnings = audit_recipe_completeness(recipe, ontology)

    assert "unknown_to_zone_id:s_setup:missing_zone" in errors
    assert "unknown_variant_id:s_setup:missing_var" in errors
    assert "unknown_zone_icon_id:t:comp:board:round_track:unknown_icon" in errors
    assert "invalid_action_variant_mutation_index:s_core_actions:0:9" in errors
    assert "unresolved_qty_token:s_core_concepts:missing:comp" in errors
    assert "inline_player_count_branch:s_setup" in warnings
    assert "missing_factions_for_asymmetry" in warnings
    assert "action_flow_without_movement:s_core_actions" in warnings
