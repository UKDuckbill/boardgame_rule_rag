import argparse
import json
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from PIL import Image

from app.agent.queue import atomic_write_json, validate_safe_id
from app.core.config import get_settings
from app.ingestion.layout_solver import (
    _from_center,
    _rect_iou,
    _reserved_seat_rects,
    _seat_zone_rects,
    solve_recipe_layout,
)
from app.ingestion.ontology_ext import extract_ontology_candidates
from app.ingestion.pdf_parser import RulebookPdfParser
from app.ingestion.prompt_loader import load_prompt_template
from app.ingestion.recipe_scaffolder import build_draft_recipe
from app.ingestion.spatial_ref import SpatialReflectionEngine, compute_iou
from app.ingestion.wikidata_etl import fetch_wikidata_metadata
from app.schemas.graph import EdgeType, GameOntologyBundle, NodeType
from app.schemas.recipe import (
    ChapterId,
    GameRecipe,
    GlossaryTerm,
    NormalizedBBox,
    TableZone,
)


def run_game_ingestion(
    game_id: str,
    pdf_path: Path,
    som_dir: Path | None = None,
    max_pages: int | None = None,
    draft_dir: Path | None = None,
    bgg_id: int | None = None,
    title_en: str | None = None,
) -> dict[str, object]:
    """Run offline PDF parsing + Set-of-Mark refinement + ontology/recipe scaffolding."""
    safe_game_id = validate_safe_id(game_id, field_name="game_id")
    parser = RulebookPdfParser()
    parsed = parser.parse(pdf_path, max_pages=max_pages)

    prefix = safe_game_id[:3]
    bundle = extract_ontology_candidates(game_id=safe_game_id, prefix=prefix, parsed=parsed)

    engine = SpatialReflectionEngine(max_retries=2)
    pages_with_visuals = sorted({vr.page_index for vr in parsed.visual_regions})
    refined_by_page: dict[int, list[dict[str, object]]] = {}
    accepted_models_by_page = {}

    for page_idx in pages_with_visuals:
        candidates = [vr.bbox for vr in parsed.visual_regions if vr.page_index == page_idx]
        ref_res = engine.refine_page_boxes(
            page_index=page_idx,
            candidates=candidates,
            pdf_path=pdf_path if som_dir else None,
            som_output_dir=som_dir,
        )
        if ref_res.accepted:
            accepted_models_by_page[page_idx] = ref_res.accepted
            refined_by_page[page_idx] = [b.model_dump(mode="json") for b in ref_res.accepted]

    wikidata_meta = None
    if bgg_id and bgg_id > 0:
        wikidata_meta = fetch_wikidata_metadata([bgg_id]).get(bgg_id)

    emitted_files: list[str] = []
    if draft_dir is not None:
        draft_dir.mkdir(parents=True, exist_ok=True)
        resolved_title = title_en or safe_game_id.replace("_", " ").title()
        draft_recipe = build_draft_recipe(
            game_id=safe_game_id,
            title_en=resolved_title,
            parsed=parsed,
            refined_boxes_by_page=accepted_models_by_page,
            wikidata_meta=wikidata_meta,
            bgg_id=bgg_id or 0,
        )
        recipe_out = draft_dir / f"{safe_game_id}.recipe.draft.json"
        ontology_out = draft_dir / f"{safe_game_id}.ontology.draft.json"
        atomic_write_json(recipe_out, draft_recipe.model_dump_json(indent=2))
        atomic_write_json(ontology_out, bundle.model_dump_json(indent=2))
        emitted_files.extend([str(recipe_out), str(ontology_out)])

    return {
        "game_id": safe_game_id,
        "source_pdf": pdf_path.name,
        "total_pages": parsed.total_pages,
        "text_chunks": len(parsed.text_chunks),
        "visual_regions_raw": len(parsed.visual_regions),
        "glossary_entries": len(parsed.glossary_entries),
        "extracted_nodes": len(bundle.nodes),
        "extracted_edges": len(bundle.edges),
        "refined_boxes_by_page": refined_by_page,
        "wikidata_qid": wikidata_meta.wikidata_qid if wikidata_meta else None,
        "emitted_drafts": emitted_files,
    }


