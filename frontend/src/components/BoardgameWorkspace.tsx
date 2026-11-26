"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, Crosshair, Trash2 } from "lucide-react";

import { HitlEditorPanel } from "@/components/HitlEditor/HitlEditorPanel";
import { LanguageToggle } from "@/components/LanguageToggle";
import { OnboardingPanel } from "@/components/Onboarding/OnboardingPanel";
import { QaDrawer } from "@/components/QaDrawer/QaDrawer";
import { SlideViewer } from "@/components/SlideViewer/SlideViewer";
import { useAssistant } from "@/context/AssistantContext";
import { useByodPdf } from "@/hooks/useByodPdf";
import {
  deleteUploadedGame,
  fetchRecipeWithOfflineCache,
  filterRecipeClientSide,
  getApiBaseUrl,
} from "@/lib/api";
import type { GameRecipe, GameSummary, Locale } from "@/types/recipe";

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
  const { player_count, locale, setGameSession } = useAssistant();
  const isEn = locale === "en";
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
  const [deletingDraft, setDeletingDraft] = useState(false);

  const isUploadedDraft =
    initialRecipe.recipe_version.includes("draft") || initialRecipe.official_pdf.publisher === "TBD";

  const handleDeleteUploadedDraft = async () => {
    if (deletingDraft) return;
    setDeletingDraft(true);
    try {
      await deleteUploadedGame(initialRecipe.game_id);
      router.push("/");
    } catch {
      setDeletingDraft(false);
    }
  };

  const pdfController = useByodPdf();
  const { loadCachedByodPdfForGame, loadPdfFromUrl } = pdfController;

  useEffect(() => {
    let active = true;
    void loadCachedByodPdfForGame(initialRecipe.game_id).then((loadedFromIdb) => {
      if (!active || loadedFromIdb) return;
      void loadPdfFromUrl(
        `${getApiBaseUrl()}/api/v1/dev/rulebooks/${initialRecipe.game_id}`,
        `${initialRecipe.game_id}.pdf (로컬 자동 로드)`,
        { silentIfMissing: true },
      );
    });
    return () => {
      active = false;
    };
  }, [initialRecipe.game_id, loadCachedByodPdfForGame, loadPdfFromUrl]);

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

  const handlePlayerCountChange = (nextCount: number) => {
    setSelectedCount(nextCount);
  };

  const sampleQuestions = SAMPLE_QUESTIONS_BY_GAME[initialRecipe.game_id]?.[locale] ?? [
    isEn
      ? "Are there any player-count exceptions on this step?"
      : "이 단계에서 인원수별 예외 규칙이 있나요?",
  ];

  return (
    <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-400 hover:text-amber-300"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          {isEn ? "Back to Catalog" : "전체 게임 카탈로그로 돌아가기"}
        </Link>
        <div className="flex flex-wrap items-center gap-3">
          <LanguageToggle />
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
          {isUploadedDraft ? (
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
          <span className="text-xs text-slate-500">
            BGG #{initialRecipe.bgg_id} · {isEn ? "Weight" : "난이도"}{" "}
            {initialRecipe.weight.toFixed(2)}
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

      <OnboardingPanel
        isOpen={onboardingOpen}
        onClose={() => setOnboardingOpen(false)}
        catalog={allGames}
      />

      <QaDrawer
        isOpen={qaOpen}
        onClose={() => setQaOpen(false)}
        gameTitle={isEn ? recipe.title_en : recipe.title_ko}
        sampleQuestions={sampleQuestions}
      />
    </div>
  );
}
