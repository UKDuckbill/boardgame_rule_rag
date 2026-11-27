"use client";

import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";

import {
  devLogin,
  fetchMe,
  fetchTierPolicies,
  getMyPlayedGames,
  logoutSession,
  putMyPlayedGames,
  resetDevQaState,
} from "@/lib/api";
import { clearAllLocalQaRecords, loadPlayerProfile, savePlayerProfile } from "@/lib/idb";
import type { AccountTier, MeResponse, TierSpecItem } from "@/types/auth";
import type { DensityMode, PlayedGameEntry, SkillLevel } from "@/types/qa";
import type { Locale } from "@/types/recipe";

const LOCALE_STORAGE_KEY = "boardgame_assistant_locale";

export interface AssistantState {
  game_id: string;
  edition: string;
  expansion_ids: string[];
  player_count: number;
  current_slide: string;
  linked_node_ids: string[];
  density_mode: DensityMode;
  locale: Locale;
  player_profile: PlayedGameEntry[];
  me: MeResponse | null;
  tiers: TierSpecItem[];
}

interface AssistantContextValue extends AssistantState {
  setGameSession: (gameId: string, playerCount: number) => void;
  setEdition: (edition: string) => void;
  setExpansionIds: (expansionIds: string[]) => void;
  setPlayerCount: (playerCount: number) => void;
  setCurrentSlideContext: (slideId: string, linkedNodeIds: string[]) => void;
  setDensityMode: (mode: DensityMode) => void;
  setLocale: (next: Locale) => void;
  togglePlayedGame: (gameId: string, title: string, skillLevel?: SkillLevel) => void;
  setPlayerProfile: (entries: PlayedGameEntry[]) => void;
  refreshMe: () => Promise<MeResponse | null>;
  devLoginAs: (tier: AccountTier, displayName?: string) => Promise<MeResponse>;
  logout: () => Promise<void>;
  resetAllQaState: (options?: { clearExpansions?: boolean }) => Promise<void>;
}

const AssistantContext = createContext<AssistantContextValue | null>(null);

function mergePlayedGames(
  localEntries: PlayedGameEntry[],
  remoteEntries: PlayedGameEntry[],
): PlayedGameEntry[] {
  const mergedMap = new Map<string, PlayedGameEntry>();
  for (const entry of localEntries) {
    mergedMap.set(entry.game_id, entry);
  }
  for (const entry of remoteEntries) {
    mergedMap.set(entry.game_id, entry);
  }
  return Array.from(mergedMap.values());
}

