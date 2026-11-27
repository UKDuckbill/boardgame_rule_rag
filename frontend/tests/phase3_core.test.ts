import assert from "node:assert/strict";
import test from "node:test";

import {
  clampBBox,
  createBBoxFromDrag,
  moveBBoxByDelta,
  normalizedToPixels,
  updateOverlayInRecipe,
} from "../src/lib/bbox-math.ts";
import {
  detectAndImportExperience,
  mergePlayedProfiles,
  parseBggCollectionCsv,
  parseBgStatsExport,
} from "../src/lib/csv-import.ts";
import { formatPlayersCount, pickText } from "../src/lib/i18n.ts";
import type { GameRecipe, GameSummary } from "../src/types/recipe.ts";

const CATALOG: GameSummary[] = [
  {
    game_id: "splendor",
    slug: "splendor",
    title_ko: "스플렌더",
    title_en: "Splendor",
    bgg_id: 148228,
    supported_player_counts: [2, 3, 4],
    weight: 1.78,
    canonical_mechanics: ["cm:engine_building"],
    tagline_ko: "보석 엔진",
  },
  {
    game_id: "orleans",
    slug: "orleans",
    title_ko: "오를레앙",
    title_en: "Orléans",
    bgg_id: 164928,
    supported_player_counts: [2, 3, 4],
    weight: 3.03,
    canonical_mechanics: ["cm:bag_building"],
    tagline_ko: "백 빌딩",
  },
  {
    game_id: "gaia_project",
    slug: "gaia-project",
    title_ko: "가이아 프로젝트",
    title_en: "Gaia Project",
    bgg_id: 220308,
    supported_player_counts: [2, 3, 4],
    weight: 4.4,
    canonical_mechanics: ["cm:variable_player_powers"],
    tagline_ko: "우주 유로",
  },
];

test("parseBggCollectionCsv maps BGG IDs, handles quoted commas, and classifies skill tiers", () => {
  const csv = [
    "objectname,objectid,own,numplays,rating",
    '"Splendor, Revised",148228,1,12,8.5',
    '"Orleans",164928,1,2,7.0',
    '"Unknown Game",999999,1,3,6.0',
  ].join("\n");

  const result = parseBggCollectionCsv(csv, CATALOG);
  assert.equal(result.format, "bgg_csv");
  assert.equal(result.matchedCount, 2);
  assert.equal(result.unmatchedCount, 1);

  const splendor = result.entries.find((e) => e.game_id === "splendor");
  const orleans = result.entries.find((e) => e.game_id === "orleans");
  assert.equal(splendor?.skill_level, "mastered");
  assert.equal(splendor?.play_count, 12);
  assert.equal(orleans?.skill_level, "played");
});

test("parseBgStatsExport parses JSON export with play counts", () => {
  const jsonText = JSON.stringify({
    games: [
      { id: 1, bggId: 220308, name: "Gaia Project" },
      { id: 2, bggId: 123456, name: "Other" },
    ],
    plays: [
      { gameRefId: 1, ignored: false },
      { gameRefId: 1, ignored: false },
      { gameRefId: 1, ignored: false },
      { gameRefId: 1, ignored: false },
      { gameRefId: 1, ignored: false },
      { gameRefId: 1, ignored: true },
    ],
  });

  const result = detectAndImportExperience("BGStatsExport.json", jsonText, CATALOG);
  assert.equal(result.format, "bgstats_json");
  assert.equal(result.matchedCount, 1);
  assert.equal(result.entries[0]?.game_id, "gaia_project");
  assert.equal(result.entries[0]?.play_count, 5);
  assert.equal(result.entries[0]?.skill_level, "mastered");

  const merged = mergePlayedProfiles(
    [{ game_id: "splendor", title: "스플렌더", skill_level: "played", play_count: 2 }],
    [{ game_id: "splendor", title: "스플렌더", skill_level: "mastered", play_count: 8 }],
  );
  assert.equal(merged[0]?.skill_level, "mastered");
  assert.equal(merged[0]?.play_count, 8);
});

test("parseBgStatsExport handles CSV fallback, invalid JSON, and dynamic catalog warning", () => {
  const csv = "name,bggId,plays\nSplendor,148228,1";
  const res = parseBgStatsExport(csv, CATALOG);
  assert.equal(res.format, "bgstats_csv");
  assert.equal(res.matchedCount, 1);

  const broken = parseBgStatsExport("{broken json payload", CATALOG);
  assert.equal(broken.format, "bgstats_json");
  assert.equal(broken.entries.length, 0);
  assert.ok(broken.warnings.some((w) => w.includes("JSON")));

  const unmatched = parseBggCollectionCsv("objectname,objectid,own,numplays\nFoo,999,1,1", CATALOG);
  assert.ok(unmatched.warnings[0]?.includes(`${CATALOG.length}종`));
});

