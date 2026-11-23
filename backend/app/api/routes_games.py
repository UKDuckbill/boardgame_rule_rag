import asyncio
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi import Path as ApiPath

from app.api.dependencies import ContainerDep
from app.schemas.qa import RecommendationItem, RecommendRequest, SlideAnchorItem, SlideAnchorRequest
from app.schemas.recipe import GameRecipe, GameSummary

router = APIRouter(prefix="/api/v1", tags=["games"])
SafeGameId = Annotated[str, ApiPath(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
PlayerCountQuery = Annotated[int | None, Query(ge=1, le=12)]


@router.get("/games", response_model=list[GameSummary])
async def list_games(container: ContainerDep) -> list[GameSummary]:
    """List all available boardgames for SEO catalog & onboarding tabs."""
    return [recipe.to_summary() for recipe in container.recipes.list_recipes()]


@router.get("/recipes/{game_id}", response_model=GameRecipe)
async def get_recipe(
    game_id: SafeGameId,
    container: ContainerDep,
    player_count: PlayerCountQuery = None,
) -> GameRecipe:
    """Return a game's 6-chapter recipe, optionally filtered by player_count."""
    recipe = container.recipes.get(game_id)
    if recipe is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Recipe not found for game_id='{game_id}'",
        )
    if player_count is not None:
        try:
            return recipe.filter_for_player_count(player_count)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc
    return recipe


@router.post("/games/recommend", response_model=list[RecommendationItem])
async def recommend_games(
    request: Request,
    body: RecommendRequest,
    container: ContainerDep,
) -> list[RecommendationItem]:
    """Recommend games sharing CanonicalMechanic implementations."""
    client_host = request.client.host if request.client else "unknown"
    container.limiter.check_or_raise(
        key=f"rec:{client_host}",
        limit=container.settings.rate_limit_recommend_per_minute,
    )
    excluded = set(body.exclude_game_ids)
    candidate_ids = [
        r.game_id for r in container.recipes.list_recipes() if r.game_id not in excluded
    ]
    recs = await asyncio.to_thread(
        container.graph_repo.recommend_games,
        body.played_game_ids,
        candidate_ids,
        body.limit,
    )
    items: list[RecommendationItem] = []
    for rec in recs:
        recipe = container.recipes.get(rec.game_id)
        if recipe is None:
            continue
        items.append(
            RecommendationItem(
                game_id=rec.game_id,
                title_ko=recipe.title_ko,
                title_en=recipe.title_en,
                score=rec.score,
                shared_canonical_mechanics=rec.shared_canonical_mechanics,
                reason_ko=rec.reason_ko,
                reason_en=rec.reason_en,
            )
        )
    return items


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
        limit=container.settings.rate_limit_recommend_per_minute,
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
