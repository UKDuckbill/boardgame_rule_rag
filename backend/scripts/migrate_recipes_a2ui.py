"""Idempotent migration script upgrading legacy recipes with A2UI v0.2 `icon` & `scene` (§7-4)."""

from __future__ import annotations

import json
from pathlib import Path

from app.schemas.recipe import (
    ComponentIcon,
    GameComponentSpec,
    GameRecipe,
    IconShape,
    SlideStep,
    StepScene,
)

KIND_TO_SHAPE: dict[str, IconShape] = {
    "board": "board",
    "player_board": "player_board",
    "tile": "tile_square",
    "card": "card_std",
    "deck": "card_std",
    "token": "token_chip",
    "cube": "cube",
    "meeple": "meeple",
    "marker": "disc",
    "die": "die",
}

ROLE_DEFAULT_COLOR: dict[str, str] = {
    "main_board": "#4A5B4E",
    "player_board": "#2F6FD0",
    "supply": "#D97706",
    "deck": "#3C9A5A",
    "market": "#3C9A5A",
    "track_marker": "#E3B23C",
    "scoring": "#7B4FC4",
}


def build_default_icon(comp: GameComponentSpec, game_id: str) -> ComponentIcon:
    """Synthesize a ComponentIcon from legacy metadata without inventing rule text."""
    from app.schemas.recipe import GridLayout, IconVariant

    shape = KIND_TO_SHAPE.get(comp.kind, "token_chip")
    color = ROLE_DEFAULT_COLOR.get(comp.role, "#3C9A5A")
    short_label = comp.label.strip()[:4] or "기물"

    # Pilot visual enhancements for authentic multi-color/multi-level rendering
    if game_id == "splendor" and comp.component_id == "spl:comp:dev_cards":
        return ComponentIcon(
            shape="card_std",
            color_hex="#3C9A5A",
            label="개발",
            label_en="Dev",
            layout=GridLayout(rows=3, cols=4, with_deck=True),
            variants=[
                IconVariant(variant_id="lv3", label="Lv.3", color_hex="#3B5BA9"),
                IconVariant(variant_id="lv2", label="Lv.2", color_hex="#C9A43A"),
                IconVariant(variant_id="lv1", label="Lv.1", color_hex="#3F8A5C"),
            ],
        )
    if game_id == "splendor" and comp.component_id == "spl:comp:gem_tokens":
        gem_counts = {"2": 4, "3": 5, "4": 7}
        return ComponentIcon(
            shape="token_chip",
            color_hex="#C8463D",
            label="보석",
            label_en="Gems",
            variants=[
                IconVariant(
                    variant_id="ruby",
                    label="루비",
                    color_hex="#C8463D",
                    count_by_players=gem_counts,
                ),
                IconVariant(
                    variant_id="sapphire",
                    label="사파이어",
                    color_hex="#3767C4",
                    count_by_players=gem_counts,
                ),
                IconVariant(
                    variant_id="emerald",
                    label="에메랄드",
                    color_hex="#3E9A5E",
                    count_by_players=gem_counts,
                ),
                IconVariant(
                    variant_id="diamond",
                    label="다이아",
                    color_hex="#EDEAE3",
                    count_by_players=gem_counts,
                ),
                IconVariant(
                    variant_id="onyx",
                    label="오닉스",
                    color_hex="#2B2B2E",
                    count_by_players=gem_counts,
                ),
            ],
        )
    if game_id == "century_spice_road" and "spices" in comp.component_id:
        return ComponentIcon(
            shape="cube",
            color_hex="#F0C232",
            label="향신료",
            label_en="Spices",
            stack=True,
            variants=[
                IconVariant(
                    variant_id="turmeric", label="노랑", label_en="Yellow", color_hex="#F0C232"
                ),
                IconVariant(
                    variant_id="saffron", label="빨강", label_en="Red", color_hex="#D2463C"
                ),
                IconVariant(
                    variant_id="cardamom", label="초록", label_en="Green", color_hex="#3C9A5A"
                ),
                IconVariant(
                    variant_id="cinnamon", label="갈색", label_en="Brown", color_hex="#8A5A36"
                ),
            ],
        )

    return ComponentIcon(
        shape=shape,
        color_hex=None if comp.per_player else color,
        player_color=bool(comp.per_player and comp.kind in {"meeple", "marker", "cube", "token"}),
        label=short_label,
        label_en=comp.label_en.strip()[:8].strip() if comp.label_en else None,
        stack=comp.kind in {"deck", "cube"},
    )


