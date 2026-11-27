from dataclasses import dataclass

from app.schemas.recipe import (
    CameraFocus,
    CanvasPlacement,
    GameRecipe,
    NormalizedBBox,
    OverlayRef,
    SlideStep,
    TableLayer,
    TableZone,
)

# Normalized canvas constants synchronized with frontend/src/lib/tabletop-scene.ts
TABLETOP_LOGICAL_WIDTH = 960.0
TABLETOP_LOGICAL_HEIGHT = 560.0
SEAT_BADGE_W = 86.0 / TABLETOP_LOGICAL_WIDTH
SEAT_BADGE_H = 34.0 / TABLETOP_LOGICAL_HEIGHT
MAX_SEAT_BOARD_SIZE = 0.14

_SEAT_PRESETS: dict[int, tuple[tuple[float, float], ...]] = {
    2: ((0.5, 0.945), (0.5, 0.055)),
    3: ((0.5, 0.945), (0.075, 0.09), (0.925, 0.09)),
    4: ((0.5, 0.945), (0.056, 0.5), (0.5, 0.055), (0.944, 0.5)),
    5: ((0.5, 0.945), (0.056, 0.62), (0.18, 0.055), (0.82, 0.055), (0.944, 0.62)),
}

# Strict 3-zone center & supply coordinates (x in [0.275..0.725], y in [0.295..0.720]),
# guaranteed clear of 2P..5P seats and personal player boards.
_SHARED_CENTER_SLOTS: tuple[tuple[float, float, float, float], ...] = (
    (0.57, 0.42, 0.28, 0.20),
    (0.57, 0.62, 0.24, 0.16),
    (0.47, 0.42, 0.16, 0.16),
    (0.66, 0.42, 0.16, 0.16),
    (0.47, 0.62, 0.14, 0.14),
    (0.66, 0.62, 0.14, 0.14),
    (0.57, 0.33, 0.20, 0.10),
    (0.45, 0.34, 0.14, 0.10),
)

_SUPPLY_SLOTS: tuple[tuple[float, float, float, float], ...] = (
    (0.34, 0.35, 0.12, 0.11),
    (0.34, 0.47, 0.12, 0.11),
    (0.34, 0.59, 0.12, 0.11),
    (0.34, 0.68, 0.12, 0.08),
)

# Transient slots strictly inside the central arena away from all 2P..5P seats
_TRANSIENT_SAFE_POCKETS: tuple[tuple[float, float, float, float], ...] = (
    (0.34, 0.36, 0.12, 0.11),
    (0.67, 0.36, 0.12, 0.11),
    (0.47, 0.64, 0.12, 0.11),
    (0.66, 0.64, 0.12, 0.11),
)

_FALLBACK_SCAN_POINTS: tuple[tuple[float, float], ...] = tuple(
    (round(0.31 + col * 0.09, 3), round(0.33 + row * 0.10, 3))
    for row in range(4)
    for col in range(5)
)


@dataclass(frozen=True)
class RectBox:
    """Center-anchored normalized canvas bounding box for collision detection."""

    x0: float
    y0: float
    w: float
    h: float


def _from_center(cx: float, cy: float, w: float, h: float) -> RectBox:
    return RectBox(x0=max(0.0, cx - w * 0.5), y0=max(0.0, cy - h * 0.5), w=w, h=h)


def _rect_iou(a: RectBox, b: RectBox) -> float:
    ix0 = max(a.x0, b.x0)
    iy0 = max(a.y0, b.y0)
    ix1 = min(a.x0 + a.w, b.x0 + b.w)
    iy1 = min(a.y0 + a.h, b.y0 + b.h)
    iw = max(0.0, ix1 - ix0)
    ih = max(0.0, iy1 - iy0)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    union = (a.w * a.h) + (b.w * b.h) - inter
    return inter / max(1e-9, union)


