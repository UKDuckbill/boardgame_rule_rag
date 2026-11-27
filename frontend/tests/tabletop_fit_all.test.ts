import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";

import { filterRecipeClientSide } from "../src/lib/recipe-filter.ts";
import {
  detectAndImportExperience,
  parseBgStatsExport,
  parseBggCollectionCsv,
} from "../src/lib/csv-import.ts";
import {
  buildTabletopScene,
  computeFitAllCamera,
  computeRectIoU,
  computeSeatBadgeRects,
  computeTabletopItemRect,
  evaluateAmountFormula,
  resolveMutationDestinationLabel,
  resolveStepCamera,
  resolveSubtitleQtyTokens,
  SEAT_BADGE_HEIGHT,
  SEAT_BADGE_WIDTH,
  TABLETOP_LOGICAL_HEIGHT,
  TABLETOP_LOGICAL_WIDTH,
} from "../src/lib/tabletop-scene.ts";
import type { GameRecipe, GameSummary } from "../src/types/recipe.ts";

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

test("step 0 full-table camera never clips seats or items across all pilot games and player counts", () => {
  const recipeFiles = fs
    .readdirSync(RECIPES_DIR)
    .filter((f) => f.endsWith(".json"))
    .sort();
  assert.ok(recipeFiles.length >= 6);

  for (const file of recipeFiles) {
    const recipe = JSON.parse(
      fs.readFileSync(path.join(RECIPES_DIR, file), "utf-8"),
    ) as GameRecipe;

    for (const playerCount of recipe.supported_player_counts) {
      const steps = filterRecipeSteps(recipe, playerCount);
      assert.ok(steps.length > 0, `${file} ${playerCount}P should have steps`);

      const scene = buildTabletopScene(steps, 0, playerCount, "ko", recipe.components ?? []);
      assert.equal(scene.seats.length, playerCount, `${file} should render ${playerCount} seats`);

      const cam = resolveStepCamera(steps[0], scene, 0);
      const fitCam = computeFitAllCamera(scene);
      assert.equal(cam.zoom, fitCam.zoom);
      assert.ok(cam.zoom <= 1.05, `${file} ${playerCount}P initial zoom=${cam.zoom} too zoomed`);

      const halfW = 0.5 / cam.zoom;
      const halfH = 0.5 / cam.zoom;
      const viewLeft = cam.centerX - halfW;
      const viewRight = cam.centerX + halfW;
      const viewTop = cam.centerY - halfH;
      const viewBottom = cam.centerY + halfH;

      const badgeHalfW = SEAT_BADGE_WIDTH / TABLETOP_LOGICAL_WIDTH / 2;
      const badgeHalfH = SEAT_BADGE_HEIGHT / TABLETOP_LOGICAL_HEIGHT / 2;
      for (const seat of scene.seats) {
        const sLeft = seat.x - badgeHalfW;
        const sRight = seat.x + badgeHalfW;
        const sTop = seat.y - badgeHalfH;
        const sBottom = seat.y + badgeHalfH;
        assert.ok(
          sLeft >= viewLeft - 0.02 &&
            sRight <= viewRight + 0.02 &&
            sTop >= viewTop - 0.02 &&
            sBottom <= viewBottom + 0.02,
          `${file} ${playerCount}P seat ${seat.zone} clipped by step 0 camera`,
        );
      }

      for (const item of scene.items) {
        const iLeft = item.x - item.w / 2;
        const iRight = item.x + item.w / 2;
        const iTop = item.y - item.h / 2;
        const iBottom = item.y + item.h / 2;
        assert.ok(
          iLeft >= viewLeft - 0.02 &&
            iRight <= viewRight + 0.02 &&
            iTop >= viewTop - 0.02 &&
            iBottom <= viewBottom + 0.02,
          `${file} ${playerCount}P item ${item.id} clipped by step 0 camera`,
        );
      }
    }
  }
});

