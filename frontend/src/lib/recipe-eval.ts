import type {
  ComponentLayout,
  ComponentMutation,
  GameComponentSpec,
  Locale,
  SlideStep,
  TableZone,
} from "../types/recipe.ts";

function localizeInline(ko: string, en: string | null | undefined, locale: Locale): string {
  return locale === "en" && en && en.trim().length > 0 ? en : ko;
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
 * 1-6d: Resolve human-friendly destination label (`to_component_id` -> `to_zone_id` -> `to_zone`).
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