@dataclass(frozen=True)
class CheckpointPaths:
    """Artifact paths for resumable Stage 1..6 ingestion runs."""

    stage_dir: Path
    glossary_path: Path
    catalog_path: Path
    ontology_path: Path
    recipe_raw_path: Path
    recipe_solved_path: Path
    report_path: Path

    @classmethod
    def for_game(cls, stage_dir: Path, game_id: str) -> "CheckpointPaths":
        safe_id = validate_safe_id(game_id, field_name="game_id")
        return cls(
            stage_dir=stage_dir,
            glossary_path=stage_dir / f"{safe_id}.stage1_glossary.json",
            catalog_path=stage_dir / f"{safe_id}.stage2_catalog.json",
            ontology_path=stage_dir / f"{safe_id}.stage3_ontology.json",
            recipe_raw_path=stage_dir / f"{safe_id}.stage4_recipe_raw.json",
            recipe_solved_path=stage_dir / f"{safe_id}.stage5_recipe_solved.json",
            report_path=stage_dir / f"{safe_id}.stage6_verification.json",
        )


def apply_catalog_sub_crops(
    recipe: GameRecipe,
    catalog_data: dict[str, object],
    pdf_path: Path | None,
) -> GameRecipe:
    """Populate `OverlayRef.sub_crops` via `detect_grid_sub_crops` for N-of-M catalog entries."""
    if pdf_path is None or not pdf_path.is_file():
        return recipe

    raw_items = catalog_data.get("catalog")
    if not isinstance(raw_items, list):
        return recipe

    sub_crop_spec_by_ref: dict[str, tuple[NormalizedBBox | None, int | None, int | None]] = {}
    for item in raw_items:
        if not isinstance(item, dict) or not item.get("is_n_of_m"):
            continue
        ref_id = item.get("ref_id")
        raw_box = item.get("source_bbox")
        if not isinstance(ref_id, str) or not isinstance(raw_box, dict):
            continue
        bbox = NormalizedBBox.model_validate(raw_box)
        limit_val = item.get("grid_limit")
        cols_val = item.get("sub_crop_cols")
        sub_crop_spec_by_ref[ref_id] = (
            bbox,
            int(limit_val) if isinstance(limit_val, int) else None,
            int(cols_val) if isinstance(cols_val, int) else None,
        )

    if not sub_crop_spec_by_ref:
        return recipe

    updated_chapters = []
    for ch in recipe.chapters:
        updated_steps = []
        for st in ch.steps:
            updated_refs = []
            for ref in st.overlay_refs:
                spec = sub_crop_spec_by_ref.get(ref.ref_id)
                if spec is None or ref.sub_crops:
                    updated_refs.append(ref)
                    continue
                bbox, limit_n, cols = spec
                if bbox is None:
                    updated_refs.append(ref)
                    continue
                detected = SpatialReflectionEngine.detect_grid_sub_crops(
                    pdf_path,
                    bbox,
                    limit=limit_n,
                )
                updated_refs.append(
                    ref.model_copy(
                        update={
                            "sub_crops": detected,
                            "sub_crop_cols": cols if cols is not None else ref.sub_crop_cols,
                        }
                    )
                )
            updated_steps.append(st.model_copy(update={"overlay_refs": updated_refs}))
        updated_chapters.append(ch.model_copy(update={"steps": updated_steps}))
    return recipe.model_copy(update={"chapters": updated_chapters})


