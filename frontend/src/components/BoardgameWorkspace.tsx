"use client";

import React, { useEffect, useState } from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, Crosshair, Trash2 } from "lucide-react";

import { AdBanner } from "@/components/Ads/AdSlots";
import { OnboardingPanel } from "@/components/Onboarding/OnboardingPanel";
import { PreStartSheet } from "@/components/PreStartSheet";
import { QaDrawer } from "@/components/QaDrawer/QaDrawer";
import { RulebookUploadEntry } from "@/components/RulebookUploadEntry";
import { SlideViewer } from "@/components/SlideViewer/SlideViewer";
import { useAssistant } from "@/context/AssistantContext";
import { useGuideSession } from "@/context/GuideSessionStore";
import {
  deleteUploadedGame,
  fetchRecipeWithOfflineCache,
  filterRecipeClientSide,
} from "@/lib/api";
import type { GameRecipe, GameSummary, Locale } from "@/types/recipe";

const HitlEditorLazy = dynamic(
  () => import("@/components/HitlEditor/HitlEditorLazy").then((m) => m.HitlEditorLazy),
  { ssr: false },
);

interface BoardgameWorkspaceProps {
  initialRecipe: GameRecipe;
  allGames: GameSummary[];
}

const SAMPLE_QUESTIONS_BY_GAME: Record<string, Record<Locale, string[]>> = {
  splendor: {
    ko: [
      "같은 색 보석 2개 가져가는 조건이 뭔가요?",
      "황금 토큰이 다 떨어졌을 때도 예약이 가능한가요?",
    ],
    en: [
      "What is the condition to take 2 gems of the same color?",
      "Can I still reserve a card when gold tokens are depleted?",
    ],
  },
  century_spice_road: {
    ko: [
      "캐러밴 큐브가 10개를 넘으면 어떻게 되나요?",
      "시장 카드 위에 올려진 큐브는 누가 가져가나요?",
    ],
    en: [
      "What happens if my caravan exceeds 10 spice cubes?",
      "Who collects the cubes placed on merchant cards?",
    ],
  },
  orleans: {
    ko: [
      "개인 시장이 꽉 차면 더 뽑을 수 있나요?",
      "수도사(조커)는 공익 사업 보드에도 쓸 수 있나요?",
    ],
    en: [
      "Can I draw more followers if my market is full?",
      "Can Monks substitute on the Beneficial Deeds board?",
    ],
  },
  quacks_of_quedlinburg: {
    ko: [
      "하얀 칩 8이 되어 폭발했는데 플라스크를 쓸 수 있나요?",
      "폭발하면 점수랑 구매 둘 다 못 받나요?",
    ],
    en: [
      "Can I use my flask after exploding with white chips summing to 8?",
      "When my pot explodes, do I lose both VP and buying?",
    ],
  },
  age_of_innovation: {
    ko: [
      "파워 리치할 때 승점은 얼마나 잃나요?",
      "파워 소각과 8레벨 이상 도시 열쇠 조건이 어떻게 되나요?",
    ],
    en: [
      "How many VP do I pay when leeching Power from adjacent builds?",
      "How do Power Burn and City Keys for Science Level 8+ work?",
    ],
  },
  gaia_project: {
    ko: [
      "테라너스 종족도 가이아 구역 파워가 1번 그릇으로 돌아가나요?",
      "QIC를 여러 개 써서 항해 거리를 중복으로 늘릴 수 있나요?",
    ],
    en: [
      "Do Terrans also return Gaia area power tokens to Bowl I?",
      "Can I spend multiple QIC to boost navigation range twice?",
    ],
  },
};

