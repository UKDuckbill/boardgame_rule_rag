from pathlib import Path

import pytest

from app.api.dependencies import RecipeCatalog
from app.graph.memory_repo import InMemoryGraphRepository
from app.schemas.graph import EdgeType, NodeType
from app.schemas.recipe import ChapterId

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
