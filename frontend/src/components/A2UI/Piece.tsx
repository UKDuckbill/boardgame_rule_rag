"use client";

import React from "react";

import { contrastInk, shadeHex } from "@/lib/a2ui-helpers";
import type { ComponentIcon, GridLayout, IconVariant, Locale } from "@/types/recipe";

export interface PieceProps {
  icon: ComponentIcon;
  locale?: Locale;
  size?: "xs" | "sm" | "md" | "lg";
  /** Override badge text rendered top-right (e.g. "×12", "4장 × 3줄"). */
  badge?: string | null;
  /** Override active variant ID when drawing a specific color/level variant. */
  variantId?: string | null;
  /** Render the back face instead of front face. */
  faceSide?: "front" | "back";
  /** When true and icon.faces exists, show both front & back side-by-side. */
  showBothFaces?: boolean;
  /** Highlight border with white (e.g. P1 tabletop highlight) or amber ring. */
  ringTone?: "none" | "p1" | "amber";
  /** Dim piece (historical setup step or unselected variant). */
  dimmed?: boolean;
  /** Render external caption underneath the piece shape. */
  caption?: string | null;
  /** Interactive flip trigger when used in action animation. */
  flipping?: boolean;
  className?: string;
}

const CARD_DIMS: Record<string, { w: number; h: number; rotate?: boolean }> = {
  card_square: { w: 46, h: 46 },
  card_std: { w: 44, h: 62 },
  card: { w: 44, h: 62 },
  card_large: { w: 50, h: 82 },
  card_tarot: { w: 50, h: 82 },
  card_small: { w: 36, h: 52 },
  card_mini: { w: 36, h: 52 },
  card_diamond: { w: 44, h: 44, rotate: true },
};

const SIZE_SCALE: Record<NonNullable<PieceProps["size"]>, number> = {
  xs: 0.65,
  sm: 0.88,
  md: 1,
  lg: 1.28,
};

function renderPlayerSvg(
  shape: string,
  colorHex: string,
  pxSize: number,
  ringTone: "none" | "p1" | "amber",
) {
  const edge = ringTone === "p1" ? "#FFFFFF" : ringTone === "amber" ? "#F2B33D" : shadeHex(colorHex, -0.42);
  const strokeWidth = ringTone === "none" ? 0.9 : 1.5;

  if (shape === "meeple") {
    return (
      <svg width={pxSize} height={pxSize} viewBox="0 0 24 24" aria-hidden="true">
        <path
          d="M12 2a3 3 0 0 1 3 3c0 .9-.4 1.7-1 2.2l4.8 2.3c1 .5 1.6 1.4 1.2 2.3-.3.7-1.1 1-1.9.8l-2.6-.6 2.3 6.5c.3.9-.3 1.5-1.2 1.5h-2.4L12 16l-2.2 4h-2.4c-.9 0-1.5-.6-1.2-1.5l2.3-6.5-2.6.6c-.8.2-1.6-.1-1.9-.8-.4-.9.2-1.8 1.2-2.3L10 7.2C9.4 6.7 9 5.9 9 5a3 3 0 0 1 3-3z"
          fill={colorHex}
          stroke={edge}
          strokeWidth={strokeWidth}
          strokeLinejoin="round"
        />
      </svg>
    );
  }
  if (shape === "pawn") {
    return (
      <svg width={pxSize} height={pxSize} viewBox="0 0 24 24" aria-hidden="true">
        <path
          d="M12 2.5a3.5 3.5 0 0 1 2.1 6.3L16 18h2v3H6v-3h2l1.9-9.2A3.5 3.5 0 0 1 12 2.5z"
          fill={colorHex}
          stroke={edge}
          strokeWidth={strokeWidth}
          strokeLinejoin="round"
        />
      </svg>
    );
  }
  // disc / marker cylinder
  return (
    <svg width={pxSize} height={pxSize} viewBox="0 0 24 24" aria-hidden="true">
      <path d="M3 10v4c0 2.2 4 4 9 4s9-1.8 9-4v-4" fill={shadeHex(colorHex, -0.35)} />
      <ellipse
        cx="12"
        cy="10"
        rx="9"
        ry="4"
        fill={colorHex}
        stroke={edge}
        strokeWidth={strokeWidth}
      />
    </svg>
  );
}

