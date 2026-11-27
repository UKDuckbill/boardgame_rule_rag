"use client";

import React, { useState } from "react";

import { Piece, PieceMarketGrid } from "@/components/A2UI/Piece";
import { resolveComponentIcon, resolveVariantCount } from "@/lib/a2ui-helpers";
import { pickText } from "@/lib/i18n";
import type { GameComponentSpec, Locale, SlideStep, StepScene } from "@/types/recipe";

export interface ComponentFocusSceneProps {
  step: SlideStep;
  scene: StepScene;
  components: GameComponentSpec[];
  playerCount: number;
  locale: Locale;
  isLandscape?: boolean;
}

/** `07` / `14`: Large focused presentation of 1~3 game components with shape, color variants, or market grid. */
export function ComponentFocusScene({
  step,
  scene,
  components,
  playerCount,
  locale,
  isLandscape = false,
}: ComponentFocusSceneProps) {
  const isEn = locale === "en";
  const focusIds = scene.focus_component_ids ?? [];
  const focusedComps = focusIds
    .map((id) => components.find((c) => c.component_id === id))
    .filter((c): c is GameComponentSpec => Boolean(c))
    .slice(0, 3);

  // Fallback to first mutation target or overlay_ref component if scene.focus_component_ids is empty
  const fallbackComp =
    focusedComps.length > 0
      ? null
      : components.find((c) =>
          step.mutations?.some((m) => m.target_component_id === c.component_id),
        ) ??
        components.find((c) =>
          step.overlay_refs?.some((r) => r.component_id === c.component_id),
        );
  const displayList =
    focusedComps.length > 0 ? focusedComps : fallbackComp ? [fallbackComp] : [];
  const [selectedIdx, setSelectedIdx] = useState(0);
  const clampedIdx = Math.min(selectedIdx, Math.max(0, displayList.length - 1));
  const activeComp = displayList[clampedIdx];

  if (!activeComp) {
    return (
      <section
        aria-label={isEn ? "Component focus" : "구성물 설명"}
        className="flex min-h-[260px] items-center justify-center rounded-[18px] bg-[#101914] p-4 text-sm text-[#8FA99B]"
      >
        {pickText(step.title, step.title_en, locale)}
      </section>
    );
  }

  const icon = resolveComponentIcon(activeComp);
  const fullLabel = pickText(activeComp.label, activeComp.label_en, locale);
  const appearanceText = pickText(
    activeComp.appearance ?? "",
    activeComp.appearance_en,
    locale,
  );
  const mutForComp = step.mutations?.find(
    (m) => m.target_component_id === activeComp.component_id,
  );

  // Compute grid badge e.g. "4장 × 3줄"
  const layoutBadge = icon.layout
    ? isEn
      ? `${icon.layout.cols} × ${icon.layout.rows}`
      : `${icon.layout.cols}장 × ${icon.layout.rows}줄`
    : mutForComp?.amount != null
      ? `×${mutForComp.amount}`
      : activeComp.quantity != null
        ? `×${activeComp.quantity}`
        : null;

  const captionMetaParts: string[] = [];
  if (appearanceText) {
    captionMetaParts.push(
      isEn ? `Look: ${appearanceText}` : `생김새: ${appearanceText}`,
    );
  }
  if (activeComp.source_page) {
    captionMetaParts.push(
      isEn ? `Rulebook p.${activeComp.source_page}` : `룰북 p.${activeComp.source_page}`,
    );
  }

  const renderFigure = () => {
    if (icon.layout) {
      return (
        <PieceMarketGrid
          layout={icon.layout}
          variants={icon.variants}
          fallbackColor={icon.color_hex ?? "#3C9A5A"}
          badge={layoutBadge}
          compact={isLandscape}
        />
      );
    }

    if ((icon.variants?.length ?? 0) > 1) {
      return (
        <div
          className="flex flex-wrap items-center justify-center gap-3.5 px-3"
          style={{ animation: "a2ui-rise 0.55s cubic-bezier(.2,.8,.2,1) both" }}
        >
          {(icon.variants ?? []).map((v) => {
            const vCount = resolveVariantCount(playerCount, v);
            const vName = pickText(v.label, v.label_en, locale);
            return (
              <Piece
                key={v.variant_id}
                icon={icon}
                variantId={v.variant_id}
                locale={locale}
                size={isLandscape ? "md" : "lg"}
                badge={vCount !== null ? `×${vCount}` : null}
                caption={vName}
              />
            );
          })}
        </div>
      );
    }

    return (
      <div style={{ animation: "a2ui-rise 0.55s cubic-bezier(.2,.8,.2,1) both" }}>
        <Piece
          icon={icon}
          locale={locale}
          size="lg"
          showBothFaces={Boolean(icon.faces)}
          badge={layoutBadge}
        />
      </div>
    );
  };

  if (isLandscape) {
    return (
      <section
        aria-label={isEn ? "Component focus" : "구성물 설명"}
        className="relative flex h-full w-full items-center justify-center gap-7 rounded-[18px] px-6 py-4"
        style={{
          background:
            "radial-gradient(ellipse at 50% 45%, #22342B 0%, #16231D 60%, #101914 100%)",
        }}
      >
        {renderFigure()}
        <div className="flex max-w-[240px] flex-col gap-2">
          {displayList.length > 1 ? (
            <div className="flex flex-wrap gap-1.5">
              {displayList.map((comp, idx) => (
                <button
                  key={comp.component_id}
                  type="button"
                  onClick={() => setSelectedIdx(idx)}
                  aria-pressed={idx === clampedIdx}
                  className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                    idx === clampedIdx
                      ? "bg-[#F2B33D] text-[#1A1406]"
                      : "bg-black/35 text-[#CFE0D6]"
                  }`}
                >
                  {idx + 1}
                </button>
              ))}
            </div>
          ) : null}
          <span className="text-xs font-bold text-[#CFE0D6]">
            {isEn
              ? `Component ${clampedIdx + 1} / ${displayList.length}`
              : `구성물 ${clampedIdx + 1} / ${displayList.length}`}
          </span>
          <h3 className="text-xl font-black leading-snug text-[#F4F2EE]">{fullLabel}</h3>
          {captionMetaParts.length > 0 ? (
            <p className="text-[11px] leading-relaxed text-[#8FA99B]">
              {captionMetaParts.join(" · ")}
            </p>
          ) : null}
        </div>
      </section>
    );
  }

  return (
    <section
      aria-label={isEn ? "Component focus" : "설명 화면"}
      className="relative flex min-h-[340px] w-full flex-col items-center justify-center gap-4 overflow-hidden rounded-[18px] px-4 py-11 sm:min-h-[390px]"
      style={{
        background:
          "radial-gradient(ellipse at 50% 45%, #22342B 0%, #16231D 60%, #101914 100%)",
      }}
    >
      <div className="absolute left-3 top-3 flex items-center gap-1.5">
        <span className="rounded-xl bg-black/35 px-2.5 py-1 text-xs font-bold text-[#CFE0D6]">
          {isEn
            ? `Component ${clampedIdx + 1} / ${displayList.length}`
            : `구성물 ${clampedIdx + 1} / ${displayList.length}`}
        </span>
        {displayList.length > 1 ? (
          <div className="flex gap-1">
            {displayList.map((comp, idx) => (
              <button
                key={comp.component_id}
                type="button"
                onClick={() => setSelectedIdx(idx)}
                aria-pressed={idx === clampedIdx}
                className={`h-6 min-w-[24px] rounded-full px-1.5 text-[11px] font-bold transition ${
                  idx === clampedIdx
                    ? "bg-[#F2B33D] text-[#1A1406]"
                    : "bg-black/40 text-[#CFE0D6] hover:bg-black/60"
                }`}
              >
                {idx + 1}
              </button>
            ))}
          </div>
        ) : null}
      </div>

      {renderFigure()}

      <div className="text-center text-base font-bold text-[#F4F2EE]">{fullLabel}</div>

      {captionMetaParts.length > 0 ? (
        <div className="absolute bottom-2.5 inset-x-4 text-center text-[11px] text-[#8FA99B]">
          {captionMetaParts.join(" · ")}
        </div>
      ) : null}
    </section>
  );
}
