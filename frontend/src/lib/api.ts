import { loadCachedRecipe, saveCachedRecipe } from "@/lib/idb";
import type {
  AccountTier,
  MeResponse,
  SearchMissRequest,
  TiersPolicyResponse,
} from "@/types/auth";
import type {
  AnswerPayload,
  AskQuestionRequest,
  AskQuestionResponse,
  FeedbackPayload,
  FeedbackResponse,
  PlayedGameEntry,
  SlideAnchorItem,
  SlideAnchorRequest,
  SseChunkEvent,
  SseTimeoutEvent,
} from "@/types/qa";
import type {
  DevRecipeSaveResponse,
  ExpansionKind,
  GameRecipe,
  Locale,
  RulebookDeleteResponse,
  RulebookJobStatusResponse,
  RulebookResolveResponse,
  RulebookUploadResponse,
} from "@/types/recipe";

export class ApiError extends Error {
  status: number;
  code: string | null;
  reason: string | null;

  constructor(
    message: string,
    status: number,
    code: string | null = null,
    reason: string | null = null,
  ) {
    super(message);
    this.status = status;
    this.code = code;
    this.reason = reason;
  }
}

async function parseApiError(res: Response, fallbackPrefix: string): Promise<ApiError> {
  let raw = "";
  try {
    raw = await res.text();
    const parsed = JSON.parse(raw) as {
      detail?: string | { code?: string; reason?: string; message?: string; message_en?: string };
    };
    if (parsed.detail && typeof parsed.detail === "object") {
      return new ApiError(
        parsed.detail.message ?? `${fallbackPrefix} (${res.status})`,
        res.status,
        parsed.detail.code ?? null,
        parsed.detail.reason ?? null,
      );
    }
    if (typeof parsed.detail === "string" && parsed.detail.trim()) {
      return new ApiError(parsed.detail, res.status, null);
    }
  } catch {
    // Plain text fallback below
  }
  return new ApiError(raw ? `${fallbackPrefix} (${res.status}): ${raw}` : `${fallbackPrefix} (${res.status})`, res.status);
}

export function getApiBaseUrl(): string {
  const explicit = process.env.NEXT_PUBLIC_API_BASE_URL?.trim();
  if (explicit) return explicit;
  if (typeof window !== "undefined") {
    const proto = window.location.protocol === "https:" ? "https:" : "http:";
    const apiPort = process.env.NEXT_PUBLIC_API_PORT?.trim() || "8000";
    return `${proto}//${window.location.hostname}:${apiPort}`;
  }
  return "http://127.0.0.1:8000";
}

import { filterRecipeClientSide } from "@/lib/recipe-filter";

export { filterRecipeClientSide };

export async function fetchGamesCatalog(): Promise<import("@/types/recipe").GameSummary[]> {
  try {
    const res = await fetch(`${getApiBaseUrl()}/api/v1/games`, {
      cache: "no-store",
    });
    if (!res.ok) return [];
    return (await res.json()) as import("@/types/recipe").GameSummary[];
  } catch {
    return [];
  }
}

export async function checkRecipeExists(gameId: string): Promise<boolean | null> {
  try {
    const res = await fetch(`${getApiBaseUrl()}/api/v1/recipes/${encodeURIComponent(gameId)}`, {
      cache: "no-store",
    });
    if (res.status === 404) return false;
    if (res.ok) return true;
    return null;
  } catch {
    return null;
  }
}