test("bbox-math normalizes drag rectangles, clamps boundaries, and updates recipe immutably", () => {
  const dragged = createBBoxFromDrag(
    { x: 100, y: 50 },
    { x: 300, y: 250 },
    1000,
    500,
    2,
    "multiply",
  );
  assert.deepEqual(dragged, {
    page_index: 2,
    x: 0.1,
    y: 0.1,
    w: 0.2,
    h: 0.4,
    blend_mode: "multiply",
  });

  const nudged = moveBBoxByDelta(dragged, 0.9, 0.9);
  assert.equal(nudged.x, 0.8);
  assert.equal(nudged.y, 0.6);

  const clamped = clampBBox({
    page_index: -1,
    x: -0.2,
    y: 0.95,
    w: 0.5,
    h: 0.5,
    blend_mode: "normal",
  });
  assert.equal(clamped.page_index, 0);
  assert.equal(clamped.x, 0);
  assert.equal(clamped.h, 0.05);

  const px = normalizedToPixels(dragged, 1000, 500);
  assert.deepEqual(px, { x: 100, y: 50, w: 200, h: 200 });

  const recipe: GameRecipe = {
    game_id: "splendor",
    slug: "splendor",
    title_ko: "스플렌더",
    title_en: "Splendor",
    bgg_id: 148228,
    supported_player_counts: [2],
    weight: 1.78,
    canonical_mechanics: [],
    tagline_ko: "",
    official_pdf: { publisher: "Space Cowboys", language: "en", cors_friendly: false },
    recipe_version: "1.0.0",
    chapters: [
      {
        chapter_id: "setup",
        title: "2. 세팅",
        summary: "",
        steps: [
          {
            step_id: "s1",
            title: "보석",
            subtitle_dense: "d",
            subtitle_concise: "c",
            linked_node_ids: [],
            overlay_refs: [],
          },
        ],
      },
    ],
  };

  const updated = updateOverlayInRecipe(recipe, "s1", {
    ref_id: "r1",
    component_id: "c1",
    label: "보석",
    source_bbox: dragged,
    placement: { x: 0.5, y: 0.5, scale: 1, highlight: true },
    fallback_icon: { shape: "token", color_hex: "#2563EB", short_label: "보석" },
  });
  assert.equal(recipe.chapters[0].steps[0].overlay_refs.length, 0);
  assert.equal(updated.chapters[0].steps[0].overlay_refs.length, 1);
});

test("verify-pdf-worker validates presence and rejects missing worker directory", async () => {
  const fs = await import("node:fs");
  const os = await import("node:os");
  const path = await import("node:path");
  const { verifyPdfWorkerFile } = await import("../scripts/verify-pdf-worker.mjs");

  const okRes = verifyPdfWorkerFile(process.cwd());
  assert.equal(okRes.ok, true);

  const emptyTmp = fs.mkdtempSync(path.join(os.tmpdir(), "pdf-worker-missing-"));
  const badRes = verifyPdfWorkerFile(emptyTmp);
  assert.equal(badRes.ok, false);
  fs.rmSync(emptyTmp, { recursive: true, force: true });
});

test("i18n helpers and CSV import locale work cleanly", () => {
  assert.equal(pickText("혁신의 시대", "Age of Innovation", "ko"), "혁신의 시대");
  assert.equal(pickText("혁신의 시대", "Age of Innovation", "en"), "Age of Innovation");
  assert.equal(pickText("한국어 전용", undefined, "en"), "한국어 전용");
  assert.equal(formatPlayersCount(4, "ko"), "4인");
  assert.equal(formatPlayersCount(4, "en"), "4P");

  const importedEn = parseBggCollectionCsv(
    "objectname,objectid,own,numplays\nSplendor,148228,1,3",
    CATALOG,
    "en",
  );
  assert.equal(importedEn.entries[0]?.title, "Splendor");

  const unmatchedEn = parseBggCollectionCsv(
    "objectname,objectid,own,numplays\nUnknown,999999,1,1",
    CATALOG,
    "en",
  );
  assert.ok(unmatchedEn.warnings[0]?.includes("No games matched"));
});
