"use client";

import React from "react";
import { ArrowRight } from "lucide-react";

import { Piece } from "@/components/A2UI/Piece";
import { resolveComponentIcon } from "@/lib/a2ui-helpers";
import { pickText } from "@/lib/i18n";
import { evaluateAmountFormula } from "@/lib/tabletop-scene";
import type { GameComponentSpec, Locale, SlideStep, StepScene } from "@/types/recipe";

export interface ConceptSceneProps {
  step: SlideStep;
  scene: StepScene;
  components: GameComponentSpec[];
  playerCount: number;
  locale: Locale;
  isLandscape?: boolean;
}

/** Ch.3 isolated concept diagram (`scene.type === "concept"`): focused pieces without full-table clutter. */
export function ConceptScene({
  step,
  scene,
  components,
  playerCount,
  locale,
  isLandscape = false,
}: ConceptSceneProps) {
  const isEn = locale === "en";
  const focusIds = scene.focus_component_ids ?? [];
  const focusComps = focusIds
    .map((id) => components.find((c) => c.component_id === id))
    .filter((c): c is GameComponentSpec => Boolean(c));

  const muts = step.mutations ?? [];
  const beforePieces = scene.before ?? [];

  return (
    <section
      aria-label={isEn ? "Concept schematic" : "개념 도식"}
      className={`relative flex flex-col items-center justify-center gap-5 overflow-hidden rounded-[18px] p-5 ${
        isLandscape ? "min-h-[250px]" : "min-h-[340px]"
      }`}
      style={{
        background:
          "radial-gradient(ellipse at 50% 45%, #22342B 0%, #16231D 60%, #101914 100%)",
      }}
    >
      <span className="rounded-full bg-black/35 px-3 py-1 text-xs font-bold text-[#CFE0D6]">
        {pickText(step.title, step.title_en, locale)}
      </span>

      <div className="flex flex-wrap items-center justify-center gap-4">
        {beforePieces.length > 0 ? (
          <>
            <div className="flex flex-wrap items-center gap-2.5 rounded-2xl border border-white/15 bg-black/25 p-3">
              {beforePieces.map((p, idx) => {
                const comp = components.find((c) => c.component_id === p.component_id);
                return (
                  <Piece
                    key={`b-${idx}`}
                    icon={resolveComponentIcon(comp)}
                    variantId={p.variant_id ?? undefined}
                    locale={locale}
                    size="sm"
                    badge={(p.amount ?? 1) > 1 ? `×${p.amount}` : null}
                  />
                );
              })}
            </div>
            <ArrowRight className="h-6 w-6 text-[#F2B33D]" aria-hidden="true" />
          </>
        ) : null}

        {muts.length > 0 ? (
          <div className="flex flex-wrap items-center justify-center gap-3 rounded-2xl border border-[#F2B33D]/45 bg-[#2A2418]/50 p-3.5">
            {muts.map((mut, idx) => {
              const comp = components.find((c) => c.component_id === mut.target_component_id);
              const qty = evaluateAmountFormula(mut.amount_formula ?? mut.amount, playerCount);
              const label = comp
                ? pickText(comp.label, comp.label_en, locale)
                : pickText(mut.target_label ?? "", mut.target_label_en, locale);
              return (
                <Piece
                  key={`m-${idx}`}
                  icon={resolveComponentIcon(comp)}
                  variantId={mut.variant_id ?? undefined}
                  locale={locale}
                  size="md"
                  badge={qty !== null ? `×${qty}` : null}
                  caption={label || null}
                  showBothFaces={mut.verb === "flip"}
                />
              );
            })}
          </div>
        ) : (
          <div className="flex flex-wrap items-center justify-center gap-4">
            {focusComps.map((comp) => (
              <Piece
                key={comp.component_id}
                icon={resolveComponentIcon(comp)}
                locale={locale}
                size="lg"
                caption={pickText(comp.label, comp.label_en, locale)}
                showBothFaces={Boolean(comp.icon?.faces)}
              />
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
