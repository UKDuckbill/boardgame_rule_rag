"use client";

import React, { createContext, useCallback, useContext, useState } from "react";

import type { AnswerPayload, ChatTurn } from "@/types/qa";

export type GuideMode = "setup" | "full" | "summary";
export type ExpansionExplainMode = "merged" | "delta";

export interface QaTurnRecord {
  queryId: string;
  question: string;
  answer: AnswerPayload;
  feedbackStatus: string | null;
  feedbackSubmitted: boolean;
}

export interface PerGameSessionState {
  preStartDone: boolean;
  prerollCompleted: boolean;
  guideMode: GuideMode;
  expansionMode: ExpansionExplainMode;
  expansionIds: string[];
  selectedFactionId: string | null;
  activeStepId: string;
  isLandscapeFullscreen: boolean;
  qaOpen: boolean;
  qaTurns: QaTurnRecord[];
  qaHistory: ChatTurn[];
  hiddenAnchorIds: string[];
  flaggedAnchorIds: string[];
}

const DEFAULT_GAME_SESSION: PerGameSessionState = {
  preStartDone: false,
  prerollCompleted: false,
  guideMode: "full",
  expansionMode: "merged",
  expansionIds: [],
  selectedFactionId: null,
  activeStepId: "",
  isLandscapeFullscreen: false,
  qaOpen: false,
  qaTurns: [],
  qaHistory: [],
  hiddenAnchorIds: [],
  flaggedAnchorIds: [],
};

interface GuideSessionStoreValue {
  getSession: (gameId: string) => PerGameSessionState;
  patchSession: (
    gameId: string,
    updater:
      | Partial<PerGameSessionState>
      | ((prev: PerGameSessionState) => PerGameSessionState),
  ) => void;
}

const GuideSessionStoreContext = createContext<GuideSessionStoreValue | null>(null);

export function GuideSessionProvider({ children }: { children: React.ReactNode }) {
  const [sessions, setSessions] = useState<Record<string, PerGameSessionState>>({});

  const getSession = useCallback(
    (gameId: string): PerGameSessionState => sessions[gameId] ?? DEFAULT_GAME_SESSION,
    [sessions],
  );

  const patchSession = useCallback(
    (
      gameId: string,
      updater:
        | Partial<PerGameSessionState>
        | ((prev: PerGameSessionState) => PerGameSessionState),
    ) => {
      setSessions((prevMap) => {
        const current = prevMap[gameId] ?? DEFAULT_GAME_SESSION;
        const next =
          typeof updater === "function" ? updater(current) : { ...current, ...updater };
        const unchanged = (Object.keys(next) as Array<keyof PerGameSessionState>).every(
          (k) => current[k] === next[k],
        );
        if (unchanged) return prevMap;
        return { ...prevMap, [gameId]: next };
      });
    },
    [],
  );

  return (
    <GuideSessionStoreContext.Provider value={{ getSession, patchSession }}>
      {children}
    </GuideSessionStoreContext.Provider>
  );
}

export function useGuideSession(gameId: string) {
  const ctx = useContext(GuideSessionStoreContext);
  if (!ctx) {
    throw new Error("useGuideSession must be used inside GuideSessionProvider");
  }
  const { getSession, patchSession } = ctx;
  const state = getSession(gameId);
  const update = useCallback(
    (
      updater:
        | Partial<PerGameSessionState>
        | ((prev: PerGameSessionState) => PerGameSessionState),
    ) => {
      patchSession(gameId, updater);
    },
    [patchSession, gameId],
  );
  return { state, update };
}
