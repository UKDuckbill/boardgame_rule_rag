import json
import threading
from pathlib import Path

from app.agent.queue import atomic_write_json, validate_safe_id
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

    def title_map(self, locale: str = "ko") -> dict[str, str]:
        """Return {game_id: localized_title} lookup from loaded recipe metadata."""
        with self._lock:
            return {
                gid: (recipe.title_en if locale == "en" else recipe.title_ko)
                for gid, recipe in self._recipes.items()
            }

    def title_maps_by_locale(self) -> dict[str, dict[str, str]]:
        """Return {'ko': {...}, 'en': {...}} game title lookup maps."""
        with self._lock:
            return {
                "ko": {gid: recipe.title_ko for gid, recipe in self._recipes.items()},
                "en": {gid: recipe.title_en for gid, recipe in self._recipes.items()},
            }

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
