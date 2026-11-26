import assert from "node:assert/strict";
import test from "node:test";

import { searchGames } from "../src/lib/search.ts";
import type { GameSummary } from "../src/types/recipe.ts";

const FIXTURE_GAMES: GameSummary[] = [
  {
    game_id: "splendor",
    slug: "splendor",
    title_ko: "스플렌더",
    title_en: "Splendor",
    bgg_id: 148228,
    supported_player_counts: [2, 3, 4],
    weight: 1.78,
    canonical_mechanics: ["cm:engine_building"],
    tagline_ko: "보석 토큰",
    names: [
      { text: "스플렌더", lang: "ko", kind: "primary" },
      { text: "Splendor", lang: "en", kind: "official" },
      { text: "세플렌더", lang: "ko", kind: "misspelling" },
      { text: "스플랜더", lang: "ko", kind: "misspelling" },
      { text: "宝石の煌き", lang: "ja", kind: "official" },
    ],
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
    names: [
      { text: "오를레앙", lang: "ko", kind: "primary" },
      { text: "Orléans", lang: "fr", kind: "official" },
      { text: "Orleans", lang: "en", kind: "alias" },
      { text: "オルレアン", lang: "ja", kind: "official" },
    ],
  },
  {
    game_id: "gaia_project",
    slug: "gaia-project",
    title_ko: "가이아 프로젝트",
    title_en: "Gaia Project",
    bgg_id: 220308,
    supported_player_counts: [2, 3, 4],
    weight: 4.4,
    canonical_mechanics: ["cm:tech_tree"],
    tagline_ko: "우주 전략",
    names: [
      { text: "가이아 프로젝트", lang: "ko", kind: "primary" },
      { text: "Gaia Project", lang: "en", kind: "official" },
    ],
  },
  {
    game_id: "quacks_of_quedlinburg",
    slug: "quacks-of-quedlinburg",
    title_ko: "돌팔이 약장수",
    title_en: "The Quacks of Quedlinburg",
    bgg_id: 244521,
    supported_player_counts: [2, 3, 4],
    weight: 1.97,
    canonical_mechanics: ["cm:push_your_luck"],
    tagline_ko: "솥 폭발",
    names: [
      { text: "돌팔이 약장수", lang: "ko", kind: "primary" },
      { text: "The Quacks of Quedlinburg", lang: "en", kind: "official" },
      { text: "Die Quacksalber von Quedlinburg", lang: "de", kind: "official" },
    ],
  },
  {
    game_id: "century_spice_road",
    slug: "century-spice-road",
    title_ko: "센추리: 향신료의 길",
    title_en: "Century: Spice Road",
    bgg_id: 209685,
    supported_player_counts: [2, 3, 4, 5],
    weight: 1.79,
    canonical_mechanics: ["cm:engine_building"],
    tagline_ko: "향신료 큐브",
    names: [
      { text: "센추리: 향신료의 길", lang: "ko", kind: "primary" },
      { text: "Century: Spice Road", lang: "en", kind: "official" },
    ],
  },
  {
    game_id: "age_of_innovation",
    slug: "age-of-innovation",
    title_ko: "혁신의 시대",
    title_en: "Age of Innovation",
    bgg_id: 383179,
    supported_player_counts: [2, 3, 4, 5],
    weight: 4.26,
    canonical_mechanics: ["cm:tech_tree"],
    tagline_ko: "테라 미스티카 계보",
    names: [
      { text: "혁신의 시대", lang: "ko", kind: "primary" },
      { text: "Age of Innovation", lang: "en", kind: "official" },
      { text: "에이지 오브 이노베이션", lang: "ko", kind: "romanized" },
    ],
  },
];

test("searchGames supports Korean prefix, chosung, jamo, diacritics, typos, and JP kana", () => {
  const koPrefix = searchGames(FIXTURE_GAMES, "스플", "ko");
  assert.equal(koPrefix.length, 1);
  assert.equal(koPrefix[0]?.game.game_id, "splendor");
  assert.deepEqual(koPrefix[0]?.highlightRange, [0, 2]);

  const cho = searchGames(FIXTURE_GAMES, "ㅅㅍㄹㄷ", "ko");
  assert.equal(cho.length, 1);
  assert.equal(cho[0]?.game.game_id, "splendor");

  const koreanOther = searchGames(FIXTURE_GAMES, "가이아", "ko");
  assert.equal(koreanOther.length, 1);
  assert.equal(koreanOther[0]?.game.game_id, "gaia_project");

  const koreanOnly = searchGames(
    [
      {
        game_id: "age_of_innovation",
        slug: "age-of-innovation",
        title_ko: "혁신의 시대",
        title_en: "Age of Innovation",
        bgg_id: 383179,
        weight: 4.26,
        canonical_mechanics: ["cm:tech_tree"],
        tagline_ko: "테라 미스티카 계보",
        supported_player_counts: [2, 3, 4, 5],
        names: [{ text: "혁신의 시대", lang: "ko", kind: "primary" }],
      },
      ...FIXTURE_GAMES,
    ],
    "ㅅㅍㄹㄷ",
    "ko",
  );
  assert.equal(koreanOnly.length, 1);
  assert.equal(koreanOnly[0]?.game.game_id, "splendor");

  const partialJamo = searchGames(FIXTURE_GAMES, "스ㅍ", "ko");
  assert.equal(partialJamo[0]?.game.game_id, "splendor");

  const accentless = searchGames(FIXTURE_GAMES, "Orleans", "ko");
  assert.equal(accentless[0]?.game.game_id, "orleans");

  const typo = searchGames(FIXTURE_GAMES, "splender", "en");
  assert.equal(typo[0]?.game.game_id, "splendor");

  const jpHiragana = searchGames(FIXTURE_GAMES, "おるれあん", "ko");
  assert.equal(jpHiragana[0]?.game.game_id, "orleans");

  const capped = searchGames(FIXTURE_GAMES, "이", "ko");
  assert.ok(capped.length <= 5);
});
