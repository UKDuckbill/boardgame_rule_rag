import type {
  ChapterId,
  ComponentIcon,
  ComponentKind,
  ComponentLayout,
  ComponentMutation,
  FallbackIconSpec,
  GameComponentSpec,
  IconShape,
  Locale,
  SlideStep,
  StepScene,
  TrackSpec,
} from "@/types/recipe";

/** Canonical 5-seat player colors matching IconKit.dc.html. */
export const PLAYER_SEAT_COLORS = [
  "#D2463C", // P1 Red
  "#2F6FD0", // P2 Blue
  "#3C9A5A", // P3 Green
  "#F0C232", // P4 Yellow
  "#7B4FC4", // P5 Purple
] as const;

export const DEFAULT_SHAPE_BY_KIND: Record<ComponentKind, IconShape> = {
  board: "board",
  player_board: "player_board",
  tile: "tile_square",
  card: "card_std",
  deck: "card_std",
  token: "token_chip",
  cube: "cube",
  meeple: "meeple",
  marker: "disc",
  die: "die",
};

/** Adjust brightness of a 6-digit hex color by t in [-1, 1]. */
export function shadeHex(hex: string | null | undefined, t: number): string {
  const safe = /^#[0-9A-Fa-f]{6}$/.test(hex ?? "") ? (hex as string) : "#4B5563";
  const n = parseInt(safe.slice(1), 16);
  let r = n >> 16;
  let g = (n >> 8) & 255;
  let b = n & 255;
  const f = t < 0 ? 0 : 255;
  const a = Math.abs(t);
  r = Math.round((f - r) * a + r);
  g = Math.round((f - g) * a + g);
  b = Math.round((f - b) * a + b);
  return `#${((1 << 24) | (r << 16) | (g << 8) | b).toString(16).slice(1)}`;
}

/** Pick dark (#1A1406) or light (#FFFFFF) text color for readable contrast on hex fill. */
export function contrastInk(hex: string | null | undefined): "#1A1406" | "#FFFFFF" {
  const safe = /^#[0-9A-Fa-f]{6}$/.test(hex ?? "") ? (hex as string) : "#4B5563";
  const n = parseInt(safe.slice(1), 16);
  const lum = (0.299 * (n >> 16) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255)) / 255;
  return lum > 0.6 ? "#1A1406" : "#FFFFFF";
}

/** Convert legacy OverlayRef.fallback_icon into the unified ComponentIcon structure. */
export function fallbackToComponentIcon(
  spec: FallbackIconSpec,
  kind?: ComponentKind,
): ComponentIcon {
  const fallbackColor = spec.color_hex || "#3C9A5A";
  const label = (spec.short_label || "").trim() || "?";
  const faces = spec.is_double_sided
    ? {
        front_label: label,
        front_label_en: spec.short_label_en ?? null,
        back_label: spec.back_label || label,
        back_label_en: spec.back_label_en ?? spec.short_label_en ?? null,
        front_color_hex: fallbackColor,
        back_color_hex: "#55585E",
      }
    : null;
  return {
    shape: spec.shape || (kind ? DEFAULT_SHAPE_BY_KIND[kind] : "token_chip"),
    color_hex: fallbackColor,
    player_color: false,
    label,
    label_en: spec.short_label_en ?? null,
    variants: [],
    layout: null,
    stack: false,
    faces,
  };
}

/** Resolve unified ComponentIcon from GameComponentSpec (falling back safely when icon is absent). */
export function resolveComponentIcon(
  comp: GameComponentSpec | undefined,
  fallbackRef?: FallbackIconSpec | null,
  seatIndex = 0,
): ComponentIcon {
  if (comp?.icon) {
    const resolvedColor = comp.icon.player_color
      ? PLAYER_SEAT_COLORS[seatIndex % PLAYER_SEAT_COLORS.length]
      : (comp.icon.color_hex ?? fallbackRef?.color_hex ?? "#3C9A5A");
    return {
      ...comp.icon,
      color_hex: resolvedColor,
    };
  }
  if (fallbackRef) {
    return fallbackToComponentIcon(fallbackRef, comp?.kind);
  }
  const shape = comp ? DEFAULT_SHAPE_BY_KIND[comp.kind] : "token_chip";
  const color = comp?.per_player
    ? PLAYER_SEAT_COLORS[seatIndex % PLAYER_SEAT_COLORS.length]
    : comp?.kind === "board"
      ? "#4A5B4E"
      : comp?.kind === "player_board"
        ? "#2F6FD0"
        : "#3C9A5A";
  const rawLabel = comp?.label ?? "";
  return {
    shape,
    color_hex: color,
    player_color: Boolean(comp?.per_player),
    label: rawLabel.slice(0, 6) || "기물",
    label_en: comp?.label_en ? comp.label_en.slice(0, 10) : null,
    variants: [],
    layout: null,
    stack: comp?.kind === "deck",
    faces: null,
  };
}

