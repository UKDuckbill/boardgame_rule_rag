import { loadCachedRecipe, saveCachedRecipe } from "@/lib/idb";
import type {
  AnswerPayload,
  AskQuestionRequest,
  AskQuestionResponse,
  FeedbackPayload,
  FeedbackResponse,
  SlideAnchorItem,
  SlideAnchorRequest,
  SseChunkEvent,
  SseTimeoutEvent,
} from "@/types/qa";
import type {
  DevRecipeSaveResponse,
  GameRecipe,
  RulebookDeleteResponse,
  RulebookJobStatusResponse,
  RulebookResolveResponse,
  RulebookUploadResponse,
} from "@/types/recipe";

export function getApiBaseUrl(): string {
  return process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000";
}

export function filterRecipeClientSide(recipe: GameRecipe, playerCount: number): GameRecipe {
  return {
    ...recipe,
    chapters: recipe.chapters.map((chapter) => ({
      ...chapter,
      steps: chapter.steps.filter(
        (step) => !step.player_counts || step.player_counts.includes(playerCount),
      ),
    })),
  };
}

export async function fetchRecipeWithOfflineCache(
  gameId: string,
  playerCount: number,
  initialRecipe?: GameRecipe,
): Promise<{ recipe: GameRecipe; fromCache: boolean }> {
  if (initialRecipe) {
    // Persist full unfiltered recipe (slot 0) so all player counts work offline
    await saveCachedRecipe(gameId, 0, initialRecipe);
  }
  const baseUrl = getApiBaseUrl();
  try {
    const res = await fetch(`${baseUrl}/api/v1/recipes/${gameId}?player_count=${playerCount}`, {
      cache: "no-store",
    });
    if (res.ok) {
      const recipe = (await res.json()) as GameRecipe;
      await saveCachedRecipe(gameId, playerCount, recipe);
      return { recipe, fromCache: false };
    }
  } catch {
    // Offline fallback handled below
  }

  const cached = await loadCachedRecipe(gameId, playerCount);
  if (cached) {
    return { recipe: cached, fromCache: true };
  }

  const cachedFull = initialRecipe ?? (await loadCachedRecipe(gameId, 0));
  if (cachedFull) {
    const filtered = filterRecipeClientSide(cachedFull, playerCount);
    await saveCachedRecipe(gameId, playerCount, filtered);
    return { recipe: filtered, fromCache: true };
  }

  throw new Error(`레시피를 불러올 수 없습니다: ${gameId} (${playerCount}인)`);
}

export async function askQuestion(payload: AskQuestionRequest): Promise<AskQuestionResponse> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/qa/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`질의 전송 실패 (${res.status}): ${text}`);
  }
  return (await res.json()) as AskQuestionResponse;
}

export interface StreamHandlers {
  onChunk: (delta: string, seq: number) => void;
  onComplete: (answer: AnswerPayload) => void;
  onTimeout: (detail: string) => void;
  onError: (err: Error) => void;
}

export function subscribeQaStream(queryId: string, handlers: StreamHandlers): () => void {
  const url = `${getApiBaseUrl()}/api/v1/qa/${queryId}/stream`;
  const source = new EventSource(url);
  let closed = false;

  const cleanup = () => {
    if (!closed) {
      closed = true;
      source.close();
    }
  };

  source.addEventListener("chunk", (event) => {
    try {
      const data = JSON.parse((event as MessageEvent<string>).data) as SseChunkEvent;
      handlers.onChunk(data.delta, data.seq);
    } catch (err) {
      handlers.onError(err instanceof Error ? err : new Error("Chunk parse error"));
    }
  });

  source.addEventListener("complete", (event) => {
    try {
      const answer = JSON.parse((event as MessageEvent<string>).data) as AnswerPayload;
      cleanup();
      handlers.onComplete(answer);
    } catch (err) {
      cleanup();
      handlers.onError(err instanceof Error ? err : new Error("Complete payload parse error"));
    }
  });

  source.addEventListener("timeout", (event) => {
    cleanup();
    try {
      const payload = JSON.parse((event as MessageEvent<string>).data) as Partial<SseTimeoutEvent>;
      handlers.onTimeout(payload.detail ?? "워커 응답 대기 시간이 초과되었습니다.");
    } catch {
      handlers.onTimeout("워커 응답 대기 시간이 초과되었습니다.");
    }
  });

  source.onerror = () => {
    if (!closed) {
      cleanup();
      handlers.onError(new Error("실시간 답변 스트림 연결이 끊어졌습니다."));
    }
  };

  return cleanup;
}

