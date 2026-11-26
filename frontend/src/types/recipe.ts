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

export type IconShape =
  | "card"
  | "tile"
  | "token"
  | "board"
  | "cube"
  | "meeple"
  | "card_square"
  | "card_std"
  | "card_large"
  | "card_small"
  | "card_tarot"
  | "card_mini"
  | "card_diamond"
  | "tile_square"
  | "tile_hex"
  | "tile_rect"
  | "tile_round"
  | "tile_circle"
  | "token_chip"
  | "chip"
  | "coin"
  | "coin_pile"
  | "pawn"
  | "disc"
  | "track_board"
  | "player_board"
  | "die"
  | "dice"
  | "bag"
  | "first_player";

export type ZoneRole = "info" | "cost" | "reward" | "effect" | "track" | "slot" | "supply" | "decor";
export type TrackTopology = "line" | "loop" | "spiral" | "rondel" | "parallel" | "branch";
export type CellSpecial = "start" | "end" | "bonus" | "threshold" | "none";

export interface FallbackIconSpec {
  shape: IconShape;
  color_hex: string;
  short_label: string;
  short_label_en?: string | null;
  quantity_label?: string | null;
  quantity_label_en?: string | null;
  dominant_colors?: string[];
  appearance_ko?: string | null;
  appearance_en?: string | null;
  is_double_sided?: boolean;
  back_label?: string | null;
  back_label_en?: string | null;
  slot_count?: number | null;
  slot_shape?: string | null;
}

export type IconSpec = FallbackIconSpec;

export interface ComponentZone {
  zone_id: string;
  label: string;
  label_en?: string | null;
  role: ZoneRole;
  rect: [number, number, number, number];
  rotate?: 0 | 90 | 180 | 270;
  order?: number;
  explain?: boolean;
  path?: [number, number][] | null;
  note?: string | null;
  note_en?: string | null;
}

export interface TrackHint {
  track_id: string;
  topology: TrackTopology;
  rect: [number, number, number, number];
  path?: [number, number][];
}

export interface ComponentLayout {
  ref_id: string;
  shape: IconShape;
  dominant_colors?: string[];
  component_rect?: [number, number, number, number];
  crop_issue?: string | null;
  zones?: ComponentZone[];
  tracks?: TrackHint[];
  confidence?: number;
}

export interface TrackCell {
  i: number;
  value?: number | null;
  icons?: string[];
  special?: CellSpecial;
  readable?: boolean;
  center?: [number, number] | null;
  source_image?: number | null;
}

export interface TrackSpec {
  track_id: string;
  topology: TrackTopology;
  wraps?: boolean;
  cell_count_stated?: number | null;
  cells: TrackCell[];
}

export interface GameNameEntry {
  text: string;
  lang: string;
  kind?: "primary" | "official" | "alias" | "romanized" | "misspelling";
}

export interface RulebookSourceLink {
  url: string;
  lang?: string;
  source_type?: "publisher" | "bgg" | "community";
  label: string;
}

export interface ExpansionSummary {
  expansion_id: string;
  title_ko: string;
  title_en?: string | null;
  status?: "ready" | "pending" | "unprocessed";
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

export interface DuplicateCandidate {
  game_id: string;
  slug: string;
  title_ko: string;
  title_en: string;
  edition?: string;
  publisher?: string | null;
  match_reason?: string;
}

export interface RulebookUploadResponse {
  cache_hit: boolean;
  status?: "ready" | "duplicate_confirm" | "awaiting_subagent";
  status_url?: string | null;
  game_id: string;
  slug: string;
  title_ko: string;
  title_en: string;
  recipe_version: string;
  verification_passed: boolean;
  pdf_sha256?: string | null;
  duplicate_candidates?: DuplicateCandidate[];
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
  queue_position?: number | null;
  estimated_wait_minutes?: number | null;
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
  edition?: string;
  supported_player_counts: number[];
  weight: number;
  asymmetry_level?: AsymmetryLevel;
  factions?: FactionSpec[];
  canonical_mechanics: string[];
  tagline_ko: string;
  tagline_en?: string | null;
  names?: GameNameEntry[];
  rulebook_sources?: RulebookSourceLink[];
  expansions?: ExpansionSummary[];
  view_count?: number;
}

export interface GameRecipe extends GameSummary {
  official_pdf: OfficialPdfInfo;
  glossary?: GlossaryTerm[];
  chapters: ChapterSlide[];
  player_aid?: PlayerAidCard | null;
  component_layouts?: Record<string, ComponentLayout>;
  tracks?: TrackSpec[];
  recipe_version: string;
}

export interface DevRecipeSaveResponse {
  saved: boolean;
  game_id: string;
  recipe_version: string;
}
