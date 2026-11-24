import type {
  ActionArrow,
  Locale,
  OverlayRef,
  SlideStep,
  TableLayer,
  TableZone,
} from "@/types/recipe";

export interface TabletopSeat {
  seatNumber: number;
  zone: TableZone;
  label: string;
  x: number;
  y: number;
}

export interface TabletopItem {
  id: string;
  ref: OverlayRef;
  stepId: string;
  stepTitle: string;
  zone: TableZone;
  layer: TableLayer;
  x: number;
  y: number;
  w: number;
  h: number;
  label: string;
  isCurrentStep: boolean;
  countBadge: string | null;
}

export interface TabletopArrow {
  fromX: number;
  fromY: number;
  toX: number;
  toY: number;
  label: string;
}

export interface TabletopScene {
  playerCount: number;
  seats: TabletopSeat[];
  items: TabletopItem[];
  arrows: TabletopArrow[];
}

export interface TabletopCamera {
  centerX: number;
  centerY: number;
  zoom: number;
  focusedItemId: string | null;
  dimOthers: boolean;
}

export const TABLETOP_LOGICAL_WIDTH = 960;
export const TABLETOP_LOGICAL_HEIGHT = 560;
export const SEAT_BADGE_WIDTH = 86;
export const SEAT_BADGE_HEIGHT = 34;
export const CROP_LOGICAL_WIDTH = 760;
export const CROP_LOGICAL_HEIGHT = 400;

