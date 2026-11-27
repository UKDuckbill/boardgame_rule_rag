import asyncio
import hashlib
import json
import logging
import re
import shutil
import time
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import unquote

from fastapi import APIRouter, Header, HTTPException, Request, status
from fastapi import Path as ApiPath

from app.agent.queue import atomic_write_json, validate_safe_id
from app.api.dependencies import (
    AppContainer,
    AuthenticatedUserDep,
    ContainerDep,
    OptionalUserDep,
)
from app.core.accounts import QuotaExceededError, resolve_limits_and_ads
from app.ingestion.expansion_merger import merge_expansions, run_expansion_patch_pipeline
from app.ingestion.recipe_scaffolder import clean_rulebook_title
from app.ingestion.run_pipeline import CheckpointPaths, run_checkpoint_pipeline
from app.schemas.auth import UserProfile
from app.schemas.graph import GameOntologyBundle
from app.schemas.recipe import (
    DuplicateCandidate,
    ExpansionKind,
    ExpansionPatch,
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


def _extract_front_page_text(raw_bytes: bytes, max_pages: int = 2) -> str:
    """Quickly extract first 1~2 pages of text in-memory for zero-LLM duplicate detection."""
    try:
        import pymupdf

        with pymupdf.open(stream=raw_bytes, filetype="pdf") as doc:
            pages = [doc[idx].get_text("text") for idx in range(min(max_pages, len(doc)))]
            return "\n".join(pages)
    except Exception:
        return ""


def find_duplicate_candidates(
    recipes: list[GameRecipe],
    *,
    filename: str,
    title_hint: str | None = None,
    front_text: str = "",
) -> list[DuplicateCandidate]:
    """Detect likely duplicate games via filename, hint, or front-page text before LLM spend."""
    file_norm = _normalize_stem(filename)
    hint_norm = _normalize_stem(title_hint) if title_hint and title_hint.strip() else ""
    hint_raw = (title_hint or "").strip().lower()
    front_lower = front_text.lower()

    matches: list[DuplicateCandidate] = []
    for recipe in recipes:
        reason: str | None = None
        ref_norm = (
            _normalize_stem(recipe.official_pdf.reference_filename)
            if recipe.official_pdf.reference_filename
            else ""
        )
        slug_norm = _normalize_stem(recipe.slug)
        en_norm = _normalize_stem(recipe.title_en)
        ko_lower = recipe.title_ko.strip().lower()
        en_lower = recipe.title_en.strip().lower()
        alias_lowers = {n.text.strip().lower() for n in recipe.names if n.text.strip()}

        if file_norm and file_norm in {recipe.game_id.lower(), slug_norm, en_norm, ref_norm}:
            reason = "filename"
        elif hint_norm and (
            hint_norm in {recipe.game_id.lower(), slug_norm, en_norm, ref_norm}
            or hint_raw in {ko_lower, en_lower, *alias_lowers}
        ):
            reason = "title_hint"
        elif front_lower:
            significant_names = [
                candidate
                for candidate in (ko_lower, en_lower, *alias_lowers)
                if len(candidate) >= 3
            ]
            if any(name in front_lower for name in significant_names):
                reason = "front_page_text"

        if reason is not None:
            matches.append(
                DuplicateCandidate(
                    game_id=recipe.game_id,
                    slug=recipe.slug,
                    title_ko=recipe.title_ko,
                    title_en=recipe.title_en,
                    edition=recipe.edition,
                    publisher=recipe.official_pdf.publisher,
                    match_reason=reason,
                )
            )
    return matches[:5]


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
    user: AuthenticatedUserDep,
    x_rulebook_filename: Annotated[str | None, Header()] = "rulebook.pdf",
    x_pdf_sha256: Annotated[str | None, Header()] = None,
    x_title_hint: Annotated[str | None, Header()] = None,
    x_allow_duplicate: Annotated[str | None, Header()] = None,
    x_upload_mode: Annotated[str | None, Header()] = None,
    x_base_game_id: Annotated[str | None, Header()] = None,
    x_expansion_kind: Annotated[str | None, Header()] = None,
) -> RulebookUploadResponse:
    """Resolve PDF, detect duplicates before LLM tokens, and queue prioritized upload."""
    client_host = request.client.host if request.client else "unknown"
    container.limiter.check_or_raise(
        key=f"upload:{client_host}",
        limit=container.settings.rate_limit_qa_per_minute,
    )
    raw_bytes = await request.body()
    if not raw_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_FILE",
                "reason": "empty",
                "message": "비어 있는 PDF 파일입니다.",
                "message_en": "Empty PDF upload body.",
            },
        )
    if len(raw_bytes) > _MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail={
                "code": "INVALID_FILE",
                "reason": "too_large",
                "message": "파일이 너무 커요 (최대 50MB).",
                "message_en": "Uploaded PDF exceeds 50MB limit.",
            },
        )
    if not raw_bytes.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_FILE",
                "reason": "invalid_header",
                "message": "올바른 PDF 형식이 아닙니다.",
                "message_en": "Invalid PDF header (expected %PDF-).",
            },
        )

    filename = (unquote(x_rulebook_filename or "rulebook.pdf")).strip() or "rulebook.pdf"
    decoded_title_hint = unquote(x_title_hint).strip() if x_title_hint else None
    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
    if x_pdf_sha256 and x_pdf_sha256.strip().lower() != sha256_hex:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_FILE",
                "reason": "checksum_mismatch",
                "message": "파일이 전송 중 손상되었습니다. 다시 선택해 주세요.",
                "message_en": "Provided X-Pdf-Sha256 does not match uploaded bytes.",
            },
        )

    def _validate_pdf_bytes() -> str | None:
        import pymupdf

        try:
            with pymupdf.open(stream=raw_bytes, filetype="pdf") as doc:
                if getattr(doc, "is_encrypted", False) or getattr(doc, "needs_pass", False):
                    return "encrypted"
                if len(doc) == 0:
                    return "corrupted"
                extracted = sum(
                    len(doc[idx].get_text("text").strip())
                    for idx in range(min(10, len(doc)))
                )
                if extracted < 10:
                    return "no_text"
        except Exception:
            return "corrupted"
        return None

    invalid_reason = await asyncio.to_thread(_validate_pdf_bytes)
    if invalid_reason is not None:
        reason_messages = {
            "encrypted": (
                "암호가 걸려 있는 PDF는 읽을 수 없습니다. 암호를 해제한 뒤 다시 올려 주세요.",
                "Encrypted PDFs cannot be processed. Remove the password and try again.",
            ),
            "no_text": (
                "글자를 읽을 수 없는 PDF입니다. 텍스트가 포함된 룰북 PDF를 올려 주세요.",
                "No extractable text found in this PDF. Upload a text-searchable rulebook PDF.",
            ),
            "corrupted": (
                "PDF 파일이 손상되어 열 수 없습니다. 다른 PDF 파일로 다시 시도해 주세요.",
                "This PDF appears corrupted and cannot be opened.",
            ),
        }
        msg_ko, msg_en = reason_messages[invalid_reason]
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_FILE",
                "reason": invalid_reason,
                "message": msg_ko,
                "message_en": msg_en,
            },
        )

    all_recipes = container.recipes.list_recipes()
    allow_duplicate = (x_allow_duplicate or "").strip().lower() == "true"

    # Exact SHA-256 match guarantees identical PDF file -> instant zero-cost entry
    exact_sha_match = next(
        (
            r
            for r in all_recipes
            if r.official_pdf.pdf_sha256 and r.official_pdf.pdf_sha256.lower() == sha256_hex
        ),
        None,
    )
    if exact_sha_match is not None and not allow_duplicate:
        return RulebookUploadResponse(
            cache_hit=True,
            game_id=exact_sha_match.game_id,
            slug=exact_sha_match.slug,
            title_ko=exact_sha_match.title_ko,
            title_en=exact_sha_match.title_en,
            recipe_version=exact_sha_match.recipe_version,
            verification_passed=True,
            pdf_sha256=sha256_hex,
        )

    upload_mode = (x_upload_mode or "base").strip().lower()
    if upload_mode not in {"base", "expansion"}:
        upload_mode = "base"
    raw_base_gid = unquote(x_base_game_id).strip() if x_base_game_id else None
    raw_exp_kind = (x_expansion_kind or "expansion").strip().lower()
    exp_kind: ExpansionKind = (
        raw_exp_kind  # type: ignore[assignment]
        if raw_exp_kind in {"expansion", "promo", "edition"}
        else "expansion"
    )

    if upload_mode == "expansion":
        if not raw_base_gid:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "code": "INVALID_EXPANSION_BASE",
                    "message": "확장 룰북 업로드는 본판 게임 선택이 필요합니다.",
                    "message_en": "Base game_id is required for expansion upload mode.",
                },
            )
        safe_base_gid = validate_safe_id(raw_base_gid, field_name="base_game_id")
        base_recipe = container.recipes.get(safe_base_gid)
        if base_recipe is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Unknown base game_id='{safe_base_gid}'",
            )
        expansion_id = _build_safe_game_id(filename, decoded_title_hint, sha256_hex)
        if expansion_id == safe_base_gid:
            expansion_id = f"{safe_base_gid}_{sha256_hex[:6]}"
        try:
            await asyncio.to_thread(
                container.accounts.reserve_quota,
                user_id=user.user_id,
                kind="upload",
                resource_id=expansion_id,
            )
        except QuotaExceededError as exc:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail={
                    "code": "QUOTA_EXCEEDED",
                    "kind": "upload",
                    "limit": exc.limit,
                    "kst_date": exc.kst_date.isoformat(),
                    "message": f"오늘 룰북 업로드 횟수({exc.limit}회)를 모두 사용했어요.",
                    "message_en": f"Daily upload limit ({exc.limit}) reached.",
                },
            ) from exc

        upload_dir = (container.settings.queue_dir / "uploads" / expansion_id).resolve()
        upload_dir.mkdir(parents=True, exist_ok=True)
        pdf_path = upload_dir / f"{expansion_id}.pdf"
        await asyncio.to_thread(pdf_path.write_bytes, raw_bytes)

        resolved_title = clean_rulebook_title(
            decoded_title_hint if decoded_title_hint else Path(filename).stem
        )
        ont_path = container.settings.ontology_dir / f"{safe_base_gid}.json"
        base_ontology = (
            GameOntologyBundle.model_validate_json(ont_path.read_text(encoding="utf-8"))
            if ont_path.is_file()
            else container.graph_repo.export_game_bundle(safe_base_gid)
        )
        try:
            exp_report = await asyncio.to_thread(
                run_expansion_patch_pipeline,
                base_recipe=base_recipe,
                base_ontology=base_ontology,
                expansion_id=expansion_id,
                kind=exp_kind,
                title_ko=resolved_title,
                title_en=resolved_title,
                pdf_path=pdf_path,
                stage_dir=upload_dir,
                pdf_sha256=sha256_hex,
                reference_filename=Path(filename).name,
                max_pages=80,
                settings=container.settings,
            )
            patch_obj = exp_report["patch"]
            if not isinstance(patch_obj, ExpansionPatch):
                raise TypeError("Expected ExpansionPatch from expansion pipeline")
            exp_verified = bool(exp_report.get("verification_passed"))
            auto_publish_exp = (
                bool((container.settings.anthropic_api_key or "").strip()) and exp_verified
            )
            _, _, _, upload_priority, _ = resolve_limits_and_ads(
                user, settings=container.settings
            )
            exp_job_status: Literal["calibrated", "awaiting_subagent"] = (
                "calibrated" if auto_publish_exp else "awaiting_subagent"
            )
            exp_job_payload: dict[str, object] = {
                "mode": "expansion",
                "base_game_id": safe_base_gid,
                "expansion_kind": patch_obj.kind,
                "game_id": patch_obj.expansion_id,
                "slug": base_recipe.slug,
                "status": exp_job_status,
                "pdf_sha256": sha256_hex,
                "reference_filename": Path(filename).name,
                "title_ko": patch_obj.title_ko,
                "title_en": patch_obj.title_en or patch_obj.title_ko,
                "recipe_version": patch_obj.patch_version,
                "verification_passed": auto_publish_exp,
                "verification_errors": list(exp_report.get("verification_errors", [])),  # type: ignore[arg-type]
                "priority": upload_priority,
                "created_at": time.time(),
                "user_id": user.user_id,
            }
            if auto_publish_exp:
                published_patch = patch_obj.model_copy(update={"status": "ready"})
                await asyncio.to_thread(container.recipes.save_patch, published_patch)
                await asyncio.to_thread(
                    container.accounts.commit_reservation,
                    kind="upload",
                    resource_id=expansion_id,
                )
                if container.semantic_cache is not None:
                    await asyncio.to_thread(
                        container.semantic_cache.invalidate_game,
                        safe_base_gid,
                        patch_obj.expansion_id,
                    )
            await asyncio.to_thread(
                atomic_write_json,
                _job_file(upload_dir, expansion_id),
                json.dumps(exp_job_payload, ensure_ascii=False, indent=2),
            )
            return RulebookUploadResponse(
                cache_hit=False,
                status=exp_job_status,
                status_url=f"/api/v1/rulebooks/jobs/{patch_obj.expansion_id}",
                game_id=patch_obj.expansion_id,
                slug=base_recipe.slug,
                title_ko=patch_obj.title_ko,
                title_en=patch_obj.title_en or patch_obj.title_ko,
                recipe_version=patch_obj.patch_version,
                verification_passed=auto_publish_exp,
                pdf_sha256=sha256_hex,
                mode="expansion",
                base_game_id=safe_base_gid,
                expansion_kind=patch_obj.kind,
            )
        except Exception as exc:
            logger.exception("Expansion ingestion failed for expansion_id=%s", expansion_id)
            await asyncio.to_thread(
                container.accounts.refund_reservation,
                kind="upload",
                resource_id=expansion_id,
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail={
                    "code": "SYSTEM_ERROR",
                    "refunded": True,
                    "message": (
                        "처리 중 일시적인 오류가 발생했어요. 업로드 횟수는 차감되지 않았습니다."
                    ),
                    "message_en": "Temporary error during expansion ingestion. Quota refunded.",
                },
            ) from exc

    if not allow_duplicate:
        front_text = await asyncio.to_thread(_extract_front_page_text, raw_bytes)
        duplicates = find_duplicate_candidates(
            all_recipes,
            filename=filename,
            title_hint=decoded_title_hint,
            front_text=front_text,
        )
        if duplicates:
            primary = duplicates[0]
            return RulebookUploadResponse(
                cache_hit=False,
                status="duplicate_confirm",
                game_id=primary.game_id,
                slug=primary.slug,
                title_ko=primary.title_ko,
                title_en=primary.title_en,
                recipe_version="0.0.0",
                verification_passed=False,
                pdf_sha256=sha256_hex,
                duplicate_candidates=duplicates,
            )

    game_id = _build_safe_game_id(filename, decoded_title_hint, sha256_hex)
    try:
        await asyncio.to_thread(
            container.accounts.reserve_quota,
            user_id=user.user_id,
            kind="upload",
            resource_id=game_id,
        )
    except QuotaExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": "QUOTA_EXCEEDED",
                "kind": "upload",
                "limit": exc.limit,
                "kst_date": exc.kst_date.isoformat(),
                "message": f"오늘 룰북 업로드 횟수({exc.limit}회)를 모두 사용했어요.",
                "message_en": f"Daily upload limit ({exc.limit}) reached.",
            },
        ) from exc

    upload_dir = (container.settings.queue_dir / "uploads" / game_id).resolve()
    upload_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = upload_dir / f"{game_id}.pdf"
    await asyncio.to_thread(pdf_path.write_bytes, raw_bytes)

    resolved_title = clean_rulebook_title(
        decoded_title_hint
        if decoded_title_hint
        else Path(filename).stem
    )
    try:
        report = await asyncio.to_thread(
            run_checkpoint_pipeline,
            game_id,
            pdf_path,
            upload_dir,
            max_pages=80,
            title_en=resolved_title,
            settings=container.settings,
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

        _, _, _, upload_priority, _ = resolve_limits_and_ads(
            user, settings=container.settings
        )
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
            "priority": upload_priority,
            "created_at": time.time(),
            "user_id": user.user_id,
        }
        await asyncio.to_thread(
            atomic_write_json,
            _job_file(upload_dir, game_id),
            json.dumps(job_payload, ensure_ascii=False, indent=2),
        )
    except Exception as exc:
        logger.exception("Rulebook ingestion failed for game_id=%s", game_id)
        await asyncio.to_thread(
            container.accounts.refund_reservation,
            kind="upload",
            resource_id=game_id,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "code": "SYSTEM_ERROR",
                "refunded": True,
                "message": "처리 중 일시적인 오류가 발생했어요. 업로드 횟수는 차감되지 않았습니다.",
                "message_en": "Temporary error during ingestion. Upload quota was not deducted.",
            },
        ) from exc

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
        pdf_sha256=sha256_hex,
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


