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
  selectedFactionId?: string | null;
  prerollCompleted?: boolean;
  onPrerollComplete?: () => void;
  onChangePlayerCount: (count: number) => void;
  onChangeExpansions: (expIds: string[]) => void;
  onChangeExpansionMode: (mode: ExpansionExplainMode) => void;
  onChangeGuideMode: (mode: GuideMode) => void;
  onChangeFaction?: (factionId: string | null) => void;
  onStart: () => void;
  onOpenUploadExpansion?: () => void;
}

export function PreStartSheet({
  recipe,
  selectedPlayerCount,
  selectedExpansionIds,
  expansionMode,
  guideMode,
  selectedFactionId = null,
  prerollCompleted: controlledPrerollCompleted,
  onPrerollComplete,
  onChangePlayerCount,
  onChangeExpansions,
  onChangeExpansionMode,
  onChangeGuideMode,
  onChangeFaction,
  onStart,
  onOpenUploadExpansion,
}: PreStartSheetProps) {
  const { locale, me, player_profile } = useAssistant();
  const [expOpen, setExpOpen] = useState(false);
  const [localPrerollCompleted, setLocalPrerollCompleted] = useState(false);
  const prerollCompleted = controlledPrerollCompleted ?? localPrerollCompleted;
  const prerollBlocking = !prerollCompleted && Boolean(me?.ads.preroll_enabled);

  const expansions: ExpansionSummary[] = useMemo(() => recipe.expansions ?? [], [recipe.expansions]);
  const readySelected = expansions.filter(
    (e) => e.status === "ready" && selectedExpansionIds.includes(e.expansion_id),
  );
  const baseMaxP = Math.max(...recipe.supported_player_counts);
  const playerOptions = useMemo(() => {
    const counts = new Set(recipe.supported_player_counts);
    for (const exp of readySelected) {
      for (const pc of exp.player_counts_added ?? []) {
        counts.add(pc);
      }
    }
    return Array.from(counts).sort((a, b) => a - b);
  }, [recipe.supported_player_counts, readySelected]);
  const hasKnownBaseGame = useMemo(
    () => player_profile.some((entry) => entry.game_id === recipe.game_id),
    [player_profile, recipe.game_id],
  );

  const expSummary =
    readySelected.length > 0
      ? `· ${readySelected
          .map((e) => (locale === "en" && e.title_en ? e.title_en : e.title_ko))
          .join(", ")}`
      : t(locale, "preStart.baseOnly");

  const minP = Math.min(...playerOptions);
  const maxP = Math.max(...playerOptions);
  const matchingModes = useMemo(
    () =>
      (recipe.modes ?? []).filter(
        (m) => m.min_players <= selectedPlayerCount && selectedPlayerCount <= m.max_players,
      ),
    [recipe.modes, selectedPlayerCount],
  );
  const mainTitle = locale === "en" ? recipe.title_en : recipe.title_ko;
  const startLabel =
    readySelected.length > 0 && expansionMode === "delta"
      ? t(locale, "preStart.startDeltaButton")
      : t(locale, "preStart.startButton");

  // Y-2: Render preroll gate completely BEFORE showing PreStartSheet setup options (never overlap)
  if (prerollBlocking) {
    return (
      <div className="mx-auto flex min-h-[80vh] w-full max-w-lg flex-col justify-center bg-[#0F1012] p-4 text-[#F4F2EE]">
        <AdPreroll
          onComplete={() => {
            setLocalPrerollCompleted(true);
            onPrerollComplete?.();
          }}
        />
      </div>
    );
  }

  return (
    <div className="mx-auto flex min-h-[80vh] w-full max-w-lg flex-col bg-[#0F1012] text-[#F4F2EE]">
      <AdBanner />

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
            {t(locale, "home.playerRange", { min: minP, max: maxP })}
            {recipe.playing_time_minutes
              ? locale === "en"
                ? ` · ~${recipe.playing_time_minutes} min`
                : ` · 약 ${recipe.playing_time_minutes}분`
              : ""}
            {recipe.weight != null
              ? ` · ${t(locale, "home.weightLabel", { weight: recipe.weight.toFixed(2) })}`
              : ""}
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
                  const isPending = exp.status === "pending";
                  const needsRebase = exp.status === "needs_rebase";
                  const checked = selectedExpansionIds.includes(exp.expansion_id);
                  const expName =
                    locale === "en" && exp.title_en ? exp.title_en : exp.title_ko;
                  const kindBadge =
                    exp.kind === "promo"
                      ? t(locale, "preStart.promoBadge")
                      : exp.kind === "edition"
                        ? t(locale, "preStart.editionBadge")
                        : null;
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
                            if (next.length > 0 && selectedExpansionIds.length === 0) {
                              onChangeExpansionMode(hasKnownBaseGame ? "delta" : "merged");
                            }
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
                        <span
                          aria-disabled="true"
                          className="h-6 w-6 shrink-0 rounded-md border-[1.5px] border-dashed border-[#3A3D44]"
                        />
                      )}
                      <div className="min-w-0 flex-1">
                        <div className={`flex flex-wrap items-center gap-1.5 text-sm font-bold ${isReady ? "text-[#F4F2EE]" : "text-[#A3A6AD]"}`}>
                          <span>{expName}</span>
                          {kindBadge ? (
                            <span className="rounded-full border border-[#3A3D44] bg-[#22242A] px-2 py-0.5 text-[10px] font-semibold text-[#D6D8DC]">
                              {kindBadge}
                            </span>
                          ) : null}
                          {isPending ? (
                            <span className="rounded-full border border-[#F2B33D]/40 bg-[#2A2418] px-2 py-0.5 text-[10px] font-semibold text-[#F2B33D]">
                              {locale === "en" ? "Preparing" : "준비 중"}
                            </span>
                          ) : null}
                        </div>
                        <div className="text-xs text-[#8B8F97]">
                          {isReady
                            ? t(locale, "preStart.readyExpNote")
                            : isPending
                              ? t(locale, "preStart.pendingExpNote")
                              : needsRebase
                                ? t(locale, "preStart.needsRebaseNote")
                                : t(locale, "preStart.missingExpNote")}
                        </div>
                      </div>
                      {!isReady && !needsRebase && !isPending && onOpenUploadExpansion ? (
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
          {matchingModes.length > 0 ? (
            <div className="mt-1 flex flex-wrap gap-1.5">
              {matchingModes.map((mode) => (
                <span
                  key={mode.mode_id}
                  className="rounded-full border border-[#2D4566] bg-[#18263A] px-2.5 py-0.5 text-[11px] font-medium text-[#B8D3F7]"
                >
                  {locale === "en" && mode.title_en ? mode.title_en : mode.title}
                </span>
              ))}
            </div>
          ) : null}
          {maxP > baseMaxP ? (
            <span className="text-xs text-[#8B8F97]">
              {t(locale, "preStart.withExpMaxHint", { max: maxP })}
            </span>
          ) : null}
        </section>

        {recipe.asymmetry_level === "asymmetric" && (recipe.factions?.length ?? 0) > 0 ? (
          <section className="flex flex-col gap-2">
            <span className="text-sm font-bold">{t(locale, "preStart.factionTitle")}</span>
            <div className="flex flex-wrap gap-1.5">
              {(recipe.factions ?? []).map((fac) => {
                const active = selectedFactionId === fac.faction_id;
                const facName =
                  locale === "en" && fac.name_en ? fac.name_en : fac.name;
                return (
                  <button
                    key={fac.faction_id}
                    type="button"
                    aria-pressed={active}
                    onClick={() => onChangeFaction?.(fac.faction_id)}
                    className={`rounded-xl border px-3 py-2 text-left text-xs font-bold transition ${
                      active
                        ? "border-[#F2B33D] bg-[#2A2418] text-[#F2B33D]"
                        : "border-[#2A2C31] bg-transparent text-[#C9CBD0] hover:border-[#55585E]"
                    }`}
                  >
                    {facName}
                  </button>
                );
              })}
            </div>
          </section>
        ) : null}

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