test("evaluateAmountFormula resolves player-count expressions deterministically", () => {
  assert.equal(evaluateAmountFormula("player_count", 4), 4);
  assert.equal(evaluateAmountFormula("player_count + 2", 3), 5);
  assert.equal(evaluateAmountFormula("2 * player_count - 1", 4), 7);
  assert.equal(evaluateAmountFormula(5, 2), 5);
  assert.equal(evaluateAmountFormula("  12 ", 4), 12);
  assert.equal(evaluateAmountFormula("alert(1)", 4), null);
  assert.equal(evaluateAmountFormula(null, 4), null);
});

test("BGG CSV and BG Stats import preserve uncataloged titles and track excluded expansions", () => {
  const miniCatalog: GameSummary[] = [
    {
      game_id: "splendor",
      slug: "splendor",
      title_ko: "스플렌더",
      title_en: "Splendor",
      bgg_id: 148228,
      edition: "base",
      supported_player_counts: [2, 3, 4],
      canonical_mechanics: [],
      tagline_ko: "보석 모으기",
      weight: 1.79,
      expansions: [],
    },
  ];

  const csv = [
    "objectname,objectid,itemtype,own,numplays,rating",
    '"Splendor",148228,standalone,1,6,8',
    '"Cities of Splendor",220653,expansion,1,2,7',
    '"Cascadia",295947,standalone,1,4,8.2',
    '"Wishlisted Game",111111,standalone,0,0,',
  ].join("\n");

  const withoutExp = parseBggCollectionCsv(csv, miniCatalog, "ko", {
    includeExpansions: false,
  });
  assert.equal(withoutExp.matchedCount, 1);
  assert.equal(withoutExp.uncatalogedCount, 1);
  assert.equal(withoutExp.excludedCount, 2);
  assert.equal(withoutExp.excludedReasons.expansion, 1);
  assert.equal(withoutExp.excludedReasons.wishlist_or_unplayed, 1);

  const cascadia = withoutExp.entries.find((e) => e.bgg_id === 295947);
  assert.ok(cascadia);
  assert.equal(cascadia.in_catalog, false);
  assert.equal(cascadia.original_name, "Cascadia");
  assert.equal(cascadia.skill_level, "mastered");

  const withExp = detectAndImportExperience("bgg.csv", csv, miniCatalog, "ko", {
    includeExpansions: true,
  });
  assert.equal(withExp.entries.length, 3);
  assert.equal(withExp.excludedReasons.expansion ?? 0, 0);

  const jsonRes = parseBgStatsExport(
    JSON.stringify({
      games: [
        { id: 1, bggId: 295947, name: "Cascadia", isBaseGame: true },
        { id: 2, bggId: 220653, name: "Cities of Splendor", isBaseGame: false },
      ],
      plays: [{ gameRefId: 1, ignored: false }],
    }),
    miniCatalog,
    "en",
  );
  assert.equal(jsonRes.uncatalogedCount, 1);
  assert.equal(jsonRes.excludedReasons.expansion, 1);
});