def _project_seat_pos(sx: float, sy: float) -> tuple[float, float]:
    cx = 0.185 if sx < 0.12 else 0.815 if sx > 0.88 else sx
    if sy > 0.88:
        cy = 0.82
    elif sy < 0.12:
        cy = 0.215 if (sx < 0.12 or sx > 0.88) else 0.185
    else:
        cy = sy
    return cx, cy


def _reserved_seat_rects(player_counts: list[int]) -> list[RectBox]:
    """Reserve seat badges across every supported player count."""
    reserved: list[RectBox] = []
    for pc in player_counts:
        coords = _SEAT_PRESETS.get(pc, _SEAT_PRESETS[4])[:pc]
        for sx, sy in coords:
            reserved.append(_from_center(sx, sy, SEAT_BADGE_W, SEAT_BADGE_H))
    return reserved


def _aspect_fit_dims(
    bbox: NormalizedBBox,
    layer: TableLayer,
    max_w: float,
    max_h: float,
) -> tuple[float, float]:
    """Preserve PDF aspect ratio inside layer-appropriate canvas bounds."""
    layer_caps: dict[TableLayer, tuple[float, float]] = {
        TableLayer.BOARD: (0.28, 0.20),
        TableLayer.ZONE: (0.18, 0.16),
        TableLayer.PIECE: (0.11, 0.12),
        TableLayer.TOKEN: (0.08, 0.08),
    }
    cap_w, cap_h = layer_caps.get(layer, (0.16, 0.18))
    bound_w = min(max_w, cap_w)
    bound_h = min(max_h, cap_h)
    # Approximate portrait rulebook page ratio (8.5 : 11) in logical 960x560 space
    src_w = max(0.02, bbox.w * 850.0 / TABLETOP_LOGICAL_WIDTH)
    src_h = max(0.02, bbox.h * 1100.0 / TABLETOP_LOGICAL_HEIGHT)
    scale = min(bound_w / src_w, bound_h / src_h)
    w = max(0.07, min(bound_w, round(src_w * scale, 4)))
    h = max(0.07, min(bound_h, round(src_h * scale, 4)))
    return w, h


def _collides(candidate: RectBox, occupied: list[RectBox], iou_limit: float = 0.005) -> bool:
    if candidate.x0 < 0.01 or candidate.y0 < 0.01:
        return True
    if candidate.x0 + candidate.w > 0.99 or candidate.y0 + candidate.h > 0.99:
        return True
    return any(_rect_iou(candidate, rect) > iou_limit for rect in occupied)


def _find_free_slot(
    ref: OverlayRef,
    occupied: list[RectBox],
    *,
    is_transient: bool,
) -> tuple[float, float, float, float]:
    zone = ref.placement.zone
    layer = ref.placement.layer
    if is_transient:
        candidates = _TRANSIENT_SAFE_POCKETS + _SUPPLY_SLOTS + _SHARED_CENTER_SLOTS
    elif zone == TableZone.SUPPLY:
        candidates = _SUPPLY_SLOTS + _SHARED_CENTER_SLOTS
    else:
        candidates = _SHARED_CENTER_SLOTS + _SUPPLY_SLOTS

    for cx, cy, max_w, max_h in candidates:
        w, h = _aspect_fit_dims(ref.source_bbox, layer, max_w, max_h)
        if (
            (
                _from_center(cx, cy, w, h).y0 < 0.285
                or _from_center(cx, cy, w, h).y0 + h > 0.73
                or _from_center(cx, cy, w, h).x0 < 0.27
                or _from_center(cx, cy, w, h).x0 + w > 0.735
            )
            and zone
            in {
                TableZone.CENTER,
                TableZone.SUPPLY,
            }
        ):
            continue
        box = _from_center(cx, cy, w, h)
        if not _collides(box, occupied):
            return cx, cy, w, h

    # Fallback dense grid scan for crowded multi-board recipes
    for cx, cy in _FALLBACK_SCAN_POINTS:
        for shrink in (1.0, 0.8, 0.65):
            w, h = _aspect_fit_dims(ref.source_bbox, layer, 0.18 * shrink, 0.18 * shrink)
            box = _from_center(cx, cy, w, h)
            if not _collides(box, occupied):
                return cx, cy, w, h

    return 0.5, 0.45, 0.12, 0.12


