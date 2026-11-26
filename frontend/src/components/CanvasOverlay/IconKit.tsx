"use client";

import React from "react";

import type { FallbackIconSpec, Locale } from "@/types/recipe";

interface IconKitProps {
  spec: FallbackIconSpec;
  locale?: Locale;
  size?: "sm" | "md" | "lg";
}

function getCardAspect(shape: string): string {
  switch (shape) {
    case "card_square":
    case "tile_square":
      return "w-14 h-14 rounded-lg";
    case "card_large":
    case "card_tarot":
      return "w-14 h-20 rounded-lg";
    case "card_small":
    case "card_mini":
      return "w-10 h-14 rounded-md";
    case "card_diamond":
      return "w-12 h-12 rotate-45 rounded-md";
    case "board":
    case "track_board":
    case "player_board":
      return "w-20 h-14 rounded-lg";
    case "tile_rect":
      return "w-16 h-11 rounded-md";
    case "tile_round":
    case "tile_circle":
    case "token":
    case "token_chip":
    case "chip":
    case "coin":
    case "coin_pile":
    case "disc":
    case "first_player":
      return "w-12 h-12 rounded-full";
    case "cube":
      return "w-9 h-9 rounded-sm";
    default:
      return "w-12 h-16 rounded-lg";
  }
}

export function IconKit({ spec, locale = "ko", size = "md" }: IconKitProps) {
  const shortLabel =
    locale === "en" && spec.short_label_en ? spec.short_label_en : spec.short_label;
  const qtyLabel =
    locale === "en" && spec.quantity_label_en ? spec.quantity_label_en : spec.quantity_label;
  const backLabel =
    locale === "en" && spec.back_label_en ? spec.back_label_en : spec.back_label;

  const secondaryColor = spec.dominant_colors?.[1] ?? "#F4F2EE";
  const scaleClass = size === "sm" ? "scale-75" : size === "lg" ? "scale-110" : "";

  if (spec.shape === "tile_hex") {
    return (
      <div className={`relative inline-flex flex-col items-center gap-1 ${scaleClass}`}>
        <svg viewBox="0 0 64 56" className="h-12 w-14 drop-shadow" aria-hidden="true">
          <polygon
            points="16,2 48,2 62,28 48,54 16,54 2,28"
            fill={spec.color_hex}
            stroke={secondaryColor}
            strokeWidth="2.5"
          />
          <text
            x="32"
            y="32"
            textAnchor="middle"
            fill="#FBF8F1"
            fontSize="11"
            fontWeight="800"
          >
            {shortLabel.slice(0, 6)}
          </text>
        </svg>
        {qtyLabel ? (
          <span className="rounded-full bg-[#1E2024] px-1.5 py-0.5 text-[10px] font-bold text-[#F2B33D]">
            {qtyLabel}
          </span>
        ) : null}
      </div>
    );
  }

  if (spec.shape === "meeple" || spec.shape === "pawn") {
    return (
      <div className={`relative inline-flex flex-col items-center gap-1 ${scaleClass}`}>
        <svg viewBox="0 0 48 48" className="h-11 w-11 drop-shadow" aria-hidden="true">
          <circle cx="24" cy="12" r="7" fill={spec.color_hex} stroke={secondaryColor} strokeWidth="2" />
          <path
            d="M12 42 L15 24 L9 20 L16 17 L32 17 L39 20 L33 24 L36 42 Z"
            fill={spec.color_hex}
            stroke={secondaryColor}
            strokeWidth="2"
            strokeLinejoin="round"
          />
        </svg>
        <span className="max-w-[76px] truncate text-[10px] font-semibold text-[#F4F2EE]">
          {shortLabel}
        </span>
      </div>
    );
  }

  if (spec.shape === "bag") {
    return (
      <div className={`relative inline-flex flex-col items-center gap-1 ${scaleClass}`}>
        <svg viewBox="0 0 56 56" className="h-12 w-12 drop-shadow" aria-hidden="true">
          <path
            d="M19 8 L37 8 L33 16 C43 20 48 31 45 43 C43 49 36 52 28 52 C20 52 13 49 11 43 C8 31 13 20 23 16 Z"
            fill={spec.color_hex}
            stroke={secondaryColor}
            strokeWidth="2.2"
          />
          <line x1="20" y1="16" x2="36" y2="16" stroke="#F2B33D" strokeWidth="2.5" />
        </svg>
        <span className="max-w-[80px] truncate text-[10px] font-semibold text-[#F4F2EE]">
          {shortLabel}
        </span>
      </div>
    );
  }

  if (spec.shape === "die" || spec.shape === "dice") {
    return (
      <div className={`relative inline-flex flex-col items-center gap-1 ${scaleClass}`}>
        <div
          className="relative flex h-11 w-11 items-center justify-center rounded-xl border-2 shadow"
          style={{ backgroundColor: spec.color_hex, borderColor: secondaryColor }}
        >
          <span className="h-2 w-2 rounded-full bg-white" />
        </div>
        <span className="max-w-[76px] truncate text-[10px] font-semibold text-[#F4F2EE]">
          {shortLabel}
        </span>
      </div>
    );
  }

  const boxShape = getCardAspect(spec.shape);
  return (
    <div className={`relative inline-flex flex-col items-center gap-1 ${scaleClass}`}>
      <div
        className={`relative flex items-center justify-center border-2 px-1.5 text-center shadow-md ${boxShape}`}
        style={{ backgroundColor: spec.color_hex, borderColor: secondaryColor }}
      >
        <span
          className={`line-clamp-2 text-[10px] font-extrabold leading-tight text-white drop-shadow-sm ${
            spec.shape === "card_diamond" ? "-rotate-45" : ""
          }`}
        >
          {shortLabel}
        </span>
        {spec.is_double_sided ? (
          <span
            title={backLabel ?? "양면"}
            className="absolute -right-1.5 -top-1.5 rounded-full bg-[#F2B33D] px-1 text-[9px] font-black text-[#1A1406]"
          >
            2×
          </span>
        ) : null}
      </div>
      {qtyLabel ? (
        <span className="rounded-full bg-[#1E2024] px-1.5 py-0.5 text-[10px] font-bold text-[#F2B33D]">
          {qtyLabel}
        </span>
      ) : null}
    </div>
  );
}