function CubeSvg({ colorHex, px }: { colorHex: string; px: number }) {
  const top = shadeHex(colorHex, 0.3);
  const left = colorHex;
  const right = shadeHex(colorHex, -0.3);
  const edge = shadeHex(colorHex, -0.5);
  return (
    <svg width={px} height={px} viewBox="0 0 40 40" aria-hidden="true">
      <polygon points="20,4 36,12 20,20 4,12" fill={top} stroke={edge} strokeWidth="0.9" strokeLinejoin="round" />
      <polygon points="4,12 20,20 20,37 4,29" fill={left} stroke={edge} strokeWidth="0.9" strokeLinejoin="round" />
      <polygon points="36,12 20,20 20,37 36,29" fill={right} stroke={edge} strokeWidth="0.9" strokeLinejoin="round" />
    </svg>
  );
}

function SinglePieceFace({
  icon,
  colorHex,
  label,
  sizePx,
  faceSide,
  ringTone,
  flipping,
}: {
  icon: ComponentIcon;
  colorHex: string;
  label: string;
  sizePx: number;
  faceSide: "front" | "back";
  ringTone: "none" | "p1" | "amber";
  flipping?: boolean;
}) {
  const shape = icon.shape;
  const edge = shadeHex(colorHex, -0.3);
  const ink = contrastInk(colorHex);
  const ringOutline =
    ringTone === "p1"
      ? "0 0 0 2.5px #FFFFFF"
      : ringTone === "amber"
        ? "0 0 0 3px #F2B33D"
        : undefined;
  const flipStyle: React.CSSProperties = flipping ? { animation: "a2ui-flip 0.4s ease-in-out" } : {};

  // 1) Cards
  if (shape in CARD_DIMS) {
    const dim = CARD_DIMS[shape];
    const scale = sizePx / 44;
    const w = Math.round(dim.w * scale);
    const h = Math.round(dim.h * scale);
    const isBack = faceSide === "back";
    const stackShadow = icon.stack
      ? "3px 3px 0 #CFC6B2, 6px 6px 0 #B5AC98, 8px 8px 0 #9A917E"
      : undefined;
    const combinedShadow = [ringOutline, stackShadow].filter(Boolean).join(", ");
    return (
      <div
        style={{
          width: w,
          height: h,
          borderRadius: Math.max(4, Math.round(6 * scale)),
          border: `1.5px solid ${edge}`,
          boxShadow: combinedShadow || "0 6px 14px rgba(0,0,0,0.35)",
          background: isBack
            ? `repeating-linear-gradient(45deg, ${colorHex} 0 5px, ${shadeHex(colorHex, -0.18)} 5px 10px)`
            : "#FBF8F1",
          transform: dim.rotate ? "rotate(45deg)" : undefined,
          overflow: "hidden",
          ...flipStyle,
        }}
        className="relative flex shrink-0 flex-col box-border"
      >
        {!isBack ? (
          <div
            style={{
              height: dim.rotate ? "100%" : "30%",
              backgroundColor: colorHex,
              color: ink,
            }}
            className="flex w-full items-center justify-center px-1"
          >
            <span
              style={{ transform: dim.rotate ? "rotate(-45deg)" : undefined }}
              className="truncate text-[11px] font-extrabold leading-none"
            >
              {label.slice(0, 6)}
            </span>
          </div>
        ) : (
          <div className="m-1 flex-1 rounded border border-white/25" />
        )}
      </div>
    );
  }

  // 2) Isometric Cubes
  if (shape === "cube") {
    if (icon.stack) {
      const mini = Math.round(sizePx * 0.78);
      return (
        <div
          style={{ width: Math.round(sizePx * 1.45), height: Math.round(sizePx * 1.05), ...flipStyle }}
          className="relative shrink-0"
        >
          <span className="absolute left-0 top-2.5"><CubeSvg colorHex={colorHex} px={mini} /></span>
          <span className="absolute right-0 top-3"><CubeSvg colorHex={colorHex} px={mini} /></span>
          <span className="absolute left-1/4 top-0"><CubeSvg colorHex={colorHex} px={mini} /></span>
        </div>
      );
    }
    return (
      <div style={flipStyle} className="inline-flex shrink-0 items-center justify-center">
        <CubeSvg colorHex={colorHex} px={sizePx} />
      </div>
    );
  }

  // 3) Player meeple / pawn / disc
  if (shape === "meeple" || shape === "pawn" || shape === "disc") {
    return (
      <div style={flipStyle} className="inline-flex shrink-0 items-center justify-center">
        {renderPlayerSvg(shape, colorHex, sizePx, ringTone)}
      </div>
    );
  }

  // 4) Coin pile or single coin / dashed resource chip / circular token
  if (shape === "coin_pile") {
    const w = Math.round(sizePx * 1.08);
    const h = Math.round(sizePx * 0.9);
    const baseShade = shadeHex(colorHex, -0.32);
    const topShade = shadeHex(colorHex, 0.12);
    return (
      <div style={{ width: w, height: h, ...flipStyle }} className="relative shrink-0">
        {[24, 15, 6].map((topOffset, i) => (
          <svg
            key={topOffset}
            width={w}
            height={Math.round(h * 0.45)}
            viewBox="0 0 56 24"
            style={{ position: "absolute", left: 0, top: `${(topOffset / 44) * h}px` }}
            aria-hidden="true"
          >
            <path d="M2 8v6c0 3.3 11.6 6 26 6s26-2.7 26-6V8" fill={baseShade} />
            <ellipse
              cx="28"
              cy="8"
              rx="26"
              ry="6"
              fill={i === 2 ? topShade : colorHex}
              stroke={baseShade}
              strokeWidth="1"
            />
          </svg>
        ))}
      </div>
    );
  }

  if (shape === "token_chip" || shape === "chip" || shape === "token" || shape === "coin") {
    const isCoin = shape === "coin";
    const inner = Math.round(sizePx * 0.7);
    const borderPx = Math.max(2, Math.round(sizePx / 13));
    return (
      <div
        style={{
          width: sizePx,
          height: sizePx,
          borderRadius: "50%",
          backgroundColor: faceSide === "back" ? "#55585E" : colorHex,
          border:
            faceSide === "back"
              ? `${borderPx}px dashed #8B8F97`
              : isCoin
                ? `2px solid ${shadeHex(colorHex, -0.3)}`
                : `${borderPx}px dashed ${shadeHex(colorHex, 0.45)}`,
          boxShadow: ringOutline
            ? `${ringOutline}, 0 3px 0 ${shadeHex(colorHex, -0.4)}`
            : `0 3px 0 ${shadeHex(colorHex, -0.4)}`,
          ...flipStyle,
        }}
        className="flex shrink-0 items-center justify-center box-border"
      >
        <span
          style={{
            width: inner,
            height: inner,
            borderRadius: "50%",
            backgroundColor: faceSide === "back" ? "#474A50" : shadeHex(colorHex, -0.08),
            border: `1.5px solid ${shadeHex(colorHex, 0.3)}`,
            color: faceSide === "back" ? "#C9CBD0" : ink,
          }}
          className="flex items-center justify-center px-0.5 text-[11px] font-black tracking-tight leading-none box-border"
        >
          <span className="truncate">{label.slice(0, 4)}</span>
        </span>
      </div>
    );
  }

  // 5) Tiles (square / hex / rect / round)
  if (shape === "tile_hex") {
    const w = Math.round(sizePx * 1.15);
    const h = sizePx;
    return (
      <div
        style={{
          width: w,
          height: h,
          backgroundColor: faceSide === "back" ? "#55585E" : colorHex,
          color: faceSide === "back" ? "#E5E7EB" : ink,
          clipPath: "polygon(25% 0, 75% 0, 100% 50%, 75% 100%, 25% 100%, 0 50%)",
          filter: ringTone === "amber" ? "drop-shadow(0 0 3px #F2B33D)" : undefined,
          ...flipStyle,
        }}
        className="flex shrink-0 items-center justify-center px-1 text-[11px] font-extrabold leading-none"
      >
        <span className="truncate">{label.slice(0, 5)}</span>
      </div>
    );
  }

  if (shape === "tile_square" || shape === "tile" || shape === "tile_rect" || shape === "tile_round" || shape === "tile_circle") {
    const isRect = shape === "tile_rect";
    const isRound = shape === "tile_round" || shape === "tile_circle";
    const w = isRect ? Math.round(sizePx * 1.38) : sizePx;
    const h = sizePx;
    return (
      <div
        style={{
          width: w,
          height: h,
          borderRadius: isRound ? "50%" : "7px",
          backgroundColor: faceSide === "back" ? "#55585E" : colorHex,
          color: faceSide === "back" ? "#E5E7EB" : ink,
          boxShadow: [ringOutline, "inset 0 -4px 0 rgba(0,0,0,0.25), inset 0 0 0 1.5px rgba(255,255,255,0.18)"]
            .filter(Boolean)
            .join(", "),
          ...flipStyle,
        }}
        className="flex shrink-0 items-center justify-center px-1 text-[11px] font-extrabold leading-tight"
      >
        <span className="truncate">{label.slice(0, 6)}</span>
      </div>
    );
  }

  // 6) Die / Bag / First-player
  if (shape === "die" || shape === "dice") {
    return (
      <svg width={sizePx} height={sizePx} viewBox="0 0 24 24" style={flipStyle} aria-hidden="true">
        <rect
          x="3"
          y="3"
          width="18"
          height="18"
          rx="4"
          fill={colorHex}
          stroke={ringTone === "amber" ? "#F2B33D" : shadeHex(colorHex, -0.35)}
          strokeWidth={ringTone === "amber" ? 1.8 : 1.1}
        />
        <circle cx="8" cy="8" r="1.6" fill={ink} />
        <circle cx="12" cy="12" r="1.6" fill={ink} />
        <circle cx="16" cy="16" r="1.6" fill={ink} />
      </svg>
    );
  }

  if (shape === "bag") {
    return (
      <svg width={sizePx} height={sizePx} viewBox="0 0 24 24" style={flipStyle} aria-hidden="true">
        <path
          d="M8.5 6.5h7l-1.2 2.2c3.4 1.3 5.7 4.4 5.7 7.6 0 3-2.6 4.7-8 4.7s-8-1.7-8-4.7c0-3.2 2.3-6.3 5.7-7.6z"
          fill={colorHex}
          stroke={ringTone === "amber" ? "#F2B33D" : shadeHex(colorHex, -0.38)}
          strokeWidth="0.9"
          strokeLinejoin="round"
        />
        <path d="M8 6.5c1.2-1.6 2.5-2.3 4-2.3s2.8.7 4 2.3" fill="none" stroke="#C9A06E" strokeWidth="1.4" strokeLinecap="round" />
      </svg>
    );
  }

  if (shape === "first_player") {
    return (
      <div
        style={{
          width: sizePx,
          height: sizePx,
          borderRadius: "50%",
          backgroundColor: "#2A2A2E",
          border: "2.5px solid #F2B33D",
          boxShadow: "0 3px 0 #111",
          ...flipStyle,
        }}
        className="flex shrink-0 flex-col items-center justify-center box-border"
      >
        <svg width={Math.round(sizePx * 0.36)} height={Math.round(sizePx * 0.36)} viewBox="0 0 24 24" fill="#F2B33D" aria-hidden="true">
          <path d="M12 2.5l2.9 6 6.6.8-4.9 4.5 1.3 6.5L12 17l-5.9 3.3 1.3-6.5L2.5 9.3l6.6-.8z" />
        </svg>
        <span className="text-[11px] font-black leading-none text-[#F2B33D]">
          {label.slice(0, 3) || "선"}
        </span>
      </div>
    );
  }

  // 7) Board / Player Board / Track Board fallback miniature
  const bw = Math.round(sizePx * 1.48);
  const bh = Math.round(sizePx * 0.92);
  return (
    <div
      style={{
        width: bw,
        height: bh,
        borderRadius: "8px",
        backgroundColor: colorHex,
        border: `2px solid ${ringTone === "amber" ? "#F2B33D" : shadeHex(colorHex, -0.35)}`,
        boxShadow: ringOutline ? `${ringOutline}, 0 4px 0 rgba(0,0,0,0.4)` : "0 4px 0 rgba(0,0,0,0.4)",
        color: ink,
        ...flipStyle,
      }}
      className="flex shrink-0 items-center justify-center p-1 text-center text-[11px] font-bold box-border"
    >
      <div className="flex h-full w-full items-center justify-center rounded border border-dashed border-white/30 px-1">
        <span className="truncate">{label.slice(0, 8)}</span>
      </div>
    </div>
  );
}

