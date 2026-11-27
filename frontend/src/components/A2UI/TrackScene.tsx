"use client";

import React, { useMemo, useState } from "react";
import { RotateCcw, X } from "lucide-react";

import { t } from "@/lib/messages";
import { formatTrackCellDisplay, layoutTrackStrip } from "@/lib/track-math";
import type { Locale, StepScene, TrackCell, TrackSpec } from "@/types/recipe";

export interface TrackSceneProps {
  track: TrackSpec;
  scene: StepScene;
  locale: Locale;
  isLandscape?: boolean;
}

/** `21` / `22`: Dedicated unrolled track view with spiral minimap, `+N` advance arc, and `?` protection. */
export function TrackScene({
  track,
  scene,
  locale,
  isLandscape = false,
}: TrackSceneProps) {
  const isEn = locale === "en";
  const initialMarker = Math.max(0, scene.to_cell ?? scene.from_cell ?? 0);
  const [markerIdx, setMarkerIdx] = useState(initialMarker);
  const [selectedCell, setSelectedCell] = useState<TrackCell | null>(null);

  const positionedCells = useMemo(() => layoutTrackStrip(track, 14), [track]);
  const cells = useMemo(() => positionedCells.map((p) => p.cell), [positionedCells]);
  const delta =
    scene.from_cell != null && scene.to_cell != null && scene.to_cell > scene.from_cell
      ? scene.to_cell - scene.from_cell
      : 1;

  const trackLabel =
    (locale === "en" ? track.label_en : track.label) || track.track_id;

  // Approximate active indicator coordinates for spiral minimap SVG (28..48 ring)
  const miniAngle =
    cells.length > 0 ? (markerIdx / Math.max(1, cells.length)) * Math.PI * 2 - Math.PI / 2 : 0;
  const miniX = Math.round(32 + Math.cos(miniAngle) * 18);
  const miniY = Math.round(32 + Math.sin(miniAngle) * 18);

  return (
    <section
      aria-label={isEn ? "Unrolled track" : "펼친 트랙"}
      className={`relative flex flex-col justify-between overflow-hidden rounded-[18px] p-4 text-[#F4F2EE] ${
        isLandscape ? "min-h-[250px]" : "min-h-[340px]"
      }`}
      style={{
        background:
          "radial-gradient(ellipse at 50% 45%, #22342B 0%, #16231D 60%, #101914 100%)",
      }}
    >
      {/* Header + top-right spiral minimap */}
      <div className="flex items-start justify-between gap-2">
        <div className="flex flex-col gap-1">
          <span className="text-xs font-bold text-[#CFE0D6]">
            {trackLabel}{" "}
            <span className="font-medium text-[#8FA99B]">
              · {isEn ? "Unrolled strip" : "펼쳐서 보기"}
            </span>
          </span>
          {track.wraps ? (
            <span className="w-fit rounded-full border border-[#F2B33D] bg-[#2A2418] px-2 py-0.5 text-[10px] font-black text-[#F2B33D]">
              {isEn ? "Wraps around" : "처음으로 순환"}
            </span>
          ) : null}
        </div>

        <div
          aria-label={isEn ? "Position on original board" : "원래 보드에서의 위치"}
          className="flex h-16 w-16 shrink-0 items-center justify-center rounded-xl bg-black/35"
        >
          <svg width="56" height="56" viewBox="0 0 64 64" aria-hidden="true">
            <path
              d="M32 32 C 28 28, 24 32, 26 36 C 28 42, 38 42, 40 34 C 42 24, 30 18, 22 24 C 14 30, 16 44, 26 48 C 38 52, 50 44, 50 32 C 50 18, 38 10, 26 12"
              fill="none"
              stroke="#4E6B5C"
              strokeWidth="4"
              strokeLinecap="round"
            />
            <circle cx={miniX} cy={miniY} r="5.5" fill="none" stroke="#F2B33D" strokeWidth="2.5" />
          </svg>
        </div>
      </div>

      {/* Horizontal unrolled cell strip with jump indicator */}
      <div className="relative my-3 overflow-x-auto pb-2 pt-7">
        {scene.from_cell != null && scene.to_cell != null ? (
          <div className="mb-1 flex items-center justify-center">
            <span className="rounded-full bg-[#F2B33D] px-2.5 py-0.5 text-xs font-black text-[#1A1406]">
              +{Math.max(1, scene.to_cell - scene.from_cell)}
            </span>
          </div>
        ) : null}
        <div className="flex items-center gap-1.5">
          {cells.map((cell, idx) => {
            const { label, isUnreadable } = formatTrackCellDisplay(cell);
            const isActive = idx === markerIdx;
            const hasBonus = cell.special === "bonus" || (cell.icons?.length ?? 0) > 0;
            return (
              <button
                key={cell.i}
                type="button"
                onClick={() => setSelectedCell(cell)}
                aria-label={`cell-${cell.i}-${label}`}
                className={`relative flex h-12 min-w-[42px] shrink-0 items-center justify-center rounded-lg px-2 text-xs font-bold transition ${
                  isUnreadable
                    ? "border border-dashed border-[#8B8F97] bg-[#1B1C20] text-[#8B8F97]"
                    : isActive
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
      </div>

      {/* Cell detail dialog */}
      {selectedCell ? (
        <div
          role="dialog"
          aria-label={isEn ? "Cell detail" : "칸 상세"}
          className="mb-2 flex items-center justify-between rounded-xl border border-[#2A2C31] bg-[#17181B] px-3 py-2 text-xs"
        >
          <span>
            <strong>
              {formatTrackCellDisplay(selectedCell).isUnreadable
                ? "?"
                : formatTrackCellDisplay(selectedCell).label}
            </strong>
            {" · "}
            {selectedCell.readable
              ? selectedCell.special !== "none"
                ? selectedCell.special
                : isEn
                  ? `Space ${selectedCell.i + 1}`
                  : `${selectedCell.i + 1}번째 칸`
              : t(locale, "guide.unreadableNote")}
          </span>
          <button
            type="button"
            onClick={() => setSelectedCell(null)}
            aria-label={isEn ? "Close" : "닫기"}
            className="rounded p-1 text-[#8B8F97] hover:text-white"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      ) : null}

      {/* Controls */}
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={() => {
            if (cells.length === 0) return;
            setMarkerIdx((prev) => {
              const next = prev + delta;
              return track.wraps ? next % cells.length : Math.min(cells.length - 1, next);
            });
          }}
          className="h-11 flex-1 rounded-[14px] bg-[#F2B33D] px-4 text-sm font-bold text-[#1A1406]"
        >
          {isEn ? `Advance +${delta}` : `+${delta}칸 전진`}
        </button>
        <button
          type="button"
          onClick={() => setMarkerIdx(initialMarker)}
          aria-label={isEn ? "Reset track" : "처음부터"}
          className="inline-flex h-11 items-center gap-1 rounded-[14px] border border-[#2A2C31] px-3.5 text-xs font-semibold text-[#C9CBD0]"
        >
          <RotateCcw className="h-3.5 w-3.5" />
          <span>{isEn ? "Reset" : "처음부터"}</span>
        </button>
      </div>
    </section>
  );
}
