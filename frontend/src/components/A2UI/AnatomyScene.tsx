"use client";

import React, { useMemo, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";

import { localizedZoneLabel } from "@/lib/a2ui-helpers";
import { pickText } from "@/lib/i18n";
import type {
  ComponentLayout,
  ComponentZone,
  GameComponentSpec,
  IconLegendEntry,
  Locale,
  StepScene,
} from "@/types/recipe";

export interface AnatomySceneProps {
  layout: ComponentLayout;
  component?: GameComponentSpec | null;
  iconLegend?: IconLegendEntry[];
  scene?: StepScene | null;
  locale: Locale;
  isLandscape?: boolean;
}

const CIRCLED_NUMS = ["①", "②", "③", "④", "⑤", "⑥", "⑦", "⑧"];

function formatZoneExample(
  example: unknown,
  iconLegend: IconLegendEntry[] = [],
  locale: Locale = "ko",
): string | null {
  if (example === null || example === undefined) return null;
  if (typeof example === "string" || typeof example === "number") return String(example);
  if (typeof example === "boolean") return example ? "○" : "—";
  if (Array.isArray(example)) {
    const formatted = example
      .slice(0, 3)
      .map((item) => formatZoneExample(item, iconLegend, locale))
      .filter((v): v is string => Boolean(v));
    return formatted.length > 0 ? formatted.join(" · ") : null;
  }
  if (typeof example === "object") {
    const obj = example as Record<string, unknown>;
    if (typeof obj.icon_id === "string" && obj.icon_id.trim()) {
      const iconId = obj.icon_id.trim();
      const entry = iconLegend.find((e) => e.icon_id === iconId);
      const sym = entry ? pickText(entry.label, entry.label_en, locale) || iconId : iconId;
      const amt = obj.amount;
      if (amt !== null && amt !== undefined && amt !== "") {
        return `${sym} ×${String(amt)}`;
      }
      return sym;
    }
    return Object.entries(obj)
      .slice(0, 3)
      .map(([k, v]) => `${k} ${String(v)}`)
      .join(" ");
  }
  return null;
}

/** `13b`: Dedicated card/board anatomy diagram with spotlight focus, corner tags, example values & icon legend. */
export function AnatomyScene({
  layout,
  component,
  iconLegend = [],
  scene,
  locale,
  isLandscape = false,
}: AnatomySceneProps) {
  const isEn = locale === "en";
  const zones = useMemo<ComponentZone[]>(() => {
    const raw = [...(layout.zones ?? [])];
    const sceneZoneIds = (scene as (StepScene & { zone_ids?: string[] }) | null | undefined)?.zone_ids ?? [];
    const focusZoneIds = [...(scene?.focus_zone_ids ?? []), ...sceneZoneIds];
    const activeComponentId = component?.component_id ?? layout.component_id;
    const normalizedIds = focusZoneIds
      .map((fid) => {
        if (!fid.includes("#")) return fid;
        const [compPrefix, zonePart] = fid.split("#", 2);
        if (activeComponentId && compPrefix && compPrefix !== activeComponentId) {
          return "";
        }
        return zonePart;
      })
      .filter(Boolean);
    const filtered =
      normalizedIds.length > 0
        ? raw.filter((z) => normalizedIds.includes(z.zone_id))
        : raw;
    const base = filtered.length > 0 ? filtered : raw;
    return base.sort((a, b) => (a.order ?? 99) - (b.order ?? 99));
  }, [layout.zones, layout.component_id, component?.component_id, scene]);

  const [selectedIdx, setSelectedIdx] = useState(0);
  const clampedIdx = Math.min(selectedIdx, Math.max(0, zones.length - 1));
  const activeZone = zones[clampedIdx] ?? null;

  const activeIcons = useMemo(() => {
    if (!activeZone?.icon_ids?.length) return [];
    return activeZone.icon_ids
      .map((iid) => iconLegend.find((e) => e.icon_id === iid))
      .filter((e): e is IconLegendEntry => Boolean(e));
  }, [activeZone, iconLegend]);

  if (zones.length === 0) {
    return null;
  }

  const primaryColor = layout.dominant_colors?.[0] || component?.icon?.color_hex || "#3C9A5A";
  const isWideBoard = layout.anatomy_class !== "card";
  const frameW = isWideBoard ? (isLandscape ? 290 : 320) : isLandscape ? 176 : 216;
  const frameH = isWideBoard ? (isLandscape ? 190 : 210) : isLandscape ? 246 : 302;

  const activeNote = activeZone
    ? activeZone.needs_review
      ? activeZone.rule_page
        ? isEn
          ? `See Rulebook p.${activeZone.rule_page}`
          : `룰북 p.${activeZone.rule_page} 참고`
        : isEn
          ? "See rulebook for details"
          : "룰북 참고"
      : pickText(activeZone.note ?? "", activeZone.note_en, locale) ||
        (activeZone.rule_page
          ? isEn
            ? `See Rulebook p.${activeZone.rule_page}`
            : `룰북 p.${activeZone.rule_page} 참고`
          : "")
    : "";

  return (
    <div className="flex flex-col gap-2.5">
      <section
        aria-label={isEn ? "Component zone anatomy" : "구성물 구역 설명"}
        className={`relative flex items-center justify-center overflow-hidden rounded-[18px] p-4 ${
          isLandscape ? "min-h-[260px]" : "min-h-[340px]"
        }`}
        style={{
          background:
            "radial-gradient(ellipse at 50% 45%, #22342B 0%, #16231D 60%, #101914 100%)",
        }}
      >
        <div
          style={{
            width: frameW,
            height: frameH,
            borderColor: primaryColor,
          }}
          className={`relative overflow-hidden rounded-[14px] border-2 shadow-[0_20px_50px_rgba(0,0,0,0.55)] ${
            isWideBoard ? "bg-[#24322B]" : "bg-[#FBF8F1]"
          }`}
        >
          {/* Card top banner or board inner backdrop */}
          {!isWideBoard ? (
            <div
              style={{ backgroundColor: primaryColor }}
              className="absolute inset-x-0 top-0 h-[21%]"
            />
          ) : null}

          {zones.map((zone, idx) => {
            const [rx, ry, rw, rh] = zone.rect;
            const on = idx === clampedIdx;
            const isDecor = zone.role === "decor";
            const exText = formatZoneExample(
              isEn && zone.example_en !== undefined ? zone.example_en : zone.example,
              iconLegend,
              locale,
            );
            // Place tag on outer edge opposite center so neighbor zones stay legible
            const tagHorizontal = rx > 0.5 ? "left-1" : "right-1";
            const tagVertical = ry > 0.4 ? "top-1" : "bottom-1";

            return (
              <button
                key={zone.zone_id}
                type="button"
                onClick={() => setSelectedIdx(idx)}
                aria-label={`${idx + 1}. ${pickText(zone.label, zone.label_en, locale)}`}
                style={{
                  left: `${Math.max(0, Math.min(0.95, rx)) * 100}%`,
                  top: `${Math.max(0, Math.min(0.95, ry)) * 100}%`,
                  width: `${Math.max(0.1, Math.min(1, rw)) * 100}%`,
                  height: `${Math.max(0.1, Math.min(1, rh)) * 100}%`,
                  boxShadow: on ? "0 0 0 999px rgba(11,12,13,0.45)" : undefined,
                  background: isDecor
                    ? "repeating-linear-gradient(135deg, rgba(140,130,115,0.22) 0 8px, rgba(170,160,145,0.28) 8px 16px)"
                    : on
                      ? "rgba(242,179,61,0.18)"
                      : "transparent",
                }}
                className={`absolute flex items-center justify-center rounded-lg transition box-border ${
                  on
                    ? "z-10 border-[3px] border-[#F2B33D]"
                    : isDecor
                      ? "border-2 border-dashed border-[#5A503C]/50"
                      : isWideBoard
                        ? "border-2 border-dashed border-white/25"
                        : "border-2 border-dashed border-[#2A6B3F]/50"
                }`}
              >
                {exText && !isDecor ? (
                  <span
                    className={`max-w-[90%] truncate rounded px-1.5 py-0.5 text-[11px] font-black ${
                      isWideBoard
                        ? "bg-black/45 text-[#F4F2EE]"
                        : ry < 0.22
                          ? "text-white drop-shadow"
                          : "bg-[#2A2418]/10 text-[#1A1406]"
                    }`}
                  >
                    {exText}
                  </span>
                ) : null}
                <span
                  className={`absolute ${tagHorizontal} ${tagVertical} flex h-[22px] w-[22px] items-center justify-center rounded-full text-xs font-black shadow ${
                    on
                      ? "bg-[#F2B33D] text-[#1A1406]"
                      : "bg-[#2A2C31] text-[#C9CBD0]"
                  }`}
                >
                  {idx + 1}
                </span>
              </button>
            );
          })}
        </div>
      </section>

      {/* Selector chips (1~4+ zones) */}
      <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
        {zones.map((zone, idx) => {
          const on = idx === clampedIdx;
          const isDecor = zone.role === "decor";
          const shortName = localizedZoneLabel(zone, locale, true);
          return (
            <button
              key={zone.zone_id}
              type="button"
              onClick={() => setSelectedIdx(idx)}
              aria-pressed={on}
              className={`h-10 truncate rounded-xl border px-2.5 text-[13px] transition ${
                on
                  ? "border-[#F2B33D] bg-[#2A2418] font-bold text-[#F2B33D]"
                  : `border-[#2A2C31] bg-transparent ${isDecor ? "text-[#8B8F97]" : "text-[#C9CBD0]"}`
              }`}
            >
              {idx + 1} {shortName}
            </button>
          );
        })}
      </div>

      {/* Active zone explanation + zone Prev/Next + icon legend */}
      {activeZone ? (
        <div className="rounded-xl border border-[#2A2C31] bg-[#141619] p-3">
          <div className="flex items-center justify-between gap-2">
            <span className="text-sm font-bold text-[#F2B33D]">
              {CIRCLED_NUMS[clampedIdx] ?? `${clampedIdx + 1}.`}{" "}
              {pickText(activeZone.label, activeZone.label_en, locale)}
              {(() => {
                const fullName = pickText(activeZone.label, activeZone.label_en, locale);
                const shortName = localizedZoneLabel(activeZone, locale, true);
                return shortName && shortName !== fullName ? ` · ${shortName}` : "";
              })()}
            </span>
            {zones.length > 1 ? (
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  disabled={clampedIdx === 0}
                  onClick={() => setSelectedIdx((i) => Math.max(0, i - 1))}
                  aria-label={isEn ? "Previous zone" : "이전 구역"}
                  className="flex h-8 w-8 items-center justify-center rounded-full border border-[#2A2C31] text-[#F4F2EE] disabled:opacity-35"
                >
                  <ChevronLeft className="h-4 w-4" />
                </button>
                <span className="px-1 text-[11px] text-[#8B8F97]">
                  {clampedIdx + 1} / {zones.length}
                </span>
                <button
                  type="button"
                  disabled={clampedIdx >= zones.length - 1}
                  onClick={() => setSelectedIdx((i) => Math.min(zones.length - 1, i + 1))}
                  aria-label={isEn ? "Next zone" : "다음 구역"}
                  className="flex h-8 w-8 items-center justify-center rounded-full bg-[#F2B33D] text-[#1A1406] disabled:opacity-35"
                >
                  <ChevronRight className="h-4 w-4" />
                </button>
              </div>
            ) : null}
          </div>
          {activeNote ? (
            <p className="mt-1.5 text-[15px] font-bold leading-snug text-[#F4F2EE]">
              {activeNote}
            </p>
          ) : null}
          {activeIcons.length > 0 ? (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {activeIcons.map((entry) => (
                <span
                  key={entry.icon_id}
                  className="rounded-lg border border-[#2A2C31] bg-[#1B1C20] px-2 py-1 text-[11px] text-[#C9CBD0]"
                >
                  <strong className="text-[#F2B33D]">
                    {pickText(entry.label, entry.label_en, locale)}
                  </strong>
                  {entry.meaning
                    ? ` · ${pickText(entry.meaning, entry.meaning_en, locale)}`
                    : ""}
                </span>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