export async function submitFeedback(
  queryId: string,
  payload: FeedbackPayload,
): Promise<FeedbackResponse> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/qa/${queryId}/feedback`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new Error(`피드백 전송 실패 (${res.status})`);
  }
  return (await res.json()) as FeedbackResponse;
}

export async function fetchSlideAnchors(
  payload: SlideAnchorRequest,
): Promise<Record<string, SlideAnchorItem>> {
  if (payload.player_profile.length === 0 || payload.node_ids.length === 0) {
    return {};
  }
  try {
    const res = await fetch(`${getApiBaseUrl()}/api/v1/games/anchors`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      return {};
    }
    return (await res.json()) as Record<string, SlideAnchorItem>;
  } catch {
    return {};
  }
}

export async function saveDevRecipe(recipe: GameRecipe): Promise<DevRecipeSaveResponse> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/dev/recipes/${recipe.game_id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(recipe),
  });
  if (!res.ok) {
    const detail = await res.text();
    throw new Error(`레시피 서버 저장 실패 (${res.status}): ${detail}`);
  }
  return (await res.json()) as DevRecipeSaveResponse;
}

export async function resolveRulebookFingerprint(payload: {
  filename: string;
  pdf_sha256?: string;
  total_pages?: number;
  title_hint?: string;
}): Promise<RulebookResolveResponse> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/rulebooks/resolve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    return { matched: false, estimated_wait_seconds: 30 };
  }
  return (await res.json()) as RulebookResolveResponse;
}

export async function uploadRulebookPdf(params: {
  bytes: ArrayBuffer;
  filename: string;
  pdfSha256?: string;
  titleHint?: string;
}): Promise<RulebookUploadResponse> {
  const headers: Record<string, string> = {
    "Content-Type": "application/pdf",
    "X-Rulebook-Filename": params.filename,
  };
  if (params.pdfSha256) {
    headers["X-Pdf-Sha256"] = params.pdfSha256;
  }
  if (params.titleHint && params.titleHint.trim()) {
    headers["X-Title-Hint"] = params.titleHint.trim();
  }
  const res = await fetch(`${getApiBaseUrl()}/api/v1/rulebooks/upload`, {
    method: "POST",
    headers,
    body: params.bytes,
  });
  if (!res.ok) {
    const detail = await res.text();
    throw new Error(`룰북 업로드 실패 (${res.status}): ${detail}`);
  }
  return (await res.json()) as RulebookUploadResponse;
}

export async function listRulebookJobs(): Promise<RulebookJobStatusResponse[]> {
  try {
    const res = await fetch(`${getApiBaseUrl()}/api/v1/rulebooks/jobs`, {
      cache: "no-store",
    });
    if (!res.ok) {
      return [];
    }
    return (await res.json()) as RulebookJobStatusResponse[];
  } catch {
    return [];
  }
}

export async function getRulebookJobStatus(gameId: string): Promise<RulebookJobStatusResponse> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/rulebooks/jobs/${gameId}`);
  if (!res.ok) {
    const detail = await res.text();
    throw new Error(`생성 상태 조회 실패 (${res.status}): ${detail}`);
  }
  return (await res.json()) as RulebookJobStatusResponse;
}

export async function deleteUploadedGame(gameId: string): Promise<RulebookDeleteResponse> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/rulebooks/${gameId}`, {
    method: "DELETE",
  });
  if (!res.ok) {
    const detail = await res.text();
    throw new Error(`검증용 게임 삭제 실패 (${res.status}): ${detail}`);
  }
  return (await res.json()) as RulebookDeleteResponse;
}
