from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi import Path as ApiPath
from fastapi.responses import FileResponse

from app.agent.queue import validate_safe_id
from app.api.dependencies import ContainerDep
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
