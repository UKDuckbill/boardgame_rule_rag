import argparse
import json
import shutil
from pathlib import Path

import httpx

from app.agent.queue import atomic_write_json, validate_safe_id
from app.core.config import get_settings
from app.graph.factory import build_graph_repository
from app.ingestion.layout_solver import solve_recipe_layout
from app.ingestion.llm_ingest import sanitize_recipe_payload
from app.ingestion.prompt_loader import load_prompt_template
from app.ingestion.run_pipeline import (
    CheckpointPaths,
    apply_catalog_sub_crops,
    audit_recipe_completeness,
    verify_recipe_and_ontology,
)
from app.ingestion.spatial_ref import SpatialReflectionEngine
from app.schemas.graph import GameOntologyBundle
from app.schemas.recipe import GameRecipe, NormalizedBBox


def inspect_uploads() -> list[dict[str, object]]:
    """List pending uploaded rulebook jobs under `data/queue/uploads/` for subagent calibration."""
    settings = get_settings()
    uploads_dir = settings.queue_dir / "uploads"
    if not uploads_dir.exists():
        return []

    prompts = {
        name: load_prompt_template(name).version
        for name in (
            "ingest_glossary",
            "ingest_catalog",
            "ingest_component_layout",
            "ingest_ontology",
            "ingest_components",
            "ingest_recipe",
        )
    }
    jobs: list[dict[str, object]] = []
    for folder in sorted(uploads_dir.iterdir()):
        if not folder.is_dir():
            continue
        gid = folder.name
        paths = CheckpointPaths.for_game(folder, gid)
        job_path = folder / f"{gid}.job.json"
        job_data = json.loads(job_path.read_text(encoding="utf-8")) if job_path.is_file() else {}
        report = (
            json.loads(paths.report_path.read_text(encoding="utf-8"))
            if paths.report_path.is_file()
            else {}
        )
        jobs.append(
            {
                "game_id": gid,
                "job_status": job_data.get("status", "unknown"),
                "title_en": job_data.get("title_en"),
                "reference_filename": job_data.get("reference_filename"),
                "folder": str(folder),
                "pdf_path": str(folder / f"{gid}.pdf"),
                "prompt_versions": prompts,
                "verification_passed": report.get("verification_passed", False),
                "verification_errors": report.get("verification_errors", []),
                "stage_paths": {
                    "glossary": str(paths.glossary_path),
                    "catalog": str(paths.catalog_path),
                    "ontology": str(paths.ontology_path),
                    "recipe_raw": str(paths.recipe_raw_path),
                    "recipe_solved": str(paths.recipe_solved_path),
                },
            }
        )
    return jobs