/**
 * Unified DOM/SVG tabletop piece renderer matching IconKit.dc.html (`a2ui_spec.md` §4).
 * Single source of truth used across ComponentFocus, ActionFlow, TableScene, and IconKit.
 */
export function Piece({
  icon,
  locale = "ko",
  size = "md",
  badge,
  variantId,
  faceSide = "front",
  showBothFaces = false,
  ringTone = "none",
  dimmed = false,
  caption,
  flipping = false,
  className = "",
}: PieceProps) {
  const activeVariant = variantId
    ? icon.variants?.find((v) => v.variant_id === variantId)
    : undefined;
  const colorHex = activeVariant?.color_hex ?? icon.color_hex ?? "#3C9A5A";
  const baseLabel =
    locale === "en" && icon.label_en ? icon.label_en : icon.label;
  const variantLabel = activeVariant
    ? locale === "en" && activeVariant.label_en
      ? activeVariant.label_en
      : activeVariant.label
    : null;
  const rawLabel =
    faceSide === "back" && icon.faces
      ? locale === "en" && icon.faces.back_label_en
        ? icon.faces.back_label_en
        : icon.faces.back_label
      : variantLabel ?? baseLabel;

  const sizePx = Math.round(44 * SIZE_SCALE[size]);

  if (showBothFaces && icon.faces) {
    const frontLabel =
      locale === "en" && icon.faces.front_label_en
        ? icon.faces.front_label_en
        : icon.faces.front_label;
    const backLabel =
      locale === "en" && icon.faces.back_label_en
        ? icon.faces.back_label_en
        : icon.faces.back_label;
    return (
      <div className={`inline-flex items-center gap-2 ${dimmed ? "opacity-45" : ""} ${className}`}>
        <div className="flex flex-col items-center gap-1">
          <SinglePieceFace
            icon={icon}
            colorHex={icon.faces.front_color_hex ?? colorHex}
            label={frontLabel}
            sizePx={sizePx}
            faceSide="front"
            ringTone="amber"
          />
          <span className="text-[11px] font-bold text-[#F2B33D]">
            {locale === "en" ? "Front" : "앞면"}
          </span>
        </div>
        <span className="text-sm font-black text-[#C9CBD0]" aria-hidden="true">⇄</span>
        <div className="flex flex-col items-center gap-1">
          <SinglePieceFace
            icon={icon}
            colorHex={icon.faces.back_color_hex ?? "#55585E"}
            label={backLabel}
            sizePx={sizePx}
            faceSide="back"
            ringTone="none"
          />
          <span className="text-[11px] text-[#8B8F97]">
            {locale === "en" ? "Back" : "뒷면"}
          </span>
        </div>
      </div>
    );
  }

  return (
    <div
      className={`relative inline-flex flex-col items-center gap-1 ${
        dimmed ? "opacity-45" : ""
      } ${className}`}
    >
      <div className="relative inline-flex items-center justify-center">
        <SinglePieceFace
          icon={icon}
          colorHex={colorHex}
          label={rawLabel}
          sizePx={sizePx}
          faceSide={faceSide}
          ringTone={ringTone}
          flipping={flipping}
        />
        {badge ? (
          <span className="absolute -right-2 -top-2 rounded-full bg-[#F2B33D] px-1.5 py-0.5 text-[10px] font-black leading-none text-[#1A1406] shadow">
            {badge}
          </span>
        ) : null}
      </div>
      {caption ? (
        <span className="max-w-[84px] break-keep text-center text-[12px] font-semibold leading-tight text-[#C9CBD0] [word-break:keep-all]">
          {caption}
        </span>
      ) : null}
    </div>
  );
}

