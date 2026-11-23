import type { BlendMode, GameRecipe, NormalizedBBox, OverlayRef } from "@/types/recipe";

export interface PixelRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface Point2D {
  x: number;
  y: number;
}

const MIN_BOX_SIZE = 0.02;

export function clamp01(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.min(1, Math.max(0, value));
}

export function roundNorm(value: number): number {
  return Math.round(value * 10000) / 10000;
}

export function clampBBox(bbox: NormalizedBBox): NormalizedBBox {
  const x = clamp01(bbox.x);
  const y = clamp01(bbox.y);
  const rawW = Number.isFinite(bbox.w) ? bbox.w : MIN_BOX_SIZE;
  const rawH = Number.isFinite(bbox.h) ? bbox.h : MIN_BOX_SIZE;
  const rawPage = Number.isFinite(bbox.page_index) ? bbox.page_index : 0;
  const w = Math.max(MIN_BOX_SIZE, Math.min(1 - x, rawW));
  const h = Math.max(MIN_BOX_SIZE, Math.min(1 - y, rawH));
  return {
    ...bbox,
    page_index: Math.max(0, Math.floor(rawPage)),
    x: roundNorm(x),
    y: roundNorm(y),
    w: roundNorm(w),
    h: roundNorm(h),
  };
}

export function normalizedToPixels(
  bbox: NormalizedBBox,
  canvasWidth: number,
  canvasHeight: number,
): PixelRect {
  return {
    x: bbox.x * canvasWidth,
    y: bbox.y * canvasHeight,
    w: bbox.w * canvasWidth,
    h: bbox.h * canvasHeight,
  };
}

export function pixelsToNormalized(
  rect: PixelRect,
  canvasWidth: number,
  canvasHeight: number,
  pageIndex: number,
  blendMode: BlendMode = "multiply",
): NormalizedBBox {
  if (canvasWidth <= 0 || canvasHeight <= 0) {
    return clampBBox({
      page_index: pageIndex,
      x: 0,
      y: 0,
      w: MIN_BOX_SIZE,
      h: MIN_BOX_SIZE,
      blend_mode: blendMode,
    });
  }
  return clampBBox({
    page_index: pageIndex,
    x: rect.x / canvasWidth,
    y: rect.y / canvasHeight,
    w: rect.w / canvasWidth,
    h: rect.h / canvasHeight,
    blend_mode: blendMode,
  });
}

export function createBBoxFromDrag(
  startPx: Point2D,
  endPx: Point2D,
  canvasWidth: number,
  canvasHeight: number,
  pageIndex: number,
  blendMode: BlendMode = "multiply",
): NormalizedBBox {
  const left = Math.min(startPx.x, endPx.x);
  const top = Math.min(startPx.y, endPx.y);
  const width = Math.abs(endPx.x - startPx.x);
  const height = Math.abs(endPx.y - startPx.y);
  return pixelsToNormalized(
    { x: left, y: top, w: width, h: height },
    canvasWidth,
    canvasHeight,
    pageIndex,
    blendMode,
  );
}

export function moveBBoxByDelta(
  bbox: NormalizedBBox,
  dxNorm: number,
  dyNorm: number,
): NormalizedBBox {
  const nextX = Math.max(0, Math.min(1 - bbox.w, bbox.x + dxNorm));
  const nextY = Math.max(0, Math.min(1 - bbox.h, bbox.y + dyNorm));
  return clampBBox({
    ...bbox,
    x: nextX,
    y: nextY,
  });
}

export function updateOverlayInRecipe(
  recipe: GameRecipe,
  stepId: string,
  updatedOverlay: OverlayRef,
): GameRecipe {
  return {
    ...recipe,
    chapters: recipe.chapters.map((chapter) => ({
      ...chapter,
      steps: chapter.steps.map((step) => {
        if (step.step_id !== stepId) return step;
        const exists = (step.overlay_refs ?? []).some(
          (ref) => ref.ref_id === updatedOverlay.ref_id,
        );
        const nextRefs = exists
          ? (step.overlay_refs ?? []).map((ref) =>
              ref.ref_id === updatedOverlay.ref_id ? updatedOverlay : ref,
            )
          : [...(step.overlay_refs ?? []), updatedOverlay];
        return {
          ...step,
          overlay_refs: nextRefs,
        };
      }),
    })),
  };
}
