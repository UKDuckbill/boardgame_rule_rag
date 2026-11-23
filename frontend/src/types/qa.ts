import type { Locale } from "@/types/recipe";

export type DensityMode = "dense" | "concise";

export type SkillLevel = "played" | "mastered";

export interface PlayedGameEntry {
  game_id: string;
  title: string;
  skill_level: SkillLevel;
  play_count: number;
}

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface AskQuestionRequest {
  game_id: string;
  player_count: number;
  slide_id: string;
  linked_node_ids: string[];
  density_mode: DensityMode;
  locale?: Locale;
  player_profile: PlayedGameEntry[];
  question: string;
  recent_history: ChatTurn[];
}

export interface AskQuestionResponse {
  query_id: string;
  status: "queued" | "completed";
  stream_url: string;
}

export interface Citation {
  source_type: "rulebook" | "official_faq" | "ruling";
  label: string;
  page_number?: number | null;
  url?: string | null;
}

export interface StructuredAnswer {
  anchor?: string | null;
  anchor_game_id?: string | null;
  anchor_similarity?: number | null;
  mechanics: string;
  delta?: string | null;
}

export interface AiDisclosureMeta {
  generated_by_ai: boolean;
  notice_ko: string;
  notice_en?: string | null;
  locale?: Locale;
  generated_at: string;
  model_or_worker: string;
}

export interface AnswerPayload {
  query_id: string;
  game_id: string;
  player_count: number;
  structured: StructuredAnswer;
  rendered_markdown: string;
  citations: Citation[];
  used_node_ids: string[];
  judge_passed: boolean;
  judge_reasons: string[];
  ai_disclosure: AiDisclosureMeta;
}

export interface FeedbackPayload {
  rating: "up" | "down";
  comment?: string | null;
}

export interface FeedbackResponse {
  query_id: string;
  recorded: boolean;
  routed_to: "review_queue" | "cache_candidate";
}

export interface RecommendationItem {
  game_id: string;
  title_ko: string;
  title_en: string;
  score: number;
  shared_canonical_mechanics: string[];
  reason_ko: string;
  reason_en?: string | null;
}

export interface RecommendRequest {
  played_game_ids: string[];
  exclude_game_ids?: string[];
  limit: number;
  locale?: Locale;
}

export interface SlideAnchorRequest {
  game_id: string;
  node_ids: string[];
  player_profile: PlayedGameEntry[];
  locale?: Locale;
}

export interface SlideAnchorItem {
  source_node_id: string;
  anchor_game_id: string;
  anchor_game_title: string;
  anchor_node_id: string;
  anchor_node_title: string;
  similarity: number;
  delta_note?: string | null;
}

export interface SseChunkEvent {
  query_id: string;
  seq: number;
  delta: string;
}

export interface SseTimeoutEvent {
  query_id: string;
  detail: string;
}