/** Market / row-column grid card display (`icon.layout`), matching GuideComponent.png. */
export function PieceMarketGrid({
  layout,
  variants,
  fallbackColor = "#3C9A5A",
  badge,
  compact = false,
  dimmed = false,
}: {
  layout: GridLayout;
  variants?: IconVariant[];
  fallbackColor?: string;
  badge?: string | null;
  compact?: boolean;
  dimmed?: boolean;
}) {
  const rowColors = Array.from({ length: layout.rows }, (_, idx) => {
    const v = variants?.[idx];
    return v?.color_hex ?? fallbackColor;
  });
  const totalCols = layout.cols + (layout.with_deck ? 1 : 0);
  const cellW = compact ? 36 : 44;
  const cellH = compact ? 48 : 60;

  return (
    <figure
      className={`relative m-0 inline-block ${dimmed ? "opacity-50" : ""}`}
      style={{ animation: dimmed ? undefined : "a2ui-rise 0.55s cubic-bezier(.2,.8,.2,1) both" }}
    >
      <div
        className="grid gap-1.5 rounded-[10px] bg-[#EDE6D6] p-2.5 shadow-[0_20px_50px_rgba(0,0,0,0.55)]"
        style={{
          gridTemplateColumns: `repeat(${totalCols}, ${cellW}px)`,
          gridAutoRows: `${cellH}px`,
        }}
      >
        {rowColors.map((rowColor, rIdx) => (
          <React.Fragment key={`row-${rIdx}`}>
            {layout.with_deck ? (
              <div
                style={{
                  backgroundColor: rowColor,
                  borderColor: shadeHex(rowColor, -0.25),
                }}
                className="rounded-[5px] border shadow-sm"
              />
            ) : null}
            {Array.from({ length: layout.cols }, (__, cIdx) => (
              <div
                key={`cell-${rIdx}-${cIdx}`}
                style={{ borderTop: `7px solid ${rowColor}` }}
                className="rounded-[5px] border border-[#CFC6B2] bg-[#FBF8F1] box-border"
              />
            ))}
          </React.Fragment>
        ))}
      </div>
      {badge ? (
        <span className="absolute -right-2.5 -top-2.5 rounded-[14px] bg-[#F2B33D] px-2.5 py-1 text-xs font-black text-[#1A1406] shadow-[0_4px_12px_rgba(0,0,0,0.4)]">
          {badge}
        </span>
      ) : null}
    </figure>
  );
}
