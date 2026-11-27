"use client";

import React, { useMemo, useState } from "react";
import { RotateCcw } from "lucide-react";

import { Piece, PieceMarketGrid } from "@/components/A2UI/Piece";
import { resolveComponentIcon } from "@/lib/a2ui-helpers";
import { pickText } from "@/lib/i18n";
import {
  evaluateAmountFormula,
  resolveMutationDestinationLabel,
} from "@/lib/tabletop-scene";
import type {
  ComponentLayout,
  ComponentMutation,
  GameComponentSpec,
  Locale,
  SlideStep,
  StepScene,
  TableZone,
} from "@/types/recipe";

export interface ActionFlowSceneProps {
  step: SlideStep;
  scene: StepScene;
  components: GameComponentSpec[];
  componentLayouts: Record<string, ComponentLayout>;
  playerCount: number;
  locale: Locale;
  isLandscape?: boolean;
}

const ZONE_KO: Record<TableZone, { ko: string; en: string }> = {
  center: { ko: "중앙", en: "Center" },
  supply: { ko: "공급처", en: "Supply" },
  player_1: { ko: "내 앞", en: "In front of me" },
  player_2: { ko: "2P 영역", en: "Player 2" },
  player_3: { ko: "3P 영역", en: "Player 3" },
  player_4: { ko: "4P 영역", en: "Player 4" },
  player_5: { ko: "5P 영역", en: "Player 5" },
  all_players: { ko: "각 플레이어 앞", en: "Each Player" },
};

function resolveZoneBoxLabel(
  zone: TableZone | null | undefined,
  componentId: string | null | undefined,
  components: GameComponentSpec[],
  locale: Locale,
  fallback: { ko: string; en: string },
): string {
  if (componentId) {
    const comp = components.find((c) => c.component_id === componentId);
    if (comp) return pickText(comp.label, comp.label_en, locale);
  }
  if (zone && ZONE_KO[zone]) {
    return locale === "en" ? ZONE_KO[zone].en : ZONE_KO[zone].ko;
  }
  return locale === "en" ? fallback.en : fallback.ko;
}

