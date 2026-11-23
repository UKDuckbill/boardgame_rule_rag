import argparse
import json
from pathlib import Path

from app.agent.queue import atomic_write_json, validate_safe_id
from app.core.config import get_settings
from app.ingestion.ontology_ext import extract_ontology_candidates
from app.ingestion.pdf_parser import RulebookPdfParser
from app.ingestion.recipe_scaffolder import build_draft_recipe
from app.ingestion.spatial_ref import SpatialReflectionEngine
from app.ingestion.wikidata_etl import fetch_wikidata_metadata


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
    if pdf_path is None:
        raise FileNotFoundError(f"No PDF found for game='{args.game}' in {raw_dir}")

    report = run_game_ingestion(
        game_id=args.game,
        pdf_path=pdf_path,
        som_dir=args.som_dir,
        max_pages=args.max_pages,
        draft_dir=args.draft_dir,
        bgg_id=args.bgg_id,
        title_en=args.title_en,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