def infer_scene_for_step(
    step: SlideStep,
    chapter_id: str,
    recipe: GameRecipe,
) -> StepScene:
    """Apply A2UI §7-4 deterministic scene inference rules."""
    valid_cids = {c.component_id for c in recipe.components}
    if step.scene is not None:
        cleaned_focus = [cid for cid in step.scene.focus_component_ids if cid in valid_cids]
        if cleaned_focus != step.scene.focus_component_ids:
            return step.scene.model_copy(update={"focus_component_ids": cleaned_focus})
        return step.scene

    mut_targets = list(
        dict.fromkeys(
            m.target_component_id
            for m in step.mutations
            if m.target_component_id and m.target_component_id in valid_cids
        )
    )
    ref_targets = list(
        dict.fromkeys(
            r.component_id
            for r in step.overlay_refs
            if r.component_id and r.component_id in valid_cids
        )
    )
    focus_ids = (mut_targets or ref_targets)[:3]

    has_movement = any(
        (m.from_zone and m.to_zone and m.from_zone != m.to_zone)
        or (
            m.from_component_id
            and m.to_component_id
            and m.from_component_id != m.to_component_id
        )
        for m in step.mutations
    )

    if step.action_variants or (chapter_id == "core_actions" and has_movement):
        return StepScene(type="action_flow", focus_component_ids=focus_ids)

    if chapter_id == "core_concepts":
        layout_match = next(
            (
                cid
                for cid in focus_ids
                if cid in recipe.component_layouts and recipe.component_layouts[cid].zones
            ),
            None,
        )
        if layout_match is not None:
            return StepScene(
                type="anatomy",
                focus_component_ids=[layout_match],
                focus_zone_ids=[z.zone_id for z in recipe.component_layouts[layout_match].zones],
            )
        if recipe.tracks and any(m.to_zone_id for m in step.mutations):
            return StepScene(
                type="track",
                focus_component_ids=focus_ids[:2],
                track_id=recipe.tracks[0].track_id,
            )
        return StepScene(type="concept", focus_component_ids=focus_ids)

    if chapter_id == "setup" and step.diagram_scope == "standalone" and 0 < len(focus_ids) <= 2:
        return StepScene(type="component_focus", focus_component_ids=focus_ids)

    return StepScene(type="table", focus_component_ids=focus_ids)


def migrate_recipe(recipe: GameRecipe) -> tuple[GameRecipe, bool]:
    """Return migrated recipe and whether any changes were needed."""
    changed = False
    new_components: list[GameComponentSpec] = []
    for comp in recipe.components:
        desired_icon = build_default_icon(comp, recipe.game_id)
        if (
            comp.icon is None
            or desired_icon.variants != comp.icon.variants
            or comp.icon.label != desired_icon.label
        ):
            comp = comp.model_copy(update={"icon": desired_icon})
            changed = True
        new_components.append(comp)

    new_chapters = []
    for ch in recipe.chapters:
        new_steps = []
        for st in ch.steps:
            inferred = infer_scene_for_step(st, ch.chapter_id.value, recipe)
            if st.scene != inferred:
                st = st.model_copy(update={"scene": inferred})
                changed = True
            new_steps.append(st)
        new_chapters.append(ch.model_copy(update={"steps": new_steps}))

    if not changed:
        return recipe, False
    return recipe.model_copy(update={"components": new_components, "chapters": new_chapters}), True


def main() -> None:
    recipes_dir = Path(__file__).resolve().parents[2] / "data" / "recipes"
    updated_files: list[str] = []
    for path in sorted(recipes_dir.glob("*.json")):
        if path.name.endswith("_expansions.json"):
            continue
        raw = path.read_text(encoding="utf-8")
        recipe = GameRecipe.model_validate_json(raw)
        migrated, changed = migrate_recipe(recipe)
        if changed:
            path.write_text(
                json.dumps(migrated.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            updated_files.append(path.name)
    print(f"Migrated {len(updated_files)} recipe(s): {', '.join(updated_files) or 'none needed'}")


if __name__ == "__main__":
    main()
