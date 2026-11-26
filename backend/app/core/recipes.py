import json
import threading
from pathlib import Path

from app.agent.queue import atomic_write_json, validate_safe_id
from app.schemas.recipe import GameRecipe, GlossaryTerm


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

    def find_by_slug(self, slug: str) -> GameRecipe | None:
        with self._lock:
            for recipe in self._recipes.values():
                if recipe.slug == slug or recipe.game_id == slug:
                    return recipe
            return None

    def register_runtime_recipe(self, recipe: GameRecipe) -> None:
        """Register an uploaded draft/generated recipe in memory without touching tracked data/."""
        safe_id = validate_safe_id(recipe.game_id, field_name="game_id")
        with self._lock:
            self._recipes[safe_id] = recipe

    def is_curated_file(self, game_id: str) -> bool:
        """Return True if `game_id` is backed by a curated JSON in `data/recipes/`."""
        safe_id = validate_safe_id(game_id, field_name="game_id")
        return (self.recipes_dir / f"{safe_id}.json").is_file()

    def remove_runtime_recipe(self, game_id: str) -> bool:
        """Remove a non-curated dynamically uploaded recipe from the in-memory catalog."""
        safe_id = validate_safe_id(game_id, field_name="game_id")
        if self.is_curated_file(safe_id):
            raise ValueError(f"Cannot delete curated recipe '{safe_id}' from disk via runtime API")
        with self._lock:
            return self._recipes.pop(safe_id, None) is not None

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

    def glossary_map(self) -> dict[str, list[GlossaryTerm]]:
        """Return {game_id: [GlossaryTerm, ...]} lookup for Q&A terminology unification."""
        with self._lock:
            return {
                gid: list(recipe.glossary)
                for gid, recipe in self._recipes.items()
                if recipe.glossary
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