/** `08` / `15`: Animated action flow with variant tabs, source/destination zones, and curved arrow. */
export function ActionFlowScene({
  step,
  scene,
  components,
  componentLayouts,
  playerCount,
  locale,
  isLandscape = false,
}: ActionFlowSceneProps) {
  const isEn = locale === "en";
  const variants = step.action_variants ?? [];
  const [activeVariantIdx, setActiveVariantIdx] = useState(0);
  const [replayNonce, setReplayNonce] = useState(0);

  const clampedVarIdx = Math.min(activeVariantIdx, Math.max(0, variants.length - 1));
  const activeVariant = variants[clampedVarIdx] ?? null;

  const activeMutations = useMemo<ComponentMutation[]>(() => {
    const allMuts = step.mutations ?? [];
    if (!activeVariant || activeVariant.mutation_indexes.length === 0) {
      return allMuts;
    }
    const picked = activeVariant.mutation_indexes
      .map((idx) => allMuts[idx])
      .filter((m): m is ComponentMutation => Boolean(m));
    return picked.length > 0 ? picked : allMuts;
  }, [step.mutations, activeVariant]);

  const primaryMut = activeMutations[0];
  const primaryComp =
    (primaryMut?.target_component_id
      ? components.find((c) => c.component_id === primaryMut.target_component_id)
      : undefined) ??
    components.find((c) => scene.focus_component_ids?.includes(c.component_id));

  const primaryIcon = resolveComponentIcon(primaryComp);
  const qty = primaryMut
    ? evaluateAmountFormula(primaryMut.amount_formula ?? primaryMut.amount, playerCount)
    : null;
  const flyCount = primaryMut?.verb === "flip" ? 1 : Math.min(4, Math.max(1, qty ?? 3));

  const sourceLabel = resolveZoneBoxLabel(
    primaryMut?.from_zone,
    primaryMut?.from_component_id,
    components,
    locale,
    { ko: "공급처", en: "Supply" },
  );
  const destLabel =
    (primaryMut &&
      resolveMutationDestinationLabel(primaryMut, components, locale, componentLayouts)) ||
    resolveZoneBoxLabel(
      primaryMut?.to_zone,
      primaryMut?.to_component_id,
      components,
      locale,
      { ko: "내 앞", en: "In front of me" },
    );

  const ruleNote =
    (activeVariant
      ? pickText(activeVariant.rule_note ?? "", activeVariant.rule_note_en, locale)
      : "") ||
    (primaryMut?.amount_note
      ? pickText(primaryMut.amount_note, primaryMut.amount_note_en, locale)
      : "");

  const pillText = activeVariant
    ? pickText(activeVariant.label, activeVariant.label_en, locale).replace(/^[A-Z]\.\s*/, "")
    : primaryComp
      ? `${pickText(primaryComp.label, primaryComp.label_en, locale)}${qty ? ` ×${qty}` : ""}`
      : pickText(step.title, step.title_en, locale);

  // Landscape background context piece (e.g., market display shown dimmed beside active zone)
  const contextMarket = useMemo(() => {
    if (!isLandscape) return null;
    return (
      components.find(
        (c) => c.icon?.layout && c.component_id !== primaryComp?.component_id,
      ) ?? null
    );
  }, [isLandscape, components, primaryComp]);

  const iconVariants = primaryIcon.variants ?? [];
  const movingPieces = Array.from({ length: flyCount }, (_, idx) => {
    const matchedVariant = primaryMut?.variant_id
      ? iconVariants.find((v) => v.variant_id === primaryMut.variant_id)
      : iconVariants[idx];
    return {
      key: `${replayNonce}-${idx}`,
      variantId: matchedVariant?.variant_id ?? primaryMut?.variant_id ?? null,
      delayMs: idx * 150,
      isFlip: primaryMut?.verb === "flip",
    };
  });

  return (
    <div className={`flex flex-col gap-2.5 ${isLandscape ? "h-full" : ""}`}>
      {variants.length > 0 && !isLandscape ? (
        <div
          role="tablist"
          aria-label={isEn ? "Action variants" : "행동 선택"}
          className="flex gap-1.5 overflow-x-auto pb-0.5"
        >
          {variants.map((av, idx) => {
            const active = idx === clampedVarIdx;
            return (
              <button
                key={`${av.label}-${idx}`}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => {
                  setActiveVariantIdx(idx);
                  setReplayNonce((n) => n + 1);
                }}
                className={`h-10 shrink-0 rounded-xl border px-3 text-[13px] transition ${
                  active
                    ? "border-[#F2B33D] bg-[#F2B33D]/16 font-bold text-[#FFE2A6]"
                    : "border-[#2A2C31] bg-[#141619] text-[#C9CBD0] hover:border-[#3E4148]"
                }`}
              >
                {pickText(av.label, av.label_en, locale)}
              </button>
            );
          })}
        </div>
      ) : null}

      <section
        aria-label={isEn ? "Action flow diagram" : "행동 흐름 화면"}
        className={`relative flex overflow-hidden rounded-[18px] p-3.5 sm:p-4 ${
          isLandscape ? "flex-1 items-center gap-4" : "min-h-[340px] flex-col justify-between"
        }`}
        style={{
          background:
            "radial-gradient(ellipse at 50% 45%, #22342B 0%, #16231D 60%, #101914 100%)",
        }}
      >
        {isLandscape && (variants.length > 0 || contextMarket) ? (
          <div className="flex w-[220px] shrink-0 flex-col gap-3 self-stretch justify-center">
            {variants.length > 0 ? (
              <div className="flex flex-col gap-1.5">
                {variants.map((av, idx) => {
                  const active = idx === clampedVarIdx;
                  return (
                    <button
                      key={`${av.label}-${idx}`}
                      type="button"
                      aria-pressed={active}
                      onClick={() => {
                        setActiveVariantIdx(idx);
                        setReplayNonce((n) => n + 1);
                      }}
                      className={`h-9 rounded-[10px] border px-2.5 text-left text-xs transition ${
                        active
                          ? "border-[#F2B33D] bg-[#F2B33D]/16 font-bold text-[#FFE2A6]"
                          : "border-white/15 bg-black/30 text-[#CFD3D8]"
                      }`}
                    >
                      {pickText(av.label, av.label_en, locale)}
                    </button>
                  );
                })}
              </div>
            ) : null}
            {contextMarket?.icon?.layout ? (
              <div className="hidden sm:flex justify-center">
                <PieceMarketGrid
                  layout={contextMarket.icon.layout}
                  variants={contextMarket.icon.variants}
                  fallbackColor={contextMarket.icon.color_hex ?? "#3C9A5A"}
                  compact
                  dimmed
                />
              </div>
            ) : null}
          </div>
        ) : null}

        <div className="relative flex flex-1 flex-col justify-between gap-3 self-stretch">
          {/* Top source box */}
          <div className="flex flex-col gap-1.5">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-bold text-[#CFE0D6]">{sourceLabel}</span>
              <button
                type="button"
                onClick={() => setReplayNonce((n) => n + 1)}
                aria-label={isEn ? "Replay motion" : "동작 다시 보기"}
                className="inline-flex h-7 items-center gap-1 rounded-full border border-white/15 bg-black/35 px-2.5 text-[11px] font-semibold text-[#F4F2EE] hover:border-[#F2B33D]"
              >
                <RotateCcw className="h-3 w-3" />
                <span>{isEn ? "Replay" : "다시 보기"}</span>
              </button>
            </div>
            <div className="relative flex min-h-[64px] flex-wrap items-center gap-2.5 rounded-[14px] border border-white/10 bg-black/30 px-3 py-2">
              {iconVariants.length > 0 ? (
                iconVariants.map((v, vIdx) => {
                  const isFlyingSource = vIdx < flyCount;
                  return (
                    <div key={`${v.variant_id}-${replayNonce}`} className="relative">
                      <Piece
                        icon={primaryIcon}
                        variantId={v.variant_id}
                        locale={locale}
                        size="sm"
                        dimmed={isFlyingSource}
                      />
                      {isFlyingSource ? (
                        <div
                          key={`fly-${replayNonce}-${vIdx}`}
                          style={
                            {
                              animation: "a2ui-fly 1.4s cubic-bezier(.22,.8,.32,1) forwards",
                              animationDelay: `${vIdx * 150}ms`,
                              "--fly-dx": "16px",
                              "--fly-dy": isLandscape ? "110px" : "150px",
                            } as React.CSSProperties
                          }
                          className="pointer-events-none absolute inset-0"
                        >
                          <Piece
                            icon={primaryIcon}
                            variantId={v.variant_id}
                            locale={locale}
                            size="sm"
                            ringTone="amber"
                          />
                        </div>
                      ) : null}
                    </div>
                  );
                })
              ) : (
                movingPieces.map((mp, mIdx) => (
                  <div key={mp.key} className="relative">
                    <Piece
                      icon={primaryIcon}
                      locale={locale}
                      size="sm"
                      dimmed
                      showBothFaces={mp.isFlip && Boolean(primaryIcon.faces)}
                      flipping={mp.isFlip}
                    />
                    <div
                      key={`fly-plain-${replayNonce}-${mIdx}`}
                      style={
                        {
                          animation: "a2ui-fly 1.4s cubic-bezier(.22,.8,.32,1) forwards",
                          animationDelay: `${mp.delayMs}ms`,
                          "--fly-dx": "16px",
                          "--fly-dy": isLandscape ? "110px" : "150px",
                        } as React.CSSProperties
                      }
                      className="pointer-events-none absolute inset-0"
                    >
                      <Piece
                        icon={primaryIcon}
                        locale={locale}
                        size="sm"
                        ringTone="amber"
                        showBothFaces={mp.isFlip && Boolean(primaryIcon.faces)}
                        flipping={mp.isFlip}
                      />
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>

          {/* Curved arrow + action pill */}
          <div className="relative flex items-center justify-center py-1">
            <svg
              width="48"
              height="68"
              viewBox="0 0 48 68"
              className="shrink-0 overflow-visible"
              aria-hidden="true"
            >
              <path
                d="M24 4 C 10 24, 10 42, 24 60"
                fill="none"
                stroke="#F2B33D"
                strokeWidth="3"
                strokeDasharray="8 8"
                strokeLinecap="round"
                style={{ animation: "a2ui-dash 1s linear 2" }}
              />
              <path
                d="M15 51 L24 62 L33 51"
                fill="none"
                stroke="#F2B33D"
                strokeWidth="3"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
            <span className="ml-2 rounded-[14px] bg-[#F2B33D] px-3 py-1.5 text-[13px] font-black text-[#1A1406] shadow">
              {pillText}
            </span>
          </div>

          {/* Bottom destination box + scene.before pieces */}
          <div
            className="relative flex min-h-[86px] flex-col justify-between rounded-[14px] border-2 border-dashed border-[#CFE0D6]/45 bg-black/20 p-3"
            style={{ animation: "a2ui-glow 1.6s ease-in-out 1" }}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-bold text-[#CFE0D6]">{destLabel}</span>
              {ruleNote ? (
                <span className="text-[11px] font-medium text-[#8FA99B]">{ruleNote}</span>
              ) : null}
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              {(scene.before ?? []).map((piece, pIdx) => {
                const bComp = components.find((c) => c.component_id === piece.component_id);
                const bIcon = resolveComponentIcon(bComp);
                return (
                  <Piece
                    key={`${piece.component_id}-${pIdx}`}
                    icon={bIcon}
                    variantId={piece.variant_id ?? undefined}
                    locale={locale}
                    size="xs"
                    badge={(piece.amount ?? 1) > 1 ? `×${piece.amount}` : null}
                  />
                );
              })}
              {activeMutations.length > 1 ? (
                <div className="flex flex-wrap gap-1.5">
                  {activeMutations.slice(1).map((m, idx) => {
                    const mComp = components.find(
                      (c) => c.component_id === m.target_component_id,
                    );
                    const mIcon = resolveComponentIcon(mComp);
                    return (
                      <Piece
                        key={`extra-${idx}`}
                        icon={mIcon}
                        variantId={m.variant_id ?? undefined}
                        locale={locale}
                        size="xs"
                        badge={m.amount ? `×${m.amount}` : null}
                      />
                    );
                  })}
                </div>
              ) : null}
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
