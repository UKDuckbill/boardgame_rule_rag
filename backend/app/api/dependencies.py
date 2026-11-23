import hmac
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status

from app.agent.broker import QaStreamBroker
from app.agent.queue import QueueInterface
from app.core.config import Settings
from app.graph.base import GraphRepository
from app.schemas.recipe import GameRecipe


class RecipeCatalog:
    """Loads curated game recipes from data/recipes/*.json."""

    def __init__(self, recipes_dir: Path) -> None:
        self._recipes: dict[str, GameRecipe] = {}
        if recipes_dir.exists():
            for path in sorted(recipes_dir.glob("*.json")):
                raw = json.loads(path.read_text(encoding="utf-8"))
                recipe = GameRecipe.model_validate(raw)
                self._recipes[recipe.game_id] = recipe

    def list_recipes(self) -> list[GameRecipe]:
        return list(self._recipes.values())

    def get(self, game_id: str) -> GameRecipe | None:
        return self._recipes.get(game_id)


@dataclass
class AppContainer:
    """Application dependency container bound to FastAPI app.state."""

    settings: Settings
    recipes: RecipeCatalog
    graph_repo: GraphRepository
    queue: QueueInterface
    broker: QaStreamBroker


def get_container(request: Request) -> AppContainer:
    return request.app.state.container  # type: ignore[no-any-return]


ContainerDep = Annotated[AppContainer, Depends(get_container)]


def verify_internal_token(
    request: Request,
    x_internal_token: Annotated[str | None, Header()] = None,
) -> None:
    container = get_container(request)
    if x_internal_token is None or not hmac.compare_digest(
        x_internal_token, container.settings.internal_api_token
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid internal API token",
        )
