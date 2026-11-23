import type { PlayedGameEntry, SkillLevel } from "@/types/qa";
import type { GameSummary, Locale } from "@/types/recipe";

export interface ImportSummary {
  format: "bgg_csv" | "bgstats_json" | "bgstats_csv";
  entries: PlayedGameEntry[];
  matchedCount: number;
  unmatchedCount: number;
  warnings: string[];
}

/** Parse RFC-4180 style CSV text handling quoted fields, escaped quotes, and CRLF. */
export function parseCsvRows(csvText: string): Record<string, string>[] {
  const rows: string[][] = [];
  let currentRow: string[] = [];
  let currentField = "";
  let inQuotes = false;

  const text = csvText.replace(/^\uFEFF/, "");
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    const next = text[i + 1];

    if (inQuotes) {
      if (ch === '"' && next === '"') {
        currentField += '"';
        i++;
      } else if (ch === '"') {
        inQuotes = false;
      } else {
        currentField += ch;
      }
      continue;
    }

    if (ch === '"') {
      inQuotes = true;
    } else if (ch === ",") {
      currentRow.push(currentField.trim());
      currentField = "";
    } else if (ch === "\r" && next === "\n") {
      currentRow.push(currentField.trim());
      if (currentRow.some((cell) => cell.length > 0)) {
        rows.push(currentRow);
      }
      currentRow = [];
      currentField = "";
      i++;
    } else if (ch === "\n" || ch === "\r") {
      currentRow.push(currentField.trim());
      if (currentRow.some((cell) => cell.length > 0)) {
        rows.push(currentRow);
      }
      currentRow = [];
      currentField = "";
    } else {
      currentField += ch;
    }
  }

  if (currentField.length > 0 || currentRow.length > 0) {
    currentRow.push(currentField.trim());
    if (currentRow.some((cell) => cell.length > 0)) {
      rows.push(currentRow);
    }
  }

  if (rows.length < 2) return [];
  const headers = rows[0].map((h) => h.toLowerCase());
  return rows.slice(1).map((cells) => {
    const record = Object.create(null) as Record<string, string>;
    headers.forEach((header, idx) => {
      if (header && header !== "__proto__" && header !== "constructor" && header !== "prototype") {
        record[header] = cells[idx] ?? "";
      }
    });
    return record;
  });
}

function classifySkillLevel(playCount: number, rating: number | null): SkillLevel {
  if (playCount >= 5 || (rating !== null && rating >= 8)) {
    return "mastered";
  }
  return "played";
}

function buildCatalogLookup(catalog: GameSummary[]): {
  byBggId: Map<number, GameSummary>;
  byName: Map<string, GameSummary>;
} {
  const byBggId = new Map<number, GameSummary>();
  const byName = new Map<string, GameSummary>();
  for (const game of catalog) {
    byBggId.set(game.bgg_id, game);
    byName.set(game.title_en.toLowerCase(), game);
    byName.set(game.title_ko.toLowerCase(), game);
  }
  return { byBggId, byName };
}

export function parseBggCollectionCsv(
  csvText: string,
  catalog: GameSummary[],
  locale: Locale = "ko",
): ImportSummary {
  const isEn = locale === "en";
  const rows = parseCsvRows(csvText);
  const { byBggId, byName } = buildCatalogLookup(catalog);
  const warnings: string[] = [];

  if (rows.length === 0) {
    return {
      format: "bgg_csv",
      entries: [],
      matchedCount: 0,
      unmatchedCount: 0,
      warnings: [isEn ? "No data rows found in CSV." : "CSV에 데이터 행이 없습니다."],
    };
  }

  const deduped = new Map<string, PlayedGameEntry>();
  let unmatchedCount = 0;

  for (const row of rows) {
    const bggIdRaw = row.objectid || row.bggid || row.bgg_id || "";
    const nameRaw = row.objectname || row.name || row.title || "";
    const numPlays = Number.parseInt(row.numplays || row.plays || "0", 10) || 0;
    const ratingVal = Number.parseFloat(row.rating || "");
    const rating = Number.isFinite(ratingVal) ? ratingVal : null;
    const owned = row.own === "1" || row.owned === "1";

    if (numPlays <= 0 && !owned && rating === null) {
      continue;
    }

    const bggId = Number.parseInt(bggIdRaw, 10);
    const matched =
      (Number.isFinite(bggId) ? byBggId.get(bggId) : undefined) ??
      (nameRaw ? byName.get(nameRaw.toLowerCase()) : undefined);

    if (!matched) {
      unmatchedCount++;
      continue;
    }

    const skill = classifySkillLevel(numPlays, rating);
    const prev = deduped.get(matched.game_id);
    if (!prev || numPlays > prev.play_count || skill === "mastered") {
      deduped.set(matched.game_id, {
        game_id: matched.game_id,
        title: isEn ? matched.title_en : matched.title_ko,
        skill_level: prev?.skill_level === "mastered" ? "mastered" : skill,
        play_count: Math.max(prev?.play_count ?? 0, numPlays || (owned ? 1 : 0)),
      });
    }
  }

  const entries = Array.from(deduped.values());
  if (entries.length === 0 && unmatchedCount > 0) {
    warnings.push(
      isEn
        ? `No games matched our current catalog (${catalog.length} titles).`
        : `현재 지원 카탈로그 ${catalog.length}종과 일치하는 게임이 없습니다.`,
    );
  }

  return {
    format: "bgg_csv",
    entries,
    matchedCount: entries.length,
    unmatchedCount,
    warnings,
  };
}

