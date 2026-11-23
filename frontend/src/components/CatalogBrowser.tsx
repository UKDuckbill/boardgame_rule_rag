"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import { BookOpenCheck, Compass, Layers, Search, Star, Users } from "lucide-react";

import { LanguageToggle } from "@/components/LanguageToggle";
import { OnboardingPanel } from "@/components/Onboarding/OnboardingPanel";
import { useAssistant } from "@/context/AssistantContext";
import { pickText } from "@/lib/i18n";
import type { GameSummary } from "@/types/recipe";

interface CatalogBrowserProps {
  games: GameSummary[];
}

type WeightTier = "all" | "light" | "medium" | "heavy";

export function CatalogBrowser({ games }: CatalogBrowserProps) {
  const { player_profile, locale } = useAssistant();
  const isEn = locale === "en";
  const [search, setSearch] = useState("");
  const [weightTier, setWeightTier] = useState<WeightTier>("all");
  const [selectedMechanic, setSelectedMechanic] = useState<string>("all");
  const [onboardingOpen, setOnboardingOpen] = useState(false);

  const allMechanics = useMemo(() => {
    const set = new Set<string>();
    for (const g of games) {
      for (const m of g.canonical_mechanics) set.add(m);
    }
    return Array.from(set).sort();
  }, [games]);

  const filteredGames = useMemo(() => {
    const q = search.trim().toLowerCase();
    return games.filter((game) => {
      if (q) {
        const hay =
          `${game.title_ko} ${game.title_en} ${game.tagline_ko} ${game.tagline_en ?? ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      if (weightTier === "light" && game.weight >= 2.5) return false;
      if (weightTier === "medium" && (game.weight < 2.5 || game.weight > 3.5)) return false;
      if (weightTier === "heavy" && game.weight <= 3.5) return false;
      if (selectedMechanic !== "all" && !game.canonical_mechanics.includes(selectedMechanic)) {
        return false;
      }
      return true;
    });
  }, [games, search, weightTier, selectedMechanic]);

  return (
    <section aria-labelledby="catalog-heading" className="space-y-5">
      {/* Search & Filter Toolbar */}
      <div className="flex flex-col gap-3 rounded-2xl border border-slate-800/90 bg-slate-900/70 p-4 backdrop-blur">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="relative min-w-[220px] flex-1">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={
                isEn
                  ? "Search game title or description (e.g. Splendor, Age of Innovation)..."
                  : "게임 이름 또는 설명 검색 (예: 스플렌더, 가이아)..."
              }
              className="w-full rounded-xl border border-slate-700/80 bg-slate-950 py-2 pl-9 pr-3 text-xs text-slate-100 placeholder:text-slate-500 focus:border-amber-500 focus:outline-none"
            />
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                ["all", isEn ? "All Weights" : "전체 난이도"],
                ["light", isEn ? "Light (<2.5)" : "입문 (<2.5)"],
                ["medium", isEn ? "Medium (2.5~3.5)" : "중급 (2.5~3.5)"],
                ["heavy", isEn ? "Heavy (>3.5)" : "헤비 (>3.5)"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setWeightTier(key)}
                className={`rounded-lg px-2.5 py-1.5 text-xs font-medium transition ${
                  weightTier === key
                    ? "bg-amber-500 text-slate-950"
                    : "border border-slate-800 bg-slate-950 text-slate-300 hover:border-slate-600"
                }`}
              >
                {label}
              </button>
            ))}

            <button
              type="button"
              onClick={() => setOnboardingOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-sky-500/40 bg-sky-500/15 px-3 py-1.5 text-xs font-medium text-sky-200 hover:bg-sky-500/25"
            >
              <Compass className="h-3.5 w-3.5" />
              {isEn
                ? `My Experience (${player_profile.length})`
                : `내 경험 설정 (${player_profile.length})`}
            </button>

            <LanguageToggle />
          </div>
        </div>

        {/* Mechanic Chips */}
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] text-slate-500">{isEn ? "Mechanics:" : "메커니즘:"}</span>
          <button
            type="button"
            onClick={() => setSelectedMechanic("all")}
            className={`rounded-full px-2.5 py-0.5 text-[11px] ${
              selectedMechanic === "all"
                ? "bg-sky-500/20 text-sky-200 ring-1 ring-sky-400/50"
                : "bg-slate-950 text-slate-400 hover:text-slate-200"
            }`}
          >
            {isEn ? "All" : "전체"}
          </button>
          {allMechanics.map((mech) => (
            <button
              key={mech}
              type="button"
              onClick={() => setSelectedMechanic(mech)}
              className={`rounded-full px-2.5 py-0.5 text-[11px] transition ${
                selectedMechanic === mech
                  ? "bg-sky-500/20 text-sky-200 ring-1 ring-sky-400/50"
                  : "bg-slate-950 text-slate-400 hover:text-slate-200"
              }`}
            >
              {mech.replace("cm:", "")}
            </button>
          ))}
        </div>
      </div>

      <div className="flex items-center justify-between">
        <h2 id="catalog-heading" className="text-base font-semibold text-slate-100">
          {isEn
            ? `Supported Boardgames (${filteredGames.length} / ${games.length})`
            : `지원 보드게임 카탈로그 (${filteredGames.length} / ${games.length}종)`}
        </h2>
        <span className="text-xs text-slate-400">
          {isEn
            ? "Offline IndexedDB Cache · Interactive 2D Setup Guide"
            : "오프라인 IndexedDB 캐싱 · 테이블탑 2D 세팅 가이드"}
        </span>
      </div>

      {filteredGames.length === 0 ? (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-10 text-center text-sm text-slate-400">
          {isEn ? "No matching boardgames found." : "조건에 일치하는 게임이 없습니다."}
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {filteredGames.map((game) => {
            const profile = player_profile.find((p) => p.game_id === game.game_id);
            const mainTitle = isEn ? game.title_en : game.title_ko;
            const subTitle = isEn ? game.title_ko : game.title_en;
            const tagline = pickText(game.tagline_ko, game.tagline_en, locale);
            return (
              <Link
                key={game.game_id}
                href={`/games/${game.slug}`}
                className="group flex flex-col justify-between rounded-2xl border border-slate-800 bg-gradient-to-b from-slate-900/90 to-slate-950 p-5 shadow-lg transition hover:-translate-y-0.5 hover:border-amber-500/50"
              >
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2">
                        <h3 className="text-lg font-bold text-slate-100 group-hover:text-amber-300">
                          {mainTitle}
                        </h3>
                        {profile ? (
                          <span className="inline-flex items-center gap-0.5 rounded-full bg-sky-500/20 px-2 py-0.5 text-[10px] font-medium text-sky-200">
                            <Star className="h-2.5 w-2.5" />
                            {profile.skill_level === "mastered"
                              ? isEn
                                ? "Mastered"
                                : "잘 앎"
                              : isEn
                                ? "Played"
                                : "해봄"}
                          </span>
                        ) : null}
                      </div>
                      <p className="text-xs text-slate-400">{subTitle}</p>
                    </div>
                    <span className="rounded-lg bg-slate-800/90 px-2 py-1 text-xs font-semibold text-amber-300">
                      {game.weight.toFixed(1)}
                    </span>
                  </div>

                  <p className="mt-3 text-xs leading-relaxed text-slate-300">{tagline}</p>
                </div>

                <div className="mt-5 space-y-2.5 border-t border-slate-800/80 pt-3">
                  <div className="flex flex-wrap gap-1.5">
                    {game.canonical_mechanics.map((mech) => (
                      <span
                        key={mech}
                        className="rounded-md bg-slate-900 px-2 py-0.5 text-[11px] text-sky-300 ring-1 ring-slate-800"
                      >
                        {mech.replace("cm:", "")}
                      </span>
                    ))}
                  </div>
                  <div className="flex items-center justify-between text-xs text-slate-400">
                    <span className="inline-flex items-center gap-1">
                      <Users className="h-3.5 w-3.5" />
                      {game.supported_player_counts[0]}~
                      {game.supported_player_counts[game.supported_player_counts.length - 1]}
                      {isEn ? "P" : "인"}
                    </span>
                    <span className="inline-flex items-center gap-1 font-medium text-amber-300 group-hover:translate-x-0.5 transition">
                      <BookOpenCheck className="h-3.5 w-3.5" />
                      {isEn ? "Open Guide" : "테이블 열기"}
                      <Layers className="h-3.5 w-3.5" />
                    </span>
                  </div>
                </div>
              </Link>
            );
          })}
        </div>
      )}

      <OnboardingPanel
        isOpen={onboardingOpen}
        onClose={() => setOnboardingOpen(false)}
        catalog={games}
      />
    </section>
  );
}