def submit_calibrated_game(
    game_id: str,
    recipe_path: Path,
    ontology_path: Path,
    render_som: bool = False,
    notify_url: str | None = "http://127.0.0.1:8000",
) -> dict[str, object]:
    """Validate subagent-authored Stage 3/4 files, solve layout, diff-sync ontology, and verify."""
    settings = get_settings()
    safe_id = validate_safe_id(game_id, field_name="game_id")
    folder = settings.queue_dir / "uploads" / safe_id
    folder.mkdir(parents=True, exist_ok=True)
    paths = CheckpointPaths.for_game(folder, safe_id)
    pdf_path = folder / f"{safe_id}.pdf"
    resolved_pdf = pdf_path if pdf_path.is_file() else None
    job_path = folder / f"{safe_id}.job.json"
    job_data: dict[str, object] = (
        json.loads(job_path.read_text(encoding="utf-8")) if job_path.is_file() else {}
    )

    ontology = GameOntologyBundle.model_validate_json(ontology_path.read_text(encoding="utf-8"))
    raw_recipe = GameRecipe.model_validate(
        sanitize_recipe_payload(json.loads(recipe_path.read_text(encoding="utf-8")))
    )
    sha_val = raw_recipe.official_pdf.pdf_sha256 or job_data.get("pdf_sha256")
    ref_val = raw_recipe.official_pdf.reference_filename or job_data.get("reference_filename")
    target_version = (
        "2.0.0"
        if raw_recipe.recipe_version.startswith("0.") or "draft" in raw_recipe.recipe_version
        else raw_recipe.recipe_version
    )
    raw_recipe = raw_recipe.model_copy(
        update={
            "recipe_version": target_version,
            "official_pdf": raw_recipe.official_pdf.model_copy(
                update={
                    "pdf_sha256": str(sha_val) if sha_val else None,
                    "reference_filename": str(ref_val) if ref_val else None,
                }
            ),
        }
    )
    catalog_data: dict[str, object] = (
        json.loads(paths.catalog_path.read_text(encoding="utf-8"))
        if paths.catalog_path.is_file()
        else {}
    )

    with_crops = apply_catalog_sub_crops(raw_recipe, catalog_data, resolved_pdf)
    solved = solve_recipe_layout(with_crops)
    errors = verify_recipe_and_ontology(solved, ontology, resolved_pdf)
    warnings = audit_recipe_completeness(solved, ontology)

    atomic_write_json(paths.ontology_path, ontology.model_dump_json(indent=2))
    atomic_write_json(paths.recipe_solved_path, solved.model_dump_json(indent=2))
    report_payload: dict[str, object] = {
        "game_id": safe_id,
        "verification_passed": len(errors) == 0,
        "verification_errors": errors,
        "completeness_warnings": warnings,
    }
    atomic_write_json(
        paths.report_path,
        json.dumps(report_payload, ensure_ascii=False, indent=2),
    )
    updated_job: dict[str, object] = {
        **job_data,
        "game_id": solved.game_id,
        "slug": solved.slug,
        "status": "calibrated",
        "title_ko": solved.title_ko,
        "title_en": solved.title_en,
        "recipe_version": solved.recipe_version,
        "verification_passed": len(errors) == 0,
        "verification_errors": errors,
    }
    atomic_write_json(job_path, json.dumps(updated_job, ensure_ascii=False, indent=2))

    if render_som and resolved_pdf is not None:
        engine = SpatialReflectionEngine()
        by_page: dict[int, list[NormalizedBBox]] = {}
        for ch in solved.chapters:
            for st in ch.steps:
                for ref in st.overlay_refs:
                    by_page.setdefault(ref.source_bbox.page_index, []).append(ref.source_bbox)
        for p_idx, boxes in by_page.items():
            engine.render_set_of_mark(resolved_pdf, p_idx, boxes, folder / "som")

    repo = build_graph_repository(settings)
    sync_stats = repo.sync_bundle(ontology)

    notified = False
    if notify_url:
        try:
            resp = httpx.post(
                f"{notify_url.rstrip('/')}/api/v1/internal/rulebooks/{safe_id}/complete",
                headers={"X-Internal-Token": settings.internal_api_token},
                timeout=3.0,
            )
            notified = resp.is_success
        except Exception:
            notified = False

    return {
        "game_id": safe_id,
        "verification_passed": len(errors) == 0,
        "verification_errors": errors,
        "sync_stats": sync_stats,
        "notified_live_api": notified,
    }


def cleanup_uploaded_game(game_id: str) -> dict[str, object]:
    """Purge a verification/test uploaded game from graph DB and `data/queue/uploads/`."""
    settings = get_settings()
    safe_id = validate_safe_id(game_id, field_name="game_id")
    if (settings.recipes_dir / f"{safe_id}.json").is_file():
        raise ValueError(f"Refusing to delete curated game '{safe_id}' in data/recipes/")

    repo = build_graph_repository(settings)
    deleted = repo.delete_game(safe_id)
    uploads_root = (settings.queue_dir / "uploads").resolve()
    target = (uploads_root / safe_id).resolve()
    removed_dir = False
    if target.is_relative_to(uploads_root) and target.is_dir():
        shutil.rmtree(target)
        removed_dir = True
    return {"game_id": safe_id, "removed_upload_dir": removed_dir, **deleted}


def main() -> None:
    parser = argparse.ArgumentParser(description="Subagent ingestion inspection, submit & cleanup.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("inspect")

    p_sub = sub.add_parser("submit")
    p_sub.add_argument("--game", required=True)
    p_sub.add_argument("--recipe", type=Path, required=True)
    p_sub.add_argument("--ontology", type=Path, required=True)
    p_sub.add_argument("--som", action="store_true")

    p_del = sub.add_parser("cleanup")
    p_del.add_argument("--game", required=True)

    args = parser.parse_args()
    if args.cmd == "inspect":
        print(json.dumps(inspect_uploads(), ensure_ascii=False, indent=2))
    elif args.cmd == "submit":
        res = submit_calibrated_game(args.game, args.recipe, args.ontology, render_som=args.som)
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif args.cmd == "cleanup":
        print(json.dumps(cleanup_uploaded_game(args.game), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
