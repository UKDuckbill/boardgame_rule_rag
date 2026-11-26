"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  ChevronRight,
  Dices,
  ExternalLink,
  FileUp,
  Search,
  User,
  X,
} from "lucide-react";

import { LanguageToggle } from "@/components/LanguageToggle";
import { RulebookUploadEntry } from "@/components/RulebookUploadEntry";
import { useAssistant } from "@/context/AssistantContext";
import { logSearchMiss } from "@/lib/api";
import { t } from "@/lib/messages";
import { searchGames } from "@/lib/search";
import type { GameSummary, RulebookSourceLink } from "@/types/recipe";

interface SearchFirstHomeProps {
  games: GameSummary[];
}

function renderHighlightedTitle(title: string, range: [number, number] | null) {
  if (!range) return title;
  const [start, end] = range;
  return (
    <>
      {title.slice(0, start)}
      <span className="text-[#F2B33D]">{title.slice(start, end)}</span>
      {title.slice(end)}
    </>
  );
}

export function SearchFirstHome({ games }: SearchFirstHomeProps) {
  const { locale, me } = useAssistant();
  const [query, setQuery] = useState("");
  const [searchActive, setSearchActive] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const lastLoggedMissRef = useRef<string>("");

  const trimmedQuery = query.trim();
  const isSearchMode = searchActive || trimmedQuery.length > 0;

  const matches = useMemo(
    () => searchGames(games, query, locale, 5),
    [games, query, locale],
  );

  // Deduplicated publisher / BGG rulebook links shown on zero-match screen ("룰북 찾는 곳")
  const rulebookSources = useMemo(() => {
    const out: Array<RulebookSourceLink & { gameTitle: string }> = [];
    const seenUrls = new Set<string>();
    for (const g of games) {
      const gameTitle = locale === "en" ? g.title_en : g.title_ko;
      for (const link of g.rulebook_sources ?? []) {
        if (seenUrls.has(link.url)) continue;
        seenUrls.add(link.url);
        out.push({ ...link, gameTitle });
        if (out.length >= 4) return out;
      }
    }
    return out;
  }, [games, locale]);

  useEffect(() => {
    if (trimmedQuery.length < 2 || matches.length > 0) return;
    if (lastLoggedMissRef.current === trimmedQuery) return;
    const timer = window.setTimeout(() => {
      lastLoggedMissRef.current = trimmedQuery;
      void logSearchMiss(trimmedQuery, locale, 0);
    }, 600);
    return () => window.clearTimeout(timer);
  }, [trimmedQuery, matches.length, locale]);

  return (
    <div className="flex min-h-screen flex-col bg-[#0F1012] text-[#F4F2EE]">
      {!isSearchMode ? (
        <>
          {/* Screen 01 — Search-First Home */}
          <header className="mx-auto flex w-full max-w-xl items-center justify-between px-5 pt-4">
            <div className="flex items-center gap-2 text-[15px] font-bold">
              <Dices className="h-5 w-5 text-[#F2B33D]" aria-hidden="true" />
              <span>{t(locale, "home.brand")}</span>
            </div>
            <div className="flex items-center gap-2">
              <LanguageToggle />
              <Link
                href="/mypage"
                aria-label={t(locale, "home.myPageAria")}
                className="flex h-11 w-11 items-center justify-center rounded-full border border-[#2A2C31] text-[#C9CBD0] transition hover:border-[#F2B33D] hover:text-[#F4F2EE]"
              >
                {me?.authenticated && me.user?.display_name ? (
                  <span className="text-xs font-bold text-[#F2B33D]">
                    {me.user.display_name.slice(0, 1).toUpperCase()}
                  </span>
                ) : (
                  <User className="h-5 w-5" />
                )}
              </Link>
            </div>
          </header>

          <main className="mx-auto flex w-full max-w-xl flex-1 flex-col justify-center gap-6 px-5 pb-32">
            <h1 className="text-[30px] font-black leading-[1.3] tracking-[-0.03em] sm:text-4xl">
              {t(locale, "home.heroLine1")}
              <br />
              {t(locale, "home.heroLine2")}
            </h1>

            <div className="flex flex-col gap-3">
              <label htmlFor="home-game-search" className="sr-only">
                {t(locale, "home.searchAria")}
              </label>
              <div className="flex h-14 items-center gap-2.5 rounded-2xl border border-[#2A2C31] bg-[#17181B] px-4 focus-within:border-[#F2B33D]">
                <Search className="h-5 w-5 shrink-0 text-[#8B8F97]" aria-hidden="true" />
                <input
                  ref={inputRef}
                  id="home-game-search"
                  type="search"
                  value={query}
                  onFocus={() => setSearchActive(true)}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder={t(locale, "home.searchPlaceholder")}
                  className="h-full min-w-0 flex-1 bg-transparent text-[17px] text-[#F4F2EE] placeholder:text-[#8B8F97] focus:outline-none"
                />
              </div>

              {/* Spec rule: Upload stays a quiet secondary text link rather than a 56px yellow CTA */}
              <div className="flex flex-wrap items-center justify-between gap-2 px-1 text-[13px] text-[#8B8F97]">
                <div className="flex items-center gap-1.5">
                  <span>{t(locale, "home.uploadHelperPrefix")}</span>
                  <button
                    type="button"
                    onClick={() => setUploadOpen(true)}
                    className="inline-flex min-h-[44px] items-center gap-1 font-semibold text-[#F2B33D] underline-offset-4 hover:text-[#FFD27A] hover:underline"
                  >
                    {t(locale, "home.uploadLink")}
                  </button>
                </div>
                <span>{t(locale, "home.uploadWaitNote")}</span>
              </div>
            </div>
          </main>
        </>
      ) : (
        /* Screen 02 — Instant Multilingual / Chosung / Typo Search Results */
        <div className="mx-auto flex w-full max-w-xl flex-1 flex-col">
          <div className="flex items-center gap-2 px-2 pb-3 pt-4">
            <button
              type="button"
              onClick={() => {
                setQuery("");
                setSearchActive(false);
              }}
              aria-label={t(locale, "home.back")}
              className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-[#F4F2EE] hover:bg-[#17181B]"
            >
              <ArrowLeft className="h-5 w-5" />
            </button>
            <label htmlFor="active-game-search" className="sr-only">
              {t(locale, "home.searchAria")}
            </label>
            <div className="flex h-12 flex-1 items-center gap-2 rounded-[14px] border border-[#F2B33D] bg-[#17181B] pl-3.5 pr-1.5">
              <input
                id="active-game-search"
                type="text"
                autoFocus
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder={t(locale, "home.searchPlaceholder")}
                className="h-full min-w-0 flex-1 bg-transparent text-[17px] text-[#F4F2EE] placeholder:text-[#8B8F97] focus:outline-none"
              />
              {query && (
                <button
                  type="button"
                  onClick={() => setQuery("")}
                  aria-label={t(locale, "home.clearSearch")}
                  className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-[#2A2C31] text-[#C9CBD0] hover:text-[#F4F2EE]"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
          </div>

          {matches.length > 0 && (
            <ul className="flex flex-col gap-2 px-3 py-2">
              {matches.map(({ game, highlightRange }) => {
                const title = locale === "en" ? game.title_en : game.title_ko;
                const minP = Math.min(...game.supported_player_counts);
                const maxP = Math.max(...game.supported_player_counts);
                return (
                  <li key={game.game_id}>
                    <Link
                      href={`/games/${game.slug}`}
                      className="flex min-h-[68px] items-center gap-3.5 rounded-2xl bg-[#17181B] p-3 text-[#F4F2EE] transition hover:bg-[#1E2024]"
                    >
                      <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-xl border border-dashed border-[#4D6157] bg-[#2E3A33] text-sm font-black text-[#A9BDB2]">
                        {title.slice(0, 2)}
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-[17px] font-bold">
                          {renderHighlightedTitle(title, highlightRange)}
                        </div>
                        <div className="mt-0.5 text-[13px] text-[#A3A6AD]">
                          {t(locale, "home.playerRange", { min: minP, max: maxP })} ·{" "}
                          {t(locale, "home.weightLabel", { weight: game.weight.toFixed(2) })}
                        </div>
                      </div>
                      <ChevronRight className="h-5 w-5 shrink-0 text-[#8B8F97]" />
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}

          {/* Fallback Upload + Official Rulebook Sources ("룰북 찾는 곳") */}
          <div className="mx-3 mt-3 flex flex-col gap-3 rounded-2xl border border-dashed border-[#3A3D44] p-[18px]">
            <span className="text-sm leading-relaxed text-[#C9CBD0]">
              {matches.length === 0 && trimmedQuery
                ? t(locale, "home.noMatchesTitle")
                : t(locale, "home.notFoundPrompt")}
              <br />
              {t(locale, "home.notFoundUploadDesc")}
            </span>
            <button
              type="button"
              onClick={() => setUploadOpen(true)}
              className="flex h-12 items-center justify-center gap-2 rounded-[14px] border border-[#F2B33D] text-[15px] font-bold text-[#F2B33D] hover:bg-[#F2B33D]/10"
            >
              <FileUp className="h-4 w-4" />
              {t(locale, "home.uploadLink")}
            </button>

            {matches.length === 0 && rulebookSources.length > 0 && (
              <div className="mt-1 border-t border-[#2A2C31] pt-3">
                <div className="mb-2 text-xs font-semibold text-[#8B8F97]">
                  {t(locale, "home.whereToFindRulebook")}
                </div>
                <ul className="flex flex-col gap-1.5">
                  {rulebookSources.map((src) => (
                    <li key={src.url}>
                      <a
                        href={src.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="flex min-h-[44px] items-center justify-between gap-2 rounded-xl bg-[#17181B] px-3 text-xs text-[#C9CBD0] hover:text-[#F2B33D]"
                      >
                        <span className="truncate">
                          {src.gameTitle} · {src.label}
                        </span>
                        <ExternalLink className="h-3.5 w-3.5 shrink-0" />
                      </a>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </div>
      )}

      <RulebookUploadEntry
        open={uploadOpen}
        initialTitleHint={trimmedQuery}
        games={games}
        onClose={() => setUploadOpen(false)}
      />
    </div>
  );
}