test("A2UI cumulative components and place mutations draw 23-step 4P setup without crops", () => {
  const components: NonNullable<GameRecipe["components"]> = [
    {
      component_id: "wor:comp:main_board",
      label: "세계 지도 보드",
      label_en: "World Map Board",
      kind: "board",
      role: "main_board",
      default_zone: "center",
      per_player: false,
      quantity: 1,
      ref_id: null,
    },
    {
      component_id: "wor:comp:player_board",
      label: "국가 개인판",
      label_en: "Country Board",
      kind: "player_board",
      role: "player_board",
      default_zone: "all_players",
      per_player: true,
      quantity: 1,
      ref_id: null,
    },
    {
      component_id: "wor:comp:oil_tokens",
      label: "석유 토큰",
      label_en: "Oil Tokens",
      kind: "token",
      role: "supply",
      default_zone: "supply",
      per_player: false,
      quantity_formula: "player_count * 4",
      ref_id: null,
    },
    {
      component_id: "wor:comp:influence_cubes",
      label: "영향력 큐브",
      label_en: "Influence Cubes",
      kind: "cube",
      role: "supply",
      default_zone: "supply",
      per_player: false,
      quantity: 40,
      ref_id: null,
    },
  ];

  const steps: GameRecipe["chapters"][number]["steps"] = Array.from({ length: 23 }, (_, idx) => ({
    step_id: `wor_setup_${idx + 1}`,
    title: `세팅 ${idx + 1}`,
    subtitle_dense: "상세 설명",
    subtitle_concise: "요약",
    linked_node_ids: [],
    overlay_refs: [],
    mutations: [
      {
        verb: "place",
        target_component_id: components[idx % components.length].component_id,
        to_zone: components[idx % components.length].default_zone,
        amount: idx === 2 ? undefined : 1,
        amount_formula: idx === 2 ? "player_count * 4" : undefined,
      },
    ],
  }));

  for (let s = 0; s < steps.length; s++) {
    const scene = buildTabletopScene(steps, s, 4, "ko", components);
    assert.ok(scene.items.length >= 1, `Step ${s + 1} should render tabletop items without crops`);
    for (const item of scene.items) {
      assert.ok(Number.isFinite(item.x) && Number.isFinite(item.y));
      assert.ok(item.label.length > 0);
    }
  }
  const finalScene = buildTabletopScene(steps, 22, 4, "ko", components);
  const seatBoards = finalScene.items.filter((i) => i.id.includes("wor:comp:player_board__seat_"));
  assert.equal(seatBoards.length, 4, "per_player board should render at all 4 seats");

  // Strict 3-zone check: shared center/supply pieces never overlap any player seat badge or seat board
  const seatItems = finalScene.items.filter((i) => i.seatNumber);
  const seatRects = [...computeSeatBadgeRects(finalScene.seats), ...seatItems.map(computeTabletopItemRect)];
  const sharedItems = finalScene.items.filter((i) => !i.seatNumber && !i.attachedToParent);
  for (const sItem of sharedItems) {
    const sRect = computeTabletopItemRect(sItem);
    for (const pRect of seatRects) {
      assert.ok(
        computeRectIoU(sRect, pRect) <= 0.01,
        `Shared item ${sItem.id} overlaps player zone ${pRect.id}`,
      );
    }
  }
});

