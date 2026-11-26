import asyncio
import hashlib
import json
import logging
import re
import shutil
import time
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException, Request, status
from fastapi import Path as ApiPath

from app.agent.queue import atomic_write_json, validate_safe_id
from app.api.dependencies import AppContainer, ContainerDep
from app.ingestion.recipe_scaffolder import clean_rulebook_title
from app.ingestion.run_pipeline import CheckpointPaths, run_checkpoint_pipeline
from app.schemas.graph import GameOntologyBundle
from app.schemas.recipe import (
    GameRecipe,
    RulebookDeleteResponse,
    RulebookJobProgress,
    RulebookJobStatusResponse,
    RulebookResolveRequest,
    RulebookResolveResponse,
    RulebookUploadResponse,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/rulebooks", tags=["rulebooks"])
SafeGameId = Annotated[str, ApiPath(pattern=r"^[A-Za-z0-9_-]{1,128}$")]

_MAX_UPLOAD_BYTES = 50 * 1024 * 1024
_LANG_SUFFIX_RE = re.compile(
    r"(?:(?:_|-)+(?:ko|en|kr|de|ja|jp|fr|es|rulebook|rules|v\d+(?:_\d+)*))+$"
)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def _normalize_stem(raw: str) -> str:
    stem = Path(raw).stem.lower().strip()
    slug = _NON_ALNUM_RE.sub("_", stem).strip("_")
    cleaned = _LANG_SUFFIX_RE.sub("", slug).strip("_")
    return cleaned or slug


def _build_safe_game_id(filename: str, title_hint: str | None, pdf_sha256: str) -> str:
    base_raw = title_hint.strip() if title_hint and title_hint.strip() else Path(filename).stem
    base_slug = _NON_ALNUM_RE.sub("_", base_raw.lower()).strip("_")
    cleaned = _LANG_SUFFIX_RE.sub("", base_slug).strip("_") or base_slug
    head = (cleaned[:32] or "uploaded_game").strip("_")
    candidate = f"{head}_{pdf_sha256[:8]}"
    return validate_safe_id(candidate, field_name="game_id")


def match_existing_recipe(
    recipes: list[GameRecipe],
    *,
    filename: str,
    pdf_sha256: str | None = None,
    total_pages: int | None = None,
    title_hint: str | None = None,
) -> GameRecipe | None:
    """Match an uploaded PDF against pre-built curated recipes cleanly without false positives."""
    if pdf_sha256:
        for recipe in recipes:
            if recipe.official_pdf.pdf_sha256 and recipe.official_pdf.pdf_sha256 == pdf_sha256:
                return recipe

    file_norm = _normalize_stem(filename)
    hint_norm = _normalize_stem(title_hint) if title_hint and title_hint.strip() else ""

    for recipe in recipes:
        ref_norm = (
            _normalize_stem(recipe.official_pdf.reference_filename)
            if recipe.official_pdf.reference_filename
            else ""
        )
        candidates = {
            recipe.game_id.lower(),
            _normalize_stem(recipe.slug),
            _normalize_stem(recipe.title_en),
            ref_norm,
        }
        candidates.discard("")
        if file_norm in candidates or (hint_norm and hint_norm in candidates):
            expected_pages = recipe.official_pdf.total_pages
            if (
                total_pages is not None
                and expected_pages is not None
                and total_pages != expected_pages
            ):
                continue
            return recipe
        if title_hint and title_hint.strip():
            hint_lower = title_hint.strip().lower()
            if hint_lower in {recipe.title_ko.lower(), recipe.title_en.lower()}:
                return recipe
    return None


@router.post("/resolve", response_model=RulebookResolveResponse)
async def resolve_rulebook(
    request: Request,
    body: RulebookResolveRequest,
    container: ContainerDep,
) -> RulebookResolveResponse:
    """Check whether a pre-built PPT recipe already exists for the uploaded rulebook PDF."""
    client_host = request.client.host if request.client else "unknown"
    container.limiter.check_or_raise(
        key=f"resolve:{client_host}",
        limit=container.settings.rate_limit_lookup_per_minute,
    )
    matched = match_existing_recipe(
        container.recipes.list_recipes(),
        filename=body.filename,
        pdf_sha256=body.pdf_sha256,
        total_pages=body.total_pages,
        title_hint=body.title_hint,
    )
    if matched is not None:
        return RulebookResolveResponse(
            matched=True,
            game_id=matched.game_id,
            slug=matched.slug,
            title_ko=matched.title_ko,
            title_en=matched.title_en,
            estimated_wait_seconds=0,
        )
    return RulebookResolveResponse(matched=False, estimated_wait_seconds=30)


@router.post("/upload", response_model=RulebookUploadResponse)
async def upload_and_ingest_rulebook(
    request: Request,
    container: ContainerDep,
    x_rulebook_filename: Annotated[str | None, Header()] = "rulebook.pdf",
    x_pdf_sha256: Annotated[str | None, Header()] = None,
    x_title_hint: Annotated[str | None, Header()] = None,
) -> RulebookUploadResponse:
    """Resolve an uploaded PDF or run Stage 0..6 ingestion and hot-load into live catalog."""
    client_host = request.client.host if request.client else "unknown"
    container.limiter.check_or_raise(
        key=f"upload:{client_host}",
        limit=container.settings.rate_limit_qa_per_minute,
    )
    raw_bytes = await request.body()
    if not raw_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Empty PDF upload body",
        )
    if len(raw_bytes) > _MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Uploaded PDF exceeds 50MB limit",
        )
    if not raw_bytes.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid PDF header (expected %PDF-)",
        )

    filename = (x_rulebook_filename or "rulebook.pdf").strip() or "rulebook.pdf"
    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
    if x_pdf_sha256 and x_pdf_sha256.strip().lower() != sha256_hex:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provided X-Pdf-Sha256 does not match uploaded bytes",
        )

    matched = match_existing_recipe(
        container.recipes.list_recipes(),
        filename=filename,
        pdf_sha256=sha256_hex,
        title_hint=x_title_hint,
    )
    if matched is not None:
        return RulebookUploadResponse(
            cache_hit=True,
            game_id=matched.game_id,
            slug=matched.slug,
            title_ko=matched.title_ko,
            title_en=matched.title_en,
            recipe_version=matched.recipe_version,
            verification_passed=True,
        )

    game_id = _build_safe_game_id(filename, x_title_hint, sha256_hex)
    upload_dir = (container.settings.queue_dir / "uploads" / game_id).resolve()
    upload_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = upload_dir / f"{game_id}.pdf"
    await asyncio.to_thread(pdf_path.write_bytes, raw_bytes)

    resolved_title = clean_rulebook_title(
        x_title_hint.strip() if x_title_hint and x_title_hint.strip() else Path(filename).stem
    )
    report = await asyncio.to_thread(
        run_checkpoint_pipeline,
        game_id,
        pdf_path,
        upload_dir,
        max_pages=80,
        title_en=resolved_title,
    )

    paths = CheckpointPaths.for_game(upload_dir, game_id)
    solved_recipe = GameRecipe.model_validate_json(
        paths.recipe_solved_path.read_text(encoding="utf-8")
    )
    solved_recipe = solved_recipe.model_copy(
        update={
            "official_pdf": solved_recipe.official_pdf.model_copy(
                update={"pdf_sha256": sha256_hex, "reference_filename": Path(filename).name}
            )
        }
    )
    atomic_write_json(paths.recipe_solved_path, solved_recipe.model_dump_json(indent=2))

    job_payload: dict[str, object] = {
        "game_id": solved_recipe.game_id,
        "slug": solved_recipe.slug,
        "status": "awaiting_subagent",
        "pdf_sha256": sha256_hex,
        "reference_filename": Path(filename).name,
        "title_ko": solved_recipe.title_ko,
        "title_en": solved_recipe.title_en,
        "recipe_version": solved_recipe.recipe_version,
        "verification_passed": False,
        "verification_errors": list(report.get("verification_errors", [])),
    }
    await asyncio.to_thread(
        atomic_write_json,
        _job_file(upload_dir, game_id),
        json.dumps(job_payload, ensure_ascii=False, indent=2),
    )

    return RulebookUploadResponse(
        cache_hit=False,
        status="awaiting_subagent",
        status_url=f"/api/v1/rulebooks/jobs/{solved_recipe.game_id}",
        game_id=solved_recipe.game_id,
        slug=solved_recipe.slug,
        title_ko=solved_recipe.title_ko,
        title_en=solved_recipe.title_en,
        recipe_version=solved_recipe.recipe_version,
        verification_passed=False,
    )


