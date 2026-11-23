"use client";

import { useCallback, useState } from "react";

import { useAssistant } from "@/context/AssistantContext";
import {
  detectAndImportExperience,
  type ImportSummary,
  mergePlayedProfiles,
} from "@/lib/csv-import";
import type { SkillLevel } from "@/types/qa";
import type { GameSummary } from "@/types/recipe";

export function useOnboardingProfile(catalog: GameSummary[]) {
  const { player_profile, locale, togglePlayedGame, setPlayerProfile } = useAssistant();
  const [lastImport, setLastImport] = useState<ImportSummary | null>(null);
  const [importError, setImportError] = useState<string | null>(null);

  const setGameSkill = useCallback(
    (gameId: string, title: string, skillLevel: SkillLevel) => {
      togglePlayedGame(gameId, title, skillLevel);
    },
    [togglePlayedGame],
  );

  const importExperienceFile = useCallback(
    async (fileName: string, textContent: string) => {
      setImportError(null);
      try {
        const result = detectAndImportExperience(fileName, textContent, catalog, locale);
        setLastImport(result);
        if (result.entries.length > 0) {
          const merged = mergePlayedProfiles(player_profile, result.entries);
          setPlayerProfile(merged);
        }
        return result;
      } catch (err) {
        const fallbackMsg =
          locale === "en"
            ? "An error occurred while parsing the file."
            : "파일 파싱 중 오류가 발생했습니다.";
        const msg = err instanceof Error ? err.message : fallbackMsg;
        setImportError(msg);
        return null;
      }
    },
    [catalog, locale, player_profile, setPlayerProfile],
  );

  const importSampleCsv = useCallback(async () => {
    const sampleBggCsv = [
      "objectname,objectid,own,numplays,rating",
      '"Splendor",148228,1,12,8.5',
      '"Orleans",164928,1,3,7.5',
      '"Age of Innovation",383179,1,6,9.0',
      '"Unmatched Unknown Game",999999,1,2,7.0',
    ].join("\n");
    return importExperienceFile("sample_bgg_collection.csv", sampleBggCsv);
  }, [importExperienceFile]);

  const clearProfile = useCallback(() => {
    setPlayerProfile([]);
    setLastImport(null);
    setImportError(null);
  }, [setPlayerProfile]);

  return {
    playerProfile: player_profile,
    lastImport,
    importError,
    setGameSkill,
    importExperienceFile,
    importSampleCsv,
    clearProfile,
  };
}
