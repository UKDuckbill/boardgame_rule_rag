"use client";

import React, { useMemo, useRef, useState } from "react";
import Link from "next/link";
import { ArrowLeft, Plus, Search, Trash2 } from "lucide-react";

import { useAssistant } from "@/context/AssistantContext";
import {
  detectAndImportExperience,
  mergePlayedProfiles,
  quickMatchCatalogGames,
  type ImportSummary,
} from "@/lib/csv-import";
import { t } from "@/lib/messages";
import type { SkillLevel } from "@/types/qa";
import type { GameSummary } from "@/types/recipe";

export function MyPlayedClient({ games }: { games: GameSummary[] }) {
  const { locale, player_profile, setPlayerProfile, togglePlayedGame } = useAssistant();
  const isEn = locale === "en";
  const [tab, setTab] = useState<SkillLevel>("mastered");
  const [searchQuery, setSearchQuery] = useState("");
  const [includeExpansions, setIncludeExpansions] = useState(false);
  const [importResult, setImportResult] = useState<ImportSummary | null>(null);
  const [importError, setImportError] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);

  const masteredCount = player_profile.filter((p) => p.skill_level === "mastered").length;
  const playedCount = player_profile.filter((p) => p.skill_level === "played").length;
  const currentTabGames = useMemo(
    () => player_profile.filter((p) => p.skill_level === tab),
    [player_profile, tab],
  );
  const quickAddMatches = useMemo(() => {
    const existingIds = new Set(player_profile.map((p) => p.game_id));
    return quickMatchCatalogGames(games, searchQuery, locale).filter(
      (g) => !existingIds.has(g.game_id),
    );
  }, [games, player_profile, searchQuery, locale]);

  const handleImportFile = async (file: File | null) => {
    if (!file) return;
    setImportError(null);
    const text = await file.text();
    const parsed = detectAndImportExperience(file.name, text, games, locale, {
      includeExpansions,
    });
    setImportResult(parsed);
    if (parsed.entries.length > 0) {
      setPlayerProfile(mergePlayedProfiles(player_profile, parsed.entries));
    } else if (parsed.warnings[0]) {
      setImportError(parsed.warnings[0]);
    } else {
      setImportError(
        isEn ? "No eligible games were found in this file." : "파일에서 가져올 게임을 찾지 못했습니다.",
      );
    }
  };

  const handleRemoveEntry = (gameId: string) => {
    setPlayerProfile(player_profile.filter((item) => item.game_id !== gameId));
  };

  const handleMoveTier = (gameId: string, nextTier: SkillLevel) => {
    setPlayerProfile(
      player_profile.map((item) =>
        item.game_id === gameId ? { ...item, skill_level: nextTier } : item,
      ),
    );
  };

  const otherTab: SkillLevel = tab === "mastered" ? "played" : "mastered";

  return (
    <div className="min-h-screen bg-[#0F1012] text-[#F4F2EE]">
      <div className="mx-auto flex min-h-screen w-full max-w-md flex-col">
        <header className="flex items-center justify-between px-2 pt-4">
          <Link
            href="/mypage"
            aria-label={t(locale, "home.back")}
            className="flex h-11 w-11 items-center justify-center rounded-full text-[#F4F2EE] hover:bg-[#17181B]"
          >
            <ArrowLeft className="h-5 w-5" />
          </Link>
          <span className="text-[15px] font-bold">{t(locale, "onboarding.title")}</span>
          <span className="w-11" />
        </header>

        <div className="flex flex-col gap-3 px-4 pt-4">
          <div role="tablist" className="grid grid-cols-2 gap-1 rounded-[14px] bg-[#17181B] p-1">
            {(
              [
                ["mastered", t(locale, "skill.mastered"), masteredCount],
                ["played", t(locale, "skill.played"), playedCount],
              ] as const
            ).map(([level, label, count]) => {
              const active = tab === level;
              return (
                <button
                  key={level}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setTab(level)}
                  className={`h-[42px] rounded-[10px] text-sm ${
                    active ? "bg-[#2A2C31] font-bold text-[#F4F2EE]" : "text-[#A3A6AD]"
                  }`}
                >
                  {label} <span className="font-medium opacity-80">{count}</span>
                </button>
              );
            })}
          </div>
          <p className="text-[13px] leading-relaxed text-[#A3A6AD]">
            {tab === "mastered" ? t(locale, "skill.masteredHint") : t(locale, "skill.playedHint")}
          </p>
        </div>

        {/* Strictly user-added games for the active tab */}
        <section className="mx-4 mt-3">
          {currentTabGames.length === 0 ? (
            <div className="rounded-2xl border border-[#2A2C31] bg-[#17181B] p-4 text-[13px] leading-relaxed text-[#A3A6AD]">
              {isEn
                ? `No games in ${tab === "mastered" ? "Mastered" : "Played"} yet. Add from search or import a BGG / BG Stats file below.`
                : `아직 '${tab === "mastered" ? t(locale, "skill.mastered") : t(locale, "skill.played")}' 목록에 추가한 게임이 없습니다. 아래에서 검색해 추가하거나 BGG/BG Stats 파일을 가져오세요.`}
            </div>
          ) : (
            <ul className="overflow-hidden rounded-2xl border border-[#2A2C31]">
              {currentTabGames.map((entry) => {
                const catalogMatch = games.find((g) => g.game_id === entry.game_id);
                const displayTitle = catalogMatch
                  ? isEn
                    ? catalogMatch.title_en
                    : catalogMatch.title_ko
                  : entry.title;
                const isCataloged = entry.in_catalog !== false && Boolean(catalogMatch);
                return (
                  <li
                    key={entry.game_id}
                    className="flex min-h-[56px] items-center gap-2 border-b border-[#2A2C31] bg-[#17181B] px-3.5 py-2 last:border-b-0"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-[14px] font-medium">{displayTitle}</div>
                      <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11px] text-[#8B8F97]">
                        <span>
                          {isCataloged
                            ? isEn
                              ? "Catalog matched"
                              : "지원 가이드 있음"
                            : isEn
                              ? "Personal library"
                              : "내 라이브러리"}
                        </span>
                        {entry.play_count > 0 ? (
                          <span>
                            · {entry.play_count}
                            {isEn ? " plays" : "회 플레이"}
                          </span>
                        ) : null}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleMoveTier(entry.game_id, otherTab)}
                      className="min-h-[34px] rounded-lg border border-[#2A2C31] px-2.5 text-[11px] font-medium text-[#C9CBD0] hover:border-[#F2B33D]"
                    >
                      {otherTab === "mastered"
                        ? isEn
                          ? "To Mastered"
                          : "마스터로"
                        : isEn
                          ? "To Played"
                          : "해봄으로"}
                    </button>
                    <button
                      type="button"
                      aria-label={isEn ? `Remove ${displayTitle}` : `${displayTitle} 삭제`}
                      onClick={() => handleRemoveEntry(entry.game_id)}
                      className="flex min-h-[34px] min-w-[34px] items-center justify-center rounded-lg text-[#8B8F97] hover:bg-[#2E1D1B] hover:text-[#F08A80]"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        {/* Quick Catalog Search & Add */}
        <section className="mx-4 mt-4 flex flex-col gap-2.5 rounded-2xl border border-[#2A2C31] bg-[#141518] p-4">
          <span className="text-[14px] font-bold">
            {isEn ? "Quick Add from Catalog" : "지원 게임 검색 후 추가"}
          </span>
          <label className="relative block">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#8B8F97]" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={isEn ? "Search title or initials..." : "게임 이름·초성 검색"}
              className="h-10 w-full rounded-xl border border-[#2A2C31] bg-[#0F1012] pl-9 pr-3 text-sm text-[#F4F2EE] placeholder:text-[#6B6F77] focus:border-[#F2B33D] focus:outline-none"
            />
          </label>
          {quickAddMatches.length === 0 ? (
            <span className="text-xs text-[#8B8F97]">
              {searchQuery.trim()
                ? isEn
                  ? "No unadded catalog matches."
                  : "일치하거나 추가 가능한 게임이 없습니다."
                : isEn
                  ? "All catalog titles are already added."
                  : "지원 게임이 모두 내 목록에 추가되었습니다."}
            </span>
          ) : (
            <div className="flex flex-wrap gap-1.5">
              {quickAddMatches.slice(0, 8).map((g) => {
                const title = isEn ? g.title_en : g.title_ko;
                return (
                  <button
                    key={g.game_id}
                    type="button"
                    onClick={() => togglePlayedGame(g.game_id, title, tab)}
                    className="inline-flex min-h-[34px] items-center gap-1 rounded-full border border-[#2A2C31] bg-[#17181B] px-3 py-1 text-xs font-medium text-[#E4E6EA] hover:border-[#F2B33D] hover:text-[#F2B33D]"
                  >
                    <Plus className="h-3.5 w-3.5 text-[#F2B33D]" />
                    <span>{title}</span>
                  </button>
                );
              })}
            </div>
          )}
        </section>

        {/* BGG / BG Stats Batch Import */}
        <section className="mx-4 mt-4 flex flex-col gap-2.5 rounded-2xl border border-dashed border-[#3A3D44] p-4">
          <span className="text-[15px] font-bold">
            {isEn ? "Batch Import" : "한 번에 가져오기"}
          </span>
          <span className="text-[13px] text-[#A3A6AD]">
            {isEn
              ? "BGG Collection CSV or BG Stats export (.csv, .json) — uncataloged titles stay in your library too."
              : "BGG 컬렉션 CSV 또는 BG Stats 파일(.csv, .json) — 카탈로그 외 게임도 내 라이브러리에 보관됩니다."}
          </span>
          <label className="flex cursor-pointer items-center gap-2 text-xs text-[#C9CBD0]">
            <input
              type="checkbox"
              checked={includeExpansions}
              onChange={(e) => setIncludeExpansions(e.target.checked)}
              className="h-4 w-4 accent-[#F2B33D]"
            />
            <span>{isEn ? "Include expansions" : "확장 게임도 포함"}</span>
          </label>
          <input
            ref={fileRef}
            type="file"
            accept=".csv,.json"
            className="hidden"
            onChange={(e) => {
              void handleImportFile(e.target.files?.[0] ?? null);
              e.currentTarget.value = "";
            }}
          />
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            className="h-[46px] rounded-xl border border-[#F2B33D] text-[15px] font-bold text-[#F2B33D]"
          >
            {isEn ? "Select File" : "파일 선택"}
          </button>
          {importResult ? (
            <div className="rounded-xl bg-[#1A2A22]/70 px-3 py-2 text-xs leading-relaxed text-[#A7E6C5]">
              {isEn
                ? `Imported ${importResult.entries.length} titles (catalog ${importResult.matchedCount} · personal ${importResult.uncatalogedCount} · excluded ${importResult.excludedCount}).`
                : `가져오기 완료: 총 ${importResult.entries.length}종 반영 (카탈로그 매칭 ${importResult.matchedCount}종 · 미등록 보관 ${importResult.uncatalogedCount}종 · 제외 ${importResult.excludedCount}종)`}
            </div>
          ) : null}
          {importError ? <span className="text-xs text-[#F2B33D]">{importError}</span> : null}
        </section>

        <div className="flex-1" />
        <div className="flex items-center justify-between px-4 pb-6 pt-3 text-xs text-[#8B8F97]">
          <span>{isEn ? "Saved on this device" : "이 기기에 저장됩니다"}</span>
          <button
            type="button"
            disabled={player_profile.length === 0}
            onClick={() => setPlayerProfile([])}
            className="min-h-[44px] px-2 text-[13px] text-[#F08A80] disabled:cursor-not-allowed disabled:opacity-35"
          >
            {isEn ? "Clear All" : "모두 지우기"}
          </button>
        </div>
      </div>
    </div>
  );
}
