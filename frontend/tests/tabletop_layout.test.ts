import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";

import {
  evaluateAmountFormula,
  resolveMutationDestinationLabel,
  resolveSubtitleQtyTokens,
} from "../src/lib/recipe-eval.ts";
import type { GameRecipe } from "../src/types/recipe.ts";

const RECIPES_DIR = path.resolve(process.cwd(), "..", "data", "recipes");

function filterRecipeSteps(recipe: GameRecipe, playerCount: number) {
  return recipe.chapters.flatMap((chapter) =>
    chapter.steps.filter(
      (step) =>
        !step.player_counts ||
        step.player_counts.length === 0 ||
        step.player_counts.includes(playerCount),
    ),
  );
}

test("all pilot recipes evaluate subtitle qty tokens and destination labels cleanly across player counts", () => {
  const recipeFiles = fs
    .readdirSync(RECIPES_DIR)
    .filter((f) => f.endsWith(".json"))
    .sort();
  assert.ok(recipeFiles.length >= 6);

  for (const fileName of recipeFiles) {
    const raw = fs.readFileSync(path.join(RECIPES_DIR, fileName), "utf8");
    const recipe = JSON.parse(raw) as GameRecipe;
    const components = recipe.components ?? [];
    const layouts = recipe.component_layouts ?? {};

    for (const pc of recipe.supported_player_counts) {
      const steps = filterRecipeSteps(recipe, pc);
      assert.ok(steps.length > 0, `${recipe.game_id} (${pc}P) must have steps`);

      for (const step of steps) {
        const denseKo = resolveSubtitleQtyTokens(step.subtitle_dense, step, components, pc);
        const conciseKo = resolveSubtitleQtyTokens(step.subtitle_concise, step, components, pc);
        assert.ok(!denseKo.includes("{qty:"), `${recipe.game_id}/${step.step_id} unresolved {qty:} in dense`);
        assert.ok(!conciseKo.includes("{qty:"), `${recipe.game_id}/${step.step_id} unresolved {qty:} in concise`);

        for (const mut of step.mutations ?? []) {
          if (mut.amount_formula) {
            const val = evaluateAmountFormula(mut.amount_formula, pc);
            assert.ok(val !== null && Number.isFinite(val), `${recipe.game_id}/${step.step_id} bad formula`);
          }
          if (mut.to_component_id || mut.to_zone_id || mut.to_zone) {
            const label = resolveMutationDestinationLabel(mut, components, "ko", layouts);
            assert.ok(label && label.length > 0, `${recipe.game_id}/${step.step_id} empty destination label`);
          }
        }
      }
    }
  }
});
