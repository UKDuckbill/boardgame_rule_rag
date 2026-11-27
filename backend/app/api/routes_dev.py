import asyncio
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException, Response, status
from fastapi import Path as ApiPath
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.agent.queue import validate_safe_id
from app.api.dependencies import ContainerDep
from app.core.qa_reset import reset_qa_container_state
from app.ingestion.expansion_merger import evaluate_patch_status, merge_expansions
from app.schemas.graph import GameOntologyBundle
from app.schemas.recipe import DevRecipeSaveResponse, GameRecipe


def verify_local_dev_env(container: ContainerDep) -> None:
    """Fail closed with 404 if dev routers are mounted outside APP_ENV=local."""
    if container.settings.app_env != "local":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dev endpoints are only available when APP_ENV=local",
        )


router = APIRouter(
    prefix="/api/v1/dev/rulebooks",
    tags=["dev-only"],
    dependencies=[Depends(verify_local_dev_env)],
)
recipes_router = APIRouter(
    prefix="/api/v1/dev/recipes",
    tags=["dev-only"],
    dependencies=[Depends(verify_local_dev_env)],
)
qa_reset_router = APIRouter(
    prefix="/api/v1/dev",
    tags=["dev-only"],
    dependencies=[Depends(verify_local_dev_env)],
)
SafeGameId = Annotated[str, ApiPath(pattern=r"^[A-Za-z0-9_-]{1,128}$")]


def _resolve_local_rulebook(data_dir: Path, game_id: str) -> Path | None:
    try:
        safe_id = validate_safe_id(game_id, field_name="game_id")
    except ValueError:
        return None
    raw_dir = (data_dir / "raw_rulebooks").resolve()
    if not raw_dir.exists():
        return None
    for candidate in (
        raw_dir / f"{safe_id}_ko.pdf",
        raw_dir / f"{safe_id}_en.pdf",
        raw_dir / f"{safe_id}.pdf",
    ):
        resolved = candidate.resolve()
        if resolved.is_relative_to(raw_dir) and resolved.is_file():
            return resolved
    return None


@router.get("/{game_id}")
async def get_local_rulebook_pdf(game_id: SafeGameId, container: ContainerDep) -> FileResponse:
    """Dev-only helper serving local PDF from data/raw_rulebooks/ for BYOD/HITL testing."""
    pdf_path = _resolve_local_rulebook(container.settings.data_dir, game_id)
    if pdf_path is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No local rulebook PDF found for game_id='{game_id}'",
        )
    return FileResponse(
        path=pdf_path,
        media_type="application/pdf",
        filename=pdf_path.name,
    )


@recipes_router.put("/{game_id}", response_model=DevRecipeSaveResponse)
async def save_local_recipe(
    game_id: SafeGameId,
    body: GameRecipe,
    container: ContainerDep,
) -> DevRecipeSaveResponse:
    """Dev-only endpoint allowing HITL editor to atomically persist calibrated recipes."""
    if body.game_id != game_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Path game_id='{game_id}' does not match body game_id='{body.game_id}'",
        )
    try:
        container.recipes.save_recipe(body)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    return DevRecipeSaveResponse(
        saved=True,
        game_id=body.game_id,
        recipe_version=body.recipe_version,
    )


class DevQaResetRequest(BaseModel):
    """Options controlling post-QA reset in local development mode."""

    clear_uploads: bool = True
    clear_queue: bool = True
    clear_accounts: bool = True
    clear_expansions: bool = False
    clear_cache: bool = False


@qa_reset_router.post("/reset-qa")
async def reset_qa_state_endpoint(
    response: Response,
    container: ContainerDep,
    body: Annotated[DevQaResetRequest | None, Body()] = None,
) -> dict[str, Any]:
    """Local-only post-QA reset: clears accounts, quotas, uploads, queues, and session cookie."""
    opts = body or DevQaResetRequest()
    report = await asyncio.to_thread(
        reset_qa_container_state,
        container,
        clear_uploads=opts.clear_uploads,
        clear_queue=opts.clear_queue,
        clear_accounts=opts.clear_accounts,
        clear_expansions=opts.clear_expansions,
        clear_cache=opts.clear_cache,
    )
    cookie_domain = (container.settings.auth_session_cookie_domain or "").strip() or None
    response.delete_cookie(
        key=container.settings.auth_session_cookie_name,
        path="/",
        domain=cookie_domain,
    )
    return report


class DevExpansionStatusRequest(BaseModel):
    """Status toggle payload for local Dev Studio expansion management (Y-5)."""

    status: str = "pending"