def find_glossary_violations(
    recipe: GameRecipe,
    ontology: GameOntologyBundle,
) -> list[str]:
    """Detect forbidden mistranslations inside localized recipe slides or ontology nodes."""
    forbidden_pairs: list[tuple[str, str]] = []
    for term in recipe.glossary:
        for bad in term.forbidden_terms:
            cleaned = bad.strip()
            if cleaned:
                forbidden_pairs.append((term.term_id, cleaned))
    if not forbidden_pairs:
        return []

    violations: list[str] = []
    for ch in recipe.chapters:
        for st in ch.steps:
            texts = [
                st.title,
                st.subtitle_dense,
                st.subtitle_concise,
                *(ref.label for ref in st.overlay_refs),
                *(arrow.label for arrow in st.action_arrows),
            ]
            combined = "\n".join(texts).lower()
            for term_id, bad in forbidden_pairs:
                if bad.lower() in combined:
                    violations.append(f"forbidden_term_in_step:{st.step_id}:{term_id}:{bad}")

    for node in ontology.nodes:
        node_text = f"{node.title}\n{node.description}".lower()
        for term_id, bad in forbidden_pairs:
            if bad.lower() in node_text:
                violations.append(f"forbidden_term_in_node:{node.node_id}:{term_id}:{bad}")
    return violations