export function AssistantProvider({ children }: { children: React.ReactNode }) {
  const [gameId, setGameId] = useState<string>("splendor");
  const [edition, setEdition] = useState<string>("base");
  const [expansionIds, setExpansionIds] = useState<string[]>([]);
  const [playerCount, setPlayerCountState] = useState<number>(2);
  const [currentSlide, setCurrentSlide] = useState<string>("");
  const [linkedNodeIds, setLinkedNodeIds] = useState<string[]>([]);
  const [densityMode, setDensityMode] = useState<DensityMode>("dense");
  const [locale, setLocaleState] = useState<Locale>("ko");
  const [playerProfile, setPlayerProfileState] = useState<PlayedGameEntry[]>([]);
  const [me, setMe] = useState<MeResponse | null>(null);
  const [tiers, setTiers] = useState<TierSpecItem[]>([]);
  const hasMutatedProfileRef = useRef(false);
  const playerProfileRef = useRef<PlayedGameEntry[]>([]);
  playerProfileRef.current = playerProfile;

  const refreshMe = useCallback(async (): Promise<MeResponse | null> => {
    const snapshot = await fetchMe();
    setMe(snapshot);
    return snapshot;
  }, []);

  useEffect(() => {
    try {
      const savedLocale = window.localStorage.getItem(LOCALE_STORAGE_KEY);
      if (savedLocale === "en" || savedLocale === "ko") {
        setLocaleState(savedLocale);
        document.documentElement.lang = savedLocale;
      }
    } catch {
      // Ignore storage access errors in restricted contexts
    }

    let cancelled = false;
    void loadPlayerProfile().then((loaded) => {
      if (!cancelled && !hasMutatedProfileRef.current && loaded.length > 0) {
        setPlayerProfileState(loaded);
      }
    });
    void fetchTierPolicies().then((policy) => {
      if (!cancelled && policy?.tiers) {
        setTiers(policy.tiers);
      }
    });
    void fetchMe().then(async (snapshot) => {
      if (cancelled) return;
      setMe(snapshot);
      if (snapshot?.authenticated) {
        const [localEntries, remote] = await Promise.all([
          loadPlayerProfile().catch(() => [] as PlayedGameEntry[]),
          getMyPlayedGames(),
        ]);
        const remoteIds = new Set(remote.map((r) => r.game_id));
        const hasGuestOnly = localEntries.some((l) => !remoteIds.has(l.game_id));
        const merged = mergePlayedGames(localEntries, remote);
        if (!cancelled && !hasMutatedProfileRef.current && merged.length > 0) {
          setPlayerProfileState(merged);
          void savePlayerProfile(merged);
          if (hasGuestOnly) {
            void putMyPlayedGames(merged).catch(() => {});
          }
        }
      }
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const setLocale = useCallback((next: Locale) => {
    setLocaleState(next);
    try {
      window.localStorage.setItem(LOCALE_STORAGE_KEY, next);
      document.documentElement.lang = next;
    } catch {
      // Ignore storage access errors
    }
  }, []);

  const setGameSession = useCallback((nextGameId: string, nextPlayerCount: number) => {
    setGameId(nextGameId);
    setPlayerCountState(nextPlayerCount);
  }, []);

  const setPlayerCount = useCallback((nextCount: number) => {
    setPlayerCountState(nextCount);
  }, []);

  const setCurrentSlideContext = useCallback((slideId: string, nodeIds: string[]) => {
    setCurrentSlide(slideId);
    setLinkedNodeIds(nodeIds);
  }, []);

  const togglePlayedGame = useCallback(
    (targetGameId: string, title: string, skillLevel: SkillLevel = "mastered") => {
      hasMutatedProfileRef.current = true;
      const prev = playerProfileRef.current;
      const exists = prev.find((item) => item.game_id === targetGameId);
      let next: PlayedGameEntry[];
      if (!exists) {
        next = [
          ...prev,
          { game_id: targetGameId, title, skill_level: skillLevel, play_count: 3 },
        ];
      } else if (exists.skill_level !== skillLevel) {
        next = prev.map((item) =>
          item.game_id === targetGameId ? { ...item, skill_level: skillLevel } : item,
        );
      } else {
        next = prev.filter((item) => item.game_id !== targetGameId);
      }
      playerProfileRef.current = next;
      setPlayerProfileState(next);
      void savePlayerProfile(next);
      if (me?.authenticated) {
        void putMyPlayedGames(next).catch(() => {});
      }
    },
    [me?.authenticated],
  );

  const setPlayerProfile = useCallback(
    (entries: PlayedGameEntry[]) => {
      hasMutatedProfileRef.current = true;
      setPlayerProfileState(entries);
      void savePlayerProfile(entries);
      if (me?.authenticated) {
        void putMyPlayedGames(entries).catch(() => {});
      }
    },
    [me?.authenticated],
  );

  const devLoginAs = useCallback(async (tier: AccountTier, displayName?: string) => {
    const nextMe = await devLogin({
      email: `${tier}@local.test`,
      display_name: displayName ?? `Player (${tier})`,
      tier,
    });
    const verified = await fetchMe();
    const resolved = verified ?? nextMe;
    setMe(resolved);
    if (resolved?.authenticated) {
      const [localEntries, remote] = await Promise.all([
        loadPlayerProfile().catch(() => [] as PlayedGameEntry[]),
        getMyPlayedGames(),
      ]);
      const remoteIds = new Set(remote.map((r) => r.game_id));
      const hasGuestOnly = localEntries.some((l) => !remoteIds.has(l.game_id));
      const merged = mergePlayedGames(localEntries, remote);
      if (merged.length > 0) {
        playerProfileRef.current = merged;
        setPlayerProfileState(merged);
        void savePlayerProfile(merged);
        if (hasGuestOnly) {
          void putMyPlayedGames(merged).catch(() => {});
        }
      }
    }
    return resolved;
  }, []);

  const logout = useCallback(async () => {
    await logoutSession();
    const snapshot = await fetchMe();
    setMe(snapshot);
  }, []);

  const resetAllQaState = useCallback(async (options?: { clearExpansions?: boolean }) => {
    await resetDevQaState({ clearExpansions: options?.clearExpansions ?? false });
    await clearAllLocalQaRecords({ preserveLocale: true });
    hasMutatedProfileRef.current = true;
    setPlayerProfileState([]);
    setExpansionIds([]);
    const snapshot = await fetchMe();
    setMe(snapshot);
  }, []);

  return (
    <AssistantContext.Provider
      value={{
        game_id: gameId,
        edition,
        expansion_ids: expansionIds,
        player_count: playerCount,
        current_slide: currentSlide,
        linked_node_ids: linkedNodeIds,
        density_mode: densityMode,
        locale,
        player_profile: playerProfile,
        me,
        tiers,
        setGameSession,
        setEdition,
        setExpansionIds,
        setPlayerCount,
        setCurrentSlideContext,
        setDensityMode,
        setLocale,
        togglePlayedGame,
        setPlayerProfile,
        refreshMe,
        devLoginAs,
        logout,
        resetAllQaState,
      }}
    >
      {children}
    </AssistantContext.Provider>
  );
}

export function useAssistant(): AssistantContextValue {
  const ctx = useContext(AssistantContext);
  if (!ctx) {
    throw new Error("useAssistant must be used within AssistantProvider");
  }
  return ctx;
}
