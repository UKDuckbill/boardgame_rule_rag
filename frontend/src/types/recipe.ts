export type ChapterId =
  "overview" | "setup" | "core_concepts" | "round_flow" | "core_actions" | "end_game";

export type AsymmetryLevel = "symmetric" | "variable_powers" | "asymmetric";

export interface FactionSpec {
  faction_id: string;
  name: string;
  name_en?: string | null;
  summary?: string | null;
  summary_en?: string | null;
}

export interface GlossaryTerm {
  term_id: string;
  source_term: string;
  source_language: string;
  term_ko: string;
  term_en: string;
  category: "component" | "action" | "track" | "phase" | "resource" | "rule";
  search_aliases?: string[];
  forbidden_terms?: string[];
}

export interface ResourceFlowItem {
  resource: string;
  resource_en?: string | null;
  sources: string[];
  sources_en?: string[];
  sinks: string[];
  sinks_en?: string[];
}

export interface PlayerAidCard {
  turn_checklist: string[];
  turn_checklist_en?: string[];
  goal_and_scoring: string;
  goal_and_scoring_en?: string | null;
  resource_economy: ResourceFlowItem[];
}

export type BlendMode = "normal" | "multiply";

export type TableZone =
  | "center"
  | "supply"
  | "player_1"
  | "player_2"
  | "player_3"
  | "player_4"
  | "player_5"
  | "all_players";

export type TableLayer = "board" | "zone" | "piece" | "token";

export type Locale = "ko" | "en";

export interface ActionArrow {
  from_zone: TableZone;
  to_zone: TableZone;
  label: string;
  label_en?: string | null;
}

export interface CameraFocus {
  target_ref_id?: string | null;
  target_zone?: TableZone | null;
  zoom: number;
  dim_others: boolean;
}

export interface NormalizedBBox {
  page_index: number;
  x: number;
  y: number;
  w: number;
  h: number;
  blend_mode: BlendMode;
}

export interface CanvasPlacement {
  x: number;
  y: number;
  w?: number | null;
  h?: number | null;
  scale: number;
  highlight: boolean;
  zone?: TableZone;
  layer?: TableLayer;
  persist?: boolean;
  count_badge?: string | null;
  count_badge_en?: string | null;
}

export interface FallbackIconSpec {
  shape: "card" | "tile" | "token" | "board" | "cube" | "meeple";
  color_hex: string;
  short_label: string;
  short_label_en?: string | null;
  quantity_label?: string | null;
  quantity_label_en?: string | null;
}

export interface OverlayRef {
  ref_id: string;
  component_id: string;
  label: string;
  label_en?: string | null;
  source_bbox: NormalizedBBox;
  sub_crops?: NormalizedBBox[];
  sub_crop_cols?: number | null;
  placement: CanvasPlacement;
  fallback_icon: FallbackIconSpec;
}

export interface SlideStep {
  step_id: string;
  title: string;
  title_en?: string | null;
  player_counts?: number[] | null;
  factions?: string[] | null;
  subtitle_dense: string;
  subtitle_dense_en?: string | null;
  subtitle_concise: string;
  subtitle_concise_en?: string | null;
  linked_node_ids: string[];
  overlay_refs: OverlayRef[];
  action_arrows?: ActionArrow[];
  camera_focus?: CameraFocus | null;
  rulebook_page?: number | null;
}

export interface ChapterSlide {
  chapter_id: ChapterId;
  title: string;
  title_en?: string | null;
  summary: string;
  summary_en?: string | null;
  steps: SlideStep[];
}

export interface OfficialPdfInfo {
  publisher: string;
  language: string;
  official_url?: string | null;
  cors_friendly: boolean;
  reference_filename?: string | null;
  pdf_sha256?: string | null;
  total_pages?: number | null;
  notes?: string | null;
  notes_en?: string | null;
}

export interface RulebookResolveResponse {
  matched: boolean;
  game_id?: string | null;
  slug?: string | null;
  title_ko?: string | null;
  title_en?: string | null;
  estimated_wait_seconds: number;
}

export interface RulebookUploadResponse {
  cache_hit: boolean;
  status?: "ready" | "awaiting_subagent";
  status_url?: string | null;
  game_id: string;
  slug: string;
  title_ko: string;
  title_en: string;
  recipe_version: string;
  verification_passed: boolean;
}

export interface RulebookJobProgress {
  stage: string;
  message_ko: string;
  message_en: string;
  started_at?: number | null;
  updated_at?: number | null;
  elapsed_seconds?: number | null;
  heartbeat_age_seconds?: number | null;
  is_alive: boolean;
  estimated_total_seconds?: number | null;
  avg_duration_seconds?: number | null;
  sample_count: number;
  total_pages?: number | null;
  current_turn?: number | null;
  last_events: string[];
  artifacts_ready: Record<string, boolean>;
}

export interface RulebookJobStatusResponse {
  game_id: string;
  slug: string;
  status: "awaiting_subagent" | "calibrating" | "calibrated" | "not_found";
  title_ko?: string | null;
  title_en?: string | null;
  recipe_version?: string | null;
  verification_passed: boolean;
  verification_errors: string[];
  progress?: RulebookJobProgress | null;
}

export interface RulebookDeleteResponse {
  deleted: boolean;
  game_id: string;
  deleted_nodes: number;
  deleted_edges: number;
  deleted_cache: number;
  removed_upload_dir: boolean;
}

export interface GameSummary {
  game_id: string;
  slug: string;
  title_ko: string;
  title_en: string;
  bgg_id: number;
  wikidata_qid?: string | null;
  supported_player_counts: number[];
  weight: number;
  asymmetry_level?: AsymmetryLevel;
  factions?: FactionSpec[];
  canonical_mechanics: string[];
  tagline_ko: string;
  tagline_en?: string | null;
}

export interface GameRecipe extends GameSummary {
  official_pdf: OfficialPdfInfo;
  glossary?: GlossaryTerm[];
  chapters: ChapterSlide[];
  player_aid?: PlayerAidCard | null;
  recipe_version: string;
}

export interface DevRecipeSaveResponse {
  saved: boolean;
  game_id: string;
  recipe_version: string;
}
