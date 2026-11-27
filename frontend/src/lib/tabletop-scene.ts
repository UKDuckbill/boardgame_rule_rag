import type {
  ActionArrow,
  ComponentKind,
  ComponentLayout,
  ComponentMutation,
  ComponentRole,
  ComponentZone,
  GameComponentSpec,
  IconShape,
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
  shortLabel?: string;
  appearance?: string | null;
  sourcePage?: number | null;
  componentKind?: ComponentKind;
  attachedToParent?: boolean;
  isCurrentStep: boolean;
  countBadge: string | null;
  seatNumber?: number | null;
}

export interface TabletopArrow {
  fromX: number;
  fromY: number;
  toX: number;
  toY: number;
  label: string;
  deltaBadge?: string | null;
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
  const outerPad = 6;
  const gap = 8;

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

    const maxDrawW = Math.max(24, cellW - 2);
    const maxDrawH = Math.max(24, cellH - 2);
    const fitScale = Math.min(maxDrawW / sw, maxDrawH / sh);
    const dw = sw * fitScale;
    const dh = sh * fitScale;

    const dx = cellX + (cellW - dw) / 2;
    const dy = cellY + (maxDrawH - dh) / 2;

    return {
      ref,
      dx,
      dy,
      dw,
      dh,
      labelX: cellX + 4,
      labelY: Math.max(4, dy),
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
  return Math.min(2.2, Math.max(1.35, Math.round((0.68 / Math.max(0.14, dominant)) * 10) / 10));
}

/** Frame every active tabletop component and player seat cleanly inside the viewport. */
export function computeFitAllCamera(scene: TabletopScene): TabletopCamera {
  if (scene.items.length === 0 && scene.seats.length === 0) {
    return DEFAULT_CAMERA;
  }
  let minX = 1;
  let maxX = 0;
  let minY = 1;
  let maxY = 0;
  for (const item of scene.items) {
    minX = Math.min(minX, item.x - item.w / 2);
    maxX = Math.max(maxX, item.x + item.w / 2);
    minY = Math.min(minY, item.y - item.h / 2);
    maxY = Math.max(maxY, item.y + item.h / 2);
  }
  const badgeHalfW = SEAT_BADGE_WIDTH / (2 * TABLETOP_LOGICAL_WIDTH);
  const badgeHalfH = SEAT_BADGE_HEIGHT / (2 * TABLETOP_LOGICAL_HEIGHT);
  for (const seat of scene.seats) {
    minX = Math.min(minX, seat.x - badgeHalfW);
    maxX = Math.max(maxX, seat.x + badgeHalfW);
    minY = Math.min(minY, seat.y - badgeHalfH);
    maxY = Math.max(maxY, seat.y + badgeHalfH);
  }
  // Never zoom past 1.0 when framing the full table so edge seats & supplies stay unclipped
  const spanX = Math.max(0.1, maxX - minX + 0.06);
  const spanY = Math.max(0.1, maxY - minY + 0.06);
  const fitZoom = Math.min(1.0, 1 / Math.max(spanX, spanY));
  return {
    centerX: 0.5,
    centerY: 0.5,
    zoom: fitZoom < 0.99 ? Math.max(0.85, Math.round(fitZoom * 100) / 100) : 1.0,
    focusedItemId: null,
    dimOthers: false,
  };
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
    zoom: Math.min(2.4, zoom ?? computeBoardZoom(item)),
    focusedItemId: item.id,
    dimOthers,
  });
}

