"use client";

import React, { useState } from "react";

import { t } from "@/lib/messages";
import type { ComponentLayout, ComponentZone, Locale } from "@/types/recipe";

interface CardAnatomyProps {
  layout: ComponentLayout;
  locale?: Locale;
}

const CIRCLED_NUMS = ["①", "②", "③", "④", "⑤", "⑥", "⑦", "⑧"];

export function CardAnatomy({ layout, locale = "ko" }: CardAnatomyProps) {
  const zones: ComponentZone[] = layout.zones ?? [];
  const [selectedIdx, setSelectedIdx] = useState(0);
  const current = zones[selectedIdx] ?? null;

  if (zones.length === 0) {
    return null;
  }

  return (
    <div className="flex flex-col gap-3 rounded-[18px] border border-[#2A2C31] bg-[#101914] p-4 text-[#F4F2EE]">
      <div className="relative mx-auto h-[260px] w-[190px] overflow-hidden rounded-[14px] border-2 border-[#2A6B3F] bg-[#FBF8F1] shadow-xl">
        <div className="h-12 bg-[#3C9A5A]" />
        {zones.map((zone, idx) => {
          const [rx, ry, rw, rh] = zone.rect;
          const active = idx === selectedIdx;
          const isDecor = zone.role === "decor";
          const borderColor = active
            ? isDecor
              ? "#8B8F97"
              : "#F2B33D"
            : "rgba(26,20,6,0.22)";
          return (
            <button
              key={zone.zone_id}
              type="button"
              onClick={() => setSelectedIdx(idx)}
              style={{
                left: `${Math.max(0, Math.min(1, rx)) * 100}%`,
                top: `${Math.max(0, Math.min(1, ry)) * 100}%`,
                width: `${Math.max(0.08, Math.min(1, rw)) * 100}%`,
                height: `${Math.max(0.08, Math.min(1, rh)) * 100}%`,
                borderColor,
              }}
              className={`absolute flex items-start justify-start rounded-md border-2 p-1 transition ${
                active ? "bg-[#F2B33D]/20" : "bg-transparent hover:bg-black/5"
              }`}
            >
              <span
                className={`rounded px-1 text-[10px] font-black ${
                  active ? "bg-[#F2B33D] text-[#1A1406]" : "bg-black/60 text-white"
                }`}
              >
                {CIRCLED_NUMS[idx] ?? idx + 1}
              </span>
            </button>
          );
        })}
      </div>

      <div className="flex flex-wrap gap-1.5">
        {zones.map((zone, idx) => {
          const active = idx === selectedIdx;
          const label = locale === "en" && zone.label_en ? zone.label_en : zone.label;
          return (
            <button
              key={zone.zone_id}
              type="button"
              aria-pressed={active}
              onClick={() => setSelectedIdx(idx)}
              className={`min-h-[36px] rounded-xl border px-2.5 text-xs font-bold transition ${
                active
                  ? "border-[#F2B33D] bg-[#2A2418] text-[#F2B33D]"
                  : "border-[#2A2C31] bg-[#17181B] text-[#C9CBD0]"
              }`}
            >
              {CIRCLED_NUMS[idx] ?? idx + 1} {label}
            </button>
          );
        })}
      </div>

      {current && (
        <div className="space-y-1 px-1">
          <div className="text-xs font-bold text-[#F2B33D]">
            {CIRCLED_NUMS[selectedIdx] ?? selectedIdx + 1}{" "}
            {locale === "en" && current.label_en ? current.label_en : current.label}
          </div>
          <p className="text-sm font-semibold leading-relaxed text-[#F4F2EE]">
            {(locale === "en" && current.note_en ? current.note_en : current.note) ||
              t(locale, "guide.schematicView")}
          </p>
        </div>
      )}
    </div>
  );
}
