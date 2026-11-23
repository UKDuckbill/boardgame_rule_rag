"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, Compass, Crosshair } from "lucide-react";

import { HitlEditorPanel } from "@/components/HitlEditor/HitlEditorPanel";
import { OnboardingPanel } from "@/components/Onboarding/OnboardingPanel";
import { QaDrawer } from "@/components/QaDrawer/QaDrawer";
import { SlideViewer } from "@/components/SlideViewer/SlideViewer";
import { useAssistant } from "@/context/AssistantContext";
import { useByodPdf } from "@/hooks/useByodPdf";
import {
  fetchRecipeWithOfflineCache,
  fetchRecommendations,
  filterRecipeClientSide,
  getApiBaseUrl,
} from "@/lib/api";
import type { RecommendationItem } from "@/types/qa";
import type { GameRecipe, GameSummary } from "@/types/recipe";

interface BoardgameWorkspaceProps {
  initialRecipe: GameRecipe;
  allGames: GameSummary[];
}

const SAMPLE_QUESTIONS_BY_GAME: Record<string, string[]> = {
  splendor: [
    "같은 색 보석 2개 가져가는 조건이 뭔가요?",
    "황금 토큰이 다 떨어졌을 때도 예약이 가능한가요?",
  ],
  century_spice_road: [
    "캐러밴 큐브가 10개를 넘으면 어떻게 되나요?",
    "시장 카드 위에 올려진 큐브는 누가 가져가나요?",
  ],
  orleans: [
    "개인 시장이 꽉 차면 더 뽑을 수 있나요?",
    "수도사(조커)는 공익 사업 보드에도 쓸 수 있나요?",
  ],
  quacks_of_quedlinburg: [
    "하얀 칩 8이 되어 폭발했는데 플라스크를 쓸 수 있나요?",
    "폭발하면 점수랑 구매 둘 다 못 받나요?",
  ],
  age_of_innovation: [
    "파워 리치할 때 승점은 얼마나 잃나요?",
    "파워 소각은 언제 어떻게 할 수 있나요?",
  ],
  gaia_project: [
    "테라너스 종족도 가이아 구역 파워가 1번 그릇으로 돌아가나요?",
    "QIC를 여러 개 써서 항해 거리를 중복으로 늘릴 수 있나요?",
  ],
};

export function BoardgameWorkspace({ initialRecipe, allGames }: BoardgameWorkspaceProps) {
  const { player_count, player_profile, setGameSession } = useAssistant();
  const resolvedDefaultCount = initialRecipe.supported_player_counts.includes(player_count)
    ? player_count
    : initialRecipe.supported_player_counts[0];
  const [selectedCount, setSelectedCount] = useState<number>(resolvedDefaultCount);

  useEffect(() => {
    setSelectedCount(
      initialRecipe.supported_player_counts.includes(player_count)
        ? player_count
        : initialRecipe.supported_player_counts[0],
    );
    // Sync initial selection only when switching games
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialRecipe.game_id]);

  const [recipe, setRecipe] = useState<GameRecipe>(() =>
    filterRecipeClientSide(initialRecipe, resolvedDefaultCount),
  );
  const [fromCache, setFromCache] = useState(false);
  const [qaOpen, setQaOpen] = useState(false);
  const [onboardingOpen, setOnboardingOpen] = useState(false);
  const [hitlOpen, setHitlOpen] = useState(false);
  const [recommendations, setRecommendations] = useState<RecommendationItem[]>([]);

  const pdfController = useByodPdf();
  const { loadPdfFromUrl } = pdfController;

  useEffect(() => {
    void loadPdfFromUrl(
      `${getApiBaseUrl()}/api/v1/dev/rulebooks/${initialRecipe.game_id}`,
      `${initialRecipe.game_id}.pdf (로컬 자동 로드)`,
      { silentIfMissing: true },
    );
  }, [initialRecipe.game_id, loadPdfFromUrl]);

  useEffect(() => {
    let active = true;
    setGameSession(initialRecipe.game_id, selectedCount);
    void fetchRecipeWithOfflineCache(initialRecipe.game_id, selectedCount, initialRecipe).then(
      ({ recipe: loaded, fromCache: cached }) => {
        if (!active) return;
        setRecipe(loaded);
        setFromCache(cached);
      },
    );
    return () => {
      active = false;
    };
  }, [initialRecipe, selectedCount, setGameSession]);

  useEffect(() => {
    const played = player_profile.map((p) => p.game_id);
    if (played.length === 0) {
      setRecommendations([]);
      return;
    }
    void fetchRecommendations(played, 3, [initialRecipe.game_id]).then((recs) =>
      setRecommendations(recs.filter((r) => r.game_id !== initialRecipe.game_id)),
    );
  }, [player_profile, initialRecipe.game_id]);

  const handlePlayerCountChange = (nextCount: number) => {
    setSelectedCount(nextCount);
  };

  const sampleQuestions = SAMPLE_QUESTIONS_BY_GAME[initialRecipe.game_id] ?? [
    "이 단계에서 인원수별 예외 규칙이 있나요?",
  ];

  return (
    <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-400 hover:text-amber-300"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          전체 게임 카탈로그로 돌아가기
        </Link>
        <div className="flex items-center gap-3">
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
            HITL 좌표 보정 {hitlOpen ? "닫기" : "열기"}
          </button>
          <span className="text-xs text-slate-500">
            BGG #{initialRecipe.bgg_id} · 난이도 {initialRecipe.weight.toFixed(2)}
          </span>
        </div>
      </div>

      <SlideViewer
        recipe={recipe}
        allGames={allGames}
        fromOfflineCache={fromCache}
        pdfController={pdfController}
        onChangePlayerCount={(c) => void handlePlayerCountChange(c)}
        onOpenQa={() => setQaOpen(true)}
        onOpenOnboarding={() => setOnboardingOpen(true)}
      />

      {hitlOpen ? (
        <HitlEditorPanel
          recipe={recipe}
          pdfController={pdfController}
          onRecipeUpdated={setRecipe}
        />
      ) : null}

      {recommendations.length > 0 ? (
        <section className="mt-6 rounded-2xl border border-slate-800 bg-slate-900/60 p-4">
          <div className="mb-3 flex items-center gap-2 text-xs font-semibold text-sky-300">
            <Compass className="h-4 w-4" />
            선택하신 경험 게임 기반 온톨로지 추천
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            {recommendations.map((rec) => {
              const targetSlug =
                allGames.find((g) => g.game_id === rec.game_id)?.slug ??
                rec.game_id.replaceAll("_", "-");
              return (
                <Link
                  key={rec.game_id}
                  href={`/games/${targetSlug}`}
                  className="rounded-xl border border-slate-800 bg-slate-950 p-3 hover:border-amber-500/40"
                >
                  <div className="text-sm font-semibold text-slate-100">{rec.title_ko}</div>
                  <div className="mt-1 text-xs text-slate-400">{rec.reason_ko}</div>
                </Link>
              );
            })}
          </div>
        </section>
      ) : null}

      <OnboardingPanel
        isOpen={onboardingOpen}
        onClose={() => setOnboardingOpen(false)}
        catalog={allGames}
      />

      <QaDrawer
        isOpen={qaOpen}
        onClose={() => setQaOpen(false)}
        gameTitleKo={recipe.title_ko}
        sampleQuestions={sampleQuestions}
      />
    </div>
  );
}
