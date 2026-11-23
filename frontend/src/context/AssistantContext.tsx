"use client";

import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";

import { loadPlayerProfile, savePlayerProfile } from "@/lib/idb";
import type { DensityMode, PlayedGameEntry, SkillLevel } from "@/types/qa";
import type { Locale } from "@/types/recipe";

const LOCALE_STORAGE_KEY = "boardgame_assistant_locale";

export interface AssistantState {
  game_id: string;
  player_count: number;
  current_slide: string;
  linked_node_ids: string[];
  density_mode: DensityMode;
  locale: Locale;
  player_profile: PlayedGameEntry[];
}

interface AssistantContextValue extends AssistantState {
  setGameSession: (gameId: string, playerCount: number) => void;
  setPlayerCount: (playerCount: number) => void;
  setCurrentSlideContext: (slideId: string, linkedNodeIds: string[]) => void;
  setDensityMode: (mode: DensityMode) => void;
  setLocale: (next: Locale) => void;
  togglePlayedGame: (gameId: string, title: string, skillLevel?: SkillLevel) => void;
  setPlayerProfile: (entries: PlayedGameEntry[]) => void;
}

const AssistantContext = createContext<AssistantContextValue | null>(null);

export function AssistantProvider({ children }: { children: React.ReactNode }) {
  const [gameId, setGameId] = useState<string>("splendor");
  const [playerCount, setPlayerCountState] = useState<number>(2);
  const [currentSlide, setCurrentSlide] = useState<string>("");
  const [linkedNodeIds, setLinkedNodeIds] = useState<string[]>([]);
  const [densityMode, setDensityMode] = useState<DensityMode>("dense");
  const [locale, setLocaleState] = useState<Locale>("ko");
  const [playerProfile, setPlayerProfileState] = useState<PlayedGameEntry[]>([]);
  const hasMutatedProfileRef = useRef(false);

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
      setPlayerProfileState((prev) => {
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
        void savePlayerProfile(next);
        return next;
      });
    },
    [],
  );

  const setPlayerProfile = useCallback((entries: PlayedGameEntry[]) => {
    hasMutatedProfileRef.current = true;
    setPlayerProfileState(entries);
    void savePlayerProfile(entries);
  }, []);

  return (
    <AssistantContext.Provider
      value={{
        game_id: gameId,
        player_count: playerCount,
        current_slide: currentSlide,
        linked_node_ids: linkedNodeIds,
        density_mode: densityMode,
        locale,
        player_profile: playerProfile,
        setGameSession,
        setPlayerCount,
        setCurrentSlideContext,
        setDensityMode,
        setLocale,
        togglePlayedGame,
        setPlayerProfile,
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