interface BgStatsJsonGame {
  id?: number;
  bggId?: number;
  name?: string;
}

interface BgStatsJsonPlay {
  gameRefId?: number;
  ignored?: boolean;
}

interface BgStatsJsonRoot {
  games?: BgStatsJsonGame[];
  plays?: BgStatsJsonPlay[];
}

export function parseBgStatsExport(
  rawText: string,
  catalog: GameSummary[],
  locale: Locale = "ko",
): ImportSummary {
  const isEn = locale === "en";
  const trimmed = rawText.trim();
  const { byBggId, byName } = buildCatalogLookup(catalog);

  if (trimmed.startsWith("{") || trimmed.startsWith("[")) {
    let parsed: unknown;
    try {
      parsed = JSON.parse(trimmed) as unknown;
    } catch {
      return {
        format: "bgstats_json",
        entries: [],
        matchedCount: 0,
        unmatchedCount: 0,
        warnings: [
          isEn
            ? "Could not parse BG Stats JSON file. Please verify it is valid JSON."
            : "BG Stats JSON 파일을 파싱할 수 없습니다. 올바른 JSON 형식인지 확인해 주세요.",
        ],
      };
    }
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      return {
        format: "bgstats_json",
        entries: [],
        matchedCount: 0,
        unmatchedCount: 0,
        warnings: [
          isEn
            ? "Invalid BG Stats JSON root structure."
            : "BG Stats JSON 루트 형식이 올바르지 않습니다.",
        ],
      };
    }
    const root = parsed as BgStatsJsonRoot;
    const games = Array.isArray(root.games) ? root.games : [];
    const plays = Array.isArray(root.plays) ? root.plays : [];

    const playCountsByRefId = new Map<number, number>();
    for (const play of plays) {
      if (!play || typeof play !== "object" || play.ignored || play.gameRefId === undefined)
        continue;
      playCountsByRefId.set(play.gameRefId, (playCountsByRefId.get(play.gameRefId) ?? 0) + 1);
    }

    const rawEntries: PlayedGameEntry[] = [];
    let unmatchedCount = 0;

    for (const game of games) {
      if (!game || typeof game !== "object") continue;
      const matched =
        (game.bggId !== undefined ? byBggId.get(game.bggId) : undefined) ??
        (typeof game.name === "string" ? byName.get(game.name.toLowerCase()) : undefined);

      if (!matched) {
        unmatchedCount++;
        continue;
      }

      const playCount = game.id !== undefined ? (playCountsByRefId.get(game.id) ?? 1) : 1;
      rawEntries.push({
        game_id: matched.game_id,
        title: isEn ? matched.title_en : matched.title_ko,
        skill_level: classifySkillLevel(playCount, null),
        play_count: playCount,
      });
    }

    const entries = mergePlayedProfiles([], rawEntries);
    return {
      format: "bgstats_json",
      entries,
      matchedCount: entries.length,
      unmatchedCount,
      warnings: [],
    };
  }

  const csvResult = parseBggCollectionCsv(rawText, catalog, locale);
  return {
    ...csvResult,
    format: "bgstats_csv",
  };
}

export function detectAndImportExperience(
  fileName: string,
  content: string,
  catalog: GameSummary[],
  locale: Locale = "ko",
): ImportSummary {
  const lower = fileName.toLowerCase();
  if (lower.endsWith(".json") || content.trim().startsWith("{")) {
    return parseBgStatsExport(content, catalog, locale);
  }
  const rows = parseCsvRows(content);
  const first = rows[0] ?? {};
  if ("bggid" in first && !("objectid" in first)) {
    return parseBgStatsExport(content, catalog, locale);
  }
  return parseBggCollectionCsv(content, catalog, locale);
}

export function mergePlayedProfiles(
  existing: PlayedGameEntry[],
  imported: PlayedGameEntry[],
): PlayedGameEntry[] {
  const merged = new Map<string, PlayedGameEntry>();
  for (const item of existing) {
    merged.set(item.game_id, item);
  }
  for (const item of imported) {
    const prev = merged.get(item.game_id);
    if (!prev) {
      merged.set(item.game_id, item);
    } else {
      merged.set(item.game_id, {
        ...item,
        skill_level:
          prev.skill_level === "mastered" || item.skill_level === "mastered"
            ? "mastered"
            : "played",
        play_count: Math.max(prev.play_count, item.play_count),
      });
    }
  }
  return Array.from(merged.values());
}
