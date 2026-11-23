from pathlib import Path

import pytest

from app.api.dependencies import RecipeCatalog
from app.graph.memory_repo import InMemoryGraphRepository
from app.ingestion.spatial_ref import compute_iou
from app.schemas.graph import EdgeType, NodeType
from app.schemas.recipe import ChapterId, NormalizedBBox, OverlayRef, TableZone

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
        ChapterId.ROUND_FLOW,
        ChapterId.CORE_ACTIONS,
        ChapterId.CLEANUP,
        ChapterId.END_GAME,
    ]
    for recipe in recipes:
        assert (DATA_DIR / "recipes" / f"{recipe.game_id}.json").exists()
        assert [c.chapter_id for c in recipe.chapters] == expected_chapters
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
                        bb = ref.source_bbox
                        assert 0 <= bb.page_index < len(doc), (
                            f"{recipe.game_id}/{ref.ref_id}: page_index={bb.page_index}"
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
                            f"{recipe.game_id}/{ref.ref_id} looks blank (nw={non_white:.2f})"
                        )
        finally:
            doc.close()


def _seat_layout_and_boards(
    player_count: int,
) -> tuple[list[tuple[str, NormalizedBBox]], list[tuple[str, float, float]]]:
    presets: dict[int, list[tuple[float, float]]] = {
        2: [(0.5, 0.945), (0.5, 0.055)],
        3: [(0.5, 0.945), (0.075, 0.09), (0.925, 0.09)],
        4: [(0.5, 0.945), (0.056, 0.5), (0.5, 0.055), (0.944, 0.5)],
        5: [(0.5, 0.945), (0.056, 0.62), (0.18, 0.055), (0.82, 0.055), (0.944, 0.62)],
    }
    coords = presets.get(player_count, presets[4])[:player_count]
    seat_w = 86.0 / 960.0
    seat_h = 34.0 / 540.0
    seat_boxes: list[tuple[str, NormalizedBBox]] = []
    board_centers: list[tuple[str, float, float]] = []
    for idx, (sx, sy) in enumerate(coords, start=1):
        seat_boxes.append(
            (
                f"seat_badge_{idx}",
                NormalizedBBox(
                    page_index=0,
                    x=max(0.0, sx - seat_w / 2),
                    y=max(0.0, sy - seat_h / 2),
                    w=seat_w,
                    h=seat_h,
                ),
            )
        )
        cx = 0.185 if sx < 0.12 else 0.815 if sx > 0.88 else sx
        cy = (
            0.82 if sy > 0.88 else (0.215 if sx < 0.12 or sx > 0.88 else 0.185) if sy < 0.12 else sy
        )
        board_centers.append((f"seat_{idx}", cx, cy))
    return seat_boxes, board_centers


def test_tabletop_placements_and_source_boxes_do_not_collide() -> None:
    """Enforce source IoU <= 0.35, tabletop seat/board IoU <= 0.01, and crop-view IoU <= 0.01."""
    catalog = RecipeCatalog(DATA_DIR / "recipes")
    for recipe in catalog.list_recipes():
        for pc in recipe.supported_player_counts:
            filtered = recipe.filter_for_player_count(pc)
            by_component: dict[str, OverlayRef] = {}
            by_page: dict[int, list[OverlayRef]] = {}

            for ch in filtered.chapters:
                for step in ch.steps:
                    # 0. Rulebook Crop View placement check for simultaneous overlays on one slide
                    crop_boxes: list[tuple[str, NormalizedBBox]] = []
                    for ref in step.overlay_refs:
                        by_page.setdefault(ref.source_bbox.page_index, []).append(ref)
                        if ref.placement.persist:
                            by_component[ref.component_id] = ref
                        fallback_dims = (
                            (0.14, 0.18)
                            if ref.placement.layer.value == "token"
                            else (0.22, 0.24)
                            if ref.placement.layer.value == "zone"
                            else (0.16, 0.20)
                            if ref.placement.layer.value == "piece"
                            else (0.32, 0.36)
                        )
                        pw = (ref.placement.w or fallback_dims[0]) * 0.94
                        ph = max(
                            24.0 / 400.0,
                            (ref.placement.h or fallback_dims[1]) - 26.0 / 400.0,
                        )
                        dx = max(6.0 / 760.0, min(1.0 - pw - 6.0 / 760.0, ref.placement.x - pw / 2))
                        dy = max(
                            26.0 / 400.0, min(1.0 - ph - 6.0 / 400.0, ref.placement.y - ph / 2)
                        )
                        crop_boxes.append(
                            (
                                ref.ref_id,
                                NormalizedBBox(page_index=0, x=dx, y=dy, w=pw, h=ph),
                            )
                        )
                    for i in range(len(crop_boxes)):
                        for j in range(i + 1, len(crop_boxes)):
                            crop_iou = compute_iou(crop_boxes[i][1], crop_boxes[j][1])
                            assert crop_iou <= 0.01, (
                                f"{recipe.game_id} ({pc}P) crop view overlap IoU={crop_iou:.3f} "
                                f"between {crop_boxes[i][0]} and {crop_boxes[j][0]}"
                            )

            # 1. Spatial Critic rule: distinct components on same page must not overlap > 0.35 IoU
            for refs_on_page in by_page.values():
                for i in range(len(refs_on_page)):
                    for j in range(i + 1, len(refs_on_page)):
                        if refs_on_page[i].ref_id == refs_on_page[j].ref_id:
                            continue
                        iou = compute_iou(refs_on_page[i].source_bbox, refs_on_page[j].source_bbox)
                        assert iou <= 0.35, (
                            f"{recipe.game_id} ({pc}P) source_bbox overlap {iou:.3f} between "
                            f"{refs_on_page[i].ref_id} and {refs_on_page[j].ref_id}"
                        )

            # 2. Live tabletop: seat badges, personal boards, and shared boards avoid collisions
            seat_boxes, board_centers = _seat_layout_and_boards(pc)
            boxes: list[tuple[str, NormalizedBBox]] = list(seat_boxes)
            for ref in by_component.values():
                p = ref.placement
                w = p.w if p.w is not None else 0.14
                h = p.h if p.h is not None else 0.14
                if p.zone == TableZone.ALL_PLAYERS:
                    pw = min(w, 0.14)
                    ph = min(h, 0.14)
                    for seat_tag, cx, cy in board_centers:
                        boxes.append(
                            (
                                f"{ref.ref_id}__{seat_tag}",
                                NormalizedBBox(
                                    page_index=0,
                                    x=max(0.0, cx - pw / 2),
                                    y=max(0.0, cy - ph / 2),
                                    w=pw,
                                    h=ph,
                                ),
                            )
                        )
                else:
                    boxes.append(
                        (
                            ref.ref_id,
                            NormalizedBBox(
                                page_index=0,
                                x=max(0.0, p.x - w / 2),
                                y=max(0.0, p.y - h / 2),
                                w=w,
                                h=h,
                            ),
                        )
                    )

            for i in range(len(boxes)):
                for j in range(i + 1, len(boxes)):
                    iou = compute_iou(boxes[i][1], boxes[j][1])
                    assert iou <= 0.01, (
                        f"{recipe.game_id} ({pc}P) tabletop overlap IoU={iou:.3f} between "
                        f"{boxes[i][0]} and {boxes[j][0]}"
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
