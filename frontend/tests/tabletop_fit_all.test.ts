import assert from "node:assert/strict";
import test from "node:test";

import { filterRecipeClientSide } from "../src/lib/recipe-filter.ts";
import {
  detectAndImportExperience,
  parseBgStatsExport,
  parseBggCollectionCsv,
} from "../src/lib/csv-import.ts";
import {
  evaluateAmountFormula,
  resolveMutationDestinationLabel,
  resolveSubtitleQtyTokens,
} from "../src/lib/recipe-eval.ts";
import type { GameRecipe, GameSummary } from "../src/types/recipe.ts";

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

test("subtitle {qty:...} and destination labels resolve cleanly", () => {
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