def verify_recipe_and_ontology(
    recipe: GameRecipe,
    ontology: GameOntologyBundle,
    pdf_path: Path | None = None,
) -> list[str]:
    """Run deterministic Stage 6 quality gates matching pytest and layout constraints."""
    errors: list[str] = []
    errors.extend(find_glossary_violations(recipe, ontology))
    expected_chapters = [
        ChapterId.OVERVIEW,
        ChapterId.SETUP,
        ChapterId.CORE_CONCEPTS,
        ChapterId.ROUND_FLOW,
        ChapterId.CORE_ACTIONS,
        ChapterId.END_GAME,
    ]
    if [c.chapter_id for c in recipe.chapters] != expected_chapters:
        errors.append("chapter_order_mismatch")

    node_map = {n.node_id: n for n in ontology.nodes}
    grounded_sources = {e.source_id for e in ontology.edges if e.edge_type == EdgeType.GROUNDED_IN}
    total_pages = recipe.official_pdf.total_pages

    for ch in recipe.chapters:
        if not ch.steps:
            errors.append(f"empty_chapter:{ch.chapter_id.value}")
            continue
        if sum(len(s.overlay_refs) for s in ch.steps) < 1:
            errors.append(f"missing_chapter_overlay:{ch.chapter_id.value}")
        for st in ch.steps:
            if not st.subtitle_dense.strip() or not st.subtitle_concise.strip():
                errors.append(f"empty_subtitle:{st.step_id}")
            if total_pages is not None and st.rulebook_page and st.rulebook_page > total_pages:
                errors.append(f"rulebook_page_out_of_range:{st.step_id}")
            for nid in st.linked_node_ids:
                node = node_map.get(nid)
                if node is None:
                    errors.append(f"missing_ontology_node:{st.step_id}:{nid}")
                elif (
                    node.node_type
                    in {
                        NodeType.GAME_MECHANIC,
                        NodeType.SETUP_STEP,
                        NodeType.EXCEPTION_RULE,
                        NodeType.RULING,
                    }
                    and nid not in grounded_sources
                    and node.page_number is None
                ):
                    errors.append(f"ungrounded_node:{nid}")

    # Check source_bbox IoU <= 0.35 and 2P..N tabletop non-overlap
    for pc in recipe.supported_player_counts:
        filtered = recipe.filter_for_player_count(pc)
        by_page: dict[int, list[tuple[str, NormalizedBBox]]] = {}
        seat_rects = _reserved_seat_rects([pc])
        persistent_boxes: dict[str, tuple[object, object]] = {}

        for ch in filtered.chapters:
            for st in ch.steps:
                for ref in st.overlay_refs:
                    by_page.setdefault(ref.source_bbox.page_index, []).append(
                        (ref.ref_id, ref.source_bbox)
                    )
                    if (
                        ref.placement.zone
                        in {
                            TableZone.CENTER,
                            TableZone.SUPPLY,
                        }
                        and ref.placement.persist
                    ):
                        w = ref.placement.w or 0.14
                        h = ref.placement.h or 0.18
                        rect = _from_center(ref.placement.x, ref.placement.y, w, h)
                        persistent_boxes[ref.ref_id] = (rect, ref.ref_id)
                    elif (
                        ref.placement.zone == TableZone.ALL_PLAYERS
                        or ref.placement.zone.value.startswith("player_")
                    ) and ref.placement.persist:
                        for sr_idx, srect in enumerate(_seat_zone_rects(ref.placement.zone, [pc])):
                            persistent_boxes[f"{ref.ref_id}__s{sr_idx}"] = (
                                srect,
                                f"{ref.ref_id}__s{sr_idx}",
                            )

        for refs_on_page in by_page.values():
            for i in range(len(refs_on_page)):
                for j in range(i + 1, len(refs_on_page)):
                    id_a, box_a = refs_on_page[i]
                    id_b, box_b = refs_on_page[j]
                    if id_a != id_b and compute_iou(box_a, box_b) > 0.35:
                        errors.append(f"source_bbox_overlap:{pc}p:{id_a}:{id_b}")

        all_boxes = [*seat_rects, *(pair[0] for pair in persistent_boxes.values())]
        for i in range(len(all_boxes)):
            for j in range(i + 1, len(all_boxes)):
                if _rect_iou(all_boxes[i], all_boxes[j]) > 0.01:
                    errors.append(f"tabletop_overlap:{pc}p:{i}:{j}")

    if pdf_path is not None and pdf_path.is_file():
        doc = pymupdf.open(pdf_path)
        try:
            for ch in recipe.chapters:
                for st in ch.steps:
                    for ref in st.overlay_refs:
                        for b_idx, bb in enumerate([ref.source_bbox, *ref.sub_crops]):
                            if not (0 <= bb.page_index < len(doc)):
                                errors.append(f"bbox_page_oob:{ref.ref_id}[{b_idx}]")
                                continue
                            pix = doc[bb.page_index].get_pixmap(dpi=72)
                            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                            x0 = int(bb.x * img.width)
                            y0 = int(bb.y * img.height)
                            x1 = min(img.width, max(x0 + 1, int((bb.x + bb.w) * img.width)))
                            y1 = min(img.height, max(y0 + 1, int((bb.y + bb.h) * img.height)))
                            crop = img.crop((x0, y0, x1, y1)).convert("L")
                            pixels = list(crop.get_flattened_data())
                            nw = sum(1 for p in pixels if p < 242) / max(1, len(pixels))
                            if nw < 0.05:
                                errors.append(f"blank_crop:{ref.ref_id}[{b_idx}]")
        finally:
            doc.close()

    return errors


