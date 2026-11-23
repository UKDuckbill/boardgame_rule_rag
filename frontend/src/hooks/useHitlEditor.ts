"use client";

import { useCallback, useMemo, useState } from "react";

import {
  clampBBox,
  createBBoxFromDrag,
  moveBBoxByDelta,
  type Point2D,
  updateOverlayInRecipe,
} from "@/lib/bbox-math";
import type { BlendMode, GameRecipe, NormalizedBBox, OverlayRef, SlideStep } from "@/types/recipe";

export interface StepOption {
  chapterTitle: string;
  step: SlideStep;
}

export function useHitlEditor(
  recipe: GameRecipe,
  onRecipeUpdated: (nextRecipe: GameRecipe) => void,
) {
  const stepOptions = useMemo<StepOption[]>(() => {
    const list: StepOption[] = [];
    for (const chapter of recipe.chapters) {
      for (const step of chapter.steps) {
        list.push({ chapterTitle: chapter.title, step });
      }
    }
    return list;
  }, [recipe]);

  const [selectedStepId, setSelectedStepId] = useState<string>(
    () => stepOptions[0]?.step.step_id ?? "",
  );
  const [selectedRefId, setSelectedRefId] = useState<string>("");
  const [dragStartPx, setDragStartPx] = useState<Point2D | null>(null);
  const [dragPreviewBBox, setDragPreviewBBox] = useState<NormalizedBBox | null>(null);

  const activeStep = useMemo(() => {
    return (
      stepOptions.find((item) => item.step.step_id === selectedStepId)?.step ?? stepOptions[0]?.step
    );
  }, [stepOptions, selectedStepId]);

  const activeOverlay = useMemo<OverlayRef | null>(() => {
    if (!activeStep) return null;
    const refs = activeStep.overlay_refs ?? [];
    return refs.find((r) => r.ref_id === selectedRefId) ?? refs[0] ?? null;
  }, [activeStep, selectedRefId]);

  const activePageIndex =
    activeOverlay?.source_bbox.page_index ?? Math.max(0, (activeStep?.rulebook_page ?? 1) - 1);

  const commitOverlay = useCallback(
    (nextOverlay: OverlayRef) => {
      if (!activeStep) return;
      const nextRecipe = updateOverlayInRecipe(recipe, activeStep.step_id, nextOverlay);
      onRecipeUpdated(nextRecipe);
    },
    [activeStep, onRecipeUpdated, recipe],
  );

  const ensureEditableOverlay = useCallback((): OverlayRef | null => {
    if (activeOverlay) return activeOverlay;
    if (!activeStep) return null;
    const newRef: OverlayRef = {
      ref_id: `${activeStep.step_id}_ref_1`,
      component_id: `${recipe.game_id}:comp:custom`,
      label: activeStep.title,
      source_bbox: {
        page_index: Math.max(0, (activeStep.rulebook_page ?? 1) - 1),
        x: 0.1,
        y: 0.1,
        w: 0.35,
        h: 0.25,
        blend_mode: "multiply",
      },
      placement: { x: 0.5, y: 0.5, scale: 1.0, highlight: true },
      fallback_icon: {
        shape: "board",
        color_hex: "#f59e0b",
        short_label: activeStep.title.slice(0, 12),
      },
    };
    commitOverlay(newRef);
    setSelectedRefId(newRef.ref_id);
    return newRef;
  }, [activeOverlay, activeStep, commitOverlay, recipe.game_id]);

  const updateBBox = useCallback(
    (patch: Partial<NormalizedBBox>) => {
      const base = ensureEditableOverlay();
      if (!base) return;
      commitOverlay({
        ...base,
        source_bbox: clampBBox({
          ...base.source_bbox,
          ...patch,
        }),
      });
    },
    [commitOverlay, ensureEditableOverlay],
  );

  const updateBlendMode = useCallback(
    (blendMode: BlendMode) => {
      updateBBox({ blend_mode: blendMode });
    },
    [updateBBox],
  );

  const nudgeBBox = useCallback(
    (dxNorm: number, dyNorm: number) => {
      const base = ensureEditableOverlay();
      if (!base) return;
      commitOverlay({
        ...base,
        source_bbox: moveBBoxByDelta(base.source_bbox, dxNorm, dyNorm),
      });
    },
    [commitOverlay, ensureEditableOverlay],
  );

  const startDrag = useCallback((pt: Point2D) => {
    setDragStartPx(pt);
    setDragPreviewBBox(null);
  }, []);

  const moveDrag = useCallback(
    (pt: Point2D, canvasW: number, canvasH: number) => {
      if (!dragStartPx) return;
      const preview = createBBoxFromDrag(
        dragStartPx,
        pt,
        canvasW,
        canvasH,
        activePageIndex,
        activeOverlay?.source_bbox.blend_mode ?? "multiply",
      );
      setDragPreviewBBox(preview);
    },
    [activeOverlay?.source_bbox.blend_mode, activePageIndex, dragStartPx],
  );

  const endDrag = useCallback(
    (pt: Point2D, canvasW: number, canvasH: number) => {
      if (!dragStartPx) return;
      const dx = Math.abs(pt.x - dragStartPx.x);
      const dy = Math.abs(pt.y - dragStartPx.y);
      setDragStartPx(null);
      setDragPreviewBBox(null);

      if (dx < 8 || dy < 8) return;
      const nextBBox = createBBoxFromDrag(
        dragStartPx,
        pt,
        canvasW,
        canvasH,
        activePageIndex,
        activeOverlay?.source_bbox.blend_mode ?? "multiply",
      );
      updateBBox(nextBBox);
    },
    [activeOverlay?.source_bbox.blend_mode, activePageIndex, dragStartPx, updateBBox],
  );

  const exportRecipeJsonString = useCallback(() => {
    return JSON.stringify(recipe, null, 2);
  }, [recipe]);

  return {
    stepOptions,
    activeStep,
    activeOverlay,
    activePageIndex,
    dragPreviewBBox,
    selectedStepId: activeStep?.step_id ?? "",
    setSelectedStepId,
    setSelectedRefId,
    updateBBox,
    updateBlendMode,
    nudgeBBox,
    startDrag,
    moveDrag,
    endDrag,
    ensureEditableOverlay,
    exportRecipeJsonString,
  };
}
