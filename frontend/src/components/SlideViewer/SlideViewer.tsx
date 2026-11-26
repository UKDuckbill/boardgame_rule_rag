"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  BookOpen,
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  Compass,
  Maximize2,
  MessageSquare,
  Minimize2,
  Subtitles,
  Users,
  WifiOff,
  Wrench,
} from "lucide-react";

import { AiDisclosureBadge } from "@/components/AiDisclosureBadge";
import { CardAnatomy } from "@/components/CanvasOverlay/CardAnatomy";
import { TabletopStage } from "@/components/CanvasOverlay/TabletopStage";
import { TrackKit } from "@/components/CanvasOverlay/TrackKit";
import { PlayerAidPanel } from "@/components/SlideViewer/PlayerAidPanel";
import { useAssistant } from "@/context/AssistantContext";
import { type GuideMode, useGuideSession } from "@/context/GuideSessionStore";
import type { UseByodPdfReturn } from "@/hooks/useByodPdf";
import { fetchSlideAnchors } from "@/lib/api";
import { formatPlayersCount, pickText } from "@/lib/i18n";
import { skillLabel, t } from "@/lib/messages";
import type { SlideAnchorItem } from "@/types/qa";
import type { GameRecipe, GameSummary, SlideStep } from "@/types/recipe";

interface SlideViewerProps {
  recipe: GameRecipe;
  allGames: GameSummary[];
  fromOfflineCache: boolean;
  pdfController?: UseByodPdfReturn;
  onChangePlayerCount: (count: number) => void;
  onOpenQa: () => void;
  onOpenOnboarding?: () => void;
}

interface FlatStepItem {
  chapterId: string;
  chapterIndex: number;
  chapterTitle: string;
  step: SlideStep;
}

const CHAPTER_ORDER = [
  "overview",
  "setup",
  "core_concepts",
  "round_flow",
  "core_actions",
  "end_game",
] as const;