export function BoardgameWorkspace({ initialRecipe, allGames }: BoardgameWorkspaceProps) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { player_count, expansion_ids, locale, setGameSession, setExpansionIds } = useAssistant();
  const { state: session, update: updateSession } = useGuideSession(initialRecipe.game_id);
  const isEn = locale === "en";
  const resolvedDefaultCount = initialRecipe.supported_player_counts.includes(player_count)
    ? player_count
    : initialRecipe.supported_player_counts[0];
  const [selectedCount, setSelectedCount] = useState<number>(resolvedDefaultCount);
  const [uploadExpansionOpen, setUploadExpansionOpen] = useState(false);
  const showHitlParam = searchParams.get("hitl") === "1";
  const skipGateParam = searchParams.get("skip_gate") === "1";

  useEffect(() => {
    setSelectedCount(
      initialRecipe.supported_player_counts.includes(player_count)
        ? player_count
        : initialRecipe.supported_player_counts[0],
    );
    setExpansionIds(session.expansionIds);
    // Sync initial selection only when switching games
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialRecipe.game_id]);

  const [recipe, setRecipe] = useState<GameRecipe>(() =>
    filterRecipeClientSide(initialRecipe, resolvedDefaultCount),
  );
  const [fromCache, setFromCache] = useState(false);
  const [onboardingOpen, setOnboardingOpen] = useState(false);
  const [hitlOpen, setHitlOpen] = useState(false);
  const [deletingDraft, setDeletingDraft] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const isUploadedDraft =
    initialRecipe.recipe_version.includes("draft") || initialRecipe.official_pdf.publisher === "TBD";

  const handleDeleteUploadedDraft = async () => {
    if (deletingDraft) return;
    setDeletingDraft(true);
    setDeleteError(null);
    try {
      await deleteUploadedGame(initialRecipe.game_id);
      router.push("/");
    } catch (err) {
      setDeletingDraft(false);
      setDeleteError(
        err instanceof Error
          ? err.message
          : isEn
            ? "Failed to delete uploaded draft."
            : "업로드된 초안을 삭제하지 못했습니다.",
      );
    }
  };

  useEffect(() => {
    let active = true;
    const readyExps = (initialRecipe.expansions ?? []).filter(
      (exp) => exp.status === "ready" && expansion_ids.includes(exp.expansion_id),
    );
    const validCounts = new Set(initialRecipe.supported_player_counts);
    for (const exp of readyExps) {
      for (const pc of exp.player_counts_added ?? []) {
        validCounts.add(pc);
      }
    }
    const targetCount = validCounts.has(selectedCount)
      ? selectedCount
      : initialRecipe.supported_player_counts[0];
    if (targetCount !== selectedCount) {
      setSelectedCount(targetCount);
    }
    setGameSession(initialRecipe.game_id, targetCount);
    void fetchRecipeWithOfflineCache(
      initialRecipe.game_id,
      targetCount,
      initialRecipe,
      readyExps.map((e) => e.expansion_id),
    ).then(({ recipe: loaded, fromCache: cached }) => {
      if (!active) return;
      const filtered =
        loaded.asymmetry_level === "asymmetric" && session.selectedFactionId
          ? filterRecipeClientSide(loaded, targetCount, session.selectedFactionId)
          : loaded;
      setRecipe(filtered);
      setFromCache(cached);
    });
    return () => {
      active = false;
    };
  }, [initialRecipe, selectedCount, expansion_ids, session.selectedFactionId, setGameSession]);

  const handlePlayerCountChange = (nextCount: number) => {
    setSelectedCount(nextCount);
  };

  const sampleQuestions = SAMPLE_QUESTIONS_BY_GAME[initialRecipe.game_id]?.[locale] ?? [
    isEn
      ? "Are there any player-count exceptions on this step?"
      : "이 단계에서 인원수별 예외 규칙이 있나요?",
  ];

  const gateBypassed = skipGateParam || session.preStartDone;

  if (!gateBypassed) {
    return (
      <div className="min-h-screen bg-[#0F1012]">
        <PreStartSheet
          recipe={initialRecipe}
          selectedPlayerCount={selectedCount}
          selectedExpansionIds={expansion_ids}
          expansionMode={session.expansionMode}
          guideMode={session.guideMode}
          selectedFactionId={
            session.selectedFactionId ?? initialRecipe.factions?.[0]?.faction_id ?? null
          }
          prerollCompleted={session.prerollCompleted}
          onPrerollComplete={() => updateSession({ prerollCompleted: true })}
          onChangePlayerCount={(cnt) => setSelectedCount(cnt)}
          onChangeExpansions={(ids) => {
            updateSession({ expansionIds: ids });
            setExpansionIds(ids);
            const nextCounts = new Set(initialRecipe.supported_player_counts);
            for (const exp of initialRecipe.expansions ?? []) {
              if (exp.status === "ready" && ids.includes(exp.expansion_id)) {
                for (const pc of exp.player_counts_added ?? []) {
                  nextCounts.add(pc);
                }
              }
            }
            if (!nextCounts.has(selectedCount)) {
              setSelectedCount(initialRecipe.supported_player_counts[0]);
            }
          }}
          onChangeExpansionMode={(mode) => updateSession({ expansionMode: mode })}
          onChangeGuideMode={(mode) => updateSession({ guideMode: mode })}
          onChangeFaction={(fid) => updateSession({ selectedFactionId: fid })}
          onStart={() => updateSession({ preStartDone: true })}
          onOpenUploadExpansion={() => setUploadExpansionOpen(true)}
        />
        <RulebookUploadEntry
          open={uploadExpansionOpen}
          initialTitleHint={initialRecipe.title_ko}
          preselectedBaseGameId={initialRecipe.game_id}
          games={allGames}
          onClose={() => setUploadExpansionOpen(false)}
        />
      </div>
    );
  }

  const currentSceneMeta = (() => {
    for (const ch of recipe.chapters) {
      const st = ch.steps.find((s) => s.step_id === session.activeStepId);
      if (st) {
        return {
          chapterTitle: isEn && ch.title_en ? ch.title_en : ch.title,
          stepTitle: isEn && st.title_en ? st.title_en : st.title,
        };
      }
    }
    const ch0 = recipe.chapters[0];
    const st0 = ch0?.steps[0];
    return {
      chapterTitle: ch0 ? (isEn && ch0.title_en ? ch0.title_en : ch0.title) : "",
      stepTitle: st0 ? (isEn && st0.title_en ? st0.title_en : st0.title) : "",
    };
  })();

  return (
    <div className="mx-auto max-w-7xl px-2.5 py-2 sm:px-6 sm:py-4">
      <AdBanner />

      {deleteError ? (
        <div
          role="alert"
          className="mb-2 flex items-center justify-between gap-2 rounded-xl border border-rose-500/40 bg-rose-950/50 px-3 py-2 text-xs text-rose-200"
        >
          <span>{deleteError}</span>
          <button
            type="button"
            onClick={() => setDeleteError(null)}
            className="text-rose-300 underline"
          >
            {isEn ? "Dismiss" : "닫기"}
          </button>
        </div>
      ) : null}

      <div className={`mb-2 flex-wrap items-center justify-between gap-2 ${showHitlParam ? "flex" : "hidden sm:flex"}`}>
        <Link
          href="/"
          className="inline-flex min-h-[38px] items-center gap-1.5 text-xs font-medium text-slate-400 hover:text-amber-300"
        >
          <ArrowLeft className="h-4 w-4" />
          {isEn ? "Home" : "홈으로"}
        </Link>
        <div className="flex flex-wrap items-center gap-2">
          {showHitlParam ? (
            <button
              type="button"
              onClick={() => setHitlOpen((v) => !v)}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs transition ${
                hitlOpen
                  ? "border-amber-400 bg-amber-500/15 text-amber-200"
                  : "border-slate-700 bg-slate-900 text-slate-300 hover:border-slate-500"
              }`}
            >
              <Crosshair className="h-3.5 w-3.5" />
              {isEn
                ? `HITL BBox Editor (${hitlOpen ? "Close" : "Open"})`
                : `HITL 좌표 보정 ${hitlOpen ? "닫기" : "열기"}`}
            </button>
          ) : null}
          {showHitlParam && isUploadedDraft ? (
            <button
              type="button"
              disabled={deletingDraft}
              onClick={() => void handleDeleteUploadedDraft()}
              className="inline-flex items-center gap-1 rounded-lg border border-rose-500/40 bg-rose-950/35 px-2.5 py-1 text-xs font-medium text-rose-200 hover:bg-rose-900/50 disabled:opacity-50"
            >
              <Trash2 className="h-3.5 w-3.5" />
              {deletingDraft
                ? isEn
                  ? "Deleting..."
                  : "삭제 중..."
                : isEn
                  ? "Delete Test Upload"
                  : "검증용 게임 삭제"}
            </button>
          ) : null}
          {showHitlParam && initialRecipe.weight != null ? (
            <span className="text-xs text-slate-500">
              {isEn ? "Weight" : "난이도"} {initialRecipe.weight.toFixed(2)}
            </span>
          ) : null}
        </div>
      </div>

      <SlideViewer
        recipe={recipe}
        allGames={allGames}
        fromOfflineCache={fromCache}
        onChangePlayerCount={(c) => void handlePlayerCountChange(c)}
        onOpenPreStart={() => updateSession({ preStartDone: false })}
        onOpenQa={() => updateSession({ qaOpen: true })}
        onOpenOnboarding={() => setOnboardingOpen(true)}
        showDevMeta={showHitlParam}
      />

      {showHitlParam && hitlOpen ? (
        <HitlEditorLazy recipe={recipe} onRecipeUpdated={setRecipe} />
      ) : null}

      <OnboardingPanel
        isOpen={onboardingOpen}
        onClose={() => setOnboardingOpen(false)}
        catalog={allGames}
      />

      <QaDrawer
        isOpen={session.qaOpen}
        onClose={() => updateSession({ qaOpen: false })}
        gameTitle={isEn ? recipe.title_en : recipe.title_ko}
        chapterTitle={currentSceneMeta.chapterTitle}
        stepTitle={currentSceneMeta.stepTitle}
        sampleQuestions={sampleQuestions}
        showDevMeta={showHitlParam}
        variant={session.isLandscapeFullscreen ? "side" : "sheet"}
      />
    </div>
  );
}
