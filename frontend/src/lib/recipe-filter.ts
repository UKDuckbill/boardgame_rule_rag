import type { GameRecipe } from "@/types/recipe";

export function filterRecipeClientSide(
  recipe: GameRecipe,
  playerCount: number,
  factionId?: string | null,
): GameRecipe {
  return {
    ...recipe,
    chapters: recipe.chapters.map((chapter) => ({
      ...chapter,
      steps: chapter.steps.filter(
        (step) =>
          (!step.player_counts || step.player_counts.includes(playerCount)) &&
          (!factionId || !step.factions || step.factions.includes(factionId)),
      ),
    })),
  };
}
