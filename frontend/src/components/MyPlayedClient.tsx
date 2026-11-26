"use client";

import React, { useRef, useState } from "react";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";

import { useAssistant } from "@/context/AssistantContext";
import { parseBgStatsExport, parseBggCollectionCsv } from "@/lib/csv-import";
import { t } from "@/lib/messages";
import type { SkillLevel } from "@/types/qa";
import type { GameSummary } from "@/types/recipe";

export function MyPlayedClient({ games }: { games: GameSummary[] }) {
  const { locale, player_profile, setPlayerProfile, togglePlayedGame } = useAssistant();
  const isEn = locale === "en";
  const [tab, setTab] = useState<SkillLevel>("mastered");
  const [importNote, setImportNote] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);

  const masteredCount = player_profile.filter((p) => p.skill_level === "mastered").length;
  const playedCount = player_profile.filter((p) => p.skill_level === "played").length;

  const handleImportFile = async (file: File | null) => {
    if (!file) return;
    const text = await file.text();
    const parsed = file.name.toLowerCase().endsWith(".json")
      ? parseBgStatsExport(text, games)
      : parseBggCollectionCsv(text, games);
    if (parsed.entries.length > 0) {
      const merged = [...player_profile];
      for (const item of parsed.entries) {
        const idx = merged.findIndex((m) => m.game_id === item.game_id);
        if (idx >= 0) {
          merged[idx] = item;
        } else {
          merged.push(item);
        }
      }
      setPlayerProfile(merged);
      setImportNote(
        isEn
          ? `Imported ${parsed.entries.length} games.`
          : `${parsed.entries.length}개 게임을 가져왔어요.`,
      );
    } else {
      setImportNote(
        parsed.warnings[0] ?? (isEn ? "No matching games found." : "일치하는 게임을 찾지 못했어요."),
      );
    }
  };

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
                    active
                      ? "bg-[#2A2C31] font-bold text-[#F4F2EE]"
                      : "text-[#A3A6AD]"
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

        <ul className="mx-4 mt-3 overflow-hidden rounded-2xl border border-[#2A2C31]">
          {games.map((g) => {
            const title = isEn ? g.title_en : g.title_ko;
            const currentTier = player_profile.find((p) => p.game_id === g.game_id)?.skill_level;
            const inCurrentTab = currentTier === tab;
            const btnLabel = inCurrentTab
              ? isEn
                ? "Remove"
                : "해제"
              : currentTier
                ? tab === "mastered"
                  ? isEn
                    ? "To Mastered"
                    : "마스터로"
                  : isEn
                    ? "To Played"
                    : "해봄으로"
                : isEn
                  ? "Add"
                  : "추가";

            return (
              <li
                key={g.game_id}
                className="flex min-h-[56px] items-center gap-2.5 border-b border-[#2A2C31] bg-[#17181B] px-4 last:border-b-0"
              >
                <span className="min-w-0 flex-1 truncate text-[15px]">{title}</span>
                {currentTier ? (
                  <span
                    className={`rounded-full px-2 py-0.5 text-[11px] font-bold ${
                      currentTier === "mastered"
                        ? "bg-[#2A2418] text-[#F2B33D]"
                        : "bg-[#18263A] text-[#8DB8F2]"
                    }`}
                  >
                    {currentTier === "mastered"
                      ? t(locale, "skill.mastered")
                      : t(locale, "skill.played")}
                  </span>
                ) : null}
                <button
                  type="button"
                  onClick={() => togglePlayedGame(g.game_id, title, tab)}
                  className={`min-h-[36px] min-w-[44px] rounded-xl px-3 text-xs font-bold ${
                    inCurrentTab
                      ? "border border-[#2A2C31] text-[#C9CBD0]"
                      : "bg-[#F2B33D]/15 text-[#F2B33D]"
                  }`}
                >
                  {btnLabel}
                </button>
              </li>
            );
          })}
        </ul>

        <section className="mx-4 mt-4 flex flex-col gap-2.5 rounded-2xl border border-dashed border-[#3A3D44] p-4">
          <span className="text-[15px] font-bold">
            {isEn ? "Batch Import" : "한 번에 가져오기"}
          </span>
          <span className="text-[13px] text-[#A3A6AD]">
            {isEn
              ? "BGG Collection CSV or BG Stats export (.csv, .json)"
              : "BGG 컬렉션 CSV 또는 BG Stats 내보내기 파일(.csv, .json)"}
          </span>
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
          {importNote ? <span className="text-xs text-[#7FD1A8]">{importNote}</span> : null}
        </section>

        <div className="flex-1" />
        <div className="flex items-center justify-between px-4 pb-6 pt-3 text-xs text-[#8B8F97]">
          <span>{isEn ? "Saved on this device" : "이 기기에 저장돼요"}</span>
          <button
            type="button"
            onClick={() => setPlayerProfile([])}
            className="min-h-[44px] px-2 text-[13px] text-[#F08A80]"
          >
            {isEn ? "Clear All" : "모두 지우기"}
          </button>
        </div>
      </div>
    </div>
  );
}
