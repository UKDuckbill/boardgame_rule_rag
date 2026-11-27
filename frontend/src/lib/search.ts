import type { GameSummary, Locale } from "../types/recipe.ts";

export interface SearchMatch {
  game: GameSummary;
  score: number;
  matchedText: string;
  highlightRange: [number, number] | null;
}

const CHOSUNG = [
  "ㄱ",
  "ㄲ",
  "ㄴ",
  "ㄷ",
  "ㄸ",
  "ㄹ",
  "ㅁ",
  "ㅂ",
  "ㅃ",
  "ㅅ",
  "ㅆ",
  "ㅇ",
  "ㅈ",
  "ㅉ",
  "ㅊ",
  "ㅋ",
  "ㅌ",
  "ㅍ",
  "ㅎ",
] as const;

const JUNGSUNG = [
  "ㅏ",
  "ㅐ",
  "ㅑ",
  "ㅒ",
  "ㅓ",
  "ㅔ",
  "ㅕ",
  "ㅖ",
  "ㅗ",
  "ㅘ",
  "ㅙ",
  "ㅚ",
  "ㅛ",
  "ㅜ",
  "ㅝ",
  "ㅞ",
  "ㅟ",
  "ㅠ",
  "ㅡ",
  "ㅢ",
  "ㅣ",
] as const;

const JONGSUNG = [
  "",
  "ㄱ",
  "ㄲ",
  "ㄳ",
  "ㄴ",
  "ㄵ",
  "ㄶ",
  "ㄷ",
  "ㄹ",
  "ㄺ",
  "ㄻ",
  "ㄼ",
  "ㄽ",
  "ㄾ",
  "ㄿ",
  "ㅀ",
  "ㅁ",
  "ㅂ",
  "ㅄ",
  "ㅅ",
  "ㅆ",
  "ㅇ",
  "ㅈ",
  "ㅊ",
  "ㅋ",
  "ㅌ",
  "ㅍ",
  "ㅎ",
] as const;

const CHOSUNG_SET = new Set<string>(CHOSUNG);

/** Normalize whitespace, accents, and Japanese kana width for cross-lingual matching. */
export function normalizeSearchText(raw: string): string {
  const nfkc = raw.normalize("NFKC").toLowerCase();
  // Strip Latin combining accents then re-normalize NFC so Hangul syllables stay composed,
  // and map any standalone NFKC/NFD leading/medial Jamo back to Compatibility Jamo.
  const stripped = nfkc
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .normalize("NFC")
    .replace(/[\u1100-\u1112]/g, (ch) => CHOSUNG[ch.charCodeAt(0) - 0x1100] ?? ch)
    .replace(/[\u1161-\u1175]/g, (ch) => JUNGSUNG[ch.charCodeAt(0) - 0x1161] ?? ch);
  // Normalize Hiragana -> Katakana so JP inputs match regardless of script
  const kanaNormalized = stripped.replace(/[\u3041-\u3096]/g, (ch) =>
    String.fromCharCode(ch.charCodeAt(0) + 0x60),
  );
  return kanaNormalized.replace(/\s+/g, " ").trim();
}

export function foldCompact(raw: string): string {
  return normalizeSearchText(raw).replace(/[^0-9a-z가-힣ㄱ-ㅎㅏ-ㅣァ-ヶー一-龯]/g, "");
}

/** Extract Hangul initial consonants (초성) while passing non-Hangul characters through. */
export function extractChosung(text: string): string {
  const out: string[] = [];
  for (const ch of text) {
    const code = ch.charCodeAt(0);
    if (code >= 0xac00 && code <= 0xd7a3) {
      const idx = Math.floor((code - 0xac00) / (21 * 28));
      out.push(CHOSUNG[idx] ?? ch);
    } else if (CHOSUNG_SET.has(ch)) {
      out.push(ch);
    } else if (/[0-9a-zA-Z]/.test(ch)) {
      out.push(ch.toLowerCase());
    }
  }
  return out.join("");
}

/** Decompose Hangul syllables into individual Jamo tokens for partial-syllable matching. */
export function decomposeHangul(text: string): string {
  const out: string[] = [];
  for (const ch of text) {
    const code = ch.charCodeAt(0);
    if (code >= 0xac00 && code <= 0xd7a3) {
      const offset = code - 0xac00;
      const cho = Math.floor(offset / (21 * 28));
      const jung = Math.floor((offset % (21 * 28)) / 28);
      const jong = offset % 28;
      out.push(CHOSUNG[cho] ?? "", JUNGSUNG[jung] ?? "");
      if (jong > 0) out.push(JONGSUNG[jong] ?? "");
    } else if (ch.trim()) {
      out.push(ch.toLowerCase());
    }
  }
  return out.join("");
}

export function isPureChosungQuery(query: string): boolean {
  const compact = foldCompact(query);
  if (compact.length < 2) return false;
  return Array.from(compact).every((ch) => CHOSUNG_SET.has(ch));
}

function damerauLevenshtein(a: string, b: string): number {
  const n = a.length;
  const m = b.length;
  if (n === 0) return m;
  if (m === 0) return n;
  const dp: number[][] = Array.from({ length: n + 1 }, () => Array<number>(m + 1).fill(0));
  for (let i = 0; i <= n; i += 1) dp[i][0] = i;
  for (let j = 0; j <= m; j += 1) dp[0][j] = j;

  for (let i = 1; i <= n; i += 1) {
    for (let j = 1; j <= m; j += 1) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      let val = Math.min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost);
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) {
        val = Math.min(val, dp[i - 2][j - 2] + 1);
      }
      dp[i][j] = val;
    }
  }
  return dp[n][m];
}