def _compute_queue_position(uploads_root: Path, safe_id: str) -> tuple[int | None, int | None]:
    """Return (1-based priority queue rank, estimated wait minutes = rank * 5) if pending."""
    if not uploads_root.is_dir():
        return None, None
    ranked: list[tuple[int, float, str]] = []
    for folder in sorted(uploads_root.iterdir()):
        if not folder.is_dir() or folder.name.startswith("."):
            continue
        job_path = folder / f"{folder.name}.job.json"
        if not job_path.is_file():
            continue
        try:
            data = json.loads(job_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if data.get("status") in {"awaiting_subagent", "calibrating"}:
            prio = int(data.get("priority") or 0)
            created_at = float(data.get("created_at") or folder.stat().st_mtime)
            ranked.append((-prio, created_at, folder.name))
    ranked.sort()
    for idx, (_, _, gid) in enumerate(ranked, start=1):
        if gid == safe_id:
            return idx, idx * 5
    return None, None


def restore_calibrated_uploads_sync(container: AppContainer) -> int:
    """Reload already-calibrated uploaded games on startup so restarts don't drop them."""
    uploads_root = (container.settings.queue_dir / "uploads").resolve()
    if not uploads_root.is_dir():
        return 0
    restored = 0
    for folder in sorted(uploads_root.iterdir()):
        if not folder.is_dir() or folder.name.startswith("."):
            continue
        safe_id = folder.name
        try:
            validate_safe_id(safe_id, field_name="game_id")
        except ValueError:
            continue
        if container.recipes.get(safe_id) is not None:
            continue
        job_path = _job_file(folder, safe_id)
        if not job_path.is_file():
            continue
        try:
            job_data = json.loads(job_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if job_data.get("status") != "calibrated":
            continue
        if job_data.get("mode") == "expansion":
            patch_path = folder / f"{safe_id}.expansion_patch.json"
            if patch_path.is_file():
                try:
                    patch = ExpansionPatch.model_validate_json(
                        patch_path.read_text(encoding="utf-8")
                    )
                    container.recipes.register_runtime_patch(patch)
                    restored += 1
                except Exception as exc:
                    logger.warning("Failed to restore expansion patch %s: %s", safe_id, exc)
            continue
        paths = CheckpointPaths.for_game(folder, safe_id)
        if not paths.recipe_solved_path.is_file() or not paths.ontology_path.is_file():
            continue
        try:
            recipe = GameRecipe.model_validate_json(
                paths.recipe_solved_path.read_text(encoding="utf-8")
            )
            ontology = GameOntologyBundle.model_validate_json(
                paths.ontology_path.read_text(encoding="utf-8")
            )
            container.recipes.register_runtime_recipe(recipe)
            container.graph_repo.sync_bundle(ontology)
            restored += 1
        except Exception as exc:
            logger.warning("Failed to restore calibrated upload %s: %s", safe_id, exc)
    return restored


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

    if job_data.get("mode") == "expansion":
        base_gid = str(job_data.get("base_game_id") or "")
        base_recipe = container.recipes.get(base_gid) if base_gid else None
        patch_path = upload_dir / f"{safe_id}.expansion_patch.json"
        if not subagent_in_progress and base_recipe is not None and patch_path.is_file():
            patch = ExpansionPatch.model_validate_json(
                await asyncio.to_thread(patch_path.read_text, "utf-8")
            )
            patch_ver = patch.patch_version.strip().lower()
            is_calibrated_patch = job_data.get("status") == "calibrated" or (
                not patch_ver.startswith("0.") and "draft" not in patch_ver
            )
            if is_calibrated_patch:
                ont_file = container.settings.ontology_dir / f"{base_gid}.json"
                base_ont = (
                    GameOntologyBundle.model_validate_json(
                        await asyncio.to_thread(ont_file.read_text, "utf-8")
                    )
                    if ont_file.is_file()
                    else await asyncio.to_thread(container.graph_repo.export_game_bundle, base_gid)
                )
                merge_res = merge_expansions(base_recipe, base_ont, [patch], verify=True)
                if not merge_res.ok:
                    await asyncio.to_thread(
                        container.accounts.refund_reservation,
                        kind="upload",
                        resource_id=safe_id,
                    )
                    failed_job = {
                        **job_data,
                        "status": "failed",
                        "recipe_version": patch.patch_version,
                        "verification_passed": False,
                        "verification_errors": merge_res.errors,
                    }
                    await asyncio.to_thread(
                        atomic_write_json,
                        job_path,
                        json.dumps(failed_job, ensure_ascii=False, indent=2),
                    )
                    return RulebookJobStatusResponse(
                        game_id=safe_id,
                        slug=base_recipe.slug,
                        status="failed",
                        title_ko=patch.title_ko,
                        title_en=patch.title_en or patch.title_ko,
                        recipe_version=patch.patch_version,
                        verification_passed=False,
                        verification_errors=merge_res.errors,
                        mode="expansion",
                        base_game_id=base_gid,
                        expansion_kind=patch.kind,
                        progress=_build_live_progress(
                            upload_dir=upload_dir,
                            safe_id=safe_id,
                            status_val="failed",
                            job_path=job_path,
                            paths=paths,
                        ),
                    )

                published_patch = patch.model_copy(update={"status": "ready"})
                await asyncio.to_thread(container.recipes.save_patch, published_patch)
                await asyncio.to_thread(
                    container.accounts.commit_reservation,
                    kind="upload",
                    resource_id=safe_id,
                )
                if container.semantic_cache is not None:
                    await asyncio.to_thread(
                        container.semantic_cache.invalidate_game,
                        base_gid,
                        patch.expansion_id,
                    )
                updated_job = {
                    **job_data,
                    "status": "calibrated",
                    "recipe_version": patch.patch_version,
                    "verification_passed": True,
                    "verification_errors": [],
                }
                await asyncio.to_thread(
                    atomic_write_json,
                    job_path,
                    json.dumps(updated_job, ensure_ascii=False, indent=2),
                )
                return RulebookJobStatusResponse(
                    game_id=safe_id,
                    slug=base_recipe.slug,
                    status="calibrated",
                    title_ko=patch.title_ko,
                    title_en=patch.title_en or patch.title_ko,
                    recipe_version=patch.patch_version,
                    verification_passed=True,
                    verification_errors=[],
                    mode="expansion",
                    base_game_id=base_gid,
                    expansion_kind=patch.kind,
                    progress=_build_live_progress(
                        upload_dir=upload_dir,
                        safe_id=safe_id,
                        status_val="calibrated",
                        job_path=job_path,
                        paths=paths,
                    ),
                )

    if (
        not subagent_in_progress
        and job_data.get("mode") != "expansion"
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
            await asyncio.to_thread(
                container.accounts.commit_reservation,
                kind="upload",
                resource_id=safe_id,
            )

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
        "calibrating"
        if (job_data.get("status") == "calibrating" or subagent_in_progress)
        else "awaiting_subagent"
    )
    queue_pos, wait_minutes = (
        _compute_queue_position(upload_dir.parent, safe_id)
        if pending_status == "awaiting_subagent"
        else (None, None)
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
        queue_position=queue_pos,
        estimated_wait_minutes=wait_minutes,
        mode="expansion" if job_data.get("mode") == "expansion" else "base",
        base_game_id=(
            str(job_data["base_game_id"]) if job_data.get("base_game_id") else None
        ),
        expansion_kind=(
            job_data.get("expansion_kind")  # type: ignore[arg-type]
            if job_data.get("expansion_kind") in {"expansion", "promo", "edition"}
            else None
        ),
        progress=_build_live_progress(
            upload_dir=upload_dir,
            safe_id=safe_id,
            status_val=pending_status,
            job_path=job_path,
            paths=paths,
        ),
    )


def _is_admin_user(container: AppContainer, user: UserProfile | None) -> bool:
    if user is None or not user.email:
        return False
    admin_set = {e.strip().lower() for e in container.settings.admin_emails if e.strip()}
    return user.email.strip().lower() in admin_set


def _sanitize_job_for_viewer(
    job_res: RulebookJobStatusResponse,
    *,
    is_admin: bool,
) -> RulebookJobStatusResponse:
    if is_admin:
        return job_res
    clean_progress = (
        job_res.progress.model_copy(update={"last_events": [], "current_turn": None})
        if job_res.progress is not None
        else None
    )
    return job_res.model_copy(
        update={
            "verification_errors": [],
            "queue_position": None,
            "estimated_wait_minutes": None,
            "progress": clean_progress,
        }
    )


def _read_job_owner_id(upload_dir: Path, safe_id: str) -> str | None:
    jp = _job_file(upload_dir, safe_id)
    if not jp.is_file():
        return None
    try:
        data = json.loads(jp.read_text(encoding="utf-8"))
        owner = data.get("user_id")
        return str(owner) if owner else None
    except (OSError, json.JSONDecodeError):
        return None


@router.get("/jobs", response_model=list[RulebookJobStatusResponse])
async def list_rulebook_jobs(
    container: ContainerDep,
    user: OptionalUserDep,
) -> list[RulebookJobStatusResponse]:
    """List current user's upload jobs (or all for admins) without leaking internal telemetry."""
    if user is None:
        return []
    uploads_root = (container.settings.queue_dir / "uploads").resolve()
    if not uploads_root.is_dir():
        return []

    viewer_is_admin = _is_admin_user(container, user)
    items: list[RulebookJobStatusResponse] = []
    for folder in sorted(uploads_root.iterdir()):
        if not folder.is_dir() or folder.name.startswith("."):
            continue
        safe_id = folder.name
        if not (folder / f"{safe_id}.job.json").is_file():
            continue
        owner_id = _read_job_owner_id(folder, safe_id)
        if not viewer_is_admin and owner_id != user.user_id:
            continue
        try:
            validate_safe_id(safe_id, field_name="game_id")
            status_item = await promote_calibrated_upload(container, safe_id)
        except Exception as exc:
            logger.warning("Skipping unreadable upload job %s: %s", safe_id, exc)
            continue
        if status_item.status != "not_found":
            items.append(_sanitize_job_for_viewer(status_item, is_admin=viewer_is_admin))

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
    user: OptionalUserDep,
) -> RulebookJobStatusResponse:
    """Poll whether a newly uploaded rulebook has finished subagent calibration (owner/admin)."""
    safe_id = validate_safe_id(game_id, field_name="game_id")
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required to inspect upload job status",
        )
    upload_dir = (container.settings.queue_dir / "uploads" / safe_id).resolve()
    viewer_is_admin = _is_admin_user(container, user)
    if upload_dir.is_dir():
        owner_id = _read_job_owner_id(upload_dir, safe_id)
        if not viewer_is_admin and owner_id != user.user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the uploader or an administrator can inspect this upload job",
            )
    result = await promote_calibrated_upload(container, safe_id)
    if result.status == "not_found":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No upload job found for game_id='{safe_id}'",
        )
    return _sanitize_job_for_viewer(result, is_admin=viewer_is_admin)


