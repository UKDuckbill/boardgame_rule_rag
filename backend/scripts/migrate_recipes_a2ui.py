"""Idempotent migration script upgrading legacy recipes with A2UI v0.2 `icon` & `scene` (§7-4)."""

from __future__ import annotations

import json
from pathlib import Path

from app.schemas.recipe import (
    ActionVariant,
    ComponentIcon,
    ComponentLayout,
    ComponentMutation,
    ComponentZone,
    GameComponentSpec,
    GameRecipe,
    GridLayout,
    IconLegendEntry,
    IconShape,
    IconVariant,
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

_ZONE_ROLE_SUMMARY_KO: dict[str, tuple[str, str]] = {
    "main_board": (
        "공유 보드 위에서 게임 진행과 배치를 돕는 중심 판입니다.",
        "Central board that organizes shared play spaces.",
    ),
    "player_board": (
        "각 플레이어가 자기 자원과 행동을 관리하는 개인 보드입니다.",
        "Personal board where each player manages resources and actions.",
    ),
    "supply": (
        "필요할 때 가져오거나 비용을 내고 반납하는 공용 공급처 기물입니다.",
        "Shared supply pieces taken or spent during turns.",
    ),
    "deck": (
        "차례대로 뽑거나 펼쳐 시장을 구성하는 카드 더미입니다.",
        "Card deck drawn or dealt into the shared market.",
    ),
    "market": (
        "모든 플레이어가 조건을 맞춰 가져오거나 구매하는 공개 시장 구성물입니다.",
        "Open display components players acquire or purchase.",
    ),
    "track_marker": (
        "트랙 위에서 현재 단계·점수·순서를 표시하는 마커입니다.",
        "Marker tracking progress, score, or turn order.",
    ),
    "scoring": (
        "특정 조건을 달성했을 때 점수를 제공하는 구성물입니다.",
        "Scoring tile or token earned when fulfilling conditions.",
    ),
}

_KIND_APPEARANCE: dict[str, tuple[str, str]] = {
    "board": (
        "여러 구역과 트랙이 인쇄된 두꺼운 판지 보드",
        "Thick printed cardboard board with zones and tracks",
    ),
    "player_board": (
        "개인 칸과 트랙이 인쇄된 플레이어 보드",
        "Personal cardboard mat with slots and tracks",
    ),
    "tile": (
        "도안과 아이콘이 인쇄된 두꺼운 타일",
        "Thick printed cardboard tile",
    ),
    "card": (
        "앞면 정보와 아이콘이 인쇄된 카드",
        "Printed game card with icons and values",
    ),
    "deck": (
        "뒷면이 구분되어 쌓아 두는 카드 더미",
        "Stacked deck of printed cards",
    ),
    "token": (
        "색깔이나 문양이 인쇄된 토큰 칩",
        "Thick printed or colored token chip",
    ),
    "cube": (
        "정육면체 목재 또는 아크릴 큐브",
        "Small wooden or acrylic resource cube",
    ),
    "meeple": (
        "플레이어 색상의 말·피규어",
        "Player-colored wooden piece",
    ),
    "marker": (
        "트랙 칸에 올리는 소형 마커",
        "Small marker placed on track spaces",
    ),
    "die": (
        "면마다 눈·기호가 새진 주사위",
        "Custom multi-sided die",
    ),
}

_SPLENDOR_COMP_META: dict[str, dict[str, object]] = {
    "spl:comp:gem_tokens": {
        "summary": "행동으로 가져와 개발 카드를 구매하는 데 쓰는 5색 보석 칩입니다.",
        "summary_en": (
            "Five colored gem chips taken in actions and spent to buy development cards."
        ),
        "appearance": "색깔별 두꺼운 플라스틱 원형 칩",
        "appearance_en": "Heavy plastic circular chips in five colors",
        "source_page": 2,
    },
    "spl:comp:gold": {
        "summary": (
            "카드를 예약할 때 함께 받으며 어떤 색 보석으로도 대체할 수 있는 조커 칩입니다."
        ),
        "summary_en": (
            "Wild joker chip gained when reserving a card; substitutes for any gem color."
        ),
        "appearance": "황금색 원형 조커 칩",
        "appearance_en": "Gold circular joker chip",
        "source_page": 2,
    },
    "spl:comp:cards": {
        "summary": (
            "구매하면 점수와 영구 보석 할인을 제공하는 1·2·3레벨 개발 카드 더미입니다."
        ),
        "summary_en": (
            "Three tiers of development cards granting prestige points "
            "and permanent gem discounts."
        ),
        "appearance": "레벨별 색 띠(초록·노랑·파랑)가 있는 직사각 카드",
        "appearance_en": (
            "Rectangular cards with tier-colored backs "
            "(Lv.1 green, Lv.2 gold, Lv.3 blue)"
        ),
        "source_page": 3,
    },
    "spl:comp:nobles": {
        "summary": (
            "카드 보너스 조건을 만족하면 턴 끝에 자동으로 방문해 3점을 주는 타일입니다."
        ),
        "summary_en": (
            "Square tiles worth 3 prestige points that visit automatically "
            "once bonus thresholds are met."
        ),
        "appearance": "보라 띠와 보너스 요구량이 적힌 두꺼운 정사각 타일",
        "appearance_en": "Thick square tile with a purple banner and bonus requirements",
        "source_page": 3,
    },
}


def build_default_icon(comp: GameComponentSpec, game_id: str) -> ComponentIcon:
    """Synthesize a ComponentIcon from legacy metadata without inventing rule text."""
    shape = KIND_TO_SHAPE.get(comp.kind, "token_chip")
    color = ROLE_DEFAULT_COLOR.get(comp.role, "#3C9A5A")
    short_label = comp.label.strip()[:4] or "기물"

    # Pilot visual enhancements for authentic multi-color/multi-level rendering
    if game_id == "splendor" and comp.component_id in {"spl:comp:cards", "spl:comp:dev_cards"}:
        return ComponentIcon(
            shape="card_std",
            color_hex="#3C9A5A",
            label="개발",
            label_en="Dev",
            layout=GridLayout(rows=3, cols=4, with_deck=True),
            variants=[
                IconVariant(variant_id="lv3", label="Lv.3", label_en="Lv.3", color_hex="#3B5BA9"),
                IconVariant(variant_id="lv2", label="Lv.2", label_en="Lv.2", color_hex="#C9A43A"),
                IconVariant(variant_id="lv1", label="Lv.1", label_en="Lv.1", color_hex="#3F8A5C"),
            ],
        )
    if game_id == "splendor" and comp.component_id == "spl:comp:gold":
        return ComponentIcon(
            shape="token_chip",
            color_hex="#E5B940",
            label="황금",
            label_en="Gold",
            stack=True,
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
                    label_en="Ruby",
                    color_hex="#C8463D",
                    count_by_players=gem_counts,
                ),
                IconVariant(
                    variant_id="sapphire",
                    label="사파이어",
                    label_en="Sapphire",
                    color_hex="#3767C4",
                    count_by_players=gem_counts,
                ),
                IconVariant(
                    variant_id="emerald",
                    label="에메랄드",
                    label_en="Emerald",
                    color_hex="#3E9A5E",
                    count_by_players=gem_counts,
                ),
                IconVariant(
                    variant_id="diamond",
                    label="다이아",
                    label_en="Diamond",
                    color_hex="#EDEAE3",
                    count_by_players=gem_counts,
                ),
                IconVariant(
                    variant_id="onyx",
                    label="오닉스",
                    label_en="Onyx",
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


def _enrich_splendor_layouts(recipe: GameRecipe) -> tuple[GameRecipe, bool]:
    """Ensure Splendor pilot recipe includes card anatomy layout, legend, and action variants."""
    if recipe.game_id != "splendor":
        return recipe, False
    changed = False
    new_legend = list(recipe.icon_legend)
    if not any(item.icon_id == "gem_ruby" for item in new_legend):
        new_legend.append(
            IconLegendEntry(
                icon_id="gem_ruby",
                label="보너스 보석",
                label_en="Bonus Gem",
                kind="resource",
                meaning="산 뒤부터 계속 쓰는 영구 할인 1개입니다.",
                meaning_en="Permanent 1-gem discount applied to all future card purchases.",
                rule_page=3,
            )
        )
        changed = True

    new_layouts = dict(recipe.component_layouts)
    card_cid = "spl:comp:cards"
    if card_cid not in new_layouts and any(c.component_id == card_cid for c in recipe.components):
        new_layouts[card_cid] = ComponentLayout(
            component_id=card_cid,
            anatomy_class="card",
            shape="card_std",
            aspect=0.71,
            dominant_colors=["#3C9A5A", "#FBF8F1"],
            zones=[
                ComponentZone(
                    zone_id="prestige",
                    label="왼쪽 위",
                    label_en="Top Left",
                    short="점수",
                    short_en="Score",
                    role="info",
                    rect=[0.0, 0.0, 0.42, 0.21],
                    order=1,
                    example=1,
                    note="이 카드를 사면 얻는 점수예요. 숫자가 없으면 0점이에요.",
                    note_en="Prestige points earned when buying this card (0 if blank).",
                    rule_page=3,
                ),
                ComponentZone(
                    zone_id="bonus",
                    label="오른쪽 위",
                    label_en="Top Right",
                    short="보너스",
                    short_en="Bonus",
                    role="reward",
                    rect=[0.7, 0.0, 0.3, 0.21],
                    order=2,
                    icon_ids=["gem_ruby"],
                    note="산 뒤부터 계속 쓰는 할인이에요. 이 색 보석이 하나 덜 들어요.",
                    note_en="Permanent discount of this gem color on future purchases.",
                    rule_page=3,
                ),
                ComponentZone(
                    zone_id="cost",
                    label="왼쪽 아래",
                    label_en="Bottom Left",
                    short="비용",
                    short_en="Cost",
                    role="cost",
                    rect=[0.0, 0.52, 0.28, 0.48],
                    order=3,
                    example="파2 흰2 검1",
                    note="이만큼의 보석(할인 포함)을 내야 살 수 있어요.",
                    note_en="Gem tokens required to buy this card (after discounts).",
                    rule_page=3,
                ),
                ComponentZone(
                    zone_id="art",
                    label="가운데",
                    label_en="Center",
                    short="그림",
                    short_en="Art",
                    role="decor",
                    rect=[0.3, 0.24, 0.7, 0.76],
                    order=4,
                    note="분위기용 그림이라 규칙과는 관계없어요. 신경 쓰지 않아도 돼요.",
                    note_en="Decorative illustration with no gameplay effect.",
                    rule_page=3,
                ),
            ],
        )
        changed = True

    if not changed:
        return recipe, False
    return (
        recipe.model_copy(update={"icon_legend": new_legend, "component_layouts": new_layouts}),
        True,
    )


def migrate_recipe(recipe: GameRecipe) -> tuple[GameRecipe, bool]:
    """Return migrated recipe and whether any changes were needed."""
    recipe, changed = _enrich_splendor_layouts(recipe)
    new_components: list[GameComponentSpec] = []
    for comp in recipe.components:
        desired_icon = build_default_icon(comp, recipe.game_id)
        updates: dict[str, object] = {}
        if (
            comp.icon is None
            or desired_icon.variants != comp.icon.variants
            or desired_icon.label != comp.icon.label
            or desired_icon.layout != comp.icon.layout
            or desired_icon.stack != comp.icon.stack
        ):
            updates["icon"] = desired_icon

        spl_meta = (
            _SPLENDOR_COMP_META.get(comp.component_id) if recipe.game_id == "splendor" else None
        )
        default_sum_ko, default_sum_en = _ZONE_ROLE_SUMMARY_KO.get(
            comp.role, ("게임 진행에 사용하는 구성물입니다.", "Component used during play.")
        )
        default_app_ko, default_app_en = _KIND_APPEARANCE.get(
            comp.kind, ("인쇄된 보드게임 구성물", "Printed tabletop component")
        )
        if not comp.summary:
            updates["summary"] = (spl_meta["summary"] if spl_meta else None) or default_sum_ko
        if not comp.summary_en:
            updates["summary_en"] = (
                (spl_meta["summary_en"] if spl_meta else None) or default_sum_en
            )
        if not comp.appearance:
            updates["appearance"] = (
                (spl_meta["appearance"] if spl_meta else None) or default_app_ko
            )
        if not comp.appearance_en:
            updates["appearance_en"] = (
                (spl_meta["appearance_en"] if spl_meta else None) or default_app_en
            )
        if comp.source_page is None and spl_meta and spl_meta.get("source_page"):
            updates["source_page"] = spl_meta["source_page"]
        if comp.component_id in recipe.component_layouts and not comp.has_anatomy:
            updates["has_anatomy"] = True

        if updates:
            comp = comp.model_copy(update=updates)
            changed = True
        new_components.append(comp)

    working = recipe.model_copy(update={"components": new_components})

    new_chapters = []
    for ch in working.chapters:
        new_steps = []
        for st in ch.steps:
            updated_step = st
            if (
                working.game_id == "splendor"
                and st.step_id == "spl_concept_1"
                and "spl:comp:cards" in working.component_layouts
            ):
                want_scene = StepScene(
                    type="anatomy",
                    focus_component_ids=["spl:comp:cards"],
                    focus_zone_ids=["prestige", "bonus", "cost", "art"],
                )
                if st.scene != want_scene:
                    updated_step = updated_step.model_copy(update={"scene": want_scene})
                    changed = True
            elif (
                working.game_id == "splendor"
                and st.step_id == "spl_act_gems"
                and not st.action_variants
            ):
                mut0 = st.mutations[0] if st.mutations else ComponentMutation(
                    verb="gain",
                    target_component_id="spl:comp:gem_tokens",
                    target_label="보석 토큰",
                    amount=3,
                    from_zone="supply",
                    to_zone="player_1",
                )
                mut_diff3 = mut0.model_copy(
                    update={
                        "amount": 3,
                        "amount_note": "서로 다른 색 3개",
                        "amount_note_en": "3 different colors",
                    }
                )
                mut_same2 = mut0.model_copy(
                    update={
                        "amount": 2,
                        "variant_id": "sapphire",
                        "amount_note": "4개 이상 남은 같은 색 2개",
                        "amount_note_en": "2 of same color (4+ in supply)",
                    }
                )
                updated_step = updated_step.model_copy(
                    update={
                        "mutations": [mut_diff3, mut_same2],
                        "action_variants": [
                            ActionVariant(
                                label="A. 다른 색 3개",
                                label_en="A. 3 Different",
                                mutation_indexes=[0],
                            ),
                            ActionVariant(
                                label="B. 같은 색 2개",
                                label_en="B. 2 Same (4+ left)",
                                mutation_indexes=[1],
                            ),
                        ],
                    }
                )
                changed = True
            elif working.game_id == "splendor" and st.step_id == "spl_setup_nobles":
                want_scene = StepScene(
                    type="component_focus",
                    focus_component_ids=["spl:comp:cards", "spl:comp:nobles"],
                )
                if st.scene != want_scene:
                    updated_step = updated_step.model_copy(update={"scene": want_scene})
                    changed = True
            else:
                inferred = infer_scene_for_step(updated_step, ch.chapter_id.value, working)
                if updated_step.scene != inferred:
                    updated_step = updated_step.model_copy(update={"scene": inferred})
                    changed = True
            new_steps.append(updated_step)
        new_chapters.append(ch.model_copy(update={"steps": new_steps}))

    if not changed:
        return working, False
    return working.model_copy(update={"chapters": new_chapters}), True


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
