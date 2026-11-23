import hmac
import json
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status

from app.agent.broker import QaStreamBroker
from app.agent.queue import QueueInterface, atomic_write_json, validate_safe_id
from app.api.rate_limit import SlidingWindowRateLimiter
from app.core.config import Settings
from app.graph.base import GraphRepository
from app.schemas.recipe import GameRecipe


class RecipeCatalog:
    """Loads curated game recipes from data/recipes/*.json."""

    def __init__(self, recipes_dir: Path) -> None:
        self.recipes_dir = recipes_dir
        self._lock = threading.Lock()
        self._recipes: dict[str, GameRecipe] = {}
        if recipes_dir.exists():
            for path in sorted(recipes_dir.glob("*.json")):
                raw = json.loads(path.read_text(encoding="utf-8"))
                recipe = GameRecipe.model_validate(raw)
                self._recipes[recipe.game_id] = recipe

    def list_recipes(self) -> list[GameRecipe]:
        with self._lock:
            return list(self._recipes.values())

    def get(self, game_id: str) -> GameRecipe | None:
        with self._lock:
            return self._recipes.get(game_id)

    def save_recipe(self, recipe: GameRecipe) -> Path:
        """Persist calibrated recipe atomically and hot-reload in-memory catalog."""
        safe_id = validate_safe_id(recipe.game_id, field_name="game_id")
        base_dir = self.recipes_dir.resolve()
        target_path = (base_dir / f"{safe_id}.json").resolve()
        if not target_path.is_relative_to(base_dir):
            raise ValueError("Recipe target path escaped recipes directory")
        atomic_write_json(target_path, recipe.model_dump_json(indent=2) + "\n")
        with self._lock:
            self._recipes[safe_id] = recipe
        return target_path


@dataclass
class AppContainer:
    """Application dependency container bound to FastAPI app.state."""

    settings: Settings
    recipes: RecipeCatalog
    graph_repo: GraphRepository
    queue: QueueInterface
    broker: QaStreamBroker
    limiter: SlidingWindowRateLimiter = field(default_factory=SlidingWindowRateLimiter)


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
