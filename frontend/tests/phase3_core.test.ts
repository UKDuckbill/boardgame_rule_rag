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
import {
  buildTabletopScene,
  computeBoardZoom,
  computeSubCropCells,
  hitTestTabletopItem,
  resolveStepCamera,
} from "../src/lib/tabletop-scene.ts";
import { formatPlayersCount, pickText } from "../src/lib/i18n.ts";
import type { GameRecipe, GameSummary, SlideStep } from "../src/types/recipe.ts";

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

test("buildTabletopScene accumulates persistent pieces across steps and generates action arrows", () => {
  const steps: SlideStep[] = [
    {
      step_id: "s_gems",
      title: "보석 배치",
      subtitle_dense: "d",
      subtitle_concise: "c",
      linked_node_ids: [],
      overlay_refs: [
        {
          ref_id: "gems",
          component_id: "c_gems",
          label: "보석",
          source_bbox: { page_index: 1, x: 0.1, y: 0.2, w: 0.1, h: 0.1, blend_mode: "multiply" },
          placement: {
            x: 0.27,
            y: 0.42,
            scale: 1,
            highlight: true,
            zone: "supply",
            persist: true,
            count_badge: "색당 4개",
          },
          fallback_icon: { shape: "token", color_hex: "#2563EB", short_label: "보석" },
        },
      ],
    },
    {
      step_id: "s_cards",
      title: "카드 배치",
      subtitle_dense: "d",
      subtitle_concise: "c",
      linked_node_ids: [],
      overlay_refs: [
        {
          ref_id: "cards",
          component_id: "c_cards",
          label: "개발카드",
          source_bbox: { page_index: 1, x: 0.5, y: 0.2, w: 0.2, h: 0.2, blend_mode: "multiply" },
          placement: { x: 0.5, y: 0.5, scale: 1, highlight: true, zone: "center", persist: true },
          fallback_icon: { shape: "card", color_hex: "#10B981", short_label: "카드" },
        },
      ],
      action_arrows: [{ from_zone: "supply", to_zone: "player_1", label: "보석 획득" }],
    },
  ];

  const scene0 = buildTabletopScene(steps, 0, 2);
  assert.equal(scene0.seats.length, 2);
  assert.equal(scene0.items.length, 1);
  assert.equal(scene0.items[0]?.isCurrentStep, true);

  const scene1 = buildTabletopScene(steps, 1, 4);
  assert.equal(scene1.seats.length, 4);
  assert.equal(scene1.items.length, 2);
  assert.equal(scene1.items.find((i) => i.ref.ref_id === "gems")?.isCurrentStep, false);
  assert.equal(scene1.items.find((i) => i.ref.ref_id === "cards")?.isCurrentStep, true);
  assert.equal(scene1.arrows.length, 1);
  assert.equal(scene1.arrows[0]?.label, "보석 획득");

  // Board layer must always sort before token/piece layers
  const layeredSteps: SlideStep[] = [
    {
      step_id: "s_board",
      title: "보드",
      subtitle_dense: "d",
      subtitle_concise: "c",
      linked_node_ids: [],
      overlay_refs: [
        {
          ref_id: "tok",
          component_id: "c_tok",
          label: "토큰",
          source_bbox: { page_index: 0, x: 0.1, y: 0.1, w: 0.1, h: 0.1, blend_mode: "multiply" },
          placement: { x: 0.5, y: 0.5, scale: 1, highlight: true, layer: "token" },
          fallback_icon: { shape: "token", color_hex: "#2563EB", short_label: "토큰" },
        },
        {
          ref_id: "map",
          component_id: "c_map",
          label: "맵",
          source_bbox: { page_index: 0, x: 0.1, y: 0.1, w: 0.5, h: 0.5, blend_mode: "normal" },
          placement: {
            x: 0.5,
            y: 0.5,
            w: 0.56,
            h: 0.56,
            scale: 1,
            highlight: true,
            layer: "board",
          },
          fallback_icon: { shape: "board", color_hex: "#1D4ED8", short_label: "맵" },
        },
      ],
    },
  ];
  const layered = buildTabletopScene(layeredSteps, 0, 2);
  assert.equal(layered.items[0]?.ref.ref_id, "map");
  assert.equal(layered.items[0]?.w, 0.56);
  assert.equal(layered.items[1]?.ref.ref_id, "tok");

  // zone: "all_players" replicates personal board across all active seats (2P vs 4P)
  const perPlayerSteps: SlideStep[] = [
    {
      step_id: "s_player_boards",
      title: "개인 보드",
      subtitle_dense: "d",
      subtitle_concise: "c",
      linked_node_ids: [],
      overlay_refs: [
        {
          ref_id: "p_board",
          component_id: "c_pb",
          label: "종족 보드",
          source_bbox: { page_index: 1, x: 0.1, y: 0.1, w: 0.2, h: 0.2, blend_mode: "normal" },
          placement: {
            x: 0.5,
            y: 0.8,
            scale: 1,
            highlight: true,
            zone: "all_players",
            layer: "board",
          },
          fallback_icon: { shape: "board", color_hex: "#B45309", short_label: "개인 보드" },
        },
      ],
    },
  ];
  const scene2pPersonal = buildTabletopScene(perPlayerSteps, 0, 2);
  assert.equal(scene2pPersonal.items.length, 2);
  assert.equal(scene2pPersonal.items[0]?.label, "종족 보드");
  assert.equal(scene2pPersonal.items[0]?.seatNumber, 1);
  assert.equal(scene2pPersonal.items[1]?.seatNumber, 2);
  assert.equal(buildTabletopScene(perPlayerSteps, 0, 4).items.length, 4);

  // Camera focus and hit testing
  const focusedStep: SlideStep = {
    step_id: "s_focus",
    title: "포커스",
    subtitle_dense: "d",
    subtitle_concise: "c",
    linked_node_ids: [],
    overlay_refs: [
      {
        ref_id: "research",
        component_id: "c_res",
        label: "연구 보드",
        source_bbox: { page_index: 1, x: 0.3, y: 0.1, w: 0.3, h: 0.2, blend_mode: "normal" },
        placement: { x: 0.68, y: 0.4, w: 0.25, h: 0.34, scale: 1, highlight: true, layer: "board" },
        fallback_icon: { shape: "board", color_hex: "#0F766E", short_label: "연구" },
      },
    ],
    camera_focus: { target_ref_id: "research", zoom: 2.2, dim_others: true },
  };
  const focusScene = buildTabletopScene([focusedStep], 0, 2);
  const cam = resolveStepCamera(focusedStep, focusScene);
  assert.equal(cam.focusedItemId, "research");
  assert.equal(cam.zoom, 2.2);
  assert.equal(cam.dimOthers, true);

  const hit = hitTestTabletopItem(focusScene, 0.5, 0.5, cam);
  assert.equal(hit?.ref.ref_id, "research");
  assert.ok(computeBoardZoom(focusScene.items[0]) >= 1.5);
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

test("i18n helpers, CSV import locale, and localized tabletop scene labels work cleanly", () => {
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

  const bilingualStep: SlideStep = {
    step_id: "s_bi",
    title: "준비",
    title_en: "Setup",
    subtitle_dense: "한글 설명",
    subtitle_dense_en: "English details",
    subtitle_concise: "요약",
    subtitle_concise_en: "Summary",
    linked_node_ids: [],
    overlay_refs: [
      {
        ref_id: "map_board",
        component_id: "c_map",
        label: "게임판",
        label_en: "Game Board",
        source_bbox: { page_index: 1, x: 0.1, y: 0.1, w: 0.3, h: 0.2, blend_mode: "normal" },
        placement: {
          x: 0.5,
          y: 0.4,
          scale: 1,
          highlight: true,
          zone: "center",
          layer: "board",
          count_badge: "1개",
          count_badge_en: "x1",
        },
        fallback_icon: {
          shape: "board",
          color_hex: "#1E293B",
          short_label: "게임판",
          short_label_en: "Board",
        },
      },
      {
        ref_id: "tokens",
        component_id: "c_tok",
        label: "파워 토큰",
        label_en: "Power Tokens",
        source_bbox: { page_index: 1, x: 0.5, y: 0.1, w: 0.1, h: 0.1, blend_mode: "multiply" },
        placement: {
          x: 0.5,
          y: 0.78,
          scale: 1,
          highlight: true,
          zone: "all_players",
          layer: "token",
        },
        fallback_icon: {
          shape: "token",
          color_hex: "#7E22CE",
          short_label: "파워",
          short_label_en: "Power",
        },
      },
    ],
    action_arrows: [
      {
        from_zone: "player_1",
        to_zone: "center",
        label: "배치",
        label_en: "Place",
      },
    ],
  };

  const sceneEn = buildTabletopScene([bilingualStep], 0, 2, "en");
  assert.equal(sceneEn.seats[0]?.label, "1P (You)");
  assert.equal(sceneEn.seats[1]?.label, "2P");
  assert.equal(sceneEn.items[0]?.countBadge, "x1");
  const arrow = sceneEn.arrows[0];
  assert.equal(arrow?.label, "Place");

  // Multi-tile individual sub_crops layout stays non-overlapping and aspect-preserved
  const cells = computeSubCropCells(
    10,
    20,
    210,
    110,
    Array.from({ length: 6 }, () => ({ sw: 84, sh: 52 })),
    3,
  );
  assert.equal(cells.length, 6);
  for (let i = 0; i < cells.length; i++) {
    const a = cells[i];
    assert.ok(a);
    assert.ok(a.dx >= 10 && a.dy >= 20 && a.dx + a.dw <= 220 && a.dy + a.dh <= 130);
    for (let j = i + 1; j < cells.length; j++) {
      const b = cells[j];
      assert.ok(b);
      const overlap =
        Math.max(0, Math.min(a.dx + a.dw, b.dx + b.dw) - Math.max(a.dx, b.dx)) *
        Math.max(0, Math.min(a.dy + a.dh, b.dy + b.dh) - Math.max(a.dy, b.dy));
      assert.equal(overlap, 0, "sub_crop tiles must not overlap");
    }
  }
});
