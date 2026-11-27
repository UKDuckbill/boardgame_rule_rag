"use client";

import React from "react";

import { Piece } from "@/components/A2UI/Piece";
import { fallbackToComponentIcon } from "@/lib/a2ui-helpers";
import type { FallbackIconSpec, Locale } from "@/types/recipe";

interface IconKitProps {
  spec: FallbackIconSpec;
  locale?: Locale;
  size?: "sm" | "md" | "lg";
}

/** Compatibility wrapper delegating all glyph rendering to unified SVG `Piece`. */
export function IconKit({ spec, locale = "ko", size = "md" }: IconKitProps) {
  const icon = fallbackToComponentIcon(spec);
  const qtyLabel =
    locale === "en" && spec.quantity_label_en ? spec.quantity_label_en : spec.quantity_label;
  const shortLabel =
    locale === "en" && spec.short_label_en ? spec.short_label_en : spec.short_label;
  return (
    <Piece
      icon={icon}
      locale={locale}
      size={size}
      badge={qtyLabel ?? null}
      caption={shortLabel || null}
    />
  );
}
