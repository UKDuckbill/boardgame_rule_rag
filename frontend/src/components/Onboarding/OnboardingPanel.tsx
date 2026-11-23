"use client";

import React, { useRef, useState } from "react";
import { FileSpreadsheet, Star, Trash2, Upload, X } from "lucide-react";

import { useAssistant } from "@/context/AssistantContext";
import { useOnboardingProfile } from "@/hooks/useOnboardingProfile";
import type { SkillLevel } from "@/types/qa";
import type { GameSummary } from "@/types/recipe";

interface OnboardingPanelProps {
  isOpen: boolean;
  onClose: () => void;
  catalog: GameSummary[];
}

export function OnboardingPanel({ isOpen, onClose, catalog }: OnboardingPanelProps) {
  const { locale } = useAssistant();
  const isEn = locale === "en";
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [activeTab, setActiveTab] = useState<SkillLevel>("mastered");
  const {
    playerProfile,
    lastImport,
    importError,
    setGameSkill,
    importExperienceFile,
    importSampleCsv,
    clearProfile,
  } = useOnboardingProfile(catalog);

  if (!isOpen) return null;

  const handleFile = async (file: File) => {
    if (file.size > 10 * 1024 * 1024) {
      return;
    }
    const content = await file.text();
    await importExperienceFile(file.name, content);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4">
      <div className="w-full max-w-2xl rounded-2xl border border-slate-700 bg-slate-900 p-5 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 pb-3">
          <div>
            <h2 className="text-base font-bold text-slate-100">
              {isEn
                ? "Player Experience Onboarding (2-Tier Tabs & CSV/BG Stats)"
                : "플레이 경험 온보딩 (2단계 탭 & CSV/BG Stats 업로더)"}
            </h2>
            <p className="text-xs text-slate-400">
              {isEn
                ? '"Mastered" games are prioritized for Anchor analogies; "Played" games power recommendations.'
                : '"잘 앎" 게임은 비유(Anchor) 최우선 후보로, "해봄" 게임은 추천에 활용됩니다.'}
            </p>
          </div>
          <button
            type="button"
            aria-label={isEn ? "Close onboarding" : "온보딩 닫기"}
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* 2-Tier Tabs */}
        <div className="mt-4 flex gap-2">
          <button
            type="button"
            onClick={() => setActiveTab("mastered")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold ${
              activeTab === "mastered"
                ? "bg-amber-500 text-slate-950"
                : "border border-slate-700 bg-slate-950 text-slate-300"
            }`}
          >
            <Star className="h-3.5 w-3.5" />
            {isEn ? "Mastered (Primary Anchors)" : "잘 앎 (비유 앵커 최우선)"}
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("played")}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
              activeTab === "played"
                ? "bg-sky-500 text-slate-950"
                : "border border-slate-700 bg-slate-950 text-slate-300"
            }`}
          >
            {isEn ? "Played (Recommendations)" : "해봄 (추천용)"}
          </button>
        </div>

        {/* Quick Toggle Grid */}
        <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3">
          {catalog.map((game) => {
            const entry = playerProfile.find((p) => p.game_id === game.game_id);
            const isSelectedInTab = entry?.skill_level === activeTab;
            const otherTier = entry && entry.skill_level !== activeTab ? entry.skill_level : null;
            const gameTitle = isEn ? game.title_en : game.title_ko;
            return (
              <button
                key={game.game_id}
                type="button"
                onClick={() => setGameSkill(game.game_id, gameTitle, activeTab)}
                className={`rounded-xl border p-2.5 text-left text-xs transition ${
                  isSelectedInTab
                    ? "border-amber-400 bg-amber-500/15 text-amber-100"
                    : otherTier
                      ? "border-sky-500/40 bg-sky-950/30 text-sky-200"
                      : "border-slate-800 bg-slate-950 text-slate-300 hover:border-slate-600"
                }`}
              >
                <div className="font-semibold">{gameTitle}</div>
                <div className="mt-0.5 text-[11px] text-slate-400">
                  {isSelectedInTab
                    ? activeTab === "mastered"
                      ? isEn
                        ? "★ Mastered"
                        : "★ 잘 앎 선택됨"
                      : isEn
                        ? "✓ Played"
                        : "✓ 해봄 선택됨"
                    : otherTier
                      ? isEn
                        ? `In "${otherTier === "mastered" ? "Mastered" : "Played"}"`
                        : `(${otherTier === "mastered" ? "잘 앎" : "해봄"}에 등록됨)`
                      : isEn
                        ? "Click to add"
                        : "클릭하여 추가"}
                </div>
              </button>
            );
          })}
        </div>

        {/* BGG / BG Stats File Uploader */}
        <div className="mt-4 rounded-xl border border-dashed border-slate-700 bg-slate-950 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs text-slate-300">
              <FileSpreadsheet className="h-4 w-4 text-emerald-400" />
              <span>
                {isEn
                  ? "Upload BGG Collection CSV / BG Stats Export (.csv, .json)"
                  : "BGG Collection CSV / BG Stats Export (.csv, .json) 업로드"}
              </span>
            </div>
            <div className="flex gap-2">
              <input
                ref={fileInputRef}
                type="file"
                accept=".csv,.json,text/csv,application/json"
                className="hidden"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) void handleFile(file);
                }}
              />
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex items-center gap-1 rounded-lg bg-slate-800 px-3 py-1.5 text-xs text-slate-100 hover:bg-slate-700"
              >
                <Upload className="h-3.5 w-3.5" /> {isEn ? "Choose File" : "파일 선택"}
              </button>
              <button
                type="button"
                onClick={() => void importSampleCsv()}
                className="rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-xs text-emerald-200 hover:bg-emerald-500/25"
              >
                {isEn ? "Sample BGG CSV" : "샘플 BGG CSV 테스트"}
              </button>
            </div>
          </div>

          {importError ? <p className="mt-2 text-xs text-rose-300">{importError}</p> : null}

          {lastImport ? (
            <div className="mt-2 rounded-lg bg-slate-900 px-3 py-2 text-xs text-slate-300">
              {isEn ? "Format:" : "형식:"}{" "}
              <span className="text-amber-300">{lastImport.format}</span> ·{" "}
              {isEn ? "Matched" : "매칭"}{" "}
              <span className="text-emerald-300">
                {lastImport.matchedCount}
                {isEn ? "" : "건"}
              </span>{" "}
              / {isEn ? "Unmatched" : "미매칭"} {lastImport.unmatchedCount}
              {isEn ? "" : "건"}
              {lastImport.warnings.length > 0 ? ` (${lastImport.warnings.join(", ")})` : ""}
            </div>
          ) : null}
        </div>

        <div className="mt-4 flex items-center justify-between text-xs text-slate-400">
          <span>
            {isEn
              ? `Saved experienced games: ${playerProfile.length} (IndexedDB auto-saved)`
              : `현재 등록된 경험 게임: ${playerProfile.length}종 (IndexedDB 자동 저장)`}
          </span>
          <button
            type="button"
            onClick={clearProfile}
            className="inline-flex items-center gap-1 text-rose-400 hover:text-rose-300"
          >
            <Trash2 className="h-3.5 w-3.5" /> {isEn ? "Clear Profile" : "프로필 초기화"}
          </button>
        </div>
      </div>
    </div>
  );
}
