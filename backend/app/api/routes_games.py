import asyncio
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi import Path as ApiPath

from app.api.dependencies import AppContainer, ContainerDep
from app.ingestion.expansion_merger import (
    merge_expansions,
    resolve_live_expansions,
)
from app.schemas.graph import GameOntologyBundle
from app.schemas.qa import SlideAnchorItem, SlideAnchorRequest
from app.schemas.recipe import GameRecipe, GameSummary

router = APIRouter(prefix="/api/v1", tags=["games"])
SafeGameId = Annotated[str, ApiPath(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
PlayerCountQuery = Annotated[int | None, Query(ge=1, le=12)]
ExpansionsQuery = Annotated[list[str] | None, Query()]


def _load_base_ontology(container: AppContainer, game_id: str) -> GameOntologyBundle:
    disk_path = container.settings.ontology_dir / f"{game_id}.json"
    if disk_path.is_file():
        return GameOntologyBundle.model_validate_json(disk_path.read_text(encoding="utf-8"))
    return container.graph_repo.export_game_bundle(game_id)


def _parse_expansion_ids(expansions: list[str] | None) -> list[str]:
    if not expansions:
        return []
    seen: list[str] = []
    for raw_item in expansions:
        for part in raw_item.split(","):
            cleaned = part.strip()
            if cleaned and cleaned not in seen:
                seen.append(cleaned)
    return seen


@router.get("/games", response_model=list[GameSummary])
async def list_games(container: ContainerDep) -> list[GameSummary]:
    """List all available boardgames for SEO catalog & onboarding tabs."""
    summaries: list[GameSummary] = []
    for recipe in container.recipes.list_recipes():
        summary = recipe.to_summary()
        patches = container.recipes.list_patches(recipe.game_id)
        if patches:
            base_ontology = _load_base_ontology(container, recipe.game_id)
            live_expansions = resolve_live_expansions(recipe, base_ontology, patches)
            summary = summary.model_copy(update={"expansions": live_expansions})
        summaries.append(summary)
    return summaries


@router.get("/recipes/{game_id}", response_model=GameRecipe)
async def get_recipe(
    game_id: SafeGameId,
    container: ContainerDep,
    player_count: PlayerCountQuery = None,
    expansions: ExpansionsQuery = None,
    faction_id: str | None = None,
) -> GameRecipe:
    """Return a game's 6-chapter recipe, optionally merged with expansions and filtered."""
    recipe = container.recipes.get(game_id)
    if recipe is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Recipe not found for game_id='{game_id}'",
        )
    patches = container.recipes.list_patches(game_id)
    base_ontology: GameOntologyBundle | None = None
    if patches:
        base_ontology = _load_base_ontology(container, game_id)
        live_expansions = resolve_live_expansions(recipe, base_ontology, patches)
        recipe = recipe.model_copy(update={"expansions": live_expansions})

    requested_exps = _parse_expansion_ids(expansions)
    if requested_exps:
        selected_patches = []
        for exp_id in requested_exps:
            patch = patches.get(exp_id)
            if patch is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail={
                        "code": "expansion_not_found",
                        "game_id": game_id,
                        "expansion_id": exp_id,
                    },
                )
            if patch.status == "pending":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "code": "expansion_pending",
                        "game_id": game_id,
                        "expansion_id": exp_id,
                    },
                )
            selected_patches.append(patch)
        if base_ontology is None:
            base_ontology = _load_base_ontology(container, game_id)
        merged = merge_expansions(recipe, base_ontology, selected_patches, verify=True)
        if not merged.ok:
            code = "expansion_needs_rebase" if merged.needs_rebase_ids else "expansion_merge_failed"
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": code,
                    "errors": merged.errors,
                    "needs_rebase_ids": merged.needs_rebase_ids,
                },
            )
        recipe = merged.recipe

    if player_count is not None:
        try:
            return recipe.filter_for_player_count(player_count, faction_id=faction_id)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc
    return recipe


@router.post("/games/anchors", response_model=dict[str, SlideAnchorItem])
async def resolve_slide_anchors(
    request: Request,
    body: SlideAnchorRequest,
    container: ContainerDep,
) -> dict[str, SlideAnchorItem]:
    """Return best cross-game SIMILAR_TO analogy card per node_id for inline SlideViewer deck."""
    client_host = request.client.host if request.client else "unknown"
    container.limiter.check_or_raise(
        key=f"anchors:{client_host}",
        limit=container.settings.rate_limit_lookup_per_minute,
    )
    if not body.player_profile or not body.node_ids:
        return {}
    matches = await asyncio.to_thread(
        container.graph_repo.get_slide_anchors,
        body.game_id,
        body.node_ids,
        body.player_profile,
        container.settings.similarity_analogy_threshold,
    )
    title_map = container.recipes.title_map(body.locale)
    return {
        node_id: SlideAnchorItem(
            source_node_id=node_id,
            anchor_game_id=match.anchor_game_id,
            anchor_game_title=title_map.get(match.anchor_game_id, match.anchor_game_id),
            anchor_node_id=match.anchor_node.node_id,
            anchor_node_title=match.anchor_node.localized_title(body.locale),
            similarity=match.similarity,
            delta_note=match.localized_delta_note(body.locale),
        )
        for node_id, match in matches.items()
    }
