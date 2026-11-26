"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import { ArrowLeft, Check, ChevronDown } from "lucide-react";

import { AdBanner, AdPreroll } from "@/components/Ads/AdSlots";
import { useAssistant } from "@/context/AssistantContext";
import type { ExpansionExplainMode, GuideMode } from "@/context/GuideSessionStore";
import { t } from "@/lib/messages";
import type { ExpansionSummary, GameRecipe } from "@/types/recipe";

interface PreStartSheetProps {
  recipe: GameRecipe;
  selectedPlayerCount: number;
  selectedExpansionIds: string[];
  expansionMode: ExpansionExplainMode;
  guideMode: GuideMode;
  onChangePlayerCount: (count: number) => void;
  onChangeExpansions: (expIds: string[]) => void;
  onChangeExpansionMode: (mode: ExpansionExplainMode) => void;
  onChangeGuideMode: (mode: GuideMode) => void;
  onStart: () => void;
  onOpenUploadExpansion?: () => void;
}

export function PreStartSheet({
  recipe,
  selectedPlayerCount,
  selectedExpansionIds,
  expansionMode,
  guideMode,
  onChangePlayerCount,
  onChangeExpansions,
  onChangeExpansionMode,
  onChangeGuideMode,
  onStart,
  onOpenUploadExpansion,
}: PreStartSheetProps) {
  const { locale, me } = useAssistant();
  const [expOpen, setExpOpen] = useState(false);
  const [prerollBlocking, setPrerollBlocking] = useState(
    () => Boolean(me?.ads.preroll_enabled),
  );

  const expansions: ExpansionSummary[] = useMemo(() => recipe.expansions ?? [], [recipe.expansions]);
  const readySelected = expansions.filter(
    (e) => e.status === "ready" && selectedExpansionIds.includes(e.expansion_id),
  );
  const hasHerbWitches = selectedExpansionIds.includes("herb_witches");
  const playerOptions = useMemo(() => {
    const base = [...recipe.supported_player_counts];
    if (hasHerbWitches && !base.includes(5)) {
      base.push(5);
    }
    return base.sort((a, b) => a - b);
  }, [recipe.supported_player_counts, hasHerbWitches]);

  const expSummary =
    readySelected.length > 0
      ? `· ${readySelected
          .map((e) => (locale === "en" && e.title_en ? e.title_en : e.title_ko))
          .join(", ")}`
      : t(locale, "preStart.baseOnly");

  const minP = Math.min(...playerOptions);
  const maxP = Math.max(...playerOptions);
  const mainTitle = locale === "en" ? recipe.title_en : recipe.title_ko;
  const startLabel =
    readySelected.length > 0 && expansionMode === "delta"
      ? t(locale, "preStart.startDeltaButton")
      : t(locale, "preStart.startButton");

  return (
    <div className="mx-auto flex min-h-[80vh] w-full max-w-lg flex-col bg-[#0F1012] text-[#F4F2EE]">
      {prerollBlocking ? (
        <AdPreroll onComplete={() => setPrerollBlocking(false)} />
      ) : (
        <AdBanner />
      )}

      <header className="flex items-center gap-2 px-2 pt-3">
        <Link
          href="/"
          aria-label={t(locale, "home.back")}
          className="flex h-11 w-11 items-center justify-center rounded-full text-[#F4F2EE] hover:bg-[#17181B]"
        >
          <ArrowLeft className="h-5 w-5" />
        </Link>
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-lg font-black">{mainTitle}</h1>
          <div className="text-xs text-[#A3A6AD]">
            {t(locale, "home.playerRange", { min: minP, max: maxP })} ·{" "}
            {t(locale, "home.weightLabel", { weight: recipe.weight.toFixed(2) })}
          </div>
        </div>
      </header>

      <div className="flex flex-col gap-5 p-4">
        {/* Accordion: Expansions */}
        {expansions.length > 0 && (
          <section
            aria-label={t(locale, "preStart.expansionsTitle")}
            className="overflow-hidden rounded-2xl border border-[#2A2C31] bg-[#17181B]"
          >
            <button
              type="button"
              onClick={() => setExpOpen((v) => !v)}
              aria-expanded={expOpen}
              className="flex min-h-[56px] w-full items-center gap-2.5 px-4 text-left"
            >
              <span className="flex-1 text-[15px] font-bold">
                {t(locale, "preStart.expansionsTitle")}{" "}
                <span className="text-xs font-medium text-[#A3A6AD]">{expSummary}</span>
              </span>
              <ChevronDown
                className={`h-4 w-4 text-[#8B8F97] transition-transform ${expOpen ? "rotate-180" : ""}`}
              />
            </button>

            {expOpen && (
              <div className="flex flex-col gap-2 border-t border-[#2A2C31] px-4 pb-4 pt-1">
                {expansions.map((exp) => {
                  const isReady = exp.status === "ready";
                  const checked = selectedExpansionIds.includes(exp.expansion_id);
                  const expName =
                    locale === "en" && exp.title_en ? exp.title_en : exp.title_ko;
                  return (
                    <div
                      key={exp.expansion_id}
                      className="flex min-h-[52px] items-center gap-3 border-b border-[#22242A] py-1 last:border-b-0"
                    >
                      {isReady ? (
                        <button
                          type="button"
                          role="checkbox"
                          aria-checked={checked}
                          onClick={() => {
                            const next = checked
                              ? selectedExpansionIds.filter((id) => id !== exp.expansion_id)
                              : [...selectedExpansionIds, exp.expansion_id];
                            onChangeExpansions(next);
                          }}
                          className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-sm font-black ${
                            checked
                              ? "bg-[#F2B33D] text-[#1A1406]"
                              : "border-[1.5px] border-[#55585E] bg-transparent"
                          }`}
                        >
                          {checked ? <Check className="h-3.5 w-3.5 stroke-[3]" /> : null}
                        </button>
                      ) : (
                        <span className="h-6 w-6 shrink-0 rounded-md border-[1.5px] border-dashed border-[#3A3D44]" />
                      )}
                      <div className="min-w-0 flex-1">
                        <div className={`text-sm font-bold ${isReady ? "text-[#F4F2EE]" : "text-[#A3A6AD]"}`}>
                          {expName}
                        </div>
                        <div className="text-xs text-[#8B8F97]">
                          {isReady
                            ? t(locale, "preStart.readyExpNote")
                            : t(locale, "preStart.missingExpNote")}
                        </div>
                      </div>
                      {!isReady && onOpenUploadExpansion ? (
                        <button
                          type="button"
                          onClick={onOpenUploadExpansion}
                          className="min-h-[36px] shrink-0 rounded-[10px] border border-[#F2B33D] px-3 text-[13px] font-bold text-[#F2B33D]"
                        >
                          {t(locale, "home.uploadLink")}
                        </button>
                      ) : null}
                    </div>
                  );
                })}

                {readySelected.length > 0 && (
                  <div className="flex flex-col gap-1.5 pt-2">
                    <span className="text-[13px] text-[#C9CBD0]">
                      {t(locale, "preStart.expansionPrompt")}
                    </span>
                    <div className="grid grid-cols-2 gap-1.5">
                      {(
                        [
                          ["merged", t(locale, "preStart.modeMergedTitle"), t(locale, "preStart.modeMergedDesc")],
                          ["delta", t(locale, "preStart.modeDeltaTitle"), t(locale, "preStart.modeDeltaDesc")],
                        ] as const
                      ).map(([modeId, title, desc]) => {
                        const active = expansionMode === modeId;
                        return (
                          <button
                            key={modeId}
                            type="button"
                            aria-pressed={active}
                            onClick={() => onChangeExpansionMode(modeId)}
                            className={`flex min-h-[64px] flex-col gap-0.5 rounded-xl border px-2.5 py-2 text-left ${
                              active
                                ? "border-[#F2B33D] bg-[#2A2418]"
                                : "border-[#2A2C31] bg-transparent"
                            }`}
                          >
                            <span className="text-sm font-bold">{title}</span>
                            <span className="text-[11px] leading-snug text-[#A3A6AD]">{desc}</span>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>
            )}
          </section>
        )}

        {/* Player Count Selector */}
        <section className="flex flex-col gap-2">
          <span className="text-sm font-bold">{t(locale, "preStart.howManyPlayers")}</span>
          <div
            className="grid gap-2"
            style={{ gridTemplateColumns: `repeat(${playerOptions.length}, minmax(0, 1fr))` }}
          >
            {playerOptions.map((cnt) => {
              const active = selectedPlayerCount === cnt;
              return (
                <button
                  key={cnt}
                  type="button"
                  aria-pressed={active}
                  onClick={() => onChangePlayerCount(cnt)}
                  className={`h-11 rounded-xl border text-[15px] ${
                    active
                      ? "border-[#F2B33D] bg-[#2A2418] font-bold text-[#F2B33D]"
                      : "border-[#2A2C31] bg-transparent text-[#C9CBD0]"
                  }`}
                >
                  {locale === "en" ? `${cnt}P` : `${cnt}인`}
                </button>
              );
            })}
          </div>
          <span className="text-xs text-[#8B8F97]">
            {hasHerbWitches
              ? t(locale, "preStart.withExp5pHint")
              : t(locale, "preStart.basePlayersHint", { min: minP, max: maxP })}
          </span>
        </section>

        {/* Guide Purpose Selector (using strict ID 'summary') */}
        <section className="flex flex-col gap-2">
          <span className="text-sm font-bold">{t(locale, "preStart.whatDoYouNeed")}</span>
          <div className="flex flex-col gap-1.5">
            {(
              [
                ["setup", t(locale, "preStart.modeSetupTitle"), t(locale, "preStart.modeSetupDesc")],
                ["full", t(locale, "preStart.modeFullTitle"), t(locale, "preStart.modeFullDesc")],
                ["summary", t(locale, "preStart.modeSummaryTitle"), t(locale, "preStart.modeSummaryDesc")],
              ] as const
            ).map(([mId, title, desc]) => {
              const active = guideMode === mId;
              return (
                <button
                  key={mId}
                  type="button"
                  aria-pressed={active}
                  onClick={() => onChangeGuideMode(mId)}
                  className={`flex min-h-[52px] flex-col gap-0.5 rounded-xl border px-3.5 py-2 text-left ${
                    active
                      ? "border-[#F2B33D] bg-[#2A2418]"
                      : "border-[#2A2C31] bg-transparent"
                  }`}
                >
                  <span className="text-[15px] font-bold">{title}</span>
                  <span className="text-xs text-[#A3A6AD]">{desc}</span>
                </button>
              );
            })}
          </div>
        </section>
      </div>

      <div className="flex-1" />

      <footer className="flex flex-col gap-2 px-4 pb-6 pt-2">
        <button
          type="button"
          disabled={prerollBlocking}
          onClick={onStart}
          className={`flex h-14 items-center justify-center rounded-2xl text-base font-bold transition ${
            prerollBlocking
              ? "bg-[#2A2C31] text-[#8B8F97]"
              : "bg-[#F2B33D] text-[#1A1406] hover:bg-[#FFD27A]"
          }`}
        >
          {prerollBlocking ? t(locale, "preStart.waitAdButton") : startLabel}
        </button>
        {me?.ads.banner_enabled || me?.ads.preroll_enabled ? (
          <span className="text-center text-xs text-[#8B8F97]">
            {t(locale, "preStart.adFooterNote")}
          </span>
        ) : null}
      </footer>
    </div>
  );
}