test("subtitle {qty:...}, destination labels, zone marker, and standalone scope work cleanly", () => {
  const components: NonNullable<GameRecipe["components"]> = [
    {
      component_id: "g:comp:board",
      label: "중앙 보드",
      label_en: "Main Board",
      kind: "board",
      role: "main_board",
      default_zone: "center",
      icon: {
        shape: "board",
        color_hex: "#1E293B",
        label: "중앙보드",
      },
    },
    {
      component_id: "g:comp:gems",
      label: "보석 토큰",
      label_en: "Gems",
      kind: "token",
      role: "supply",
      default_zone: "supply",
      quantity_formula: "player_count + 2",
      icon: {
        shape: "token_chip",
        color_hex: "#0EA5E9",
        label: "보석",
        stack: true,
      },
    },
    {
      component_id: "g:comp:round_marker",
      label: "라운드 마커",
      kind: "marker",
      role: "track_marker",
      default_zone: "center",
    },
  ];
  const componentLayouts: NonNullable<GameRecipe["component_layouts"]> = {
    "g:comp:board": {
      component_id: "g:comp:board",
      anatomy_class: "board",
      shape: "board",
      zones: [
        {
          zone_id: "round_track",
          label: "라운드 트랙",
          label_en: "Round Track",
          short: "라운드",
          role: "track",
          rect: [0.1, 0.1, 0.8, 0.25],
        },
      ],
    },
  };

  const steps: GameRecipe["chapters"][number]["steps"] = [
    {
      step_id: "s_setup",
      title: "세팅",
      subtitle_dense: "보석 {qty:g:comp:gems}개와 {qty:g:comp:missing}를 둡니다.",
      subtitle_concise: "보석 {qty:g:comp:gems}개",
      linked_node_ids: [],
      overlay_refs: [],
      diagram_scope: "cumulative",
      mutations: [
        {
          verb: "place",
          target_component_id: "g:comp:board",
          to_zone: "center",
        },
        {
          verb: "place",
          target_component_id: "g:comp:gems",
          amount_formula: "player_count + 3",
          to_zone: "supply",
        },
        {
          verb: "place",
          target_component_id: "g:comp:round_marker",
          to_component_id: "g:comp:board",
          to_zone_id: "round_track",
        },
      ],
    },
    {
      step_id: "s_concept",
      title: "개념 도식",
      subtitle_dense: "독립 개념",
      subtitle_concise: "개념",
      linked_node_ids: [],
      overlay_refs: [],
      diagram_scope: "standalone",
      mutations: [
        {
          verb: "gain",
          target_component_id: "g:comp:gems",
          amount: 2,
          to_zone: "player_1",
        },
      ],
    },
  ];

  assert.equal(
    resolveSubtitleQtyTokens(steps[0].subtitle_dense, steps[0], components, 3),
    "보석 6개와 를 둡니다.",
  );
  assert.equal(
    resolveMutationDestinationLabel(steps[0].mutations![2], components, "ko", componentLayouts),
    "중앙 보드 · 라운드 트랙",
  );
  assert.equal(
    resolveMutationDestinationLabel(steps[0].mutations![1], components, "ko", componentLayouts),
    "공급처",
  );

  const setupScene = buildTabletopScene(steps, 0, 4, "ko", components, componentLayouts);
  const boardItem = setupScene.items.find((i) => i.ref.component_id === "g:comp:board");
  const markerItem = setupScene.items.find((i) => i.attachedToParent);
  assert.ok(boardItem && markerItem, "marker should attach inside component_layouts zones");
  assert.ok(
    markerItem.x >= boardItem.x - boardItem.w / 2 &&
      markerItem.x <= boardItem.x + boardItem.w / 2 &&
      markerItem.y >= boardItem.y - boardItem.h / 2 &&
      markerItem.y <= boardItem.y + boardItem.h / 2,
  );

  const conceptScene = buildTabletopScene(steps, 1, 4, "ko", components);
  assert.ok(
    !conceptScene.items.some((i) => i.ref.component_id === "g:comp:board"),
    "standalone step should not inherit setup board",
  );
});

test("filterRecipeClientSide filters asymmetric faction steps while preserving common rules", () => {
  const asymRecipe: GameRecipe = {
    game_id: "asym_test",
    slug: "asym-test",
    title_ko: "비대칭 테스트",
    title_en: "Asym Test",
    bgg_id: 1,
    supported_player_counts: [2, 4],
    asymmetry_level: "asymmetric",
    factions: [
      { faction_id: "cats", name: "고양이" },
      { faction_id: "birds", name: "이어리" },
    ],
    canonical_mechanics: [],
    tagline_ko: "테스트",
    official_pdf: { publisher: "Test", language: "ko", cors_friendly: false },
    recipe_version: "1.0.0",
    chapters: [
      {
        chapter_id: "setup",
        title: "세팅",
        summary: "세팅",
        steps: [
          {
            step_id: "shared_map",
            title: "공용 지도",
            subtitle_dense: "d",
            subtitle_concise: "c",
            linked_node_ids: [],
            overlay_refs: [],
          },
          {
            step_id: "setup_cats",
            title: "고양이 세팅",
            factions: ["cats"],
            subtitle_dense: "d",
            subtitle_concise: "c",
            linked_node_ids: [],
            overlay_refs: [],
          },
          {
            step_id: "setup_birds",
            title: "이어리 세팅",
            factions: ["birds"],
            subtitle_dense: "d",
            subtitle_concise: "c",
            linked_node_ids: [],
            overlay_refs: [],
          },
        ],
      },
    ],
  };

  const catsFiltered = filterRecipeClientSide(asymRecipe, 4, "cats");
  assert.deepEqual(
    catsFiltered.chapters[0].steps.map((s) => s.step_id),
    ["shared_map", "setup_cats"],
  );
});
