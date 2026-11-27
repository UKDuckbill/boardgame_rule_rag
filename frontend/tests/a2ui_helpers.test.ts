import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";

import {
  contrastInk,
  fallbackToComponentIcon,
  resolveComponentIcon,
  resolveEffectiveStepScene,
  resolveVariantCount,
  shadeHex,
} from "../src/lib/a2ui-helpers.ts";
import type { GameRecipe } from "../src/types/recipe.ts";

test("a2ui-helpers resolveComponentIcon, contrastInk, and variant counts cleanly", () => {
  assert.equal(contrastInk("#FFFFFF"), "#1A1406");
  assert.equal(contrastInk("#1A1406"), "#FFFFFF");
  assert.match(shadeHex("#3C9A5A", 0.3), /^#[0-9a-f]{6}$/i);

  const count = resolveVariantCount(3, {
    count_by_players: { "2": 4, "3": 5, "4": 7 },
    count_formula: "player_count + 1",
    count: 9,
  });
  assert.equal(count, 5);

  const fromFallback = fallbackToComponentIcon({
    shape: "card_square",
    color_hex: "#7B4FC4",
    short_label: "귀족",
    is_double_sided: true,
    back_label: "뒷면",
  });
  assert.equal(fromFallback.shape, "card_square");
  assert.equal(fromFallback.faces?.back_label, "뒷면");

  const resolved = resolveComponentIcon({
    component_id: "g:comp:meeple",
    label: "미플",
    kind: "meeple",
    role: "player_board",
    default_zone: "all_players",
    per_player: true,
    icon: {
      shape: "meeple",
      player_color: true,
      label: "일꾼",
    },
  }, null, 1);
  assert.equal(resolved.color_hex, "#2F6FD0");
});

test("a2ui_splendor fixture covers component_focus, action_flow, anatomy, and table scenes", () => {
  const fixturePath = path.resolve(process.cwd(), "e2e/fixtures/a2ui_splendor.json");
  const recipe = JSON.parse(fs.readFileSync(fixturePath, "utf-8")) as GameRecipe;

  assert.ok(recipe.components && recipe.components.length >= 4);
  const steps = recipe.chapters.flatMap((ch) =>
    ch.steps.map((st) => ({ chapterId: ch.chapter_id, step: st })),
  );
  const sceneTypes = new Set(
    steps.map((s) =>
      resolveEffectiveStepScene(s.step, s.chapterId, recipe.component_layouts ?? {}, recipe.tracks ?? []).type,
    ),
  );
  assert.ok(sceneTypes.has("component_focus"));
  assert.ok(sceneTypes.has("action_flow"));
  assert.ok(sceneTypes.has("anatomy"));
  assert.ok(sceneTypes.has("table"));
  assert.ok(sceneTypes.has("concept"));
});
