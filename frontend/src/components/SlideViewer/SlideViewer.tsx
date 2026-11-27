"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  Compass,
  Maximize2,
  MessageSquare,
  Minimize2,
  SlidersHorizontal,
  Subtitles,
  WifiOff,
} from "lucide-react";

import { SceneStage } from "@/components/A2UI/SceneStage";
import { PlayerAidPanel } from "@/components/SlideViewer/PlayerAidPanel";
import { useAssistant } from "@/context/AssistantContext";
import { type GuideMode, useGuideSession } from "@/context/GuideSessionStore";
import type { UseByodPdfReturn } from "@/hooks/useByodPdf";
import { fetchSlideAnchors } from "@/lib/api";
import { formatPlayersCount, pickText } from "@/lib/i18n";
import { t } from "@/lib/messages";
import {
  evaluateAmountFormula,
  resolveMutationDestinationLabel,
  resolveSubtitleQtyTokens,
} from "@/lib/tabletop-scene";
import type { SlideAnchorItem } from "@/types/qa";
import type { GameRecipe, GameSummary, MutationVerb, SlideStep } from "@/types/recipe";

interface SlideViewerProps {
  recipe: GameRecipe;
  allGames?: GameSummary[];
  fromOfflineCache: boolean;
  pdfController?: UseByodPdfReturn;
  onChangePlayerCount?: (count: number) => void;
  onOpenPreStart?: () => void;
  onOpenQa: () => void;
  onOpenOnboarding?: () => void;
  showDevMeta?: boolean;
  landscapeQaPanel?: React.ReactNode;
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

const MUTATION_VERB_LABELS: Record<MutationVerb, { ko: string; en: string; tone: string }> = {
  consume: { ko: "소모", en: "Spend", tone: "border-rose-500/35 bg-rose-500/10 text-rose-200" },
  gain: { ko: "획득", en: "Gain", tone: "border-emerald-500/35 bg-emerald-500/10 text-emerald-200" },
  move: { ko: "이동", en: "Move", tone: "border-sky-500/35 bg-sky-500/10 text-sky-200" },
  place: { ko: "배치", en: "Place", tone: "border-amber-500/35 bg-amber-500/10 text-amber-200" },
  flip: { ko: "뒤집기", en: "Flip", tone: "border-violet-500/35 bg-violet-500/10 text-violet-200" },
  reserve: { ko: "예약", en: "Reserve", tone: "border-amber-400/40 bg-amber-400/10 text-amber-100" },
  draw: { ko: "뽑기", en: "Draw", tone: "border-cyan-500/35 bg-cyan-500/10 text-cyan-200" },
};

export function SlideViewer({
  recipe,
  fromOfflineCache,
  onOpenPreStart,
  onOpenQa,
  showDevMeta = false,
  landscapeQaPanel,
}: SlideViewerProps) {
  const {
    player_count,
    expansion_ids,
    density_mode,
    locale,
    player_profile,
    setCurrentSlideContext,
    setDensityMode,
  } = useAssistant();
  const isEn = locale === "en";
  const { state: session, update: updateSession } = useGuideSession(recipe.game_id);
  const { guideMode, expansionMode, selectedFactionId, activeStepId, isLandscapeFullscreen, hiddenAnchorIds, flaggedAnchorIds } = session;
  const [hudVisible, setHudVisible] = useState(true);

  const expansionOrderById = useMemo(() => {
    const order = new Map<string, number>();
    (recipe.expansion_changes ?? []).forEach((item, idx) => {
      order.set(item.step_id, idx);
    });
    return order;
  }, [recipe.expansion_changes]);

  const expansionKindById = useMemo(() => {
    const map = new Map<string, string>();
    for (const exp of recipe.expansions ?? []) {
      map.set(exp.expansion_id, exp.kind ?? "expansion");
    }
    return map;
  }, [recipe.expansions]);

  const visibleChapters = useMemo(() => {
    let base =
      guideMode === "setup"
        ? recipe.chapters.filter((chapter) => chapter.chapter_id === "setup")
        : recipe.chapters;
    if (expansion_ids.length > 0 && expansionMode === "delta") {
      const changedChapters = base
        .map((ch) => {
          const matched = ch.steps.filter(
            (st) =>
              (st.origin && st.origin !== "base") ||
              expansionOrderById.has(st.step_id) ||
              st.linked_node_ids.some((id) => expansion_ids.some((e) => id.includes(e))),
          );
          if (matched.length === 0) return null;
          const sorted =
            expansionOrderById.size > 0
              ? [...matched].sort(
                  (a, b) =>
                    (expansionOrderById.get(a.step_id) ?? 9999) -
                    (expansionOrderById.get(b.step_id) ?? 9999),
                )
              : matched;
          return { ...ch, steps: sorted };
        })
        .filter((ch): ch is NonNullable<typeof ch> => ch !== null);
      if (changedChapters.length > 0) {
        base = changedChapters;
      }
    }
    return base;
  }, [recipe.chapters, guideMode, expansion_ids, expansionMode, expansionOrderById]);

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
      try {
        window.localStorage.setItem(
          "bg_last_guide",
          JSON.stringify({
            game_id: recipe.game_id,
            slug: recipe.slug,
            title_ko: recipe.title_ko,
            title_en: recipe.title_en,
            player_count,
            guide_mode: guideMode,
            step_index: activeIndex,
            total_steps: flatSteps.length,
            step_title: pickText(currentItem.step.title, currentItem.step.title_en, locale),
          }),
        );
      } catch {
        // Ignore storage quota restrictions
      }
    }
  }, [
    currentItem,
    activeStepId,
    updateSession,
    setCurrentSlideContext,
    recipe.game_id,
    recipe.slug,
    recipe.title_ko,
    recipe.title_en,
    player_count,
    guideMode,
    activeIndex,
    flatSteps.length,
    locale,
  ]);

  // A-2: Auto-enter Landscape Fullscreen when mobile device rotates to landscape (max-height <= 520px)
  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia("(orientation: landscape) and (max-height: 520px)");
    const syncOrientation = () => {
      updateSession({ isLandscapeFullscreen: mq.matches });
    };
    if (mq.matches) syncOrientation();
    mq.addEventListener("change", syncOrientation);
    return () => mq.removeEventListener("change", syncOrientation);
  }, [updateSession]);

  // Auto-hide top bar in Landscape Fullscreen after 3.5s idle; reveal on interaction
  useEffect(() => {
    if (!isLandscapeFullscreen) {
      setHudVisible(true);
      return;
    }
    if (!hudVisible) return;
    const timer = window.setTimeout(() => setHudVisible(false), 3500);
    return () => window.clearTimeout(timer);
  }, [isLandscapeFullscreen, hudVisible, activeIndex]);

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

  const activeStepsOnly = useMemo(() => flatSteps.map((item) => item.step), [flatSteps]);

  if (!currentItem) {
    return (
      <div className="rounded-2xl border border-slate-800 bg-slate-900 p-8 text-center text-sm text-slate-400">
        {isEn
          ? "No slides available for the selected player count."
          : "선택한 인원수에 해당하는 슬라이드가 없습니다."}
      </div>
    );
  }

  const rawSubtitleText =
    density_mode === "dense"
      ? pickText(currentItem.step.subtitle_dense, currentItem.step.subtitle_dense_en, locale)
      : pickText(currentItem.step.subtitle_concise, currentItem.step.subtitle_concise_en, locale);
  const subtitleText = resolveSubtitleQtyTokens(
    rawSubtitleText,
    currentItem.step,
    recipe.components ?? [],
    player_count,
  );
  const progressPercent = Math.round(((activeIndex + 1) / Math.max(1, flatSteps.length)) * 100);
  const mainGameTitle = isEn ? recipe.title_en : recipe.title_ko;
  const secondaryGameTitle = isEn ? recipe.title_ko : recipe.title_en;
  const currentChapterIdx = Math.max(
    0,
    CHAPTER_ORDER.indexOf(currentItem.chapterId as (typeof CHAPTER_ORDER)[number]),
  );
  const modeChipLabel =
    guideMode === "setup"
      ? isEn
        ? "Setup"
        : "세팅만"
      : guideMode === "summary"
        ? isEn
          ? "Summary"
          : "요약표"
        : isEn
          ? "Full Rules"
          : "전체 룰";

  // Fullscreen Landscape Mode (14-16: available to ALL users, preserves chapter/step/Q&A seamlessly)
  if (isLandscapeFullscreen) {
    return (
      <div
        role="region"
        aria-label={t(locale, "guide.landscape")}
        onPointerMove={() => setHudVisible(true)}
        onTouchStart={() => setHudVisible(true)}
        className="fixed inset-0 z-40 flex flex-row bg-gradient-to-b from-[#22342B] via-[#16231D] to-[#101914] text-[#F4F2EE]"
      >
        <div className="relative flex min-w-0 flex-1 flex-col">
          <header
            className={`absolute inset-x-0 top-0 z-20 flex items-center gap-3 bg-gradient-to-b from-black/75 to-transparent px-3 py-2 transition-opacity duration-300 ${
              hudVisible ? "opacity-100" : "pointer-events-none opacity-0"
            }`}
          >
            <button
              type="button"
              onClick={() => updateSession({ isLandscapeFullscreen: false })}
              aria-label={t(locale, "guide.portrait")}
              className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-black/45 text-[#E4E6EA] hover:bg-black/65"
            >
              <Minimize2 className="h-5 w-5" />
            </button>
            <span className="truncate text-sm font-bold">{mainGameTitle}</span>
            <nav aria-label="chapter-progress" className="grid w-36 grid-cols-6 gap-1 sm:w-56">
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
              {currentItem.chapterTitle} · {activeIndex + 1}/{flatSteps.length}
            </span>
            <span className="flex-1" />
            <button
              type="button"
              onClick={onOpenQa}
              aria-label={t(locale, "guide.askScene")}
              className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-black/45 text-[#F4F2EE] hover:bg-[#F2B33D] hover:text-[#1A1406]"
            >
              <MessageSquare className="h-5 w-5" />
            </button>
          </header>

          <div
            onClick={() => setHudVisible(true)}
            className="relative flex-1 overflow-hidden px-14 pb-20 pt-14"
          >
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
              <SceneStage
                chapterId={currentItem.chapterId}
                steps={activeStepsOnly}
                activeIndex={activeIndex}
                playerCount={player_count}
                locale={locale}
                components={recipe.components ?? []}
                componentLayouts={recipe.component_layouts ?? {}}
                iconLegend={recipe.icon_legend ?? []}
                tracks={recipe.tracks ?? []}
                isLandscape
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

          <footer className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/85 via-black/65 to-transparent px-5 pb-3 pt-6">
            <p className="mx-auto max-w-4xl text-sm font-semibold leading-relaxed text-[#F4F2EE] sm:text-base">
              {subtitleText}
            </p>
          </footer>
        </div>

        {landscapeQaPanel}
      </div>
    );
  }

  return (
    <div className="flex min-h-[calc(100dvh-1rem)] flex-col gap-2.5 sm:min-h-0 sm:gap-3">
      {/* Compact Canvas 07 Header + 6-Chapter Progress Track (opaque bg prevents bleed-through on summary scroll) */}
      <div className="sticky top-0 z-30 flex flex-col gap-1.5 rounded-2xl border border-[#2A2C31] bg-[#141518] px-3 py-2 shadow-xl sm:top-1 sm:gap-2 sm:px-3.5 sm:py-2.5">
        <div className="flex items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-1.5 sm:gap-2">
            <Link
              href="/"
              aria-label={t(locale, "guide.exit")}
              className="inline-flex min-h-[32px] shrink-0 items-center gap-1 rounded-full border border-[#2A2C31] bg-[#1E2024] px-2 text-[11px] font-medium text-[#C9CBD0] hover:border-[#F2B33D] hover:text-[#F4F2EE] sm:hidden"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              {t(locale, "guide.exit")}
            </Link>
            <h1 className="truncate text-sm font-bold tracking-tight text-[#F4F2EE] sm:text-lg">
              {mainGameTitle}
            </h1>
            {showDevMeta ? (
              <span className="hidden text-xs text-slate-400 sm:inline">{secondaryGameTitle}</span>
            ) : null}
            {fromOfflineCache ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-[#1E2024] px-2 py-0.5 text-[11px] text-[#C9CBD0]">
                <WifiOff className="h-3 w-3 text-[#F2B33D]" />
                {isEn ? "Offline" : "오프라인"}
              </span>
            ) : null}
            {onOpenPreStart ? (
              <button
                type="button"
                onClick={onOpenPreStart}
                aria-label={isEn ? "Change setup options" : "진행 옵션 변경"}
                className="inline-flex min-h-[32px] shrink-0 items-center gap-1 rounded-full border border-[#2A2C31] bg-[#1E2024] px-2.5 py-1 text-[11px] font-medium text-[#E4E6EA] hover:border-[#F2B33D] hover:text-[#F2B33D] sm:min-h-[34px] sm:text-xs"
              >
                <SlidersHorizontal className="h-3 w-3 text-[#F2B33D]" />
                <span>
                  {formatPlayersCount(player_count, locale)} · {modeChipLabel}
                </span>
              </button>
            ) : null}
          </div>

          <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">
            <span className="text-[11px] font-medium text-[#A3A6AD] sm:text-xs">
              <span className="hidden sm:inline">{currentItem.chapterTitle} · </span>
              {activeIndex + 1}/{flatSteps.length}
            </span>
            <button
              type="button"
              onClick={() => updateSession({ isLandscapeFullscreen: true })}
              aria-label={t(locale, "guide.landscape")}
              className="flex h-8 w-8 items-center justify-center rounded-xl border border-[#2A2C31] bg-[#17181B] text-[#E4E6EA] hover:border-[#F2B33D] hover:text-[#F2B33D] sm:h-9 sm:w-9"
            >
              <Maximize2 className="h-4 w-4" />
            </button>
          </div>
        </div>

        <nav aria-label="6-chapter-progress" className="grid grid-cols-6 gap-1">
          {CHAPTER_ORDER.map((chId, idx) => (
            <span
              key={chId}
              className={`h-1 rounded-full transition-colors ${
                idx <= currentChapterIdx ? "bg-[#F2B33D]" : "bg-[#3A3D44]"
              }`}
            />
          ))}
        </nav>
      </div>

      {guideMode === "summary" ? (
        <PlayerAidPanel
          gameTitle={mainGameTitle}
          playerCount={player_count}
          playerAid={recipe.player_aid}
          asymmetryLevel={recipe.asymmetry_level}
          factions={recipe.factions ?? []}
          selectedFactionId={selectedFactionId}
          onSelectFaction={(fid) => updateSession({ selectedFactionId: fid })}
          locale={locale}
          onStartSetupOnly={() => handleSelectGuideMode("setup")}
          onStartFullTutorial={() => handleSelectGuideMode("full")}
          onOpenQa={onOpenQa}
        />
      ) : (
        <>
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
                          <span className="ml-1 flex shrink-0 items-center gap-1">
                            {step.origin && step.origin !== "base" ? (
                              <span className="rounded bg-violet-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-violet-200">
                                {expansionKindById.get(step.origin) === "promo"
                                  ? t(locale, "guide.promoBadge")
                                  : t(locale, "guide.expansionBadge")}
                              </span>
                            ) : null}
                            {step.rulebook_page ? (
                              <span className="text-[10px] text-slate-500">
                                p.{step.rulebook_page}
                              </span>
                            ) : null}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                ))}
              </div>
            </nav>

            <div className="flex flex-col gap-2.5 lg:col-span-9 sm:gap-3.5">
              <SceneStage
                chapterId={currentItem.chapterId}
                steps={activeStepsOnly}
                activeIndex={activeIndex}
                playerCount={player_count}
                locale={locale}
                components={recipe.components ?? []}
                componentLayouts={recipe.component_layouts ?? {}}
                iconLegend={recipe.icon_legend ?? []}
                tracks={recipe.tracks ?? []}
              />

              {/* Cinema Subtitle Deck (No TTS) */}
              <div className="rounded-2xl border border-slate-800 bg-gradient-to-b from-slate-900 to-slate-950 p-3.5 shadow-xl sm:p-5">
                <div className="mb-1.5 flex items-center justify-between text-xs text-slate-400 sm:mb-2">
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

                <h2 className="mb-1.5 flex flex-wrap items-center gap-2 text-sm font-bold tracking-tight text-amber-200 sm:text-base">
                  <span>
                    {currentItem.chapterTitle} ·{" "}
                    {pickText(currentItem.step.title, currentItem.step.title_en, locale)}
                  </span>
                  {currentItem.step.origin && currentItem.step.origin !== "base" ? (
                    <span className="rounded-full border border-violet-400/40 bg-violet-500/20 px-2 py-0.5 text-[11px] font-semibold text-violet-200">
                      {expansionKindById.get(currentItem.step.origin) === "promo"
                        ? t(locale, "guide.promoBadge")
                        : t(locale, "guide.expansionBadge")}
                    </span>
                  ) : null}
                </h2>

                <p className="min-h-[3.5rem] text-base font-medium leading-relaxed text-slate-50 sm:text-lg">
                  {subtitleText}
                </p>

                {(currentItem.step.mutations?.length ?? 0) > 0 ? (
                  <div
                    aria-label={isEn ? "Component flow" : "기물 조작 안내"}
                    className="mt-2.5 flex flex-wrap gap-1.5"
                  >
                    {currentItem.step.mutations?.map((mut, mIdx) => {
                      const verbMeta = MUTATION_VERB_LABELS[mut.verb] ?? MUTATION_VERB_LABELS.place;
                      const matchedComp = recipe.components?.find(
                        (c) => c.component_id === mut.target_component_id,
                      );
                      const rawLabel =
                        (mut.target_label && mut.target_label.trim()) ||
                        matchedComp?.label ||
                        mut.target_component_id ||
                        "";
                      const rawLabelEn =
                        mut.target_label_en ?? matchedComp?.label_en ?? undefined;
                      const compName = pickText(rawLabel, rawLabelEn, locale);
                      const qty = evaluateAmountFormula(
                        mut.amount_formula ?? mut.amount,
                        player_count,
                      );
                      const noteText = mut.amount_note
                        ? pickText(mut.amount_note, mut.amount_note_en, locale)
                        : null;
                      const qtySuffix =
                        qty !== null
                          ? ` × ${qty}${isEn ? "" : "개"}`
                          : noteText
                            ? ` (${noteText})`
                            : "";
                      const destLabel = resolveMutationDestinationLabel(
                        mut,
                        recipe.components ?? [],
                        locale,
                        recipe.component_layouts ?? {},
                      );
                      return (
                        <span
                          key={`${mut.target_component_id ?? mut.target_label}-${mut.verb}-${mIdx}`}
                          className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] font-semibold ${verbMeta.tone}`}
                        >
                          <span>{isEn ? verbMeta.en : verbMeta.ko}</span>
                          <span>·</span>
                          <span>
                            {compName}
                            {qtySuffix}
                            {destLabel ? ` → ${destLabel}` : ""}
                          </span>
                        </span>
                      );
                    })}
                  </div>
                ) : null}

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

                {/* Bottom 1-Row Control Bar: [상세|간결], [질문], [이전 / 다음] */}
                <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800/80 pt-3">
                  <div className="flex items-center gap-2">
                    <div
                      role="group"
                      aria-label={isEn ? "Subtitle density" : "자막 밀도"}
                      className="inline-flex rounded-xl border border-[#2A2C31] bg-[#0F1012] p-0.5 text-xs"
                    >
                      {(
                        [
                          ["dense", isEn ? "Detailed" : "상세"],
                          ["concise", isEn ? "Concise" : "간결"],
                        ] as const
                      ).map(([mode, lbl]) => (
                        <button
                          key={mode}
                          type="button"
                          aria-pressed={density_mode === mode}
                          onClick={() => setDensityMode(mode)}
                          className={`min-h-[34px] rounded-lg px-2.5 font-semibold transition ${
                            density_mode === mode
                              ? "bg-[#2A2C31] text-[#F4F2EE]"
                              : "text-[#8B8F97] hover:text-[#C9CBD0]"
                          }`}
                        >
                          {lbl}
                        </button>
                      ))}
                    </div>

                    <button
                      type="button"
                      onClick={onOpenQa}
                      className="inline-flex min-h-[38px] items-center gap-1.5 rounded-xl bg-[#F2B33D] px-3 text-xs font-bold text-[#1A1406] hover:bg-[#FFD27A]"
                    >
                      <MessageSquare className="h-3.5 w-3.5" />
                      {isEn ? "Ask" : "질문"}
                    </button>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={activeIndex === 0}
                      onClick={() => setActiveIndex((idx) => Math.max(0, idx - 1))}
                      className="inline-flex min-h-[38px] items-center gap-1 rounded-xl border border-slate-700 bg-slate-900 px-3.5 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-40"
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
