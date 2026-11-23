import type { Locale } from "../types/recipe.ts";

export function pickText(ko: string, en: string | null | undefined, locale: Locale): string {
  if (locale === "en" && en && en.trim().length > 0) {
    return en;
  }
  return ko;
}

export function formatPlayersCount(count: number, locale: Locale): string {
  return locale === "en" ? `${count}P` : `${count}인`;
}
