"use client";

import React, { useMemo, useState } from "react";
import { Layers, X } from "lucide-react";

import { Piece, PieceMarketGrid } from "@/components/A2UI/Piece";
import { localizedZoneLabel, resolveComponentIcon, resolveVariantCount } from "@/lib/a2ui-helpers";
import { pickText } from "@/lib/i18n";
import { evaluateAmountFormula, resolveMutationDestinationLabel } from "@/lib/tabletop-scene";
import type {
  ComponentLayout,
  ComponentMutation,
  GameComponentSpec,
  Locale,
  SlideStep,
  StepScene,
  TableZone,
} from "@/types/recipe";

export interface TableSceneProps {
  steps: SlideStep[];
  activeIndex: number;
  scene: StepScene;
  components: GameComponentSpec[];
  componentLayouts: Record<string, ComponentLayout>;
  playerCount: number;
  locale: Locale;
  isLandscape?: boolean;
}

type ZoneGroup = "center" | "supply" | "personal";

interface PlacedEntry {
  key: string;
  componentId: string;
  comp?: GameComponentSpec;
  label: string;
  badge: string | null;
  isCurrentStep: boolean;
  zoneGroup: ZoneGroup;
  attachedToComponentId?: string | null;
  attachedZoneId?: string | null;
  callOutLabel?: string | null;
}

const MAX_PIECES_PER_ZONE = 12;

function toZoneGroup(zone: TableZone | null | undefined, perPlayer?: boolean): ZoneGroup {
  if (perPlayer || zone === "all_players" || zone?.startsWith("player_")) {
    return "personal";
  }
  if (zone === "supply") return "supply";
  return "center";
}

