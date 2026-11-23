import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { BoardgameWorkspace } from "@/components/BoardgameWorkspace";
import { loadAllGamesServer, loadRecipeBySlugServer } from "@/lib/server-recipes";

export const dynamic = "force-dynamic";

interface GamePageProps {
  params: Promise<{ slug: string }>;
}

export async function generateMetadata({ params }: GamePageProps): Promise<Metadata> {
  const { slug } = await params;
  const recipe = await loadRecipeBySlugServer(slug);
  if (!recipe) {
    return { title: "게임을 찾을 수 없습니다" };
  }
  return {
    title: `${recipe.title_ko} (${recipe.title_en}) 세팅·룰 가이드`,
    description: `${recipe.tagline_ko} — ${recipe.supported_player_counts.join(", ")}인 세팅 및 6대 챕터 자막 가이드`,
    keywords: [
      recipe.title_ko,
      recipe.title_en,
      "보드게임 룰",
      "보드게임 세팅",
      ...recipe.canonical_mechanics,
    ],
  };
}

export default async function GameGuidePage({ params }: GamePageProps) {
  const { slug } = await params;
  const [recipe, allGames] = await Promise.all([
    loadRecipeBySlugServer(slug),
    loadAllGamesServer(),
  ]);

  if (!recipe) {
    notFound();
  }

  return <BoardgameWorkspace initialRecipe={recipe} allGames={allGames} />;
}