def run_checkpoint_pipeline(
    game_id: str,
    pdf_path: Path | None,
    stage_dir: Path,
    *,
    max_pages: int | None = None,
    bgg_id: int | None = None,
    title_en: str | None = None,
) -> dict[str, object]:
    """Run resumable Stage 0..6 ingestion: scaffold, slice grids, solve layout, and verify."""
    safe_game_id = validate_safe_id(game_id, field_name="game_id")
    stage_dir.mkdir(parents=True, exist_ok=True)
    paths = CheckpointPaths.for_game(stage_dir, safe_game_id)

    # Validate prompt templates exist for every LLM stage
    prompt_versions = {
        name: load_prompt_template(name).version
        for name in ("ingest_glossary", "ingest_catalog", "ingest_ontology", "ingest_recipe")
    }

    parsed = (
        RulebookPdfParser().parse(pdf_path, max_pages=max_pages)
        if pdf_path is not None and pdf_path.is_file()
        else None
    )

    if not paths.glossary_path.is_file():
        wikidata_meta = (
            fetch_wikidata_metadata([bgg_id]).get(bgg_id) if bgg_id and bgg_id > 0 else None
        )
        glossary_stub = {
            "game_id": safe_game_id,
            "title_ko": (wikidata_meta.label if wikidata_meta and wikidata_meta.label else None)
            or title_en
            or safe_game_id.replace("_", " ").title(),
            "title_en": title_en or safe_game_id.replace("_", " ").title(),
            "asymmetry_level": "symmetric",
            "factions": [],
            "glossary": [
                {"term_en": g.label, "term_ko": g.label, "category": "component"}
                for g in (parsed.glossary_entries[:12] if parsed else [])
            ],
        }
        atomic_write_json(
            paths.glossary_path, json.dumps(glossary_stub, ensure_ascii=False, indent=2)
        )

    catalog_data: dict[str, object] = {}
    if paths.catalog_path.is_file():
        catalog_data = json.loads(paths.catalog_path.read_text(encoding="utf-8"))
    elif parsed is not None:
        engine = SpatialReflectionEngine(max_retries=2)
        refined_boxes: list[dict[str, object]] = []
        for page_idx in sorted({vr.page_index for vr in parsed.visual_regions}):
            cands = [vr.bbox for vr in parsed.visual_regions if vr.page_index == page_idx]
            ref_res = engine.refine_page_boxes(page_index=page_idx, candidates=cands)
            for idx, box in enumerate(ref_res.accepted[:4]):
                refined_boxes.append(
                    {
                        "ref_id": f"{safe_game_id[:3]}_p{page_idx}_{idx}",
                        "source_bbox": box.model_dump(mode="json"),
                        "is_n_of_m": False,
                    }
                )
        catalog_data = {"catalog": refined_boxes}
        atomic_write_json(
            paths.catalog_path, json.dumps(catalog_data, ensure_ascii=False, indent=2)
        )

    if paths.ontology_path.is_file():
        ontology = GameOntologyBundle.model_validate_json(
            paths.ontology_path.read_text(encoding="utf-8")
        )
    elif parsed is not None:
        ontology = extract_ontology_candidates(
            game_id=safe_game_id, prefix=safe_game_id[:3], parsed=parsed
        )
        atomic_write_json(paths.ontology_path, ontology.model_dump_json(indent=2))
    else:
        ontology = GameOntologyBundle(game_id=safe_game_id, nodes=[], edges=[])

    if paths.recipe_raw_path.is_file():
        raw_recipe = GameRecipe.model_validate_json(
            paths.recipe_raw_path.read_text(encoding="utf-8")
        )
    elif parsed is not None:
        engine = SpatialReflectionEngine(max_retries=2)
        accepted_by_page = {}
        for page_idx in sorted({vr.page_index for vr in parsed.visual_regions}):
            cands = [vr.bbox for vr in parsed.visual_regions if vr.page_index == page_idx]
            ref_res = engine.refine_page_boxes(page_index=page_idx, candidates=cands)
            if ref_res.accepted:
                accepted_by_page[page_idx] = ref_res.accepted
        raw_recipe = build_draft_recipe(
            game_id=safe_game_id,
            title_en=title_en or safe_game_id.replace("_", " ").title(),
            parsed=parsed,
            refined_boxes_by_page=accepted_by_page,
            bgg_id=bgg_id or 0,
            bundle=ontology,
        )
        atomic_write_json(paths.recipe_raw_path, raw_recipe.model_dump_json(indent=2))
    else:
        raise FileNotFoundError(
            f"Missing both {paths.recipe_raw_path} and local PDF for game_id='{safe_game_id}'"
        )

    if not raw_recipe.glossary and paths.glossary_path.is_file():
        glossary_payload = json.loads(paths.glossary_path.read_text(encoding="utf-8"))
        raw_terms = glossary_payload.get("glossary")
        if isinstance(raw_terms, list):
            parsed_terms: list[GlossaryTerm] = []
            for idx, item in enumerate(raw_terms):
                if not isinstance(item, dict) or "term_ko" not in item:
                    continue
                if "term_id" in item and "source_term" in item and "term_en" in item:
                    parsed_terms.append(GlossaryTerm.model_validate(item))
                else:
                    src = str(item.get("source_term") or item.get("term_en") or item["term_ko"])
                    parsed_terms.append(
                        GlossaryTerm(
                            term_id=f"{safe_game_id[:3]}:term:{idx + 1}",
                            source_term=src,
                            source_language=str(item.get("source_language") or "en"),
                            term_ko=str(item["term_ko"]),
                            term_en=str(item.get("term_en") or src),
                        )
                    )
            if parsed_terms:
                raw_recipe = raw_recipe.model_copy(update={"glossary": parsed_terms})

    with_sub_crops = apply_catalog_sub_crops(raw_recipe, catalog_data, pdf_path)
    solved_recipe = solve_recipe_layout(with_sub_crops)
    atomic_write_json(paths.recipe_solved_path, solved_recipe.model_dump_json(indent=2))

    verification_errors = verify_recipe_and_ontology(solved_recipe, ontology, pdf_path)
    report = {
        "game_id": safe_game_id,
        "prompt_versions": prompt_versions,
        "stages_written": {
            "glossary": str(paths.glossary_path),
            "catalog": str(paths.catalog_path),
            "ontology": str(paths.ontology_path),
            "recipe_raw": str(paths.recipe_raw_path),
            "recipe_solved": str(paths.recipe_solved_path),
        },
        "verification_passed": len(verification_errors) == 0,
        "verification_errors": verification_errors,
    }
    atomic_write_json(paths.report_path, json.dumps(report, ensure_ascii=False, indent=2))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run offline rulebook PDF ingestion pipeline.")
    parser.add_argument("--game", required=True, help="game_id (e.g. splendor)")
    parser.add_argument("--max-pages", type=int, default=6, help="Max pages to inspect")
    parser.add_argument(
        "--som-dir",
        type=Path,
        default=None,
        help="Optional directory to output Set-of-Mark verification PNGs",
    )
    parser.add_argument(
        "--draft-dir",
        type=Path,
        default=None,
        help="Optional output directory for draft recipe/ontology JSONs",
    )
    parser.add_argument(
        "--stage-dir",
        type=Path,
        default=None,
        help="Optional checkpoint directory to run Stage 0..6 layout solver & verification",
    )
    parser.add_argument("--bgg-id", type=int, default=None, help="Optional BGG ID for Wikidata ETL")
    parser.add_argument(
        "--title-en", type=str, default=None, help="Optional English title override"
    )
    args = parser.parse_args()

    settings = get_settings()
    raw_dir = settings.data_dir / "raw_rulebooks"
    candidates = [
        raw_dir / f"{args.game}_ko.pdf",
        raw_dir / f"{args.game}_en.pdf",
        raw_dir / f"{args.game}.pdf",
    ]
    pdf_path = next((p for p in candidates if p.is_file()), None)
    if pdf_path is None and args.stage_dir is None:
        raise FileNotFoundError(f"No PDF found for game='{args.game}' in {raw_dir}")

    if args.stage_dir is not None:
        report = run_checkpoint_pipeline(
            game_id=args.game,
            pdf_path=pdf_path,
            stage_dir=args.stage_dir,
            max_pages=args.max_pages,
            bgg_id=args.bgg_id,
            title_en=args.title_en,
        )
    elif pdf_path is not None:
        report = run_game_ingestion(
            game_id=args.game,
            pdf_path=pdf_path,
            som_dir=args.som_dir,
            max_pages=args.max_pages,
            draft_dir=args.draft_dir,
            bgg_id=args.bgg_id,
            title_en=args.title_en,
        )
    else:
        raise FileNotFoundError(f"No PDF found for game='{args.game}' in {raw_dir}")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