@router.delete("/{game_id}", response_model=RulebookDeleteResponse)
async def delete_uploaded_rulebook_game(
    game_id: SafeGameId,
    container: ContainerDep,
    user: AuthenticatedUserDep,
) -> RulebookDeleteResponse:
    """Purge a dynamically uploaded/verification game (owner or admin only)."""
    safe_id = validate_safe_id(game_id, field_name="game_id")
    if container.recipes.is_curated_file(safe_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot delete curated recipe '{safe_id}' via runtime cleanup API",
        )

    uploads_root = (container.settings.queue_dir / "uploads").resolve()
    target_dir = (uploads_root / safe_id).resolve()
    owner_id = _read_job_owner_id(target_dir, safe_id) if target_dir.is_dir() else None
    if not _is_admin_user(container, user) and (owner_id is None or owner_id != user.user_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators or the uploader can delete this uploaded game",
        )

    removed_recipe = container.recipes.remove_runtime_recipe(safe_id)
    deleted_stats = await asyncio.to_thread(container.graph_repo.delete_game, safe_id)
    if container.semantic_cache is not None:
        await asyncio.to_thread(container.semantic_cache.invalidate_game, safe_id)
    await asyncio.to_thread(
        container.accounts.refund_reservation,
        kind="upload",
        resource_id=safe_id,
    )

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