export function resolveStepCamera(
  step: SlideStep | undefined,
  scene: TabletopScene,
  activeIndex?: number,
): TabletopCamera {
  // Always open step 0 on the full table so every seat and placed supply piece is visible.
  if (activeIndex === 0) {
    return computeFitAllCamera(scene);
  }
  const focus = step?.camera_focus;
  if (!focus) return computeFitAllCamera(scene);

  if (focus.target_ref_id) {
    const exact = scene.items.find(
      (item) =>
        item.id === focus.target_ref_id ||
        item.ref.ref_id === focus.target_ref_id ||
        item.id.startsWith(`${focus.target_ref_id}__seat_1`),
    );
    if (exact) {
      return focusOnItem(exact, Math.min(2.2, focus.zoom), focus.dim_others);
    }
  }

  if (focus.target_zone) {
    const zoneMatch = scene.items.find((item) => item.zone === focus.target_zone);
    if (zoneMatch) {
      return focusOnItem(zoneMatch, Math.min(2.2, focus.zoom), focus.dim_others);
    }
    const anchor = resolveZoneAnchor(focus.target_zone, scene.seats);
    return clampCamera({
      centerX: anchor.x,
      centerY: anchor.y,
      zoom: Math.min(2.2, focus.zoom),
      focusedItemId: null,
      dimOthers: focus.dim_others,
    });
  }

  return computeFitAllCamera(scene);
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

function kindToDimensions(
  kind: ComponentKind,
  role?: ComponentRole,
): { w: number; h: number } {
  if (kind === "board" || kind === "player_board") {
    if (role === "player_board") {
      return { w: 0.135, h: 0.095 };
    }
    if (role === "track_marker" || role === "scoring") {
      return { w: 0.145, h: 0.105 };
    }
    return { w: 0.275, h: 0.185 };
  }
  if (kind === "tile") {
    return { w: 0.088, h: 0.088 };
  }
  if (kind === "card" || kind === "deck") {
    return { w: 0.08, h: 0.102 };
  }
  return { w: 0.058, h: 0.058 };
}

function inferKindFromShape(shape: IconShape): ComponentKind {
  switch (shape) {
    case "board":
    case "track_board":
      return "board";
    case "player_board":
      return "player_board";
    case "card":
    case "card_square":
    case "card_std":
    case "card_large":
    case "card_small":
    case "card_tarot":
    case "card_mini":
    case "card_diamond":
      return "card";
    case "tile":
    case "tile_square":
    case "tile_hex":
    case "tile_rect":
    case "tile_round":
    case "tile_circle":
      return "tile";
    case "cube":
      return "cube";
    case "meeple":
    case "pawn":
      return "meeple";
    case "die":
    case "dice":
      return "die";
    default:
      return "token";
  }
}

function resolveDimensions(
  ref: OverlayRef,
  layer: TableLayer,
  comp?: GameComponentSpec,
): { w: number; h: number } {
  if (comp) {
    return kindToDimensions(comp.kind, comp.role);
  }
  if (ref.placement.w && ref.placement.h) {
    return { w: ref.placement.w, h: ref.placement.h };
  }
  const inferredKind = inferKindFromShape(ref.fallback_icon.shape);
  if (layer === "board") {
    return kindToDimensions("board");
  }
  if (layer === "zone") {
    return { w: 0.14, h: 0.11 };
  }
  return kindToDimensions(inferredKind);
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

function placeItemAtSeat(
  itemByKey: Map<string, TabletopItem>,
  itemId: string,
  seat: TabletopSeat,
  ref: OverlayRef,
  stepId: string,
  stepTitle: string,
  isCurrentStep: boolean,
  layer: TableLayer,
  refLabel: string,
  countBadge: string | null,
  seatOrderMap: Map<number, number>,
  comp?: GameComponentSpec,
  locale: Locale = "ko",
): void {
  const pos = projectSeatBoardPosition(seat);
  const slotIdx = seatOrderMap.get(seat.seatNumber) ?? 0;
  seatOrderMap.set(seat.seatNumber, slotIdx + 1);

  const kind = comp?.kind ?? inferKindFromShape(ref.fallback_icon.shape);
  const isBoardKind = kind === "board" || kind === "player_board" || layer === "board";
  const w = isBoardKind ? (seat.seatNumber === 1 ? 0.145 : 0.132) : 0.056;
  const h = isBoardKind ? 0.096 : 0.056;

  // Offset sibling seat tokens/markers slightly beside the seat's personal board
  const siblingOffsets = [
    { dx: 0, dy: 0 },
    { dx: 0.054, dy: -0.024 },
    { dx: -0.054, dy: -0.024 },
    { dx: 0.054, dy: 0.028 },
    { dx: -0.054, dy: 0.028 },
  ];
  const off = isBoardKind ? siblingOffsets[0] : siblingOffsets[(slotIdx % 4) + 1];

  itemByKey.set(itemId, {
    id: itemId,
    ref,
    stepId,
    stepTitle,
    zone: seat.zone,
    layer,
    x: pos.x + off.dx,
    y: pos.y + off.dy,
    w,
    h,
    label: refLabel,
    shortLabel: localizeInline(
      comp?.icon?.label ?? ref.fallback_icon.short_label,
      comp?.label_en ?? ref.fallback_icon.short_label_en,
      locale,
    ),
    appearance: localizeInline(
      comp?.appearance ?? ref.fallback_icon.appearance_ko ?? "",
      comp?.appearance_en ?? ref.fallback_icon.appearance_en,
      locale,
    ) || null,
    sourcePage: comp?.source_page ?? (ref.source_bbox ? ref.source_bbox.page_index + 1 : null),
    componentKind: kind,
    isCurrentStep,
    countBadge,
    seatNumber: seat.seatNumber,
  });
}

function formatNumericCountBadge(
  evaluatedQty: number | null,
  rawBadge: string | null,
  isStack?: boolean,
): string | null {
  if (evaluatedQty !== null) {
    return `×${evaluatedQty}`;
  }
  if (!rawBadge) return null;
  const trimmed = rawBadge.trim();
  const numMatch = trimmed.match(/^(\d+)(?:\s*(?:개|장|ea|pcs))?$/i);
  if (numMatch) {
    return `×${numMatch[1]}`;
  }
  if (isStack) {
    return trimmed;
  }
  return trimmed;
}

function findNonCollidingSharedSlot(
  zone: TableZone,
  dims: { w: number; h: number },
  occupiedShared: NormalizedRect[],
  preferredX?: number,
  preferredY?: number,
): { x: number; y: number; w: number; h: number } {
  const minBoundX = zone === "supply" ? 0.275 : 0.415;
  const maxBoundX = zone === "supply" ? 0.41 : 0.73;
  const minBoundY = 0.29;
  const maxBoundY = 0.73;

  const tryPlace = (
    cx: number,
    cy: number,
    w: number,
    h: number,
  ): { x: number; y: number; w: number; h: number } | null => {
    const minX = minBoundX + w / 2;
    const maxX = Math.max(minX, maxBoundX - w / 2);
    const minY = minBoundY + h / 2;
    const maxY = Math.max(minY, maxBoundY - h / 2);
    const px = Math.min(maxX, Math.max(minX, cx));
    const py = Math.min(maxY, Math.max(minY, cy));
    const cand: NormalizedRect = { id: "cand", x: px - w / 2, y: py - h / 2, w, h };
    if (!occupiedShared.some((o) => computeRectIoU(cand, o) > 0.01)) {
      return { x: px, y: py, w, h };
    }
    return null;
  };

  if (preferredX !== undefined && preferredY !== undefined && dims.w <= 0.3 && dims.h <= 0.24) {
    const hit = tryPlace(preferredX, preferredY, dims.w, dims.h);
    if (hit) return hit;
  }

  const slots =
    zone === "supply"
      ? [
          { x: 0.34, y: 0.345 },
          { x: 0.34, y: 0.455 },
          { x: 0.34, y: 0.565 },
          { x: 0.34, y: 0.67 },
          { x: 0.41, y: 0.345 },
          { x: 0.41, y: 0.67 },
        ]
      : [
          { x: 0.57, y: 0.39 },
          { x: 0.57, y: 0.635 },
          { x: 0.47, y: 0.615 },
          { x: 0.575, y: 0.615 },
          { x: 0.675, y: 0.615 },
          { x: 0.47, y: 0.34 },
          { x: 0.675, y: 0.34 },
          { x: 0.465, y: 0.49 },
          { x: 0.675, y: 0.49 },
        ];

  const xs =
    zone === "supply"
      ? [0.305, 0.34, 0.38, 0.43, 0.48, 0.54, 0.60, 0.66]
      : [0.44, 0.50, 0.56, 0.62, 0.68, 0.34, 0.39];
  const ys = [0.315, 0.38, 0.445, 0.51, 0.575, 0.64, 0.695];

  for (const shrink of [1.0, 0.85, 0.72, 0.58, 0.45]) {
    const sw = Math.min(maxBoundX - minBoundX - 0.01, Math.round(dims.w * shrink * 1000) / 1000);
    const sh = Math.min(maxBoundY - minBoundY - 0.01, Math.round(dims.h * shrink * 1000) / 1000);
    for (const s of slots) {
      const hit = tryPlace(s.x, s.y, sw, sh);
      if (hit) return hit;
    }
    for (const y of ys) {
      for (const x of xs) {
        const candMinX = x - sw / 2;
        const candMaxX = x + sw / 2;
        const candMinY = y - sh / 2;
        const candMaxY = y + sh / 2;
        if (candMinX < 0.27 || candMaxX > 0.735 || candMinY < 0.285 || candMaxY > 0.735) {
          continue;
        }
        const cand: NormalizedRect = { id: "cand", x: candMinX, y: candMinY, w: sw, h: sh };
        if (!occupiedShared.some((o) => computeRectIoU(cand, o) > 0.01)) {
          return { x, y, w: sw, h: sh };
        }
      }
    }
  }

  return {
    x: (minBoundX + maxBoundX) / 2,
    y: (minBoundY + maxBoundY) / 2,
    w: Math.min(dims.w, 0.12),
    h: Math.min(dims.h, 0.12),
  };
}

function appendOverlayRefItems(
  itemByKey: Map<string, TabletopItem>,
  ref: OverlayRef,
  stepId: string,
  stepTitle: string,
  isCurrentStep: boolean,
  seats: TabletopSeat[],
  locale: Locale,
  seatOrderMap: Map<number, number>,
  comp?: GameComponentSpec,
): void {
  const zone = ref.placement.zone ?? "center";
  const layer = inferLayer(ref);
  const dims = resolveDimensions(ref, layer, comp);
  const refLabel = localizeInline(ref.label, ref.label_en, locale);
  const rawBadge =
    locale === "en"
      ? (ref.placement.count_badge_en ??
        ref.placement.count_badge ??
        ref.fallback_icon.quantity_label_en ??
        ref.fallback_icon.quantity_label ??
        null)
      : (ref.placement.count_badge ?? ref.fallback_icon.quantity_label ?? null);
  const badge = formatNumericCountBadge(null, rawBadge, Boolean(comp?.icon?.stack));

  if (zone === "all_players") {
    for (const seat of seats) {
      placeItemAtSeat(
        itemByKey,
        `${ref.ref_id}__seat_${seat.seatNumber}`,
        seat,
        ref,
        stepId,
        stepTitle,
        isCurrentStep,
        layer,
        refLabel,
        seat.seatNumber === 1 ? badge : null,
        seatOrderMap,
        comp,
        locale,
      );
    }
    return;
  }

  if (zone.startsWith("player_")) {
    const targetSeat = seats.find((seat) => seat.zone === zone);
    if (!targetSeat) {
      return;
    }
    placeItemAtSeat(
      itemByKey,
      ref.ref_id,
      targetSeat,
      ref,
      stepId,
      stepTitle,
      isCurrentStep,
      layer,
      refLabel,
      badge,
      seatOrderMap,
      comp,
      locale,
    );
    return;
  }

  const occupiedShared = Array.from(itemByKey.values())
    .filter((it) => !it.zone.startsWith("player_") && it.zone !== "all_players" && !it.attachedToParent)
    .map(computeTabletopItemRect);
  const existing = itemByKey.get(ref.ref_id);
  const pos = existing
    ? { x: existing.x, y: existing.y, w: existing.w, h: existing.h }
    : !comp && ref.placement.w && ref.placement.h && ref.placement.w > 0.5 && ref.placement.h > 0.5
      ? { x: ref.placement.x, y: ref.placement.y, w: ref.placement.w, h: ref.placement.h }
      : findNonCollidingSharedSlot(zone, dims, occupiedShared, ref.placement.x, ref.placement.y);
  const kind = comp?.kind ?? inferKindFromShape(ref.fallback_icon.shape);
  itemByKey.set(ref.ref_id, {
    id: ref.ref_id,
    ref,
    stepId,
    stepTitle,
    zone,
    layer,
    x: pos.x,
    y: pos.y,
    w: pos.w,
    h: pos.h,
    label: refLabel,
    shortLabel: localizeInline(
      comp?.icon?.label ?? ref.fallback_icon.short_label,
      comp?.label_en ?? ref.fallback_icon.short_label_en,
      locale,
    ),
    appearance: localizeInline(
      comp?.appearance ?? ref.fallback_icon.appearance_ko ?? "",
      comp?.appearance_en ?? ref.fallback_icon.appearance_en,
      locale,
    ) || null,
    sourcePage: comp?.source_page ?? (ref.source_bbox ? ref.source_bbox.page_index + 1 : null),
    componentKind: kind,
    isCurrentStep,
    countBadge: badge,
  });
}

function kindToIconShape(kind: ComponentKind): IconShape {
  switch (kind) {
    case "board":
    case "player_board":
      return "board";
    case "card":
    case "deck":
      return "card";
    case "cube":
      return "cube";
    case "meeple":
    case "marker":
      return "meeple";
    case "tile":
      return "tile";
    case "token":
    case "die":
    default:
      return "token";
  }
}

function roleToLayer(role: ComponentRole, kind: ComponentKind): TableLayer {
  if (role === "main_board" || role === "player_board" || role === "track_marker" || role === "scoring") {
    return "board";
  }
  if (kind === "token" || kind === "cube") return "token";
  return "piece";
}

const ROLE_COLORS: Record<ComponentRole, string[]> = {
  main_board: ["#27333B", "#2F3D46"],
  player_board: ["#2B3544", "#364354"],
  track_marker: ["#36334A", "#433F59"],
  scoring: ["#3F352B", "#4C4034"],
  market: ["#D97706", "#F59E0B"],
  deck: ["#0284C7", "#2563EB"],
  supply: ["#10B981", "#F59E0B", "#3B82F6", "#EC4899", "#A855F7"],
};

function computeSyntheticSlot(
  role: ComponentRole,
  zone: TableZone,
  slotIndex: number,
): { x: number; y: number } {
  if (zone === "supply") {
    const col = Math.floor(slotIndex / 4);
    const row = slotIndex % 4;
    return {
      x: Math.min(0.41, 0.34 + col * 0.07),
      y: 0.345 + row * 0.105,
    };
  }
  if (role === "main_board") {
    return {
      x: 0.57 + (slotIndex % 2) * 0.04,
      y: 0.415,
    };
  }
  if (role === "track_marker" || role === "scoring") {
    const trackSlots = [
      { x: 0.475, y: 0.615 },
      { x: 0.655, y: 0.615 },
      { x: 0.565, y: 0.335 },
    ];
    return trackSlots[slotIndex % trackSlots.length];
  }
  const centerOffsets = [
    { x: 0.47, y: 0.615 },
    { x: 0.575, y: 0.615 },
    { x: 0.675, y: 0.615 },
    { x: 0.47, y: 0.335 },
    { x: 0.675, y: 0.335 },
  ];
  return centerOffsets[slotIndex % centerOffsets.length];
}

function synthesizeRefFromComponent(
  comp: GameComponentSpec,
  zone: TableZone,
  slotIndex: number,
  amountBadge: string | null,
  matchedRef?: OverlayRef,
): OverlayRef {
  const dims = kindToDimensions(comp.kind, comp.role);
  const slot = computeSyntheticSlot(comp.role, zone, slotIndex);
  if (matchedRef) {
    return {
      ...matchedRef,
      placement: {
        ...matchedRef.placement,
        zone,
        x: slot.x,
        y: slot.y,
        w: dims.w,
        h: dims.h,
        count_badge: amountBadge ?? matchedRef.placement.count_badge,
      },
      fallback_icon: {
        ...matchedRef.fallback_icon,
        short_label: comp.icon?.label ?? matchedRef.fallback_icon.short_label,
        short_label_en: comp.icon?.label_en ?? comp.label_en ?? matchedRef.fallback_icon.short_label_en,
        is_double_sided:
          Boolean(comp.icon?.faces) || matchedRef.fallback_icon.is_double_sided,
      },
    };
  }
  const shape = kindToIconShape(comp.kind);
  const layer = roleToLayer(comp.role, comp.kind);
  const palette = ROLE_COLORS[comp.role] ?? ROLE_COLORS.supply;
  const color = comp.icon?.color_hex ?? palette[slotIndex % palette.length];
  return {
    ref_id: comp.ref_id ?? comp.component_id,
    component_id: comp.component_id,
    label: comp.label,
    label_en: comp.label_en ?? comp.label,
    source_bbox: {
      page_index: Math.max(0, (comp.source_page ?? 1) - 1),
      x: 0.1,
      y: 0.1,
      w: 0.2,
      h: 0.2,
      blend_mode: "normal",
    },
    placement: {
      x: slot.x,
      y: slot.y,
      w: dims.w,
      h: dims.h,
      scale: 1,
      highlight: true,
      zone,
      layer,
      persist: true,
      count_badge: amountBadge,
    },
    fallback_icon: {
      shape,
      color_hex: color,
      short_label: comp.icon?.label ?? comp.label,
      short_label_en: comp.icon?.label_en ?? comp.label_en ?? comp.label,
      quantity_label: amountBadge,
      appearance_ko: comp.appearance ?? null,
      appearance_en: comp.appearance_en ?? null,
      is_double_sided: Boolean(comp.icon?.faces),
    },
  };
}

export function buildTabletopScene(
  steps: SlideStep[],
  activeIndex: number,
  playerCount: number,
  locale: Locale = "ko",
  components: GameComponentSpec[] = [],
  componentLayouts: Record<string, ComponentLayout> = {},
): TabletopScene {
  const seats = getSeatLayout(playerCount, locale);
  const clampedIndex = Math.max(0, Math.min(activeIndex, Math.max(0, steps.length - 1)));
  const itemByKey = new Map<string, TabletopItem>();

  const componentMap = new Map<string, GameComponentSpec>();
  for (const comp of components) {
    componentMap.set(comp.component_id, comp);
  }
  const refById = new Map<string, OverlayRef>();
  for (const step of steps) {
    for (const ref of step.overlay_refs ?? []) {
      refById.set(ref.ref_id, ref);
      if (ref.component_id && !refById.has(ref.component_id)) {
        refById.set(ref.component_id, ref);
      }
    }
  }

  const seatOrderMap = new Map<number, number>();
  const slotCounters = new Map<string, number>();
  const allocatedComponentIds = new Set<string>();
  const componentSlots = new Map<string, number>();
  const nextSlotFor = (compId: string, bucketKey: string): number => {
    if (componentSlots.has(compId)) return componentSlots.get(compId) ?? 0;
    const prev = slotCounters.get(bucketKey) ?? 0;
    slotCounters.set(bucketKey, prev + 1);
    componentSlots.set(compId, prev);
    allocatedComponentIds.add(compId);
    return prev;
  };

  const visibleRefs = (step: SlideStep) =>
    (step.overlay_refs ?? []).filter(
      (r) =>
        r.placement.count_badge !== "검수 필요" &&
        r.fallback_icon.quantity_label !== "초안",
    );

  const applyMutationPlacement = (
    mut: ComponentMutation,
    step: SlideStep,
    isCurrentStep: boolean,
  ) => {
    const cid = mut.target_component_id ?? "";
    const comp = componentMap.get(cid);
    const localizedStepTitle = localizeInline(step.title, step.title_en, locale);
    const evaluatedQty = evaluateAmountFormula(
      mut.amount_formula ?? mut.amount ?? comp?.quantity_formula ?? comp?.quantity,
      playerCount,
    );
    const badge = formatNumericCountBadge(
      evaluatedQty,
      mut.amount !== null && mut.amount !== undefined ? String(mut.amount) : null,
      Boolean(comp?.icon?.stack),
    );

    if (mut.to_component_id && mut.to_zone_id) {
      const parentComp = componentMap.get(mut.to_component_id);
      const bz: ComponentZone | undefined = componentLayouts[mut.to_component_id]?.zones?.find(
        (z) => z.zone_id === mut.to_zone_id,
      );
      let parentItem = Array.from(itemByKey.values()).find(
        (it) => it.ref.component_id === mut.to_component_id || it.id === mut.to_component_id,
      );
      if (!parentItem && parentComp) {
        const pSlot = nextSlotFor(parentComp.component_id, `${parentComp.default_zone}:${parentComp.role}`);
        const pRef = synthesizeRefFromComponent(
          parentComp,
          parentComp.per_player ? "all_players" : parentComp.default_zone,
          pSlot,
          null,
          refById.get(parentComp.component_id),
        );
        appendOverlayRefItems(
          itemByKey,
          pRef,
          step.step_id,
          localizedStepTitle,
          isCurrentStep,
          seats,
          locale,
          seatOrderMap,
          parentComp,
        );
        parentItem = Array.from(itemByKey.values()).find(
          (it) => it.ref.component_id === mut.to_component_id || it.id === mut.to_component_id,
        );
      }
      const rx = bz?.rect?.[0] ?? 0.35;
      const ry = bz?.rect?.[1] ?? 0.35;
      const rw = bz?.rect?.[2] ?? 0.3;
      const rh = bz?.rect?.[3] ?? 0.3;
      if (parentItem && bz) {
        const markerW = Math.min(0.05, Math.max(0.032, parentItem.w * rw * 0.72));
        const markerH = Math.min(0.05, Math.max(0.032, parentItem.h * rh * 0.72));
        const markerX = parentItem.x - parentItem.w / 2 + parentItem.w * (rx + rw / 2);
        const markerY = parentItem.y - parentItem.h / 2 + parentItem.h * (ry + rh / 2);
        const markerLabel = comp
          ? localizeInline(comp.label, comp.label_en, locale)
          : localizeInline(mut.target_label ?? "", mut.target_label_en, locale);
        const markerRef =
          (comp?.ref_id ? refById.get(comp.ref_id) : undefined) ??
          refById.get(cid) ??
          synthesizeRefFromComponent(
            comp ?? {
              component_id: cid || `zone_marker:${bz.zone_id}`,
              label: markerLabel || mut.to_zone_id,
              kind: "marker",
              role: "track_marker",
              default_zone: parentItem.zone,
            },
            parentItem.zone,
            0,
            badge,
          );
        const key = `${cid || mut.target_label}__on__${mut.to_component_id}:${bz.zone_id}`;
        itemByKey.set(key, {
          id: key,
          ref: markerRef,
          stepId: step.step_id,
          stepTitle: localizedStepTitle,
          zone: parentItem.zone,
          layer: "token",
          x: markerX,
          y: markerY,
          w: markerW,
          h: markerH,
          label: markerLabel,
          shortLabel: localizeInline(
            comp?.icon?.label ?? markerRef.fallback_icon.short_label,
            comp?.label_en ?? markerRef.fallback_icon.short_label_en,
            locale,
          ),
          appearance: comp?.appearance ?? null,
          sourcePage: comp?.source_page ?? null,
          componentKind: comp?.kind ?? "marker",
          attachedToParent: true,
          isCurrentStep,
          countBadge: badge,
        });
        return;
      }
    }

    if (comp) {
      const targetZone: TableZone =
        mut.to_zone ?? (comp.per_player ? "all_players" : comp.default_zone ?? "center");
      const isPerPlayer = comp.per_player || targetZone === "all_players";
      const effectiveZone: TableZone = isPerPlayer ? "all_players" : targetZone;
      const bucket = `${effectiveZone}:${effectiveZone === "supply" ? "supply" : comp.role}`;
      const slotIdx = nextSlotFor(comp.component_id, bucket);
      const matchedRef =
        (comp.ref_id ? refById.get(comp.ref_id) : undefined) ?? refById.get(comp.component_id);
      const synthRef = synthesizeRefFromComponent(comp, effectiveZone, slotIdx, badge, matchedRef);
      appendOverlayRefItems(
        itemByKey,
        synthRef,
        step.step_id,
        localizedStepTitle,
        isCurrentStep,
        seats,
        locale,
        seatOrderMap,
        comp,
      );
      return;
    }

    // Fallback when mutation names a label without matching component registry entry
    if (mut.target_label && mut.target_label.trim()) {
      const syntheticComp: GameComponentSpec = {
        component_id: cid || `ad_hoc:${mut.target_label}`,
        label: mut.target_label,
        label_en: mut.target_label_en ?? mut.target_label,
        kind: "token",
        role: mut.to_zone === "all_players" ? "player_board" : "supply",
        default_zone: mut.to_zone ?? "center",
        per_player: mut.to_zone === "all_players",
      };
      const slotIdx = nextSlotFor(syntheticComp.component_id, `${syntheticComp.default_zone}:adhoc`);
      const synthRef = synthesizeRefFromComponent(
        syntheticComp,
        syntheticComp.default_zone,
        slotIdx,
        badge,
      );
      appendOverlayRefItems(
        itemByKey,
        synthRef,
        step.step_id,
        localizedStepTitle,
        isCurrentStep,
        seats,
        locale,
        seatOrderMap,
        syntheticComp,
      );
    }
  };

  // 2-4: standalone diagram_scope isolates current step (e.g. Ch.3 concept diagram) without cumulative setup clutter
  const activeStep = steps[clampedIndex];
  const startIndex = activeStep?.diagram_scope === "standalone" ? clampedIndex : 0;

  for (let i = startIndex; i <= clampedIndex; i++) {
    const step = steps[i];
    if (!step) continue;
    const isCurrent = i === clampedIndex;
    const refs = visibleRefs(step);
    const localizedStepTitle = localizeInline(step.title, step.title_en, locale);
    const stepPlaceMutations = (step.mutations ?? []).filter((m) => m.verb === "place");

    // In Chapter 1-2 setup accumulation, place mutations build the persistent table state
    for (const mut of stepPlaceMutations) {
      applyMutationPlacement(mut, step, isCurrent);
    }

    // On current step in Chapter 3+, highlight active mutation targets on top of settled board
    if (isCurrent) {
      for (const mut of step.mutations ?? []) {
        if (mut.verb === "place") continue;
        const cid = mut.target_component_id;
        let highlightedExisting = false;
        if (cid) {
          for (const [k, existingItem] of itemByKey.entries()) {
            if (existingItem.ref.component_id === cid || existingItem.id === cid) {
              itemByKey.set(k, { ...existingItem, isCurrentStep: true, stepId: step.step_id });
              highlightedExisting = true;
            }
          }
        }
        if (!highlightedExisting) {
          applyMutationPlacement(mut, step, true);
        }
      }
    }

    // Preserve explicit overlay_refs positioning when components[] didn't already synthesize that ref
    for (const ref of refs) {
      const persist = ref.placement.persist ?? true;
      if (!isCurrent && !persist) continue;
      const alreadyPlaced =
        (ref.component_id && allocatedComponentIds.has(ref.component_id)) ||
        itemByKey.has(ref.ref_id);
      if (alreadyPlaced && !isCurrent) continue;
      if (!alreadyPlaced || (isCurrent && !stepPlaceMutations.some((m) => m.target_component_id === ref.component_id))) {
        const comp = ref.component_id ? componentMap.get(ref.component_id) : undefined;
        appendOverlayRefItems(
          itemByKey,
          ref,
          step.step_id,
          localizedStepTitle,
          isCurrent,
          seats,
          locale,
          seatOrderMap,
          comp,
        );
      }
    }
  }

  // If initial overview step has no refs or place mutations, show dimmed setup preview so tabletop isn't blank
  if (clampedIndex === 0 && itemByKey.size === 0) {
    const previewStep = steps.find(
      (s) => visibleRefs(s).length > 0 || (s.mutations ?? []).some((m) => m.verb === "place"),
    );
    if (previewStep) {
      for (const mut of (previewStep.mutations ?? []).filter((m) => m.verb === "place")) {
        applyMutationPlacement(mut, previewStep, false);
      }
      if (itemByKey.size === 0) {
        const previewTitle = localizeInline(previewStep.title, previewStep.title_en, locale);
        for (const ref of visibleRefs(previewStep)) {
          const comp = ref.component_id ? componentMap.get(ref.component_id) : undefined;
          appendOverlayRefItems(
            itemByKey,
            ref,
            previewStep.step_id,
            previewTitle,
            false,
            seats,
            locale,
            seatOrderMap,
            comp,
          );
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
  if (arrows.length === 0 && activeStep?.mutations?.length) {
    for (const mut of activeStep.mutations) {
      const targetAnchorZone = mut.to_zone ?? (mut.to_component_id ? "center" : null);
      if (mut.from_zone && targetAnchorZone && mut.from_zone !== targetAnchorZone) {
        const fromPt = resolveZoneAnchor(mut.from_zone, seats);
        const toPt = resolveZoneAnchor(targetAnchorZone, seats);
        const deltaQty = evaluateAmountFormula(mut.amount_formula ?? mut.amount, playerCount);
        const deltaBadge =
          deltaQty !== null
            ? `${mut.verb === "consume" ? "-" : "+"}${deltaQty}`
            : null;
        arrows.push({
          fromX: fromPt.x,
          fromY: fromPt.y,
          toX: toPt.x,
          toY: toPt.y,
          label: localizeInline(mut.target_label ?? "", mut.target_label_en, locale) || mut.verb,
          deltaBadge,
        });
      }
    }
  }

  return {
    playerCount,
    seats,
    items: sortedItems,
    arrows,
  };
}

/**
 * Evaluate a deterministic component amount formula (e.g. "player_count + 2", "2 * player_count", "5")
 * without eval(), clamping to a non-negative integer.
 */
export function evaluateAmountFormula(
  formula: string | number | null | undefined,
  playerCount: number,
): number | null {
  if (formula === null || formula === undefined) return null;
  if (typeof formula === "number") {
    return Number.isFinite(formula) ? Math.max(0, Math.round(formula)) : null;
  }
  const normalized = formula.trim().toLowerCase().replaceAll(/\s+/g, "");
  if (!normalized) return null;
  if (/^\d+$/.test(normalized)) {
    return Number.parseInt(normalized, 10);
  }
  const substituted = normalized.replaceAll("player_count", String(Math.max(1, playerCount)));
  if (!/^[\d+\-*()]+$/.test(substituted)) {
    return null;
  }
  // Support simple linear terms: a*b +/- c, or flat +/- chain (all non-eval deterministic)
  const addParts = substituted.split(/(?=[+-])/);
  let total = 0;
  for (const part of addParts) {
    if (!part) continue;
    const sign = part.startsWith("-") ? -1 : 1;
    const body = part.replace(/^[+-]/, "");
    if (!body) return null;
    const mulFactors = body.split("*");
    let term = 1;
    for (const f of mulFactors) {
      if (!/^\d+$/.test(f)) return null;
      term *= Number.parseInt(f, 10);
    }
    total += sign * term;
  }
  return Math.max(0, Math.round(total));
}

const ZONE_LABELS: Record<TableZone, { ko: string; en: string }> = {
  center: { ko: "중앙 보드", en: "Center" },
  supply: { ko: "공급처", en: "Supply" },
  all_players: { ko: "각 플레이어 앞", en: "Each Player" },
  player_1: { ko: "내 앞", en: "1P Area" },
  player_2: { ko: "2P 앞", en: "2P Area" },
  player_3: { ko: "3P 앞", en: "3P Area" },
  player_4: { ko: "4P 앞", en: "4P Area" },
  player_5: { ko: "5P 앞", en: "5P Area" },
};

/**
 * 1-6c: Resolve `{qty:<component_id>}` tokens inside subtitles dynamically using the selected player count.
 * Resolution order: current step mutation (`amount_formula` -> `amount`) -> `components[]` (`quantity_formula` -> `quantity`).
 */
export function resolveSubtitleQtyTokens(
  text: string,
  step: SlideStep | undefined,
  components: GameComponentSpec[],
  playerCount: number,
): string {
  if (!text || !text.includes("{qty:")) return text;
  return text.replace(/\{qty:([a-zA-Z0-9_:-]+)\}/g, (_full, cid: string) => {
    const mut = step?.mutations?.find((m) => m.target_component_id === cid);
    const comp = components.find((c) => c.component_id === cid);
    const mutVal = mut ? evaluateAmountFormula(mut.amount_formula ?? mut.amount, playerCount) : null;
    if (mutVal !== null) return String(mutVal);
    const compVal = comp
      ? evaluateAmountFormula(comp.quantity_formula ?? comp.quantity, playerCount)
      : null;
    if (compVal !== null) return String(compVal);
    if (typeof console !== "undefined") {
      console.warn(`[SlideViewer] Unresolved {qty:${cid}} token in step ${step?.step_id ?? "unknown"}`);
    }
    return "";
  });
}

/**
 * 1-6d: Resolve human-friendly destination label (`to_component_id` -> `to_board_zone` -> `to_zone`).
 * Never uses `target_component_id` (starting/moved piece) as the destination.
 */
export function resolveMutationDestinationLabel(
  mut: ComponentMutation,
  components: GameComponentSpec[],
  locale: Locale,
  componentLayouts: Record<string, ComponentLayout> = {},
): string | null {
  if (mut.to_component_id) {
    const destComp = components.find((c) => c.component_id === mut.to_component_id);
    const compLabel = destComp
      ? localizeInline(destComp.label, destComp.label_en, locale)
      : mut.to_component_id;
    if (mut.to_zone_id) {
      const bz = componentLayouts[mut.to_component_id]?.zones?.find(
        (z) => z.zone_id === mut.to_zone_id,
      );
      const bzLabel = bz ? localizeInline(bz.label, bz.label_en, locale) : mut.to_zone_id;
      return `${compLabel} · ${bzLabel}`;
    }
    return compLabel;
  }
  if (mut.to_zone_id) {
    return mut.to_zone_id;
  }
  if (mut.to_zone) {
    const zl = ZONE_LABELS[mut.to_zone];
    return zl ? (locale === "en" ? zl.en : zl.ko) : mut.to_zone;
  }
  return null;
}