/** `11` / `A5`: 3-zone DOM/SVG virtual tabletop with deterministic sort, dimmed history, and cumulative popover. */
export function TableScene({
  steps,
  activeIndex,
  scene,
  components,
  componentLayouts,
  playerCount,
  locale,
  isLandscape = false,
}: TableSceneProps) {
  const isEn = locale === "en";
  const [popoverOpen, setPopoverOpen] = useState(false);
  const [expandedZones, setExpandedZones] = useState<Record<ZoneGroup, boolean>>({
    center: false,
    supply: false,
    personal: false,
  });
  const [selectedPiece, setSelectedPiece] = useState<PlacedEntry | null>(null);

  const componentMap = useMemo(() => {
    const map = new Map<string, GameComponentSpec>();
    for (const c of components) {
      map.set(c.component_id, c);
    }
    return map;
  }, [components]);

  const placedEntries = useMemo<PlacedEntry[]>(() => {
    const activeStep = steps[activeIndex];
    const startIdx = activeStep?.diagram_scope === "standalone" ? activeIndex : 0;
    const byKey = new Map<string, PlacedEntry>();

    for (let idx = startIdx; idx <= activeIndex; idx++) {
      const st = steps[idx];
      if (!st) continue;
      const isCurrentStep = idx === activeIndex;
      const muts: ComponentMutation[] = st.mutations ?? [];

      for (const mut of muts) {
        const cid = mut.target_component_id ?? "";
        const comp = componentMap.get(cid);
        const label = comp
          ? pickText(comp.label, comp.label_en, locale)
          : pickText(mut.target_label ?? cid, mut.target_label_en, locale);
        const qty = evaluateAmountFormula(
          mut.amount_formula ?? mut.amount ?? comp?.quantity_formula ?? comp?.quantity,
          playerCount,
        );
        const badge = qty !== null ? `×${qty}` : mut.amount != null ? `×${mut.amount}` : null;
        const zone = mut.to_zone ?? (comp?.per_player ? "all_players" : comp?.default_zone ?? "center");
        const zoneGroup = mut.to_component_id
          ? toZoneGroup(componentMap.get(mut.to_component_id)?.default_zone ?? zone)
          : toZoneGroup(zone, comp?.per_player);

        // Ensure parent board exists in center when attaching marker onto board zone
        if (mut.to_component_id && !byKey.has(mut.to_component_id)) {
          const parentComp = componentMap.get(mut.to_component_id);
          if (parentComp) {
            byKey.set(parentComp.component_id, {
              key: parentComp.component_id,
              componentId: parentComp.component_id,
              comp: parentComp,
              label: pickText(parentComp.label, parentComp.label_en, locale),
              badge: null,
              isCurrentStep: false,
              zoneGroup: toZoneGroup(parentComp.default_zone, parentComp.per_player),
            });
          }
        }

        const key = cid || label;
        const destLabel = mut.to_zone_id
          ? resolveMutationDestinationLabel(mut, components, locale, componentLayouts)
          : null;
        byKey.set(key, {
          key,
          componentId: cid || key,
          comp,
          label,
          badge,
          isCurrentStep,
          zoneGroup,
          attachedToComponentId: mut.to_component_id ?? null,
          attachedZoneId: mut.to_zone_id ?? null,
          callOutLabel:
            isCurrentStep && destLabel && mut.to_zone_id
              ? `${label} → ${destLabel}`
              : null,
        });
      }

      // If current step has no mutations yet, check overlay_refs / scene.focus_component_ids
      if (isCurrentStep && muts.length === 0) {
        const refIds = (scene.focus_component_ids ?? []).length
          ? scene.focus_component_ids!
          : (st.overlay_refs ?? []).map((r) => r.component_id);
        for (const cid of refIds) {
          const comp = componentMap.get(cid);
          if (!comp) continue;
          const prev = byKey.get(cid);
          byKey.set(cid, {
            key: cid,
            componentId: cid,
            comp,
            label: pickText(comp.label, comp.label_en, locale),
            badge: prev?.badge ?? (comp.quantity != null ? `×${comp.quantity}` : null),
            isCurrentStep: true,
            zoneGroup: toZoneGroup(comp.default_zone, comp.per_player),
          });
        }
      }
    }

    // Deterministic sort by componentId to eliminate drift across steps
    return Array.from(byKey.values()).sort((a, b) =>
      a.componentId.localeCompare(b.componentId),
    );
  }, [steps, activeIndex, componentMap, components, componentLayouts, locale, playerCount, scene.focus_component_ids]);

  const byZone: Record<ZoneGroup, PlacedEntry[]> = {
    center: placedEntries.filter((e) => e.zoneGroup === "center" && !e.attachedToComponentId),
    supply: placedEntries.filter((e) => e.zoneGroup === "supply" && !e.attachedToComponentId),
    personal: placedEntries.filter((e) => e.zoneGroup === "personal" && !e.attachedToComponentId),
  };
  const attachedChildren = placedEntries.filter((e) => Boolean(e.attachedToComponentId));

  const renderPieceItem = (entry: PlacedEntry, seatIndex = 0) => {
    const icon = resolveComponentIcon(entry.comp, null, seatIndex);
    const showGrid = Boolean(icon.layout);
    const dim = !entry.isCurrentStep;
    const childMarkers = attachedChildren.filter(
      (ch) => ch.attachedToComponentId === entry.componentId,
    );
    const parentLayout = componentLayouts[entry.componentId];

    // If this component has a sub-zone layout and active child marker attached -> draw mini schematic board
    if (parentLayout && (childMarkers.length > 0 || entry.comp?.kind === "board")) {
      const layoutZones = parentLayout.zones ?? [];
      const activeChild = childMarkers.find((c) => c.isCurrentStep) ?? childMarkers[0];
      const targetZone = activeChild?.attachedZoneId
        ? layoutZones.find((z) => z.zone_id === activeChild.attachedZoneId)
        : undefined;
      return (
        <div key={entry.key} className="flex flex-col gap-1.5">
          <div className="relative rounded-[10px] border-2 border-[#6C7F70] bg-[#4A5B4E] p-2.5 min-w-[180px] sm:min-w-[230px]">
            <div className="flex flex-wrap gap-1.5">
              {layoutZones.slice(0, 6).map((z) => {
                const activeZ = targetZone?.zone_id === z.zone_id;
                return (
                  <span
                    key={z.zone_id}
                    className={`rounded px-2 py-0.5 text-[10px] font-bold ${
                      activeZ
                        ? "border-2 border-[#F2B33D] bg-[#F2B33D]/25 text-[#FFE2A6]"
                        : "bg-white/10 text-[#CFE0D6]"
                    }`}
                  >
                    {localizedZoneLabel(z, locale, true)}
                  </span>
                );
              })}
            </div>
            {activeChild ? (
              <div className="mt-2 flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setSelectedPiece(activeChild)}
                  className="shrink-0"
                >
                  <Piece
                    icon={resolveComponentIcon(activeChild.comp)}
                    locale={locale}
                    size="xs"
                    ringTone={activeChild.isCurrentStep ? "amber" : "none"}
                    dimmed={!activeChild.isCurrentStep}
                  />
                </button>
                {activeChild.callOutLabel ? (
                  <span className="rounded-[10px] bg-[#F2B33D] px-2.5 py-1 text-xs font-black text-[#1A1406] shadow">
                    {activeChild.callOutLabel}
                  </span>
                ) : null}
              </div>
            ) : null}
          </div>
          {entry.isCurrentStep ? (
            <span className="text-[11px] font-semibold text-[#F4F2EE]">{entry.label}</span>
          ) : null}
        </div>
      );
    }

    if (showGrid && icon.layout) {
      return (
        <button
          key={entry.key}
          type="button"
          onClick={() => setSelectedPiece(entry)}
          className="flex flex-col items-center gap-1 text-left"
        >
          <PieceMarketGrid
            layout={icon.layout}
            variants={icon.variants}
            fallbackColor={icon.color_hex ?? "#3C9A5A"}
            compact
            dimmed={dim}
          />
          {entry.isCurrentStep ? (
            <span className="text-[11px] font-bold text-[#F4F2EE]">{entry.label}</span>
          ) : null}
        </button>
      );
    }

    // Multiple variants -> expand individually (will fold cleanly via MAX_PIECES_PER_ZONE if >12)
    if ((icon.variants?.length ?? 0) > 1 && entry.isCurrentStep) {
      return (
        <button
          key={entry.key}
          type="button"
          onClick={() => setSelectedPiece(entry)}
          className="flex items-center gap-1.5 rounded-xl bg-black/20 px-2 py-1 hover:bg-black/35"
        >
          {(icon.variants ?? []).slice(0, 5).map((v) => {
            const vc = resolveVariantCount(playerCount, v);
            return (
              <Piece
                key={v.variant_id}
                icon={icon}
                variantId={v.variant_id}
                locale={locale}
                size="xs"
                badge={vc !== null ? `×${vc}` : null}
              />
            );
          })}
          <span className="text-[11px] font-semibold text-[#F4F2EE]">{entry.label}</span>
        </button>
      );
    }

    return (
      <button
        key={entry.key}
        type="button"
        onClick={() => setSelectedPiece(entry)}
        className="flex flex-col items-center rounded-lg px-1 py-0.5 transition hover:bg-white/5"
      >
        <Piece
          icon={icon}
          locale={locale}
          size="sm"
          badge={entry.isCurrentStep ? entry.badge : null}
          ringTone={seatIndex === 0 && entry.zoneGroup === "personal" && entry.isCurrentStep ? "p1" : "none"}
          dimmed={dim}
          caption={entry.isCurrentStep ? entry.label : null}
        />
      </button>
    );
  };

  const renderZoneBox = (
    group: ZoneGroup,
    title: string,
    rightHint?: string,
    seatIndex = 0,
  ) => {
    const list = byZone[group];
    const expanded = expandedZones[group];
    const visible = expanded ? list : list.slice(0, MAX_PIECES_PER_ZONE);
    const hiddenCount = Math.max(0, list.length - visible.length);
    const hasCurrentInZone = list.some((e) => e.isCurrentStep);

    return (
      <div
        className={`relative flex flex-wrap items-center gap-2.5 rounded-xl border border-dashed px-3 pb-2.5 pt-6 transition ${
          hasCurrentInZone
            ? "border-[#F2B33D]/55 bg-black/15"
            : "border-white/20 bg-transparent"
        }`}
      >
        <span className="absolute left-2.5 top-1 text-[11px] font-semibold text-[#8FA99B]">
          {title}
        </span>
        {rightHint ? (
          <span className="absolute right-2.5 top-1 text-[11px] text-[#8B8F97]">
            {rightHint}
          </span>
        ) : null}

        {visible.length === 0 ? (
          <span className="text-[11px] text-[#6E727A]">
            {isEn ? "Empty" : "놓인 기물 없음"}
          </span>
        ) : (
          visible.map((e) => renderPieceItem(e, seatIndex))
        )}

        {hiddenCount > 0 ? (
          <button
            type="button"
            onClick={() =>
              setExpandedZones((prev) => ({ ...prev, [group]: true }))
            }
            className="h-8 rounded-full border border-[#2A2C31] bg-[#1E2024] px-2.5 text-xs font-bold text-[#F2B33D]"
          >
            +{hiddenCount}
          </button>
        ) : null}
      </div>
    );
  };

  const otherSeatsHint =
    playerCount > 1
      ? isEn
        ? `Same for P2${playerCount > 2 ? `..P${playerCount}` : ""}`
        : `${Array.from({ length: playerCount - 1 }, (_, i) => `${i + 2}P`).join(" · ")}는 같은 배치`
      : undefined;

  return (
    <div className="relative flex flex-col gap-2">
      {/* Top bar cumulative pill button */}
      <div className="flex items-center justify-end">
        <button
          type="button"
          onClick={() => setPopoverOpen((prev) => !prev)}
          className="inline-flex min-h-[30px] items-center gap-1.5 rounded-2xl border border-[#2A2C31] bg-[#141619] px-2.5 text-xs text-[#C9CBD0] hover:border-[#F2B33D]"
        >
          <Layers className="h-3.5 w-3.5 text-[#F2B33D]" />
          <span>
            {isEn
              ? `Placed pieces (${placedEntries.length})`
              : `배치된 기물 (${placedEntries.length})`}
          </span>
        </button>
      </div>

      {/* Cumulative popover */}
      {popoverOpen ? (
        <div
          role="dialog"
          aria-label={isEn ? "Placed components list" : "배치된 기물 목록"}
          className="absolute right-0 top-9 z-30 w-72 rounded-xl border border-[#2A2C31] bg-[#17181B] p-3 shadow-2xl"
        >
          <div className="mb-2 flex items-center justify-between text-xs font-bold text-[#F4F2EE]">
            <span>
              {isEn
                ? `Placed components (${placedEntries.length})`
                : `지금까지 배치된 기물 (${placedEntries.length})`}
            </span>
            <button
              type="button"
              onClick={() => setPopoverOpen(false)}
              aria-label={isEn ? "Close" : "닫기"}
              className="rounded p-0.5 text-[#8B8F97] hover:text-white"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
          <ul className="max-h-48 space-y-1 overflow-y-auto text-xs">
            {placedEntries.map((e) => (
              <li
                key={`pop-${e.key}`}
                className="flex items-center justify-between rounded bg-[#1E2024] px-2 py-1"
              >
                <span className={e.isCurrentStep ? "font-bold text-[#F2B33D]" : "text-[#C9CBD0]"}>
                  {e.label}
                </span>
                {e.badge ? <span className="text-[11px] text-[#8FA99B]">{e.badge}</span> : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {/* Piece detail inspection popover */}
      {selectedPiece ? (
        <div
          role="dialog"
          aria-label={selectedPiece.label}
          className="rounded-xl border border-[#F2B33D]/50 bg-[#17181B] p-3 text-xs shadow-lg"
        >
          <div className="flex items-start justify-between gap-2">
            <div>
              <div className="font-bold text-[#F4F2EE]">
                {selectedPiece.label}
                {selectedPiece.badge ? ` (${selectedPiece.badge})` : ""}
              </div>
              {selectedPiece.comp?.summary ? (
                <p className="mt-1 text-[#C9CBD0]">
                  {pickText(
                    selectedPiece.comp.summary,
                    selectedPiece.comp.summary_en,
                    locale,
                  )}
                </p>
              ) : null}
              {selectedPiece.comp?.appearance ? (
                <p className="mt-0.5 text-[11px] text-[#8FA99B]">
                  {pickText(
                    selectedPiece.comp.appearance,
                    selectedPiece.comp.appearance_en,
                    locale,
                  )}
                </p>
              ) : null}
            </div>
            <button
              type="button"
              onClick={() => setSelectedPiece(null)}
              aria-label={isEn ? "Close" : "닫기"}
              className="rounded p-1 text-[#8B8F97] hover:text-white"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      ) : null}

      {/* 3-Zone Tabletop Container */}
      <section
        aria-label={isEn ? "Tabletop" : "테이블"}
        className={`flex flex-col gap-2.5 rounded-[18px] p-2.5 sm:p-3 ${
          isLandscape ? "min-h-[250px]" : "min-h-[340px]"
        }`}
        style={{
          background:
            "radial-gradient(ellipse at 50% 40%, #22342B 0%, #16231D 60%, #101914 100%)",
        }}
      >
        {renderZoneBox("center", isEn ? "Center" : "중앙")}
        {renderZoneBox("supply", isEn ? "Supply" : "공급처")}
        {renderZoneBox(
          "personal",
          isEn ? "My Area (1P)" : "내 영역 (1P)",
          otherSeatsHint,
          0,
        )}
      </section>
    </div>
  );
}