export async function fetchRecipeWithOfflineCache(
  gameId: string,
  playerCount: number,
  initialRecipe?: GameRecipe,
  expansionIds: string[] = [],
): Promise<{ recipe: GameRecipe; fromCache: boolean }> {
  const cleanExpansions = Array.from(
    new Set(expansionIds.map((e) => e.trim()).filter(Boolean)),
  ).sort();
  const cacheKey = cleanExpansions.length > 0 ? `${gameId}__${cleanExpansions.join("+")}` : gameId;
  if (initialRecipe && cleanExpansions.length === 0) {
    // Persist full unfiltered recipe (slot 0) so all player counts work offline
    await saveCachedRecipe(gameId, 0, initialRecipe);
  }
  const baseUrl = getApiBaseUrl();
  const expQuery =
    cleanExpansions.length > 0
      ? `&expansions=${cleanExpansions.map((id) => encodeURIComponent(id)).join(",")}`
      : "";
  try {
    const res = await fetch(
      `${baseUrl}/api/v1/recipes/${gameId}?player_count=${playerCount}${expQuery}`,
      {
        cache: "no-store",
      },
    );
    if (res.ok) {
      const recipe = (await res.json()) as GameRecipe;
      await saveCachedRecipe(cacheKey, playerCount, recipe);
      return { recipe, fromCache: false };
    }
  } catch {
    // Offline fallback handled below
  }

  const cached = await loadCachedRecipe(cacheKey, playerCount);
  if (cached) {
    return { recipe: cached, fromCache: true };
  }

  const cachedFull =
    cleanExpansions.length === 0 ? (initialRecipe ?? (await loadCachedRecipe(gameId, 0))) : null;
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
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw await parseApiError(res, "질의 전송 실패");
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
  allowDuplicate?: boolean;
  mode?: "base" | "expansion";
  baseGameId?: string;
  expansionKind?: ExpansionKind;
}): Promise<RulebookUploadResponse> {
  const headers: Record<string, string> = {
    "Content-Type": "application/pdf",
    "X-Rulebook-Filename": encodeURIComponent(params.filename),
  };
  if (params.pdfSha256) {
    headers["X-Pdf-Sha256"] = params.pdfSha256;
  }
  if (params.titleHint && params.titleHint.trim()) {
    headers["X-Title-Hint"] = encodeURIComponent(params.titleHint.trim());
  }
  if (params.allowDuplicate) {
    headers["X-Allow-Duplicate"] = "true";
  }
  if (params.mode === "expansion" && params.baseGameId) {
    headers["X-Upload-Mode"] = "expansion";
    headers["X-Base-Game-Id"] = encodeURIComponent(params.baseGameId);
    headers["X-Expansion-Kind"] = params.expansionKind ?? "expansion";
  }
  const res = await fetch(`${getApiBaseUrl()}/api/v1/rulebooks/upload`, {
    method: "POST",
    credentials: "include",
    headers,
    body: params.bytes,
  });
  if (!res.ok) {
    throw await parseApiError(res, "룰북 업로드 실패");
  }
  return (await res.json()) as RulebookUploadResponse;
}

export async function listRulebookJobs(): Promise<RulebookJobStatusResponse[]> {
  try {
    const res = await fetch(`${getApiBaseUrl()}/api/v1/rulebooks/jobs`, {
      credentials: "include",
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
  const res = await fetch(`${getApiBaseUrl()}/api/v1/rulebooks/jobs/${gameId}`, {
    credentials: "include",
    cache: "no-store",
  });
  if (!res.ok) {
    const detail = await res.text();
    throw new Error(`생성 상태 조회 실패 (${res.status}): ${detail}`);
  }
  return (await res.json()) as RulebookJobStatusResponse;
}

export async function deleteUploadedGame(gameId: string): Promise<RulebookDeleteResponse> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/rulebooks/${gameId}`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!res.ok) {
    const detail = await res.text();
    throw new Error(`검증용 게임 삭제 실패 (${res.status}): ${detail}`);
  }
  return (await res.json()) as RulebookDeleteResponse;
}

export async function fetchMe(): Promise<MeResponse | null> {
  try {
    const res = await fetch(`${getApiBaseUrl()}/api/v1/me`, {
      credentials: "include",
      cache: "no-store",
    });
    if (!res.ok) return null;
    return (await res.json()) as MeResponse;
  } catch {
    return null;
  }
}

export async function fetchTierPolicies(): Promise<TiersPolicyResponse | null> {
  try {
    const res = await fetch(`${getApiBaseUrl()}/api/v1/tiers`, {
      cache: "no-store",
    });
    if (!res.ok) return null;
    return (await res.json()) as TiersPolicyResponse;
  } catch {
    return null;
  }
}

export function getGoogleAuthStartUrl(): string {
  return `${getApiBaseUrl()}/api/v1/auth/google/start`;
}

export async function devLogin(params: {
  email?: string;
  display_name?: string;
  tier?: AccountTier;
}): Promise<MeResponse> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/auth/dev-login`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    throw await parseApiError(res, "개발용 로그인 실패");
  }
  return (await res.json()) as MeResponse;
}

export async function logoutSession(): Promise<void> {
  await fetch(`${getApiBaseUrl()}/api/v1/auth/logout`, {
    method: "POST",
    credentials: "include",
  });
}

export async function resetDevQaState(options?: {
  clearUploads?: boolean;
  clearQueue?: boolean;
  clearAccounts?: boolean;
  clearExpansions?: boolean;
}): Promise<{ reset: boolean }> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/dev/reset-qa`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      clear_uploads: options?.clearUploads ?? true,
      clear_queue: options?.clearQueue ?? true,
      clear_accounts: options?.clearAccounts ?? true,
      clear_expansions: options?.clearExpansions ?? false,
    }),
  });
  if (!res.ok) {
    throw await parseApiError(res, "QA 상태 초기화 실패");
  }
  return (await res.json()) as { reset: boolean };
}

export async function getMyPlayedGames(): Promise<PlayedGameEntry[]> {
  try {
    const res = await fetch(`${getApiBaseUrl()}/api/v1/me/played-games`, {
      credentials: "include",
      cache: "no-store",
    });
    if (!res.ok) return [];
    return (await res.json()) as PlayedGameEntry[];
  } catch {
    return [];
  }
}

export async function putMyPlayedGames(games: PlayedGameEntry[]): Promise<PlayedGameEntry[]> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/me/played-games`, {
    method: "PUT",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ games }),
  });
  if (!res.ok) {
    throw await parseApiError(res, "해본 게임 저장 실패");
  }
  return (await res.json()) as PlayedGameEntry[];
}