export interface NormalizedRect {
  id: string;
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface CropLayoutBox {
  ref: OverlayRef;
  dx: number;
  dy: number;
  dw: number;
  dh: number;
  labelX: number;
  labelY: number;
  labelMaxW: number;
  normRect: NormalizedRect;
}

export interface SubCropCell {
  index: number;
  dx: number;
  dy: number;
  dw: number;
  dh: number;
}

/**
 * Lay out individual sub-cropped component sprites (e.g. 6 Innovation tiles out of 18)
 * inside a container rectangle without overlap while preserving aspect ratios.
 */
export function computeSubCropCells(
  containerX: number,
  containerY: number,
  containerW: number,
  containerH: number,
  subDims: ReadonlyArray<{ sw: number; sh: number }>,
  preferredCols?: number | null,
  padding = 6,
  gap = 5,
): SubCropCell[] {
  const count = subDims.length;
  if (count === 0 || containerW <= 0 || containerH <= 0) return [];

  const innerW = Math.max(4, containerW - padding * 2);
  const innerH = Math.max(4, containerH - padding * 2);

  let bestCols = preferredCols && preferredCols >= 1 ? Math.min(count, preferredCols) : 1;
  if (!preferredCols || preferredCols < 1) {
    let bestArea = -1;
    for (let c = 1; c <= count; c++) {
      const r = Math.ceil(count / c);
      const cellW = Math.max(2, (innerW - gap * (c - 1)) / c);
      const cellH = Math.max(2, (innerH - gap * (r - 1)) / r);
      let area = 0;
      for (const dim of subDims) {
        const fit = Math.min(cellW / Math.max(1, dim.sw), cellH / Math.max(1, dim.sh));
        area += dim.sw * fit * (dim.sh * fit);
      }
      if (area > bestArea) {
        bestArea = area;
        bestCols = c;
      }
    }
  }

  const rows = Math.ceil(count / bestCols);
  const cellW = Math.max(2, (innerW - gap * (bestCols - 1)) / bestCols);
  const cellH = Math.max(2, (innerH - gap * (rows - 1)) / rows);
  const offsetX = containerX + padding;
  const offsetY = containerY + padding;

  return subDims.map((dim, idx) => {
    const col = idx % bestCols;
    const row = Math.floor(idx / bestCols);
    const cellLeft = offsetX + col * (cellW + gap);
    const cellTop = offsetY + row * (cellH + gap);
    const fit = Math.max(
      0.01,
      Math.min(cellW / Math.max(1, dim.sw), cellH / Math.max(1, dim.sh)),
    );
    const dw = dim.sw * fit;
    const dh = dim.sh * fit;
    return {
      index: idx,
      dx: cellLeft + (cellW - dw) / 2,
      dy: cellTop + (cellH - dh) / 2,
      dw,
      dh,
    };
  });
}

export function computeRectIoU(a: NormalizedRect, b: NormalizedRect): number {
  const ix0 = Math.max(a.x, b.x);
  const iy0 = Math.max(a.y, b.y);
  const ix1 = Math.min(a.x + a.w, b.x + b.w);
  const iy1 = Math.min(a.y + a.h, b.y + b.h);
  const iw = Math.max(0, ix1 - ix0);
  const ih = Math.max(0, iy1 - iy0);
  const inter = iw * ih;
  if (inter <= 0) return 0;
  const union = a.w * a.h + b.w * b.h - inter;
  return union > 0 ? inter / union : 0;
}

export function computeSeatBadgeRects(seats: TabletopSeat[]): NormalizedRect[] {
  const badgeW = SEAT_BADGE_WIDTH / TABLETOP_LOGICAL_WIDTH;
  const badgeH = SEAT_BADGE_HEIGHT / TABLETOP_LOGICAL_HEIGHT;
  return seats.map((seat) => ({
    id: `seat_badge_${seat.seatNumber}`,
    x: Math.max(0, seat.x - badgeW / 2),
    y: Math.max(0, seat.y - badgeH / 2),
    w: badgeW,
    h: badgeH,
  }));
}

export function computeTabletopItemRect(item: TabletopItem): NormalizedRect {
  return {
    id: item.id,
    x: Math.max(0, item.x - item.w / 2),
    y: Math.max(0, item.y - item.h / 2),
    w: item.w,
    h: item.h,
  };
}

/**
 * Compute non-overlapping grid cells for Rulebook Crop View so each crop fills
 * the maximum aspect-preserved area inside its assigned grid tile.
 */
export function computeCropGridLayout(
  refs: OverlayRef[],
  pageDimsByRefId?: Record<string, { sw: number; sh: number }>,
): CropLayoutBox[] {
  const count = refs.length;
  if (count === 0) return [];

  const cols = count === 1 ? 1 : count <= 4 ? 2 : Math.ceil(Math.sqrt(count));
  const rows = Math.ceil(count / cols);
  const outerPad = 12;
  const gap = 10;
  const labelH = 22;

  const usableW = CROP_LOGICAL_WIDTH - outerPad * 2 - gap * (cols - 1);
  const usableH = CROP_LOGICAL_HEIGHT - outerPad * 2 - gap * (rows - 1);
  const cellW = usableW / cols;
  const cellH = usableH / rows;

  return refs.map((ref, idx) => {
    const col = idx % cols;
    const row = Math.floor(idx / cols);
    const cellX = outerPad + col * (cellW + gap);
    const cellY = outerPad + row * (cellH + gap);

    const dims = pageDimsByRefId?.[ref.ref_id];
    const sw = dims ? Math.max(16, dims.sw) : Math.max(16, ref.source_bbox.w * 850);
    const sh = dims ? Math.max(16, dims.sh) : Math.max(16, ref.source_bbox.h * 1100);

    const maxDrawW = Math.max(24, cellW - 8);
    const maxDrawH = Math.max(24, cellH - labelH - 6);
    const fitScale = Math.min(maxDrawW / sw, maxDrawH / sh);
    const dw = sw * fitScale;
    const dh = sh * fitScale;

    const dx = cellX + (cellW - dw) / 2;
    const dy = cellY + labelH + (maxDrawH - dh) / 2;
    const labelY = Math.max(4, dy - labelH);

    return {
      ref,
      dx,
      dy,
      dw,
      dh,
      labelX: cellX + 4,
      labelY,
      labelMaxW: cellW - 8,
      normRect: {
        id: ref.ref_id,
        x: dx / CROP_LOGICAL_WIDTH,
        y: dy / CROP_LOGICAL_HEIGHT,
        w: dw / CROP_LOGICAL_WIDTH,
        h: dh / CROP_LOGICAL_HEIGHT,
      },
    };
  });
}

export const DEFAULT_CAMERA: TabletopCamera = {
  centerX: 0.5,
  centerY: 0.5,
  zoom: 1.0,
  focusedItemId: null,
  dimOthers: false,
};

export function clampCamera(camera: TabletopCamera): TabletopCamera {
  const rawZoom = Number.isFinite(camera.zoom) ? camera.zoom : 1.0;
  const zoom = Math.min(3.5, Math.max(1.0, Math.round(rawZoom * 100) / 100));
  if (zoom <= 1.01) {
    return {
      ...camera,
      centerX: 0.5,
      centerY: 0.5,
      zoom: 1.0,
    };
  }
  const halfSpan = 0.5 / zoom;
  const rawCenterX = Number.isFinite(camera.centerX) ? camera.centerX : 0.5;
  const rawCenterY = Number.isFinite(camera.centerY) ? camera.centerY : 0.5;
  return {
    ...camera,
    zoom,
    centerX: Math.min(1 - halfSpan, Math.max(halfSpan, rawCenterX)),
    centerY: Math.min(1 - halfSpan, Math.max(halfSpan, rawCenterY)),
  };
}

export function computeBoardZoom(item: TabletopItem): number {
  const dominant = Math.max(item.w, item.h);
  return Math.min(2.8, Math.max(1.5, Math.round((0.68 / Math.max(0.12, dominant)) * 10) / 10));
}

export function computePdfRenderScale(zoom: number, viewportWidth: number, dpr: number): number {
  const safeDpr = Math.min(2, Math.max(1, Number.isFinite(dpr) ? dpr : 1));
  if (viewportWidth > 0 && viewportWidth < 768) {
    return Math.min(2.0, Math.max(1.25, safeDpr * (zoom > 1.3 ? 1.2 : 1.0)));
  }
  return Math.min(3.5, Math.max(1.75, safeDpr * (zoom > 1.3 ? 1.75 : 1.25)));
}

export function focusOnItem(item: TabletopItem, zoom?: number, dimOthers = true): TabletopCamera {
  return clampCamera({
    centerX: item.x,
    centerY: item.y,
    zoom: zoom ?? computeBoardZoom(item),
    focusedItemId: item.id,
    dimOthers,
  });
}

export function resolveStepCamera(
  step: SlideStep | undefined,
  scene: TabletopScene,
): TabletopCamera {
  const focus = step?.camera_focus;
  if (!focus) return DEFAULT_CAMERA;

  if (focus.target_ref_id) {
    const exact = scene.items.find(
      (item) =>
        item.id === focus.target_ref_id ||
        item.ref.ref_id === focus.target_ref_id ||
        item.id.startsWith(`${focus.target_ref_id}__seat_1`),
    );
    if (exact) {
      return focusOnItem(exact, focus.zoom, focus.dim_others);
    }
  }

  if (focus.target_zone) {
    const zoneMatch = scene.items.find((item) => item.zone === focus.target_zone);
    if (zoneMatch) {
      return focusOnItem(zoneMatch, focus.zoom, focus.dim_others);
    }
    const anchor = resolveZoneAnchor(focus.target_zone, scene.seats);
    return clampCamera({
      centerX: anchor.x,
      centerY: anchor.y,
      zoom: focus.zoom,
      focusedItemId: null,
      dimOthers: focus.dim_others,
    });
  }

  return DEFAULT_CAMERA;
}

export function screenToWorldNorm(
  screenNormX: number,
  screenNormY: number,
  camera: TabletopCamera,
): { x: number; y: number } {
  return {
    x: camera.centerX + (screenNormX - 0.5) / camera.zoom,
    y: camera.centerY + (screenNormY - 0.5) / camera.zoom,
  };
}

export function hitTestTabletopItem(
  scene: TabletopScene,
  screenNormX: number,
  screenNormY: number,
  camera: TabletopCamera,
): TabletopItem | null {
  const world = screenToWorldNorm(screenNormX, screenNormY, camera);
  // Traverse top-most Z-order first
  for (let i = scene.items.length - 1; i >= 0; i--) {
    const item = scene.items[i];
    if (
      world.x >= item.x - item.w / 2 &&
      world.x <= item.x + item.w / 2 &&
      world.y >= item.y - item.h / 2 &&
      world.y <= item.y + item.h / 2
    ) {
      return item;
    }
  }
  return null;
}

const LAYER_ORDER: Record<TableLayer, number> = {
  board: 0,
  zone: 1,
  piece: 2,
  token: 3,
};

function inferLayer(ref: OverlayRef): TableLayer {
  if (ref.placement.layer) return ref.placement.layer;
  if (ref.fallback_icon.shape === "board") return "board";
  if (ref.fallback_icon.shape === "token" || ref.fallback_icon.shape === "cube") return "token";
  return "piece";
}

function resolveDimensions(ref: OverlayRef, layer: TableLayer): { w: number; h: number } {
  const scale = ref.placement.scale ?? 1.0;
  if (ref.placement.w && ref.placement.h) {
    return { w: ref.placement.w, h: ref.placement.h };
  }
  switch (layer) {
    case "board":
      return { w: 0.38 * scale, h: 0.44 * scale };
    case "zone":
      return { w: 0.22 * scale, h: 0.24 * scale };
    case "token":
      return { w: 0.09 * scale, h: 0.12 * scale };
    case "piece":
    default:
      return { w: 0.14 * scale, h: 0.18 * scale };
  }
}

export function getSeatLayout(playerCount: number, locale: Locale = "ko"): TabletopSeat[] {
  const presets: Record<number, Array<{ x: number; y: number }>> = {
    2: [
      { x: 0.5, y: 0.945 },
      { x: 0.5, y: 0.055 },
    ],
    3: [
      { x: 0.5, y: 0.945 },
      { x: 0.075, y: 0.09 },
      { x: 0.925, y: 0.09 },
    ],
    4: [
      { x: 0.5, y: 0.945 },
      { x: 0.056, y: 0.5 },
      { x: 0.5, y: 0.055 },
      { x: 0.944, y: 0.5 },
    ],
    5: [
      { x: 0.5, y: 0.945 },
      { x: 0.056, y: 0.62 },
      { x: 0.18, y: 0.055 },
      { x: 0.82, y: 0.055 },
      { x: 0.944, y: 0.62 },
    ],
  };

  const coords = presets[playerCount] ?? presets[4];
  return coords.slice(0, playerCount).map((pos, idx) => ({
    seatNumber: idx + 1,
    zone: `player_${idx + 1}` as TableZone,
    label: idx === 0 ? (locale === "en" ? "1P (You)" : "1P (나)") : `${idx + 1}P`,
    x: pos.x,
    y: pos.y,
  }));
}

export function resolveZoneAnchor(
  zone: TableZone,
  seats: TabletopSeat[],
): { x: number; y: number } {
  if (zone === "center") return { x: 0.46, y: 0.48 };
  if (zone === "supply") return { x: 0.22, y: 0.48 };
  if (zone === "all_players") {
    return seats[0] ? { x: seats[0].x, y: seats[0].y - 0.12 } : { x: 0.5, y: 0.8 };
  }
  const seat = seats.find((s) => s.zone === zone);
  return seat ? { x: seat.x, y: seat.y } : { x: 0.5, y: 0.5 };
}

function projectSeatBoardPosition(seat: TabletopSeat): { x: number; y: number } {
  // Position personal boards clearly inside seat badges while keeping shared center clear
  const cx = seat.x < 0.12 ? 0.185 : seat.x > 0.88 ? 0.815 : seat.x;
  const cy =
    seat.y > 0.88
      ? 0.82
      : seat.y < 0.12
        ? seat.x < 0.12 || seat.x > 0.88
          ? 0.215
          : 0.185
        : seat.y;
  return {
    x: cx,
    y: cy,
  };
}

/**
 * Build a multi-board, layered Tabletop-Simulator-style scene:
 * - Unfolds multiple shared boards simultaneously in the center/supply zones
 * - Replicates `all_players` personal boards at every active seat (1..playerCount)
 * - Sorts Z-order so boards/zones sit underneath pieces & tokens
 */
function localizeInline(ko: string, en: string | null | undefined, locale: Locale): string {
  return locale === "en" && en && en.trim().length > 0 ? en : ko;
}

export function buildTabletopScene(
  steps: SlideStep[],
  activeIndex: number,
  playerCount: number,
  locale: Locale = "ko",
): TabletopScene {
  const seats = getSeatLayout(playerCount, locale);
  const clampedIndex = Math.max(0, Math.min(activeIndex, Math.max(0, steps.length - 1)));
  const itemByKey = new Map<string, TabletopItem>();

  for (let i = 0; i <= clampedIndex; i++) {
    const step = steps[i];
    if (!step) continue;
    const isCurrent = i === clampedIndex;
    const refs = step.overlay_refs ?? [];
    const localizedStepTitle = localizeInline(step.title, step.title_en, locale);

    for (const ref of refs) {
      const persist = ref.placement.persist ?? true;
      if (!isCurrent && !persist) continue;

      const zone = ref.placement.zone ?? "center";
      const layer = inferLayer(ref);
      const dims = resolveDimensions(ref, layer);
      const refLabel = localizeInline(ref.label, ref.label_en, locale);
      const rawBadge =
        locale === "en"
          ? (ref.placement.count_badge_en ??
            ref.placement.count_badge ??
            ref.fallback_icon.quantity_label_en ??
            ref.fallback_icon.quantity_label ??
            null)
          : (ref.placement.count_badge ?? ref.fallback_icon.quantity_label ?? null);

      if (zone === "all_players") {
        for (const seat of seats) {
          const pos = projectSeatBoardPosition(seat);
          const itemId = `${ref.ref_id}__seat_${seat.seatNumber}`;
          itemByKey.set(itemId, {
            id: itemId,
            ref,
            stepId: step.step_id,
            stepTitle: localizedStepTitle,
            zone: seat.zone,
            layer,
            x: pos.x,
            y: pos.y,
            w: Math.min(ref.placement.w ?? 0.14, 0.14),
            h: Math.min(ref.placement.h ?? 0.14, 0.14),
            label: `${seat.seatNumber}P ${refLabel}`,
            isCurrentStep: isCurrent,
            countBadge: seat.seatNumber === 1 ? rawBadge : null,
          });
        }
        continue;
      }

      itemByKey.set(ref.ref_id, {
        id: ref.ref_id,
        ref,
        stepId: step.step_id,
        stepTitle: localizedStepTitle,
        zone,
        layer,
        x: ref.placement.x,
        y: ref.placement.y,
        w: dims.w,
        h: dims.h,
        label: refLabel,
        isCurrentStep: isCurrent,
        countBadge: rawBadge,
      });
    }
  }

  // If initial overview step has no refs, show dimmed setup preview so tabletop isn't blank
  if (clampedIndex === 0 && itemByKey.size === 0) {
    const previewStep = steps.find((s) => (s.overlay_refs ?? []).length > 0);
    if (previewStep) {
      const previewTitle = localizeInline(previewStep.title, previewStep.title_en, locale);
      for (const ref of previewStep.overlay_refs ?? []) {
        const zone = ref.placement.zone ?? "center";
        const layer = inferLayer(ref);
        const dims = resolveDimensions(ref, layer);
        const refLabel = localizeInline(ref.label, ref.label_en, locale);
        const rawBadge =
          locale === "en"
            ? (ref.placement.count_badge_en ??
              ref.placement.count_badge ??
              ref.fallback_icon.quantity_label_en ??
              ref.fallback_icon.quantity_label ??
              null)
            : (ref.placement.count_badge ?? ref.fallback_icon.quantity_label ?? null);
        if (zone === "all_players") {
          for (const seat of seats) {
            const pos = projectSeatBoardPosition(seat);
            const itemId = `${ref.ref_id}__seat_${seat.seatNumber}`;
            itemByKey.set(itemId, {
              id: itemId,
              ref,
              stepId: previewStep.step_id,
              stepTitle: previewTitle,
              zone: seat.zone,
              layer,
              x: pos.x,
              y: pos.y,
              w: Math.min(ref.placement.w ?? 0.14, 0.14),
              h: Math.min(ref.placement.h ?? 0.14, 0.14),
              label: `${seat.seatNumber}P ${refLabel}`,
              isCurrentStep: false,
              countBadge: seat.seatNumber === 1 ? rawBadge : null,
            });
          }
        } else {
          itemByKey.set(ref.ref_id, {
            id: ref.ref_id,
            ref,
            stepId: previewStep.step_id,
            stepTitle: previewTitle,
            zone,
            layer,
            x: ref.placement.x,
            y: ref.placement.y,
            w: dims.w,
            h: dims.h,
            label: refLabel,
            isCurrentStep: false,
            countBadge: rawBadge,
          });
        }
      }
    }
  }

  const sortedItems = Array.from(itemByKey.values()).sort((a, b) => {
    const layerDiff = LAYER_ORDER[a.layer] - LAYER_ORDER[b.layer];
    if (layerDiff !== 0) return layerDiff;
    if (a.isCurrentStep !== b.isCurrentStep) return a.isCurrentStep ? 1 : -1;
    return 0;
  });

  const activeStep = steps[clampedIndex];
  const rawArrows: ActionArrow[] = activeStep?.action_arrows ?? [];
  const arrows: TabletopArrow[] = rawArrows.map((arrow) => {
    const fromPt = resolveZoneAnchor(arrow.from_zone, seats);
    const toPt = resolveZoneAnchor(arrow.to_zone, seats);
    return {
      fromX: fromPt.x,
      fromY: fromPt.y,
      toX: toPt.x,
      toY: toPt.y,
      label: localizeInline(arrow.label, arrow.label_en, locale),
    };
  });

  return {
    playerCount,
    seats,
    items: sortedItems,
    arrows,
  };
}