@qa_reset_router.get("/expansions")
async def list_dev_expansions(container: ContainerDep) -> list[dict[str, Any]]:
    """List all base-game expansions & patch states for Dev Studio D2."""
    items: list[dict[str, Any]] = []
    for recipe in container.recipes.list_recipes():
        patches = container.recipes.list_patches(recipe.game_id)
        ont_path = container.settings.ontology_dir / f"{recipe.game_id}.json"
        ontology = (
            GameOntologyBundle.model_validate_json(ont_path.read_text(encoding="utf-8"))
            if ont_path.is_file()
            else container.graph_repo.export_game_bundle(recipe.game_id)
        )
        seen_ids: set[str] = set()
        for exp in recipe.expansions:
            seen_ids.add(exp.expansion_id)
            patch = patches.get(exp.expansion_id)
            if patch is not None:
                live_status = (
                    "pending"
                    if patch.status == "pending"
                    else evaluate_patch_status(recipe, ontology, patch)
                )
            else:
                live_status = exp.status
            items.append(
                {
                    "base_game_id": recipe.game_id,
                    "base_title_ko": recipe.title_ko,
                    "expansion_id": exp.expansion_id,
                    "title_ko": exp.title_ko,
                    "kind": exp.kind,
                    "status": live_status,
                    "has_patch": patch is not None,
                }
            )
        for exp_id, patch in patches.items():
            if exp_id in seen_ids:
                continue
            live_status = (
                "pending"
                if patch.status == "pending"
                else evaluate_patch_status(recipe, ontology, patch)
            )
            items.append(
                {
                    "base_game_id": recipe.game_id,
                    "base_title_ko": recipe.title_ko,
                    "expansion_id": exp_id,
                    "title_ko": patch.title_ko,
                    "kind": patch.kind,
                    "status": live_status,
                    "has_patch": True,
                }
            )
    return items


@qa_reset_router.post("/expansions/{base_game_id}/{expansion_id}/status")
async def update_dev_expansion_status(
    base_game_id: SafeGameId,
    expansion_id: SafeGameId,
    body: DevExpansionStatusRequest,
    container: ContainerDep,
) -> dict[str, Any]:
    """Update expansion status (`pending` | `ready` | `needs_rebase`) & invalidate cache."""
    if body.status not in {"ready", "pending", "needs_rebase"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="status must be ready, pending, or needs_rebase",
        )
    recipe = container.recipes.get(base_game_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Unknown base game")

    updated_exps = [
        e.model_copy(update={"status": body.status}) if e.expansion_id == expansion_id else e
        for e in recipe.expansions
    ]
    container.recipes.save_recipe(recipe.model_copy(update={"expansions": updated_exps}))

    patch = container.recipes.get_patch(base_game_id, expansion_id)
    if patch is not None:
        container.recipes.save_patch(patch.model_copy(update={"status": body.status}))

    invalidated = (
        container.semantic_cache.invalidate_game(base_game_id, expansion_id)
        if container.semantic_cache is not None
        else 0
    )
    return {
        "updated": True,
        "base_game_id": base_game_id,
        "expansion_id": expansion_id,
        "status": body.status,
        "invalidated_cache": invalidated,
    }


@qa_reset_router.post("/expansions/{base_game_id}/{expansion_id}/regenerate")
async def regenerate_dev_expansion(
    base_game_id: SafeGameId,
    expansion_id: SafeGameId,
    container: ContainerDep,
) -> dict[str, Any]:
    """Re-verify & regenerate expansion merge against latest base recipe."""
    recipe = container.recipes.get(base_game_id)
    patch = container.recipes.get_patch(base_game_id, expansion_id)
    if recipe is None or patch is None:
        raise HTTPException(status_code=404, detail="Base recipe or expansion patch not found")

    ont_path = container.settings.ontology_dir / f"{base_game_id}.json"
    ontology = (
        GameOntologyBundle.model_validate_json(ont_path.read_text(encoding="utf-8"))
        if ont_path.is_file()
        else container.graph_repo.export_game_bundle(base_game_id)
    )
    merged = merge_expansions(recipe, ontology, [patch], verify=True)
    next_status = "ready" if merged.ok else "needs_rebase"
    container.recipes.save_patch(
        patch.model_copy(
            update={
                "status": next_status,
                "based_on_recipe_version": recipe.recipe_version,
            }
        )
    )
    updated_exps = [
        e.model_copy(update={"status": next_status}) if e.expansion_id == expansion_id else e
        for e in recipe.expansions
    ]
    container.recipes.save_recipe(recipe.model_copy(update={"expansions": updated_exps}))
    invalidated = (
        container.semantic_cache.invalidate_game(base_game_id, expansion_id)
        if container.semantic_cache is not None
        else 0
    )
    return {
        "regenerated": True,
        "base_game_id": base_game_id,
        "expansion_id": expansion_id,
        "status": next_status,
        "errors": merged.errors,
        "invalidated_cache": invalidated,
    }
