import type { Locale } from "../types/recipe.ts";
import type { SkillLevel } from "../types/qa.ts";

/**
 * UI message dictionary (app chrome only — game terminology lives in each recipe's glossary).
 * Add a key to `ko` first; `en` is typed against it so a missing translation fails type-check.
 * Placeholders use `{name}` and are filled by `t()`.
 */
const ko = {
  skill: {
    mastered: "마스터",
    played: "해봄",
    masteredHint: "비유 기준으로 먼저 써요",
    playedHint: "비교에 함께 써요",
    selected: "{level} 선택됨",
    registeredIn: "{level}에 등록됨",
    clickToAdd: "눌러서 추가",
  },
  onboarding: {
    title: "해본 게임",
    description:
      '새 게임을 설명할 때 "마스터"한 게임을 먼저 비교 기준으로 쓰고, "해봄" 게임도 함께 써요.',
    close: "닫기",
  },
} as const;

type Widen<T> = { [K in keyof T]: T[K] extends string ? string : Widen<T[K]> };
type Messages = Widen<typeof ko>;

const en: Messages = {
  skill: {
    mastered: "Mastered",
    played: "Played",
    masteredHint: "Used first for comparisons",
    playedHint: "Also used for comparisons",
    selected: "{level} selected",
    registeredIn: "In {level}",
    clickToAdd: "Tap to add",
  },
  onboarding: {
    title: "Games you've played",
    description:
      'When explaining a new game, "Mastered" games are used first for comparisons, then "Played" games.',
    close: "Close",
  },
};

const dictionaries: Record<Locale, Messages> = { ko, en };

type Join<K, P> = K extends string ? (P extends string ? `${K}.${P}` : never) : never;
type Paths<T> = {
  [K in keyof T]: T[K] extends string ? K & string : Join<K, Paths<T[K]>>;
}[keyof T];
export type MessageKey = Paths<Messages>;

export function t(
  locale: Locale,
  key: MessageKey,
  vars: Record<string, string | number> = {},
): string {
  const dict = dictionaries[locale] ?? dictionaries.ko;
  const raw = key
    .split(".")
    .reduce<unknown>((node, part) => (node as Record<string, unknown>)?.[part], dict);
  const text = typeof raw === "string" ? raw : key;
  return text.replace(/\{(\w+)\}/g, (match, name: string) =>
    name in vars ? String(vars[name]) : match,
  );
}

export function skillLabel(level: SkillLevel, locale: Locale): string {
  return t(locale, level === "mastered" ? "skill.mastered" : "skill.played");
}
