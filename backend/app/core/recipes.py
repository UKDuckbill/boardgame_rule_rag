import json
import threading
from pathlib import Path

from app.agent.queue import atomic_write_json, validate_safe_id
from app.ingestion.expansion_merger import (
    discover_expansion_patches,
    save_expansion_patch,
)
from app.schemas.recipe import ExpansionPatch, GameRecipe, GlossaryTerm


class RecipeCatalog:
    """Loads curated game recipes from data/recipes/*.json and expansion patches."""

    def __init__(self, recipes_dir: Path, expansions_dir: Path | None = None) -> None:
        self.recipes_dir = recipes_dir
        self.expansions_dir = expansions_dir or (recipes_dir.parent / "expansions")
        self._lock = threading.Lock()
        self._recipes: dict[str, GameRecipe] = {}
        self._patches: dict[str, dict[str, ExpansionPatch]] = {}
        self.reload()

    def reload(self) -> int:
        """Reload curated recipes and on-disk expansion patches cleanly."""
        loaded_recipes: dict[str, GameRecipe] = {}
        loaded_patches: dict[str, dict[str, ExpansionPatch]] = {}
        if self.recipes_dir.exists():
            for path in sorted(self.recipes_dir.glob("*.json")):
                raw = json.loads(path.read_text(encoding="utf-8"))
                recipe = GameRecipe.model_validate(raw)
                loaded_recipes[recipe.game_id] = recipe
                patches = discover_expansion_patches(self.expansions_dir, recipe.game_id)
                if patches:
                    loaded_patches[recipe.game_id] = patches
        with self._lock:
            self._recipes = loaded_recipes
            self._patches = loaded_patches
            return len(self._recipes)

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

    def list_patches(self, game_id: str) -> dict[str, ExpansionPatch]:
        """Return loaded ExpansionPatch objects keyed by expansion_id for `game_id`."""
        safe_id = validate_safe_id(game_id, field_name="game_id")
        with self._lock:
            cached = self._patches.get(safe_id)
            if cached is not None:
                return dict(cached)
        disk = discover_expansion_patches(self.expansions_dir, safe_id)
        if disk:
            with self._lock:
                self._patches[safe_id] = disk
        return disk

    def get_patch(self, game_id: str, expansion_id: str) -> ExpansionPatch | None:
        """Return a single ExpansionPatch for `game_id`, refreshing from disk if needed."""
        return self.list_patches(game_id).get(expansion_id)

    def register_runtime_patch(self, patch: ExpansionPatch) -> None:
        """Register an in-memory ExpansionPatch without mutating tracked data/."""
        safe_base = validate_safe_id(patch.base_game_id, field_name="base_game_id")
        safe_exp = validate_safe_id(patch.expansion_id, field_name="expansion_id")
        with self._lock:
            self._patches.setdefault(safe_base, {})[safe_exp] = patch

    def save_patch(self, patch: ExpansionPatch) -> Path:
        """Persist an ExpansionPatch atomically under `data/expansions/{base}/{exp}.json`."""
        target_path = save_expansion_patch(self.expansions_dir, patch)
        with self._lock:
            self._patches.setdefault(patch.base_game_id, {})[patch.expansion_id] = patch
        return target_path

    def patches_map(self) -> dict[str, dict[str, ExpansionPatch]]:
        """Return {base_game_id: {expansion_id: ExpansionPatch}} for all games."""
        with self._lock:
            return {gid: dict(patches) for gid, patches in self._patches.items()}

    def expansion_title_maps_by_locale(self) -> dict[str, dict[str, dict[str, str]]]:
        """Return {'ko': {gid: {exp_id: title}}, 'en': {...}} across base recipes & patches."""
        with self._lock:
            ko: dict[str, dict[str, str]] = {}
            en: dict[str, dict[str, str]] = {}
            for gid, recipe in self._recipes.items():
                ko_map: dict[str, str] = {}
                en_map: dict[str, str] = {}
                for exp in recipe.expansions:
                    ko_map[exp.expansion_id] = exp.title_ko
                    en_map[exp.expansion_id] = exp.title_en or exp.title_ko
                for exp_id, patch in self._patches.get(gid, {}).items():
                    ko_map[exp_id] = patch.title_ko
                    en_map[exp_id] = patch.title_en or patch.title_ko
                if ko_map:
                    ko[gid] = ko_map
                    en[gid] = en_map
            return {"ko": ko, "en": en}