/** Resolve variant count for the active player count (count_by_players -> count_formula -> count). */
export function resolveVariantCount(
  playerCount: number,
  variant: {
    count?: number | null;
    count_formula?: string | null;
    count_by_players?: Record<string, number> | null;
  },
): number | null {
  const byP = variant.count_by_players?.[String(playerCount)];
  if (typeof byP === "number" && Number.isFinite(byP)) return byP;
  if (variant.count_formula) {
    const expr = variant.count_formula
      .replace(/player_count|players/gi, String(playerCount))
      .replace(/[^0-9+\-*/().\s]/g, "")
      .trim();
    const matchAdd = expr.match(/^(\d+)\s*\+\s*(\d+)$/);
    if (matchAdd) return Number(matchAdd[1]) + Number(matchAdd[2]);
    const matchMul = expr.match(/^(\d+)\s*\*\s*(\d+)$/);
    if (matchMul) return Number(matchMul[1]) * Number(matchMul[2]);
    const matchNum = expr.match(/^(\d+)$/);
    if (matchNum) return Number(matchNum[1]);
  }
  return typeof variant.count === "number" ? variant.count : null;
}

/**
 * Resolve effective StepScene for a SlideStep when `step.scene` isn't explicitly authored
 * yet (matches `a2ui_spec.md` §7-4 legacy conversion heuristic).
 */
export function resolveEffectiveStepScene(
  step: SlideStep,
  chapterId: ChapterId | string,
  componentLayouts: Record<string, ComponentLayout>,
  tracks: TrackSpec[],
): StepScene {
  if (step.scene) {
    return step.scene;
  }

  const muts: ComponentMutation[] = step.mutations ?? [];
  const mutTargetIds = Array.from(
    new Set(
      muts
        .map((m) => m.target_component_id)
        .filter((id): id is string => Boolean(id && id.trim())),
    ),
  );
  const refCompIds = Array.from(
    new Set(
      (step.overlay_refs ?? [])
        .map((r) => r.component_id)
        .filter((id): id is string => Boolean(id && id.trim())),
    ),
  );
  const inferredFocusIds = mutTargetIds.length > 0 ? mutTargetIds : refCompIds;

  // 1) Action / turn step with inter-zone movement -> action_flow
  const hasMovement = muts.some(
    (m) =>
      (m.from_zone && m.to_zone && m.from_zone !== m.to_zone) ||
      (m.from_component_id && m.to_component_id && m.from_component_id !== m.to_component_id),
  );
  if ((step.action_variants?.length ?? 0) > 0 || (chapterId === "core_actions" && hasMovement)) {
    return {
      type: "action_flow",
      focus_component_ids: inferredFocusIds.slice(0, 3),
    };
  }

  // 2) Core concepts mentioning/matching a component with component_layouts -> anatomy
  if (chapterId === "core_concepts") {
    const layoutCompId =
      inferredFocusIds.find((cid) => (componentLayouts[cid]?.zones?.length ?? 0) > 0) ??
      Object.keys(componentLayouts).find((cid) => {
        const zones = componentLayouts[cid]?.zones ?? [];
        if (zones.length === 0) return false;
        const stepRefIds = new Set((step.overlay_refs ?? []).map((r) => r.ref_id));
        const layoutRef = componentLayouts[cid]?.ref_id;
        return Boolean(layoutRef && stepRefIds.has(layoutRef));
      });
    if (layoutCompId) {
      return {
        type: "anatomy",
        focus_component_ids: [layoutCompId],
        focus_zone_ids: componentLayouts[layoutCompId]?.zones?.map((z) => z.zone_id) ?? [],
      };
    }
    if (tracks.length > 0 && muts.some((m) => Boolean(m.to_zone_id))) {
      return {
        type: "track",
        focus_component_ids: inferredFocusIds.slice(0, 2),
        track_id: tracks[0].track_id,
      };
    }
    return {
      type: "concept",
      focus_component_ids: inferredFocusIds.slice(0, 3),
    };
  }

  // 3) Single/two new setup component intro (no parent board attachment yet) -> component_focus when focused
  if (chapterId === "setup" && step.diagram_scope === "standalone" && inferredFocusIds.length <= 2) {
    return {
      type: "component_focus",
      focus_component_ids: inferredFocusIds,
    };
  }

  // 4) Default setup/overview/round_flow -> cumulative table
  return {
    type: "table",
    focus_component_ids: inferredFocusIds.slice(0, 3),
  };
}

export function localizedZoneLabel(
  zone: { label: string; label_en?: string | null; short?: string | null; short_en?: string | null },
  locale: Locale,
  preferShort = true,
): string {
  if (preferShort && zone.short) {
    return locale === "en" && zone.short_en ? zone.short_en : zone.short;
  }
  return locale === "en" && zone.label_en ? zone.label_en : zone.label;
}
