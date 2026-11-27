import type { Locale } from "@/types/recipe";

export type DensityMode = "dense" | "concise";

export type SkillLevel = "played" | "mastered";

export interface PlayedGameEntry {
  game_id: string;
  title: string;
  bgg_id?: number | null;
  original_name?: string | null;
  in_catalog?: boolean;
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
  edition?: string;
  expansion_ids?: string[];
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
  answer?: AnswerPayload | null;
}

export interface Citation {
  source_type: "rulebook" | "official_faq" | "ruling";
  label: string;
  page_number?: number | null;
  url?: string | null;
}

export interface StructuredAnswer {
  conclusion?: string | null;
  other_count_notes?: string[];
  anchor?: string | null;
  anchor_game_id?: string | null;
  anchor_similarity?: number | null;
  mechanics: string;
  delta?: string | null;
  used_history?: boolean;
  resolved_question?: string | null;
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
  edition?: string;
  expansion_ids?: string[];
  condition_label_ko?: string | null;
  condition_label_en?: string | null;
  cache_hit?: boolean;
  cache_source?: string | null;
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
