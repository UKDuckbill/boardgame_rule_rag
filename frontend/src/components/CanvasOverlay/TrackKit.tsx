"use client";

import React, { useMemo, useState } from "react";
import { RotateCcw, X } from "lucide-react";

import { t } from "@/lib/messages";
import { formatTrackCellDisplay, layoutTrackStrip } from "@/lib/track-math";
import type { Locale, TrackCell, TrackSpec } from "@/types/recipe";

interface TrackKitProps {
  track: TrackSpec;
  locale?: Locale;
  activeStepDelta?: number;
}

export function TrackKit({ track, locale = "ko", activeStepDelta = 1 }: TrackKitProps) {
  const [markerIndex, setMarkerIndex] = useState(0);
  const [selectedCell, setSelectedCell] = useState<TrackCell | null>(null);

  const positionedCells = useMemo(() => layoutTrackStrip(track, 14), [track]);
  const visibleCells = useMemo(() => positionedCells.map((p) => p.cell), [positionedCells]);
  const isRondel = track.topology === "rondel" && visibleCells.length <= 12;

  const advance = () => {
    if (visibleCells.length === 0) return;
    setMarkerIndex((prev) => {
      const next = prev + Math.max(1, activeStepDelta);
      return track.wraps ? next % visibleCells.length : Math.min(visibleCells.length - 1, next);
    });
  };

  return (
    <div className="rounded-[18px] border border-[#2A2C31] bg-gradient-to-b from-[#16231D] to-[#101914] p-4 text-[#F4F2EE]">
      <div className="mb-3 flex items-center justify-between gap-2">
        <span className="text-xs font-bold text-[#CFE0D6]">
          {track.track_id}{" "}
          <span className="font-medium text-[#8FA99B]">
            · {isRondel ? (locale === "en" ? "Rondel" : "원형 회전판") : locale === "en" ? "Unrolled strip" : "펼쳐서 보기"}
          </span>
        </span>
        {track.wraps ? (
          <span className="rounded-full border border-[#F2B33D] bg-[#2A2418] px-2.5 py-0.5 text-[11px] font-black text-[#F2B33D]">
            {locale === "en" ? "Wraps around" : "처음으로 순환"}
          </span>
        ) : null}
      </div>

      {isRondel && visibleCells.length > 0 ? (
        <div className="relative mx-auto my-2 h-40 w-40">
          {visibleCells.map((cell, idx) => {
            const angle = (idx / visibleCells.length) * Math.PI * 2 - Math.PI / 2;
            const cx = 80 + Math.cos(angle) * 56;
            const cy = 80 + Math.sin(angle) * 56;
            const { label, isUnreadable } = formatTrackCellDisplay(cell);
            const active = idx === markerIndex;
            return (
              <button
                key={cell.i}
                type="button"
                onClick={() => setSelectedCell(cell)}
                style={{ left: `${cx - 18}px`, top: `${cy - 18}px` }}
                className={`absolute flex h-9 w-9 items-center justify-center rounded-full text-xs font-bold transition ${
                  isUnreadable
                    ? "border border-dashed border-[#8B8F97] bg-[#1E2024] text-[#8B8F97]"
                    : active
                      ? "bg-[#F2B33D] text-[#1A1406] ring-2 ring-[#FFE2A6]"
                      : "border border-[#4E6B5C] bg-[#1E2024] text-[#F4F2EE]"
                }`}
              >
                {label}
              </button>
            );
          })}
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-1.5 py-2">
          {visibleCells.map((cell, idx) => {
            const { label, isUnreadable } = formatTrackCellDisplay(cell);
            const active = idx === markerIndex;
            const hasBonus = cell.special === "bonus" || (cell.icons?.length ?? 0) > 0;
            return (
              <button
                key={cell.i}
                type="button"
                onClick={() => setSelectedCell(cell)}
                aria-label={`cell-${cell.i}-${label}`}
                className={`relative flex h-11 min-w-[40px] items-center justify-center rounded-lg px-2 text-xs font-bold transition ${
                  isUnreadable
                    ? "border border-dashed border-[#8B8F97] bg-[#1B1C20] text-[#8B8F97]"
                    : active
                      ? "border-2 border-[#F2B33D] bg-[#2A2418] text-[#F2B33D]"
                      : "border border-[#3A4D43] bg-[#1B2A22] text-[#F4F2EE]"
                }`}
              >
                <span>{label}</span>
                {hasBonus ? (
                  <span className="absolute -right-1 -top-1 h-3 w-3 rounded-full border border-[#F0B3AC] bg-[#D2463C]" />
                ) : null}
              </button>
            );
          })}
        </div>
      )}

      {selectedCell && (
        <div
          role="dialog"
          aria-label="cell-detail"
          className="mt-3 flex items-center justify-between gap-2 rounded-xl border border-[#2A2C31] bg-[#141518] px-3 py-2.5 text-xs"
        >
          <div className="space-y-0.5">
            <div className="font-bold text-[#F2B33D]">
              {selectedCell.readable === false
                ? t(locale, "guide.unreadableNote")
                : `#${selectedCell.i + 1} · ${formatTrackCellDisplay(selectedCell).label}`}
            </div>
            {selectedCell.icons?.length ? (
              <div className="text-[#A3A6AD]">{selectedCell.icons.join(", ")}</div>
            ) : null}
          </div>
          <button
            type="button"
            onClick={() => setSelectedCell(null)}
            aria-label={t(locale, "onboarding.close")}
            className="flex h-7 w-7 items-center justify-center rounded-full bg-[#2A2C31] text-[#C9CBD0]"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      <div className="mt-3 flex gap-2">
        <button
          type="button"
          onClick={advance}
          className="flex h-11 flex-1 items-center justify-center rounded-xl bg-[#F2B33D] text-sm font-bold text-[#1A1406]"
        >
          +{activeStepDelta} {locale === "en" ? "Advance" : "칸 이동 미리보기"}
        </button>
        <button
          type="button"
          onClick={() => setMarkerIndex(0)}
          className="flex h-11 items-center gap-1 rounded-xl border border-[#2A2C31] px-3 text-xs text-[#C9CBD0]"
        >
          <RotateCcw className="h-3.5 w-3.5" />
          {locale === "en" ? "Reset" : "처음부터"}
        </button>
      </div>
    </div>
  );
}