def _load_agy_metrics(uploads_root: Path) -> tuple[float | None, int]:
    metrics_path = uploads_root / "_metrics.json"
    if not metrics_path.is_file():
        return None, 0
    try:
        items = json.loads(metrics_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, 0
    if not isinstance(items, list):
        return None, 0
    durations = [
        float(it["duration_seconds"])
        for it in items
        if isinstance(it, dict)
        and it.get("mode") == "agy_cli"
        and isinstance(it.get("duration_seconds"), (int, float))
    ]
    if not durations:
        return None, 0
    return round(sum(durations) / len(durations), 1), len(durations)


def _read_progress_raw(upload_dir: Path, safe_id: str) -> dict[str, object]:
    progress_path = upload_dir / f"{safe_id}.progress.json"
    if not progress_path.is_file():
        return {}
    try:
        loaded = json.loads(progress_path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _build_live_progress(
    *,
    upload_dir: Path,
    safe_id: str,
    status_val: str,
    job_path: Path,
    paths: CheckpointPaths,
) -> RulebookJobProgress:
    now = time.time()
    progress_path = upload_dir / f"{safe_id}.progress.json"
    raw = _read_progress_raw(upload_dir, safe_id)

    started_raw = raw.get("started_at")
    started_at = (
        float(started_raw)
        if isinstance(started_raw, (int, float))
        else (job_path.stat().st_mtime if job_path.is_file() else now)
    )
    updated_raw = raw.get("updated_at")
    updated_at = (
        float(updated_raw)
        if isinstance(updated_raw, (int, float))
        else (progress_path.stat().st_mtime if progress_path.is_file() else started_at)
    )
    is_calibrated = status_val == "calibrated"
    elapsed_end = updated_at if is_calibrated else now
    elapsed_seconds = round(max(0.0, elapsed_end - started_at), 1)
    heartbeat_age = round(max(0.0, now - updated_at), 1)
    is_alive = status_val == "calibrating" and heartbeat_age <= 45.0

    workdir = upload_dir / "_subagent_work"
    pages_dir = workdir / "pages"
    som_dir = upload_dir / "som"
    total_pages_raw = raw.get("total_pages")
    total_pages = int(total_pages_raw) if isinstance(total_pages_raw, int) else None

    avg_duration, sample_count = _load_agy_metrics(upload_dir.parent)
    estimated_total = (
        avg_duration
        if avg_duration is not None
        else (round(90.0 + total_pages * 6.0, 1) if total_pages else 240.0)
    )

    events_raw = raw.get("last_events")
    last_events = [str(item) for item in events_raw] if isinstance(events_raw, list) else []
    turn_raw = raw.get("current_turn")
    current_turn = int(turn_raw) if isinstance(turn_raw, int) else None

    artifacts_ready = {
        "full_text": (workdir / "full_text.txt").is_file(),
        "page_pngs": pages_dir.is_dir() and any(pages_dir.glob("p*.png")),
        "ontology_updated": is_calibrated
        or (paths.ontology_path.is_file() and paths.ontology_path.stat().st_mtime > started_at + 3),
        "recipe_updated": is_calibrated
        or (
            paths.recipe_raw_path.is_file()
            and paths.recipe_raw_path.stat().st_mtime > started_at + 3
        ),
        "som_rendered": som_dir.is_dir() and any(som_dir.glob("*.png")),
    }
    default_msg_ko = "검수 및 생성 완료" if is_calibrated else "서브에이전트 검수 진행 중입니다."
    default_msg_en = (
        "Calibration complete." if is_calibrated else "Subagent calibration in progress."
    )
    return RulebookJobProgress(
        stage=str(raw.get("stage") or status_val),
        message_ko=str(raw.get("message_ko") or default_msg_ko),
        message_en=str(raw.get("message_en") or default_msg_en),
        started_at=started_at,
        updated_at=updated_at,
        elapsed_seconds=elapsed_seconds,
        heartbeat_age_seconds=heartbeat_age,
        is_alive=is_alive,
        estimated_total_seconds=estimated_total,
        avg_duration_seconds=avg_duration,
        sample_count=sample_count,
        total_pages=total_pages,
        current_turn=current_turn,
        last_events=last_events[-6:],
        artifacts_ready=artifacts_ready,
    )


def _job_file(upload_dir: Path, safe_id: str) -> Path:
    return upload_dir / f"{safe_id}.job.json"


def _is_calibrated_recipe(recipe: GameRecipe, job_data: dict[str, object]) -> bool:
    if job_data.get("status") == "calibrated":
        return True
    ver = recipe.recipe_version.strip().lower()
    return not ver.startswith("0.") and "draft" not in ver


async def promote_calibrated_upload(
    container: AppContainer,
    safe_id: str,
) -> RulebookJobStatusResponse:
    """Promote a calibrated subagent upload into runtime catalog + graph repository."""
    upload_dir = (container.settings.queue_dir / "uploads" / safe_id).resolve()
    paths = CheckpointPaths.for_game(upload_dir, safe_id)
    job_path = _job_file(upload_dir, safe_id)

    existing = container.recipes.get(safe_id)
    if existing is not None:
        return RulebookJobStatusResponse(
            game_id=existing.game_id,
            slug=existing.slug,
            status="calibrated",
            title_ko=existing.title_ko,
            title_en=existing.title_en,
            recipe_version=existing.recipe_version,
            verification_passed=True,
            verification_errors=[],
            progress=(
                _build_live_progress(
                    upload_dir=upload_dir,
                    safe_id=safe_id,
                    status_val="calibrated",
                    job_path=job_path,
                    paths=paths,
                )
                if upload_dir.is_dir()
                else None
            ),
        )

    if not upload_dir.is_dir():
        return RulebookJobStatusResponse(
            game_id=safe_id,
            slug=safe_id.replace("_", "-"),
            status="not_found",
        )

    job_data: dict[str, object] = (
        json.loads(await asyncio.to_thread(job_path.read_text, "utf-8"))
        if job_path.is_file()
        else {}
    )
    report_data: dict[str, object] = (
        json.loads(await asyncio.to_thread(paths.report_path.read_text, "utf-8"))
        if paths.report_path.is_file()
        else {}
    )
    progress_raw = _read_progress_raw(upload_dir, safe_id)
    progress_stage = str(progress_raw.get("stage") or "")
    subagent_in_progress = job_data.get("status") != "calibrated" and progress_stage in {
        "preparing_subagent",
        "running_subagent",
        "finalizing",
    }

    if (
        not subagent_in_progress
        and paths.recipe_solved_path.is_file()
        and paths.ontology_path.is_file()
    ):
        solved_recipe = GameRecipe.model_validate_json(
            await asyncio.to_thread(paths.recipe_solved_path.read_text, "utf-8")
        )
        if _is_calibrated_recipe(solved_recipe, job_data):
            sha_val = solved_recipe.official_pdf.pdf_sha256 or job_data.get("pdf_sha256")
            ref_val = solved_recipe.official_pdf.reference_filename or job_data.get(
                "reference_filename"
            )
            solved_recipe = solved_recipe.model_copy(
                update={
                    "official_pdf": solved_recipe.official_pdf.model_copy(
                        update={
                            "pdf_sha256": str(sha_val) if sha_val else None,
                            "reference_filename": str(ref_val) if ref_val else None,
                        }
                    )
                }
            )
            ontology = GameOntologyBundle.model_validate_json(
                await asyncio.to_thread(paths.ontology_path.read_text, "utf-8")
            )
            container.recipes.register_runtime_recipe(solved_recipe)
            await asyncio.to_thread(container.graph_repo.sync_bundle, ontology)

            errs_raw = report_data.get(
                "verification_errors", job_data.get("verification_errors", [])
            )
            errors = [str(item) for item in errs_raw] if isinstance(errs_raw, list) else []
            verified = bool(
                report_data.get("verification_passed", job_data.get("verification_passed", True))
            )
            updated_job = {
                **job_data,
                "game_id": solved_recipe.game_id,
                "slug": solved_recipe.slug,
                "status": "calibrated",
                "title_ko": solved_recipe.title_ko,
                "title_en": solved_recipe.title_en,
                "recipe_version": solved_recipe.recipe_version,
                "verification_passed": verified,
                "verification_errors": errors,
            }
            await asyncio.to_thread(
                atomic_write_json,
                job_path,
                json.dumps(updated_job, ensure_ascii=False, indent=2),
            )
            return RulebookJobStatusResponse(
                game_id=solved_recipe.game_id,
                slug=solved_recipe.slug,
                status="calibrated",
                title_ko=solved_recipe.title_ko,
                title_en=solved_recipe.title_en,
                recipe_version=solved_recipe.recipe_version,
                verification_passed=verified,
                verification_errors=errors,
                progress=_build_live_progress(
                    upload_dir=upload_dir,
                    safe_id=safe_id,
                    status_val="calibrated",
                    job_path=job_path,
                    paths=paths,
                ),
            )

    raw_errs = report_data.get("verification_errors", [])
    pending_errors = [str(item) for item in raw_errs] if isinstance(raw_errs, list) else []
    title_ko = job_data.get("title_ko")
    title_en = job_data.get("title_en")
    recipe_ver = job_data.get("recipe_version")
    pending_status: Literal["awaiting_subagent", "calibrating"] = (
        "calibrating" if job_data.get("status") == "calibrating" else "awaiting_subagent"
    )
    return RulebookJobStatusResponse(
        game_id=safe_id,
        slug=str(job_data.get("slug") or safe_id.replace("_", "-")),
        status=pending_status,
        title_ko=str(title_ko) if title_ko else None,
        title_en=str(title_en) if title_en else None,
        recipe_version=str(recipe_ver) if recipe_ver else None,
        verification_passed=False,
        verification_errors=pending_errors,
        progress=_build_live_progress(
            upload_dir=upload_dir,
            safe_id=safe_id,
            status_val=pending_status,
            job_path=job_path,
            paths=paths,
        ),
    )


@router.get("/jobs", response_model=list[RulebookJobStatusResponse])
async def list_rulebook_jobs(
    container: ContainerDep,
) -> list[RulebookJobStatusResponse]:
    """List active and recent PDF upload jobs with live subagent heartbeat telemetry."""
    uploads_root = (container.settings.queue_dir / "uploads").resolve()
    if not uploads_root.is_dir():
        return []

    items: list[RulebookJobStatusResponse] = []
    for folder in sorted(uploads_root.iterdir()):
        if not folder.is_dir() or folder.name.startswith("."):
            continue
        safe_id = folder.name
        if not (folder / f"{safe_id}.job.json").is_file():
            continue
        try:
            validate_safe_id(safe_id, field_name="game_id")
            status_item = await promote_calibrated_upload(container, safe_id)
        except Exception as exc:
            logger.warning("Skipping unreadable upload job %s: %s", safe_id, exc)
            continue
        if status_item.status != "not_found":
            items.append(status_item)

    status_rank = {"calibrating": 0, "awaiting_subagent": 1, "calibrated": 2}
    items.sort(
        key=lambda item: (
            status_rank.get(item.status, 3),
            -(item.progress.updated_at if item.progress and item.progress.updated_at else 0.0),
        )
    )
    return items[:10]


@router.get("/jobs/{game_id}", response_model=RulebookJobStatusResponse)
async def get_rulebook_job_status(
    game_id: SafeGameId,
    container: ContainerDep,
) -> RulebookJobStatusResponse:
    """Poll whether a newly uploaded rulebook has finished subagent calibration."""
    safe_id = validate_safe_id(game_id, field_name="game_id")
    result = await promote_calibrated_upload(container, safe_id)
    if result.status == "not_found":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No upload job found for game_id='{safe_id}'",
        )
    return result


@router.delete("/{game_id}", response_model=RulebookDeleteResponse)
async def delete_uploaded_rulebook_game(
    game_id: SafeGameId,
    container: ContainerDep,
) -> RulebookDeleteResponse:
    """Purge a dynamically uploaded/verification game from catalog, ontology, cache, and queue."""
    safe_id = validate_safe_id(game_id, field_name="game_id")
    if container.recipes.is_curated_file(safe_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot delete curated recipe '{safe_id}' via runtime cleanup API",
        )

    removed_recipe = container.recipes.remove_runtime_recipe(safe_id)
    deleted_stats = await asyncio.to_thread(container.graph_repo.delete_game, safe_id)

    uploads_root = (container.settings.queue_dir / "uploads").resolve()
    target_dir = (uploads_root / safe_id).resolve()
    removed_dir = False
    if target_dir.is_relative_to(uploads_root) and target_dir.is_dir():
        await asyncio.to_thread(shutil.rmtree, target_dir)
        removed_dir = True

    deleted_any = removed_recipe or deleted_stats.get("deleted_nodes", 0) > 0 or removed_dir
    if not deleted_any:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No uploaded game found for game_id='{safe_id}'",
        )

    return RulebookDeleteResponse(
        deleted=True,
        game_id=safe_id,
        deleted_nodes=deleted_stats.get("deleted_nodes", 0),
        deleted_edges=deleted_stats.get("deleted_edges", 0),
        deleted_cache=deleted_stats.get("deleted_cache", 0),
        removed_upload_dir=removed_dir,
    )
