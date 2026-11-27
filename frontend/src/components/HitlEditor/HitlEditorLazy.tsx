"use client";

import React, { useEffect } from "react";

import { HitlEditorPanel } from "@/components/HitlEditor/HitlEditorPanel";
import { useByodPdf } from "@/hooks/useByodPdf";
import { getApiBaseUrl } from "@/lib/api";
import type { GameRecipe } from "@/types/recipe";

interface HitlEditorLazyProps {
  recipe: GameRecipe;
  onRecipeUpdated: (updated: GameRecipe) => void;
}

/** Lazy HITL wrapper that loads PDF.js and local dev PDFs only when ?hitl=1 editor is opened. */
export function HitlEditorLazy({ recipe, onRecipeUpdated }: HitlEditorLazyProps) {
  const pdfController = useByodPdf();
  const { loadCachedByodPdfForGame, loadPdfFromUrl } = pdfController;

  useEffect(() => {
    let active = true;
    void loadCachedByodPdfForGame(recipe.game_id).then((loadedFromIdb) => {
      if (!active || loadedFromIdb) return;
      void loadPdfFromUrl(
        `${getApiBaseUrl()}/api/v1/dev/rulebooks/${encodeURIComponent(recipe.game_id)}`,
        `${recipe.game_id}.pdf (로컬 자동 로드)`,
        { silentIfMissing: true },
      );
    });
    return () => {
      active = false;
    };
  }, [recipe.game_id, loadCachedByodPdfForGame, loadPdfFromUrl]);

  return (
    <HitlEditorPanel
      recipe={recipe}
      pdfController={pdfController}
      onRecipeUpdated={onRecipeUpdated}
    />
  );
}