export async function logSearchMiss(
  queryText: string,
  locale: Locale,
  resultCount = 0,
): Promise<void> {
  const payload: SearchMissRequest = {
    query_text: queryText.trim().slice(0, 200),
    locale,
    result_count: resultCount,
  };
  if (!payload.query_text) return;
  try {
    await fetch(`${getApiBaseUrl()}/api/v1/search/miss`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  } catch {
    // Non-blocking search miss telemetry
  }
}

export interface DevExpansionItem {
  base_game_id: string;
  base_title_ko: string;
  expansion_id: string;
  title_ko: string;
  kind: string;
  status: string;
  has_patch: boolean;
}

export async function listDevExpansions(): Promise<DevExpansionItem[]> {
  try {
    const res = await fetch(`${getApiBaseUrl()}/api/v1/dev/expansions`, {
      cache: "no-store",
    });
    if (!res.ok) return [];
    return (await res.json()) as DevExpansionItem[];
  } catch {
    return [];
  }
}

export async function updateDevExpansionStatus(
  baseGameId: string,
  expansionId: string,
  status: "ready" | "pending" | "needs_rebase",
): Promise<{ status: string; invalidated_cache: number }> {
  const res = await fetch(
    `${getApiBaseUrl()}/api/v1/dev/expansions/${encodeURIComponent(baseGameId)}/${encodeURIComponent(expansionId)}/status`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    },
  );
  if (!res.ok) {
    throw await parseApiError(res, "확장 상태 변경 실패");
  }
  return (await res.json()) as { status: string; invalidated_cache: number };
}

export async function regenerateDevExpansion(
  baseGameId: string,
  expansionId: string,
): Promise<{ status: string; errors: string[]; invalidated_cache: number }> {
  const res = await fetch(
    `${getApiBaseUrl()}/api/v1/dev/expansions/${encodeURIComponent(baseGameId)}/${encodeURIComponent(expansionId)}/regenerate`,
    {
      method: "POST",
    },
  );
  if (!res.ok) {
    throw await parseApiError(res, "확장 다시 생성 실패");
  }
  return (await res.json()) as { status: string; errors: string[]; invalidated_cache: number };
}

export interface CachedQaItem {
  question: string;
  slide_id?: string;
  hit_count?: number;
  answer: AnswerPayload;
}

export async function fetchMatchingCachedQa(params: {
  gameId: string;
  playerCount: number;
  edition?: string;
  expansionIds?: string[];
  slideId?: string;
  locale?: Locale;
  limit?: number;
}): Promise<CachedQaItem[]> {
  try {
    const qs = new URLSearchParams({
      game_id: params.gameId,
      player_count: String(params.playerCount),
      edition: params.edition ?? "base",
      expansion_ids: (params.expansionIds ?? []).join(","),
      locale: params.locale ?? "ko",
      limit: String(params.limit ?? 5),
    });
    if (params.slideId) {
      qs.set("slide_id", params.slideId);
    }
    const res = await fetch(`${getApiBaseUrl()}/api/v1/qa/cached?${qs.toString()}`, {
      cache: "no-store",
    });
    if (!res.ok) return [];
    return (await res.json()) as CachedQaItem[];
  } catch {
    return [];
  }
}
