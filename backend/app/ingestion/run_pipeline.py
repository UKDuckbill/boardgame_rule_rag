import argparse
import json
from pathlib import Path

from app.core.config import get_settings
from app.ingestion.ontology_ext import extract_ontology_candidates
from app.ingestion.pdf_parser import RulebookPdfParser
from app.ingestion.spatial_ref import SpatialReflectionEngine


def run_game_ingestion(
    game_id: str,
    pdf_path: Path,
    som_dir: Path | None = None,
    max_pages: int | None = None,
) -> dict[str, object]:
    """Run offline PDF parsing + Set-of-Mark refinement + ontology candidate extraction."""
    parser = RulebookPdfParser()
    parsed = parser.parse(pdf_path, max_pages=max_pages)

    prefix = game_id[:3]
    bundle = extract_ontology_candidates(game_id=game_id, prefix=prefix, parsed=parsed)

    engine = SpatialReflectionEngine(max_retries=2)
    pages_with_visuals = sorted({vr.page_index for vr in parsed.visual_regions})
    refined_by_page: dict[int, list[dict[str, object]]] = {}

    for page_idx in pages_with_visuals:
        candidates = [vr.bbox for vr in parsed.visual_regions if vr.page_index == page_idx]
        ref_res = engine.refine_page_boxes(
            page_index=page_idx,
            candidates=candidates,
            pdf_path=pdf_path if som_dir else None,
            som_output_dir=som_dir,
        )
        if ref_res.accepted:
            refined_by_page[page_idx] = [b.model_dump(mode="json") for b in ref_res.accepted]

    return {
        "game_id": game_id,
        "source_pdf": pdf_path.name,
        "total_pages": parsed.total_pages,
        "text_chunks": len(parsed.text_chunks),
        "visual_regions_raw": len(parsed.visual_regions),
        "glossary_entries": len(parsed.glossary_entries),
        "extracted_nodes": len(bundle.nodes),
        "extracted_edges": len(bundle.edges),
        "refined_boxes_by_page": refined_by_page,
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
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