def _seat_zone_rects(zone: TableZone, player_counts: list[int]) -> list[RectBox]:
    rects: list[RectBox] = []
    for pc in player_counts:
        coords = _SEAT_PRESETS.get(pc, _SEAT_PRESETS[4])[:pc]
        if zone == TableZone.ALL_PLAYERS:
            indices = range(len(coords))
        else:
            seat_idx = int(zone.value.split("_")[1]) - 1
            indices = [seat_idx] if 0 <= seat_idx < len(coords) else []
        for idx in indices:
            px, py = _project_seat_pos(*coords[idx])
            rects.append(_from_center(px, py, MAX_SEAT_BOARD_SIZE, MAX_SEAT_BOARD_SIZE))
    return rects


def solve_recipe_layout(recipe: GameRecipe) -> GameRecipe:
    """Deterministically assign collision-free tabletop coordinates across 2P..N supported seats."""
    counts = recipe.supported_player_counts
    base_reserved = _reserved_seat_rects(counts)
    # Pre-reserve seat projection areas whenever any step uses personal-seat boards
    seat_reserved: list[RectBox] = []
    for ch in recipe.chapters:
        for st in ch.steps:
            for ref in st.overlay_refs:
                z = ref.placement.zone
                if z == TableZone.ALL_PLAYERS or z.value.startswith("player_"):
                    seat_reserved.extend(_seat_zone_rects(z, counts))

    persistent_placements: dict[str, tuple[CanvasPlacement, RectBox]] = {}
    persistent_occupied: list[RectBox] = list(base_reserved) + list(seat_reserved)
    updated_chapters = []

    for ch in recipe.chapters:
        updated_steps: list[SlideStep] = []
        for st in ch.steps:
            step_occupied = list(persistent_occupied)
            new_refs: list[OverlayRef] = []

            for ref in st.overlay_refs:
                zone = ref.placement.zone
                if zone == TableZone.ALL_PLAYERS or zone.value.startswith("player_"):
                    w = min(ref.placement.w or MAX_SEAT_BOARD_SIZE, MAX_SEAT_BOARD_SIZE)
                    h = min(ref.placement.h or MAX_SEAT_BOARD_SIZE, MAX_SEAT_BOARD_SIZE)
                    solved = ref.placement.model_copy(update={"x": 0.5, "y": 0.82, "w": w, "h": h})
                    new_refs.append(ref.model_copy(update={"placement": solved}))
                    continue

                if ref.placement.persist and ref.ref_id in persistent_placements:
                    pinned_placement, _ = persistent_placements[ref.ref_id]
                    solved = pinned_placement.model_copy(
                        update={
                            "highlight": ref.placement.highlight,
                            "count_badge": ref.placement.count_badge,
                            "count_badge_en": ref.placement.count_badge_en,
                        }
                    )
                    new_refs.append(ref.model_copy(update={"placement": solved}))
                    continue

                cx, cy, w, h = _find_free_slot(
                    ref,
                    step_occupied,
                    is_transient=not ref.placement.persist,
                )
                solved = ref.placement.model_copy(
                    update={"x": round(cx, 4), "y": round(cy, 4), "w": w, "h": h}
                )
                box = _from_center(cx, cy, w, h)
                step_occupied.append(box)
                if ref.placement.persist:
                    persistent_occupied.append(box)
                    persistent_placements[ref.ref_id] = (solved, box)

                new_refs.append(ref.model_copy(update={"placement": solved}))

            focus = st.camera_focus
            if focus is None and new_refs:
                focus = CameraFocus(target_ref_id=new_refs[0].ref_id, zoom=1.8, dim_others=True)
            updated_steps.append(
                st.model_copy(update={"overlay_refs": new_refs, "camera_focus": focus})
            )
        updated_chapters.append(ch.model_copy(update={"steps": updated_steps}))

    return recipe.model_copy(update={"chapters": updated_chapters})
