"use client";

import { Sparkles } from "lucide-react";

import { useAssistant } from "@/context/AssistantContext";

interface AiDisclosureBadgeProps {
  notice?: string;
  compact?: boolean;
}

export function AiDisclosureBadge({ notice, compact = false }: AiDisclosureBadgeProps) {
  const { locale } = useAssistant();
  const isEn = locale === "en";
  return (
    <div
      className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/30 bg-amber-500/10 px-2.5 py-1 text-xs text-amber-200"
      title={
        notice ??
        (isEn
          ? "AI Transparency Notice: Generated from curated ontology & official rulebook citations."
          : "2026 인공지능기본법 투명성 고지: AI가 온톨로지 및 룰북 근거를 바탕으로 생성한 안내입니다.")
      }
    >
      <Sparkles className="h-3.5 w-3.5 text-amber-400 shrink-0" />
      <span>
        {compact
          ? isEn
            ? "AI Guide"
            : "AI 생성 안내"
          : isEn
            ? "AI Guide · Rulebook Citations"
            : "AI 생성 안내 · 공식 룰북 출처 표기"}
      </span>
    </div>
  );
}
