"use client";

import React from "react";
import { ArrowRight, CheckCircle2, Coins, MessageSquare, RotateCcw, Trophy, Wrench } from "lucide-react";

import type {
  AsymmetryLevel,
  FactionSpec,
  Locale,
  PlayerAidCard,
} from "@/types/recipe";

const ASYMMETRY_LABELS: Record<AsymmetryLevel, { ko: string; en: string }> = {
  symmetric: { ko: "대칭", en: "Symmetric" },
  variable_powers: { ko: "약한 비대칭", en: "Variable Powers" },
  asymmetric: { ko: "강한 비대칭", en: "Asymmetric" },
};

interface PlayerAidPanelProps {
  gameTitle: string;
  playerCount: number;
  playerAid: PlayerAidCard | null | undefined;
  asymmetryLevel?: AsymmetryLevel;
  factions?: FactionSpec[];
  selectedFactionId?: string | null;
  onSelectFaction?: (factionId: string) => void;
  locale: Locale;
  onStartFullTutorial: () => void;
  onStartSetupOnly: () => void;
  onOpenQa: () => void;
}

export function PlayerAidPanel({
  gameTitle,
  playerCount,
  playerAid,
  asymmetryLevel = "symmetric",
  factions = [],
  selectedFactionId = null,
  onSelectFaction,
  locale,
  onStartFullTutorial,
  onStartSetupOnly,
  onOpenQa,
}: PlayerAidPanelProps) {
  const isEn = locale === "en";
  const activeFaction =
    factions.find((f) => f.faction_id === selectedFactionId) ?? factions[0] ?? null;
  const activeFactionAid = activeFaction
    ? playerAid?.faction_aids?.find((a) => a.faction_id === activeFaction.faction_id) ?? null
    : null;
  const isStrongAsymmetric = asymmetryLevel === "asymmetric" && activeFaction !== null;
  const checklist =
    isEn && playerAid?.turn_checklist_en && playerAid.turn_checklist_en.length > 0
      ? playerAid.turn_checklist_en
      : (playerAid?.turn_checklist ?? []);
  const goalText =
    isEn && playerAid?.goal_and_scoring_en
      ? playerAid.goal_and_scoring_en
      : (playerAid?.goal_and_scoring ?? "");
  const resources = playerAid?.resource_economy ?? [];

  const factionCard = activeFaction ? (
    <div className="mt-4 rounded-xl border border-amber-500/35 bg-slate-900/80 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="text-xs font-bold text-amber-300">
            {isEn ? "My Faction Reference" : "내 세력 · 종족 참고"}
          </span>
          <span className="rounded-full border border-slate-700 bg-slate-950 px-2 py-0.5 text-[10px] font-medium text-slate-300">
            {isEn ? ASYMMETRY_LABELS[asymmetryLevel].en : ASYMMETRY_LABELS[asymmetryLevel].ko}
          </span>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {factions.map((fac) => {
            const selected = activeFaction.faction_id === fac.faction_id;
            const facName = isEn && fac.name_en ? fac.name_en : fac.name;
            return (
              <button
                key={fac.faction_id}
                type="button"
                aria-pressed={selected}
                onClick={() => onSelectFaction?.(fac.faction_id)}
                className={`rounded-full border px-2.5 py-1 text-xs font-semibold transition ${
                  selected
                    ? "border-amber-400 bg-amber-500/20 text-amber-200"
                    : "border-slate-700 bg-slate-950 text-slate-300 hover:border-slate-500"
                }`}
              >
                {facName}
              </button>
            );
          })}
        </div>
      </div>
      <div className="mt-3 space-y-2 text-xs text-slate-200">
        {(activeFaction.ability || activeFaction.summary) && (
          <p className="rounded-lg border border-slate-800 bg-slate-950/80 p-2.5 leading-relaxed">
            {isEn
              ? (activeFaction.ability_en ?? activeFaction.summary_en ?? activeFaction.ability ?? activeFaction.summary)
              : (activeFaction.ability ?? activeFaction.summary)}
          </p>
        )}
        {(activeFaction.starting_differences?.length ?? 0) > 0 && (
          <div>
            <div className="mb-1 text-[11px] font-semibold text-emerald-300">
              {isEn ? "Setup Differences" : "초기 세팅 차이"}
            </div>
            <ul className="space-y-1 text-slate-300">
              {activeFaction.starting_differences?.map((n, idx) => (
                <li key={idx}>• {isEn && n.text_en ? n.text_en : n.text}</li>
              ))}
            </ul>
          </div>
        )}
        {(activeFaction.score_sources?.length ?? 0) > 0 && (
          <div>
            <div className="mb-1 text-[11px] font-semibold text-amber-300">
              {isEn ? "Scoring Focus" : "주요 승점 원천"}
            </div>
            <ul className="space-y-1 text-slate-300">
              {activeFaction.score_sources?.map((n, idx) => (
                <li key={idx}>• {isEn && n.text_en ? n.text_en : n.text}</li>
              ))}
            </ul>
          </div>
        )}
        {activeFactionAid && (
          <div className="space-y-2 border-t border-slate-800 pt-2">
            {(isEn && activeFactionAid.turn_checklist_en?.length
              ? activeFactionAid.turn_checklist_en
              : activeFactionAid.turn_checklist ?? []
            ).map((stepLine, idx) => (
              <div key={idx} className="rounded bg-slate-950/75 px-2.5 py-1.5 text-slate-200">
                {stepLine}
              </div>
            ))}
            {(activeFactionAid.scoring || activeFactionAid.scoring_en) && (
              <p className="text-slate-300">
                {isEn && activeFactionAid.scoring_en
                  ? activeFactionAid.scoring_en
                  : activeFactionAid.scoring}
              </p>
            )}
          </div>
        )}
      </div>
    </div>
  ) : null;

  return (
    <section
      aria-label={isEn ? "Player Aid Summary" : "플레이 요약 정리"}
      className="mt-2 scroll-mt-24 rounded-2xl border border-amber-500/35 bg-gradient-to-b from-slate-900 via-slate-950 to-slate-950 p-5 shadow-2xl sm:p-6"
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-800 pb-4">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-400/30 bg-amber-500/10 px-2.5 py-0.5 text-[11px] font-semibold text-amber-300">
            <Trophy className="h-3.5 w-3.5" />
            {isEn
              ? `Final Cheat Sheet · ${playerCount}P`
              : `플레이 직전 총정리 · ${playerCount}인`}
          </span>
          <h2 className="mt-2 text-lg font-bold text-slate-50 sm:text-xl">
            {isEn ? `${gameTitle} — Player Aid` : `${gameTitle} — 한눈에 보는 플레이 요약`}
          </h2>
          <p className="mt-0.5 text-xs text-slate-400">
            {isEn
              ? "Keep this screen handy during your first round: turn sequence, scoring goal, and resource sources/sinks."
              : "첫 라운드에 바로 참고할 수 있도록 내 턴 할 일, 게임 목표(승점), 중요 자원 수급·사용처를 정리했습니다."}
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={onStartSetupOnly}
            className="inline-flex items-center gap-1 rounded-xl border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
          >
            <Wrench className="h-3.5 w-3.5 text-emerald-400" />
            {isEn ? "Review Setup" : "세팅 다시 보기"}
          </button>
          <button
            type="button"
            onClick={onStartFullTutorial}
            className="inline-flex items-center gap-1 rounded-xl border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
          >
            <RotateCcw className="h-3.5 w-3.5 text-sky-400" />
            {isEn ? "Restart Rules" : "룰 설명 처음으로"}
          </button>
          <button
            type="button"
            onClick={onOpenQa}
            className="inline-flex items-center gap-1 rounded-xl bg-amber-500 px-3 py-1.5 text-xs font-bold text-slate-950 hover:bg-amber-400"
          >
            <MessageSquare className="h-3.5 w-3.5" />
            {isEn ? "Ask Q&A" : "궁금한 룰 질문"}
          </button>
        </div>
      </div>

      {isStrongAsymmetric ? factionCard : null}

      {isStrongAsymmetric ? (
        <details className="mt-4 rounded-xl border border-slate-800 bg-slate-900/50 p-3">
          <summary className="cursor-pointer text-xs font-semibold text-slate-300">
            {isEn ? "Common Rules & Shared Flow" : "공통 규칙 보기"}
          </summary>
          <div className="mt-3 grid grid-cols-1 gap-4 lg:grid-cols-2">
            {/* 1. Turn Checklist */}
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-emerald-300">
                <CheckCircle2 className="h-4 w-4" />
                {isEn ? "1. What to Do on Your Turn" : "1. 내 턴에 해야 할 일"}
              </div>
              {checklist.length > 0 ? (
                <ul className="space-y-2 text-xs leading-relaxed text-slate-200 sm:text-sm">
                  {checklist.map((item, idx) => (
                    <li
                      key={idx}
                      className="rounded-lg border border-slate-800/80 bg-slate-950/80 px-3 py-2"
                    >
                      {item}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-xs text-slate-400">
                  {isEn
                    ? "Follow the round flow steps in Chapter 4."
                    : "4. 라운드 진행 챕터 순서를 참고하세요."}
                </p>
              )}
            </div>

            {/* 2. Goal & Scoring */}
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-amber-300">
                <Trophy className="h-4 w-4" />
                {isEn ? "2. Game Goal & Victory Points" : "2. 게임 목표 & 점수 원천"}
              </div>
              <p className="rounded-lg border border-slate-800/80 bg-slate-950/80 p-3.5 text-xs leading-relaxed text-slate-100 sm:text-sm">
                {goalText ||
                  (isEn
                    ? "Score the highest victory points when end-game triggers."
                    : "종료 조건 달성 후 최다 승점을 획득하세요.")}
              </p>
            </div>
          </div>
        </details>
      ) : (
        <div className="mt-5 grid grid-cols-1 gap-4 lg:grid-cols-2">
          {/* 1. Turn Checklist */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-emerald-300">
              <CheckCircle2 className="h-4 w-4" />
              {isEn ? "1. What to Do on Your Turn" : "1. 내 턴에 해야 할 일"}
            </div>
            {checklist.length > 0 ? (
              <ul className="space-y-2 text-xs leading-relaxed text-slate-200 sm:text-sm">
                {checklist.map((item, idx) => (
                  <li
                    key={idx}
                    className="rounded-lg border border-slate-800/80 bg-slate-950/80 px-3 py-2"
                  >
                    {item}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-xs text-slate-400">
                {isEn
                  ? "Follow the round flow steps in Chapter 4."
                  : "4. 라운드 진행 챕터 순서를 참고하세요."}
              </p>
            )}
          </div>

          {/* 2. Goal & Scoring */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-amber-300">
              <Trophy className="h-4 w-4" />
              {isEn ? "2. Game Goal & Victory Points" : "2. 게임 목표 & 점수 원천"}
            </div>
            <p className="rounded-lg border border-slate-800/80 bg-slate-950/80 p-3.5 text-xs leading-relaxed text-slate-100 sm:text-sm">
              {goalText ||
                (isEn
                  ? "Score the highest victory points when end-game triggers."
                  : "종료 조건 달성 후 최다 승점을 획득하세요.")}
            </p>
          </div>
        </div>
      )}

      {!isStrongAsymmetric ? factionCard : null}

      {/* 3. Resource Economy Matrix */}
      <div className="mt-4 rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-sky-300">
          <Coins className="h-4 w-4" />
          {isEn
            ? "3. Key Resources: Where to Gain vs. Where to Spend"
            : "3. 중요 자원 수급처 · 사용처 총정리"}
        </div>
        {resources.length > 0 ? (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {resources.map((item, idx) => {
              const name = isEn && item.resource_en ? item.resource_en : item.resource;
              const sources =
                isEn && item.sources_en && item.sources_en.length > 0
                  ? item.sources_en
                  : item.sources;
              const sinks =
                isEn && item.sinks_en && item.sinks_en.length > 0 ? item.sinks_en : item.sinks;
              return (
                <div
                  key={`${name}-${idx}`}
                  className="rounded-xl border border-slate-800 bg-slate-950/90 p-3.5"
                >
                  <div className="text-xs font-bold text-slate-100 sm:text-sm">{name}</div>
                  <div className="mt-2.5 grid grid-cols-1 gap-2 sm:grid-cols-2">
                    <div className="rounded-lg bg-emerald-950/35 p-2.5 ring-1 ring-emerald-500/20">
                      <div className="mb-1 text-[11px] font-semibold text-emerald-300">
                        {isEn ? "Sources (Gain)" : "수급처 (얻는 곳)"}
                      </div>
                      <ul className="space-y-1 text-xs text-slate-200">
                        {sources.map((src, sIdx) => (
                          <li key={sIdx} className="flex items-start gap-1">
                            <span className="mt-0.5 text-emerald-400">+</span>
                            <span>{src}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                    <div className="rounded-lg bg-amber-950/30 p-2.5 ring-1 ring-amber-500/20">
                      <div className="mb-1 text-[11px] font-semibold text-amber-300">
                        {isEn ? "Sinks (Spend)" : "사용처 (쓰는 곳)"}
                      </div>
                      <ul className="space-y-1 text-xs text-slate-200">
                        {sinks.map((snk, kIdx) => (
                          <li key={kIdx} className="flex items-start gap-1">
                            <ArrowRight className="mt-0.5 h-3 w-3 shrink-0 text-amber-400" />
                            <span>{snk}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <p className="text-xs text-slate-400">
            {isEn
              ? "No resource economy matrix registered yet."
              : "등록된 자원 수급·사용처 요약이 없습니다."}
          </p>
        )}
      </div>
    </section>
  );
}
