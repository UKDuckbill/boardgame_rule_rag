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
import type { GameRecipe, OverlayRef, SlideStep } from "../src/types/recipe.ts";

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

test("asymmetric player_1..player_4 zones project cleanly onto active seats without badge overlap", () => {
  const mkSeatRef = (zone: "player_1" | "player_2" | "player_3" | "player_4", label: string): OverlayRef => ({
    ref_id: `asym_${zone}`,
    component_id: `asym:comp:${zone}`,
    label,
    source_bbox: { page_index: 0, x: 0.1, y: 0.1, w: 0.2, h: 0.2, blend_mode: "multiply" },
    placement: { x: 0.5, y: 0.5, w: 0.14, h: 0.14, scale: 1.0, highlight: true, zone, layer: "board", persist: true },
    fallback_icon: { shape: "board", color_hex: "#0F766E", short_label: label },
  });
  const step: SlideStep = {
    step_id: "asym_setup",
    title: "비대칭 개인 보드",
    subtitle_dense: "각 좌석 세력 보드",
    subtitle_concise: "세력 보드",
    linked_node_ids: [],
    overlay_refs: [
      mkSeatRef("player_1", "고양이 보드"),
      mkSeatRef("player_2", "이어리 보드"),
      mkSeatRef("player_3", "우드랜드"),
      mkSeatRef("player_4", "방랑자"),
    ],
  };

  const scene2p = buildTabletopScene([step], 0, 2);
  assert.deepEqual(
    scene2p.items.map((item) => item.id),
    ["asym_player_1", "asym_player_2"],
  );

  for (const pc of [2, 3, 4]) {
    const scene = buildTabletopScene([step], 0, pc);
    assert.equal(scene.items.length, pc);
    const boxes: NormalizedRect[] = [
      ...computeSeatBadgeRects(scene.seats),
      ...scene.items.map(computeTabletopItemRect),
    ];
    for (let i = 0; i < boxes.length; i++) {
      for (let j = i + 1; j < boxes.length; j++) {
        const iou = computeRectIoU(boxes[i], boxes[j]);
        assert.ok(
          iou <= 0.01,
          `asymmetric (${pc}P) overlap IoU=${iou.toFixed(3)} between ${boxes[i].id} and ${boxes[j].id}`,
        );
      }
    }
  }
});