function computeHighlightRange(displayTitle: string, rawQuery: string): [number, number] | null {
  const qNorm = normalizeSearchText(rawQuery);
  if (!qNorm) return null;
  const lowerTitle = displayTitle.toLowerCase();
  const directIdx = lowerTitle.indexOf(rawQuery.trim().toLowerCase());
  if (directIdx >= 0) {
    return [directIdx, directIdx + rawQuery.trim().length];
  }
  if (isPureChosungQuery(rawQuery)) {
    const qCho = extractChosung(rawQuery);
    const titleChars = Array.from(displayTitle);
    const titleChoChars = titleChars.map((ch) => extractChosung(ch) || " ");
    const joined = titleChoChars.join("");
    const idx = joined.indexOf(qCho);
    if (idx >= 0) {
      return [idx, idx + qCho.length];
    }
  }
  return null;
}

function scoreCandidate(query: string, candidateText: string, isPrimaryTitle: boolean): number {
  const qNorm = normalizeSearchText(query);
  const qCompact = foldCompact(query);
  const cNorm = normalizeSearchText(candidateText);
  const cCompact = foldCompact(candidateText);
  if (!qNorm || !cNorm || !qCompact || !cCompact) return 0;

  // 1. Exact & Prefix matches
  if (cCompact === qCompact || cNorm === qNorm) {
    return isPrimaryTitle ? 1000 : 900;
  }
  if (cCompact.startsWith(qCompact) || cNorm.startsWith(qNorm)) {
    return isPrimaryTitle ? 850 : 750;
  }

  // 2. Direct substring match
  if (cNorm.includes(qNorm) || (qCompact.length >= 2 && cCompact.includes(qCompact))) {
    return isPrimaryTitle ? 700 : 620;
  }

  // 3. Hangul chosung (e.g. "ㅅㅍㄹㄷ" -> "스플렌더") & jamo decomposition ("ㅅㅍ" / "스플ㄹ")
  const qCho = extractChosung(query);
  const cCho = extractChosung(candidateText);
  if (isPureChosungQuery(query) && qCho.length >= 2 && cCho) {
    if (cCho.startsWith(qCho)) return isPrimaryTitle ? 680 : 600;
    if (cCho.includes(qCho)) return isPrimaryTitle ? 580 : 520;
  }

  const qJamo = decomposeHangul(qCompact);
  const cJamo = decomposeHangul(cCompact);
  if (qJamo.length >= 3 && cJamo) {
    if (cJamo.startsWith(qJamo)) return isPrimaryTitle ? 610 : 540;
    if (cJamo.includes(qJamo)) return isPrimaryTitle ? 510 : 460;
  }

  // 4. Bounded typo tolerance for multi-char queries (Latin/Korean)
  if (qCompact.length >= 4) {
    const tokens = cNorm
      .split(/\s+/)
      .map((tok) => foldCompact(tok))
      .filter((tok) => tok.length >= 3);
    const maxAllowed = qCompact.length <= 5 ? 1 : 2;
    let bestEdit = Infinity;
    for (const target of [cCompact, ...tokens]) {
      if (Math.abs(target.length - qCompact.length) > maxAllowed + 1) continue;
      const dist = damerauLevenshtein(qCompact, target.slice(0, qCompact.length + maxAllowed));
      if (dist < bestEdit) bestEdit = dist;
    }
    if (bestEdit <= maxAllowed) {
      return (isPrimaryTitle ? 450 : 400) - bestEdit * 40;
    }
  }

  return 0;
}

/** Rank catalog games against multilingual / chosung / jamo / typo-tolerant query. */
export function searchGames(
  games: GameSummary[],
  query: string,
  locale: Locale = "ko",
  maxResults = 5,
): SearchMatch[] {
  const trimmed = query.trim();
  if (!trimmed) return [];

  const ranked: SearchMatch[] = [];
  for (const game of games) {
    const primaryTitle = locale === "en" ? game.title_en : game.title_ko;
    const candidates: Array<{ text: string; primary: boolean }> = [
      { text: primaryTitle, primary: true },
      { text: game.title_ko, primary: game.title_ko === primaryTitle },
      { text: game.title_en, primary: game.title_en === primaryTitle },
      { text: game.slug.replace(/-/g, " "), primary: false },
      ...(game.names ?? []).map((entry) => ({
        text: entry.text,
        primary: entry.kind === "primary",
      })),
    ];

    let bestScore = 0;
    let bestText = primaryTitle;
    for (const cand of candidates) {
      const s = scoreCandidate(trimmed, cand.text, cand.primary);
      if (s > bestScore) {
        bestScore = s;
        bestText = cand.text;
      }
    }

    if (bestScore > 0) {
      ranked.push({
        game,
        score: bestScore,
        matchedText: bestText,
        highlightRange: computeHighlightRange(primaryTitle, trimmed),
      });
    }
  }

  ranked.sort((a, b) => {
    if (b.score !== a.score) return b.score - a.score;
    return (b.game.view_count ?? 0) - (a.game.view_count ?? 0);
  });
  return ranked.slice(0, maxResults);
}