export function SlideViewer({
  recipe,
  allGames,
  fromOfflineCache,
  pdfController,
  onChangePlayerCount,
  onOpenQa,
  onOpenOnboarding,
}: SlideViewerProps) {
  const {
    player_count,
    expansion_ids,
    density_mode,
    locale,
    player_profile,
    setCurrentSlideContext,
    setDensityMode,
    togglePlayedGame,
  } = useAssistant();
  const isEn = locale === "en";
  const { state: session, update: updateSession } = useGuideSession(recipe.game_id);
  const { guideMode, expansionMode, activeStepId, isLandscapeFullscreen, hiddenAnchorIds, flaggedAnchorIds } = session;

  const visibleChapters = useMemo(() => {
    let base =
      guideMode === "setup"
        ? recipe.chapters.filter((chapter) => chapter.chapter_id === "setup")
        : recipe.chapters;
    if (expansion_ids.length > 0 && expansionMode === "delta") {
      // Delta mode prioritizes setup & core rules where player counts/expansions change behavior
      const filtered = base.map((ch) => {
        const expSteps = ch.steps.filter(
          (st) =>
            (st.player_counts && st.player_counts.length > 0) ||
            st.linked_node_ids.some((id) => expansion_ids.some((e) => id.includes(e))),
        );
        return expSteps.length > 0 ? { ...ch, steps: expSteps } : ch;
      });
      base = filtered;
    }
    return base;
  }, [recipe.chapters, guideMode, expansion_ids, expansionMode]);

  const flatSteps = useMemo<FlatStepItem[]>(() => {
    const items: FlatStepItem[] = [];
    visibleChapters.forEach((chapter, chapterIndex) => {
      const localizedChapterTitle = pickText(chapter.title, chapter.title_en, locale);
      chapter.steps.forEach((step) => {
        items.push({
          chapterId: chapter.chapter_id,
          chapterIndex,
          chapterTitle: localizedChapterTitle,
          step,
        });
      });
    });
    return items;
  }, [visibleChapters, locale]);

  const activeIndex = useMemo(() => {
    if (flatSteps.length === 0) return 0;
    const found = activeStepId
      ? flatSteps.findIndex((item) => item.step.step_id === activeStepId)
      : -1;
    return found !== -1 ? found : 0;
  }, [flatSteps, activeStepId]);

  const setActiveIndex = useCallback(
    (nextOrUpdater: number | ((prev: number) => number)) => {
      const nextIdx =
        typeof nextOrUpdater === "function" ? nextOrUpdater(activeIndex) : nextOrUpdater;
      const clamped = Math.max(0, Math.min(flatSteps.length - 1, nextIdx));
      const targetStep = flatSteps[clamped];
      if (targetStep) {
        updateSession({ activeStepId: targetStep.step.step_id });
      }
    },
    [activeIndex, flatSteps, updateSession],
  );

  const handleSelectGuideMode = (nextMode: GuideMode, jumpChapterId?: string) => {
    if (nextMode === "setup") {
      const firstSetup = recipe.chapters.find((ch) => ch.chapter_id === "setup")?.steps[0];
      updateSession({
        guideMode: nextMode,
        activeStepId: firstSetup?.step_id ?? "",
      });
      return;
    }
    if (nextMode === "full" && jumpChapterId) {
      const targetStep = recipe.chapters.find((ch) => ch.chapter_id === jumpChapterId)?.steps[0];
      updateSession({
        guideMode: nextMode,
        activeStepId: targetStep?.step_id ?? "",
      });
      return;
    }
    if (nextMode === "full") {
      const firstStep = recipe.chapters[0]?.steps[0];
      updateSession({
        guideMode: nextMode,
        activeStepId: firstStep?.step_id ?? "",
      });
      return;
    }
    updateSession({ guideMode: nextMode });
  };

  const currentItem = flatSteps[activeIndex] ?? flatSteps[0];

  useEffect(() => {
    if (currentItem) {
      if (activeStepId !== currentItem.step.step_id) {
        updateSession({ activeStepId: currentItem.step.step_id });
      }
      setCurrentSlideContext(currentItem.step.step_id, currentItem.step.linked_node_ids ?? []);
    }
  }, [currentItem, activeStepId, updateSession, setCurrentSlideContext]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;
      if (e.key === "ArrowRight") {
        setActiveIndex((idx) => idx + 1);
      } else if (e.key === "ArrowLeft") {
        setActiveIndex((idx) => idx - 1);
      } else if (e.key === "Escape" && isLandscapeFullscreen) {
        updateSession({ isLandscapeFullscreen: false });
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [setActiveIndex, isLandscapeFullscreen, updateSession]);

  const otherGames = useMemo(
    () => allGames.filter((g) => g.game_id !== recipe.game_id),
    [allGames, recipe.game_id],
  );

  const allRecipeNodeIds = useMemo(() => {
    const ids = new Set<string>();
    for (const ch of recipe.chapters) {
      for (const st of ch.steps) {
        for (const nid of st.linked_node_ids ?? []) {
          ids.add(nid);
        }
      }
    }
    return Array.from(ids);
  }, [recipe]);

  const [anchorsByNode, setAnchorsByNode] = useState<Record<string, SlideAnchorItem>>({});

  useEffect(() => {
    let active = true;
    if (player_profile.length === 0 || allRecipeNodeIds.length === 0) {
      setAnchorsByNode({});
      return () => {
        active = false;
      };
    }
    void fetchSlideAnchors({
      game_id: recipe.game_id,
      node_ids: allRecipeNodeIds,
      player_profile,
      locale,
    }).then((res) => {
      if (active) setAnchorsByNode(res);
    });
    return () => {
      active = false;
    };
  }, [recipe.game_id, allRecipeNodeIds, player_profile, locale]);

  const activeAnchors = useMemo<SlideAnchorItem[]>(() => {
    if (!currentItem) return [];
    const hiddenSet = new Set(hiddenAnchorIds);
    const seen = new Set<string>();
    const list: SlideAnchorItem[] = [];
    for (const nid of currentItem.step.linked_node_ids ?? []) {
      const match = anchorsByNode[nid];
      if (!match || hiddenSet.has(match.anchor_game_id)) continue;
      const dedupeKey = `${match.anchor_game_id}:${match.anchor_node_id}:${match.delta_note ?? ""}`;
      if (seen.has(dedupeKey)) continue;
      seen.add(dedupeKey);
      list.push(match);
    }
    return list.sort((a, b) => b.similarity - a.similarity).slice(0, 2);
  }, [currentItem, anchorsByNode, hiddenAnchorIds]);

  const activeLayout = useMemo(() => {
    const layouts = recipe.component_layouts;
    if (!layouts || !currentItem) return null;
    for (const ref of currentItem.step.overlay_refs) {
      if (layouts[ref.ref_id]) return layouts[ref.ref_id];
      if (layouts[ref.component_id]) return layouts[ref.component_id];
    }
    return null;
  }, [recipe.component_layouts, currentItem]);

  const activeTrack = useMemo(() => {
    const tracks = recipe.tracks;
    if (!tracks?.length) return null;
    return tracks[0];
  }, [recipe.tracks]);

  const activeStepsOnly = useMemo(() => flatSteps.map((item) => item.step), [flatSteps]);

  if (!currentItem || !pdfController) {
    return (
      <div className="rounded-2xl border border-slate-800 bg-slate-900 p-8 text-center text-sm text-slate-400">
        {isEn
          ? "No slides available for the selected player count."
          : "선택한 인원수에 해당하는 슬라이드가 없습니다."}
      </div>
    );
  }

  const subtitleText =
    density_mode === "dense"
      ? pickText(currentItem.step.subtitle_dense, currentItem.step.subtitle_dense_en, locale)
      : pickText(currentItem.step.subtitle_concise, currentItem.step.subtitle_concise_en, locale);
  const progressPercent = Math.round(((activeIndex + 1) / Math.max(1, flatSteps.length)) * 100);
  const mainGameTitle = isEn ? recipe.title_en : recipe.title_ko;
  const secondaryGameTitle = isEn ? recipe.title_ko : recipe.title_en;
  const taglineText = pickText(recipe.tagline_ko, recipe.tagline_en, locale);

  const currentChapterIdx = Math.max(
    0,
    CHAPTER_ORDER.indexOf(currentItem.chapterId as (typeof CHAPTER_ORDER)[number]),
  );

  // Fullscreen Landscape Mode (14-16: available to ALL users, preserves chapter/step/Q&A seamlessly)
  if (isLandscapeFullscreen) {
    return (
      <div
        role="region"
        aria-label={t(locale, "guide.landscape")}
        className="fixed inset-0 z-40 flex flex-col bg-gradient-to-b from-[#22342B] via-[#16231D] to-[#101914] text-[#F4F2EE]"
      >
        <header className="flex items-center gap-3 bg-gradient-to-b from-black/60 to-transparent px-3 py-2">
          <button
            type="button"
            onClick={() => updateSession({ isLandscapeFullscreen: false })}
            aria-label={t(locale, "guide.portrait")}
            className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-black/35 text-[#E4E6EA] hover:bg-black/55"
          >
            <Minimize2 className="h-5 w-5" />
          </button>
          <span className="truncate text-sm font-bold">{mainGameTitle}</span>
          <nav aria-label="chapter-progress" className="grid w-48 grid-cols-6 gap-1 sm:w-64">
            {CHAPTER_ORDER.map((chId, idx) => (
              <span
                key={chId}
                className={`h-[3px] rounded-full ${
                  idx <= currentChapterIdx ? "bg-[#F2B33D]" : "bg-white/25"
                }`}
              />
            ))}
          </nav>
          <span className="hidden truncate text-xs text-[#CFE0D6] sm:inline">
            {currentItem.chapterTitle} · {pickText(currentItem.step.title, currentItem.step.title_en, locale)}
          </span>
          <span className="flex-1" />
          <button
            type="button"
            onClick={onOpenQa}
            aria-label={t(locale, "guide.askScene")}
            className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-black/35 text-[#F4F2EE] hover:bg-[#F2B33D] hover:text-[#1A1406]"
          >
            <MessageSquare className="h-5 w-5" />
          </button>
        </header>

        <div className="relative flex-1 overflow-hidden px-14 pb-20 pt-2">
          <button
            type="button"
            disabled={activeIndex === 0}
            onClick={() => setActiveIndex((idx) => idx - 1)}
            aria-label={isEn ? "Previous" : "이전"}
            className="absolute left-2 top-1/2 z-10 flex h-16 w-12 -translate-y-1/2 items-center justify-center rounded-[14px] bg-black/35 text-[#F4F2EE] disabled:opacity-35"
          >
            <ChevronLeft className="h-6 w-6" />
          </button>

          <div className="mx-auto h-full max-w-5xl overflow-y-auto">
            <TabletopStage
              gameTitle={mainGameTitle}
              chapterTitle={currentItem.chapterTitle}
              steps={activeStepsOnly}
              activeIndex={activeIndex}
              playerCount={player_count}
              officialPdf={recipe.official_pdf}
              pdfController={pdfController}
            />
          </div>

          <button
            type="button"
            disabled={activeIndex >= flatSteps.length - 1}
            onClick={() => setActiveIndex((idx) => idx + 1)}
            aria-label={isEn ? "Next" : "다음"}
            className="absolute right-2 top-1/2 z-10 flex h-16 w-12 -translate-y-1/2 items-center justify-center rounded-[14px] bg-[#F2B33D]/90 text-[#1A1406] disabled:opacity-35"
          >
            <ChevronRight className="h-6 w-6" />
          </button>
        </div>

        <footer className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/85 via-black/65 to-transparent px-5 pb-4 pt-6">
          <p className="mx-auto max-w-4xl text-sm font-semibold leading-relaxed text-[#F4F2EE] sm:text-base">
            {subtitleText}
          </p>
        </footer>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-3.5">
      {/* 6-Chapter Yellow Progress Track (Screens 07-09) */}
      <nav aria-label="6-chapter-progress" className="grid grid-cols-6 gap-1 px-1">
        {CHAPTER_ORDER.map((chId, idx) => (
          <span
            key={chId}
            className={`h-1 rounded-full transition-colors ${
              idx <= currentChapterIdx ? "bg-[#F2B33D]" : "bg-[#3A3D44]"
            }`}
          />
        ))}
      </nav>

      {/* Sticky Top Command Bar */}
      <div className="sticky top-2 z-20 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-800/90 bg-slate-900/95 p-3.5 shadow-xl backdrop-blur">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-lg font-bold tracking-tight text-slate-50 sm:text-xl">
              {mainGameTitle}
            </h1>
            <span className="hidden text-xs text-slate-400 sm:inline">{secondaryGameTitle}</span>
            <AiDisclosureBadge compact />
            {fromOfflineCache ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-slate-800 px-2 py-0.5 text-[11px] text-slate-300">
                <WifiOff className="h-3 w-3 text-amber-400" />
                {isEn ? "Offline Cache" : "오프라인 캐시"}
              </span>
            ) : null}
          </div>
          <p className="mt-0.5 line-clamp-1 text-xs text-slate-400">{taglineText}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* Player Count Selector */}
          <div className="inline-flex items-center gap-1 rounded-xl border border-slate-700 bg-slate-950 p-1">
            <Users className="ml-1.5 h-3.5 w-3.5 text-slate-400" />
            {recipe.supported_player_counts.map((cnt) => (
              <button
                key={cnt}
                type="button"
                onClick={() => onChangePlayerCount(cnt)}
                className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition ${
                  player_count === cnt
                    ? "bg-amber-500 text-slate-950 shadow"
                    : "text-slate-300 hover:bg-slate-800"
                }`}
              >
                {formatPlayersCount(cnt, locale)}
              </button>
            ))}
          </div>

          {/* Subtitle Density Toggle */}
          <div className="inline-flex items-center rounded-xl border border-slate-700 bg-slate-950 p-1">
            <button
              type="button"
              onClick={() => setDensityMode("dense")}
              className={`rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                density_mode === "dense"
                  ? "bg-sky-500 text-slate-950"
                  : "text-slate-300 hover:bg-slate-800"
              }`}
            >
              {isEn ? "Detailed" : "꼼꼼하게"}
            </button>
            <button
              type="button"
              onClick={() => setDensityMode("concise")}
              className={`rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                density_mode === "concise"
                  ? "bg-sky-500 text-slate-950"
                  : "text-slate-300 hover:bg-slate-800"
              }`}
            >
              {isEn ? "Quick Summary" : "핵심만 빠르게"}
            </button>
          </div>

          <button
            type="button"
            onClick={() => updateSession({ isLandscapeFullscreen: true })}
            aria-label={t(locale, "guide.landscape")}
            className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-xl border border-slate-700 bg-slate-950 px-2.5 text-xs text-slate-200 hover:border-[#F2B33D] hover:text-[#F2B33D]"
          >
            <Maximize2 className="h-4 w-4" />
          </button>

          <button
            type="button"
            onClick={onOpenQa}
            className="inline-flex min-h-[44px] items-center gap-1.5 rounded-xl bg-amber-500 px-3.5 py-2 text-xs font-bold text-slate-950 shadow-lg shadow-amber-500/20 hover:bg-amber-400"
          >
            <MessageSquare className="h-3.5 w-3.5" />
            {isEn ? "Ask Slide Q&A" : "현재 슬라이드 Q&A"}
          </button>
        </div>
      </div>

      {/* Quick Anchor Profile Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-800/80 bg-slate-900/50 px-3.5 py-2 text-xs">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="inline-flex items-center gap-1 font-medium text-sky-300">
            <Compass className="h-3.5 w-3.5" />
            {isEn ? "Known Games (Anchors):" : "아는 게임(비유 앵커):"}
          </span>
          {otherGames.map((g) => {
            const matched = player_profile.find((p) => p.game_id === g.game_id);
            const isMastered = matched?.skill_level === "mastered";
            const isPlayed = matched?.skill_level === "played";
            const chipTitle = isEn ? g.title_en : g.title_ko;
            return (
              <button
                key={g.game_id}
                type="button"
                onClick={() => togglePlayedGame(g.game_id, chipTitle, "mastered")}
                className={`rounded-full border px-2.5 py-0.5 text-[11px] transition ${
                  isMastered
                    ? "border-sky-400 bg-sky-500/20 text-sky-200"
                    : isPlayed
                      ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-200"
                      : "border-slate-700 bg-slate-950 text-slate-400 hover:text-slate-200"
                }`}
              >
                {isMastered ? "★ " : isPlayed ? "○ " : "+ "}
                {chipTitle}
                {isPlayed ? ` (${skillLabel("played", locale)})` : ""}
              </button>
            );
          })}
        </div>
        {onOpenOnboarding ? (
          <button
            type="button"
            onClick={onOpenOnboarding}
            className="rounded-lg border border-sky-500/40 bg-sky-500/10 px-2.5 py-1 text-[11px] font-medium text-sky-200 hover:bg-sky-500/20"
          >
            {isEn ? "CSV / BG Stats Import" : "CSV / BG Stats 온보딩"}
          </button>
        ) : null}
      </div>

      {/* Purpose Mode Prompt Bar: Setup Quick-Start vs Full Tutorial vs Final Player Aid */}
      <div
        aria-label={isEn ? "Explanation mode selector" : "설명 목적 선택"}
        className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-slate-800 bg-slate-900/75 px-3.5 py-2.5 text-xs"
      >
        <span className="font-medium text-slate-300">
          {isEn
            ? "What do you need right now?"
            : "지금 어떤 설명이 필요하신가요? (목적에 따라 다르게 안내합니다)"}
        </span>
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => handleSelectGuideMode("setup")}
            className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 font-semibold transition ${
              guideMode === "setup"
                ? "bg-emerald-500 text-slate-950 shadow"
                : "border border-slate-700 bg-slate-950 text-slate-300 hover:border-emerald-500/50"
            }`}
          >
            <Wrench className="h-3.5 w-3.5" />
            {isEn ? "Real Play Setup Only" : "실제 플레이 세팅"}
          </button>
          <button
            type="button"
            onClick={() => handleSelectGuideMode("full")}
            className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 font-semibold transition ${
              guideMode === "full"
                ? "bg-amber-500 text-slate-950 shadow"
                : "border border-slate-700 bg-slate-950 text-slate-300 hover:border-amber-500/50"
            }`}
          >
            <BookOpen className="h-3.5 w-3.5" />
            {isEn ? "Full Rule Tutorial" : "전체 룰 설명"}
          </button>
          <button
            type="button"
            onClick={() => handleSelectGuideMode("summary")}
            className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 font-semibold transition ${
              guideMode === "summary"
                ? "bg-sky-500 text-slate-950 shadow"
                : "border border-slate-700 bg-slate-950 text-slate-300 hover:border-sky-500/50"
            }`}
          >
            <ClipboardList className="h-3.5 w-3.5" />
            {isEn ? "Player Aid Summary" : "플레이 요약표"}
          </button>
        </div>
      </div>

      {guideMode === "summary" ? (
        <PlayerAidPanel
          gameTitle={mainGameTitle}
          playerCount={player_count}
          playerAid={recipe.player_aid}
          locale={locale}
          onStartSetupOnly={() => handleSelectGuideMode("setup")}
          onStartFullTutorial={() => handleSelectGuideMode("full")}
          onOpenQa={onOpenQa}
        />
      ) : (
        <>
          {/* Mobile Horizontal Step Pill Strip */}
          <div className="flex gap-1.5 overflow-x-auto pb-1 lg:hidden">
            {flatSteps.map((item, idx) => (
              <button
                key={item.step.step_id}
                type="button"
                onClick={() => setActiveIndex(idx)}
                className={`shrink-0 rounded-full px-3 py-1.5 text-xs font-medium transition ${
                  idx === activeIndex
                    ? "bg-amber-500 text-slate-950"
                    : "border border-slate-800 bg-slate-900 text-slate-300"
                }`}
              >
                {idx + 1}. {pickText(item.step.title, item.step.title_en, locale)}
              </button>
            ))}
          </div>

          {/* Main Studio Layout: Left TOC (Desktop) + Center Hero Stage & Subtitle Deck */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <nav className="hidden rounded-2xl border border-slate-800 bg-slate-900/70 p-3.5 lg:col-span-3 lg:block">
              <div className="mb-2 flex items-center justify-between px-2">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  {guideMode === "setup"
                    ? isEn
                      ? "Setup Checklist"
                      : "실제 플레이 세팅 순서"
                    : isEn
                      ? "6 Standard Chapters"
                      : "6대 표준 챕터"}
                </span>
                <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] text-amber-300">
                  {formatPlayersCount(player_count, locale)}
                </span>
              </div>
              <div className="mb-3 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                <div
                  className="h-full bg-amber-500 transition-all duration-300"
                  style={{ width: `${progressPercent}%` }}
                />
              </div>
              <div className="space-y-2.5">
                {visibleChapters.map((chapter) => (
                  <div key={chapter.chapter_id} className="space-y-1">
                    <div className="px-2 text-xs font-semibold text-slate-200">
                      {pickText(chapter.title, chapter.title_en, locale)}
                    </div>
                    {chapter.steps.map((step) => {
                      const stepIdx = flatSteps.findIndex(
                        (item) => item.step.step_id === step.step_id,
                      );
                      const isCurrent = stepIdx === activeIndex;
                      return (
                        <button
                          key={step.step_id}
                          type="button"
                          onClick={() => setActiveIndex(stepIdx)}
                          className={`flex w-full items-center justify-between rounded-xl px-2.5 py-2 text-left text-xs transition ${
                            isCurrent
                              ? "bg-amber-500/20 font-semibold text-amber-200 ring-1 ring-amber-500/40"
                              : "text-slate-400 hover:bg-slate-800/80 hover:text-slate-200"
                          }`}
                        >
                          <span className="truncate">
                            {pickText(step.title, step.title_en, locale)}
                          </span>
                          {step.rulebook_page ? (
                            <span className="ml-1 shrink-0 text-[10px] text-slate-500">
                              p.{step.rulebook_page}
                            </span>
                          ) : null}
                        </button>
                      );
                    })}
                  </div>
                ))}
              </div>
            </nav>

            <div className="flex flex-col gap-3.5 lg:col-span-9">
              <TabletopStage
                gameTitle={mainGameTitle}
                chapterTitle={currentItem.chapterTitle}
                steps={activeStepsOnly}
                activeIndex={activeIndex}
                playerCount={player_count}
                officialPdf={recipe.official_pdf}
                pdfController={pdfController}
              />

              {activeLayout ? <CardAnatomy layout={activeLayout} locale={locale} /> : null}
              {activeTrack ? <TrackKit track={activeTrack} locale={locale} /> : null}

              {/* Cinema Subtitle Deck (No TTS) */}
              <div className="rounded-2xl border border-slate-800 bg-gradient-to-b from-slate-900 to-slate-950 p-4 shadow-xl sm:p-5">
                <div className="mb-2 flex items-center justify-between text-xs text-slate-400">
                  <span className="inline-flex items-center gap-1.5 font-semibold text-amber-300">
                    <Subtitles className="h-4 w-4" />
                    {guideMode === "setup"
                      ? isEn
                        ? "Setup Checklist"
                        : "세팅 체크리스트"
                      : isEn
                        ? "Subtitle Guide"
                        : "자막 가이드"}{" "}
                    ·{" "}
                    {density_mode === "dense"
                      ? isEn
                        ? "Detailed"
                        : "꼼꼼하게"
                      : isEn
                        ? "Quick Summary"
                        : "핵심만 빠르게"}
                  </span>
                  <span className="rounded-full bg-slate-900 px-2.5 py-0.5 text-[11px] text-slate-300 ring-1 ring-slate-800">
                    {activeIndex + 1} / {flatSteps.length}
                  </span>
                </div>

                <h2 className="mb-1.5 text-sm font-bold tracking-tight text-amber-200 sm:text-base">
                  {currentItem.chapterTitle} ·{" "}
                  {pickText(currentItem.step.title, currentItem.step.title_en, locale)}
                </h2>

                <p className="min-h-[3.5rem] text-base font-medium leading-relaxed text-slate-50 sm:text-lg">
                  {subtitleText}
                </p>

                {activeAnchors.length > 0 ? (
                  <div
                    aria-label={isEn ? "Anchor game comparison" : "아는 게임 기준 비교 설명"}
                    className="mt-3 space-y-2 rounded-xl border border-[#2D4566] bg-[#18263A] p-3.5"
                  >
                    {activeAnchors.map((anchor) => {
                      const flagged = flaggedAnchorIds.includes(anchor.anchor_node_id);
                      return (
                        <div
                          key={`${anchor.source_node_id}-${anchor.anchor_node_id}`}
                          className="space-y-1.5 text-xs leading-relaxed text-[#DCE6F3]"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2 font-semibold text-[#B8D3F7]">
                            <span className="flex items-center gap-1.5">
                              <Compass className="h-3.5 w-3.5 shrink-0" />
                              {isEn
                                ? `Compared with ${anchor.anchor_game_title} ("${anchor.anchor_node_title}")`
                                : `내가 아는 《${anchor.anchor_game_title}》 '${anchor.anchor_node_title}' 기준 비교`}
                            </span>
                            <button
                              type="button"
                              onClick={() =>
                                updateSession((prev) => ({
                                  ...prev,
                                  hiddenAnchorIds: prev.hiddenAnchorIds.includes(
                                    anchor.anchor_game_id,
                                  )
                                    ? prev.hiddenAnchorIds
                                    : [...prev.hiddenAnchorIds, anchor.anchor_game_id],
                                }))
                              }
                              className="min-h-[32px] rounded-full border border-[#2D4566] px-2.5 text-[11px] text-[#8DB8F2] hover:border-[#8DB8F2]"
                            >
                              {t(locale, "guide.hideAnalogy")}
                            </button>
                          </div>
                          {anchor.delta_note ? (
                            <p className="text-[#DCE6F3]">{anchor.delta_note}</p>
                          ) : null}
                          <div>
                            {flagged ? (
                              <span className="text-[11px] text-[#7FD1A8]">
                                {t(locale, "guide.analogyReported")}
                              </span>
                            ) : (
                              <button
                                type="button"
                                onClick={() =>
                                  updateSession((prev) => ({
                                    ...prev,
                                    flaggedAnchorIds: [
                                      ...prev.flaggedAnchorIds,
                                      anchor.anchor_node_id,
                                    ],
                                  }))
                                }
                                className="text-[11px] text-[#8DB8F2] underline underline-offset-2"
                              >
                                {t(locale, "guide.reportBadAnalogy")}
                              </button>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                ) : null}

                <div className="mt-4 flex flex-wrap items-center justify-end gap-2 border-t border-slate-800/80 pt-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={activeIndex === 0}
                      onClick={() => setActiveIndex((idx) => Math.max(0, idx - 1))}
                      className="inline-flex items-center gap-1 rounded-xl border border-slate-700 bg-slate-900 px-4 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-40"
                    >
                      <ChevronLeft className="h-4 w-4" /> {isEn ? "Prev" : "이전"}
                    </button>
                    {activeIndex >= flatSteps.length - 1 ? (
                      guideMode === "setup" ? (
                        <>
                          <button
                            type="button"
                            onClick={() => handleSelectGuideMode("full", "core_concepts")}
                            className="inline-flex items-center gap-1 rounded-xl bg-amber-500 px-4 py-2 text-xs font-bold text-slate-950 hover:bg-amber-400"
                          >
                            {isEn ? "Continue to Rules" : "세팅 완료 · 룰 설명 보기"}{" "}
                            <ChevronRight className="h-4 w-4" />
                          </button>
                          <button
                            type="button"
                            onClick={() => handleSelectGuideMode("summary")}
                            className="inline-flex items-center gap-1 rounded-xl bg-sky-500 px-4 py-2 text-xs font-bold text-slate-950 hover:bg-sky-400"
                          >
                            <ClipboardList className="h-4 w-4" />
                            {isEn ? "View Player Aid" : "플레이 요약 보기"}
                          </button>
                        </>
                      ) : (
                        <button
                          type="button"
                          onClick={() => handleSelectGuideMode("summary")}
                          className="inline-flex items-center gap-1 rounded-xl bg-sky-500 px-4 py-2 text-xs font-bold text-slate-950 hover:bg-sky-400"
                        >
                          <ClipboardList className="h-4 w-4" />
                          {isEn ? "Finish: Player Aid Summary" : "마지막 정리: 플레이 요약 보기"}
                        </button>
                      )
                    ) : (
                      <button
                        type="button"
                        onClick={() =>
                          setActiveIndex((idx) => Math.min(flatSteps.length - 1, idx + 1))
                        }
                        className="inline-flex items-center gap-1 rounded-xl bg-slate-100 px-4 py-2 text-xs font-bold text-slate-950 hover:bg-white"
                      >
                        {isEn ? "Next" : "다음"} <ChevronRight className="h-4 w-4" />
                      </button>
                    )}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
