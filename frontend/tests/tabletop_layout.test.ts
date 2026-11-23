import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";

import {
  buildTabletopScene,
  computeCropGridLayout,
  computePdfRenderScale,
  computeRectIoU,
  computeSeatBadgeRects,
  computeTabletopItemRect,
  type NormalizedRect,
} from "../src/lib/tabletop-scene.ts";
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

test("real tabletop scene and crop grid layout have zero overlaps across all pilot games", () => {
  const recipeFiles = fs
    .readdirSync(RECIPES_DIR)
    .filter((f) => f.endsWith(".json"))
    .sort();
  assert.ok(recipeFiles.length >= 6);

  for (const fileName of recipeFiles) {
    const raw = fs.readFileSync(path.join(RECIPES_DIR, fileName), "utf8");
    const recipe = JSON.parse(raw) as GameRecipe;

    for (const pc of recipe.supported_player_counts) {
      const steps = filterRecipeSteps(recipe, pc);

      for (let idx = 0; idx < steps.length; idx++) {
        const step = steps[idx];
        const cropBoxes = computeCropGridLayout(step.overlay_refs ?? []);
        for (let i = 0; i < cropBoxes.length; i++) {
          const boxA = cropBoxes[i];
          assert.ok(
            Math.max(boxA.dw, boxA.dh) >= 48 && Math.min(boxA.dw, boxA.dh) >= 24,
            `${recipe.game_id}/${step.step_id}/${boxA.ref.ref_id} crop too small (${boxA.dw.toFixed(1)}x${boxA.dh.toFixed(1)})`,
          );
          for (let j = i + 1; j < cropBoxes.length; j++) {
            const cropIoU = computeRectIoU(boxA.normRect, cropBoxes[j].normRect);
            assert.ok(
              cropIoU <= 0.01,
              `${recipe.game_id} (${pc}P) crop overlap IoU=${cropIoU.toFixed(3)} between ${boxA.ref.ref_id} and ${cropBoxes[j].ref.ref_id}`,
            );
          }
        }
      }

      // Check cumulative final scene seats + placed items against real tabletop-scene geometry
      const finalScene = buildTabletopScene(steps, Math.max(0, steps.length - 1), pc);
      const boxes: NormalizedRect[] = [
        ...computeSeatBadgeRects(finalScene.seats),
        ...finalScene.items.map(computeTabletopItemRect),
      ];
      for (let i = 0; i < boxes.length; i++) {
        for (let j = i + 1; j < boxes.length; j++) {
          const iou = computeRectIoU(boxes[i], boxes[j]);
          assert.ok(
            iou <= 0.01,
            `${recipe.game_id} (${pc}P) tabletop overlap IoU=${iou.toFixed(3)} between ${boxes[i].id} and ${boxes[j].id}`,
          );
        }
      }
    }
  }
});

test("computePdfRenderScale caps mobile viewports at <= 2.0", () => {
  assert.ok(computePdfRenderScale(2.5, 390, 3) <= 2.0);
  assert.ok(computePdfRenderScale(1.0, 390, 2) <= 2.0);
  assert.equal(computePdfRenderScale(2.3, 1440, 2), 3.5);
  assert.equal(computePdfRenderScale(1.0, 1440, 2), 2.5);
});
