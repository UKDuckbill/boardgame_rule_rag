export type ChapterId =
  "overview" | "setup" | "core_concepts" | "round_flow" | "core_actions" | "end_game";

export type AsymmetryLevel = "symmetric" | "variable_powers" | "asymmetric";

export interface FactionNote {
  text: string;
  text_en?: string | null;
}

export interface FactionSpec {
  faction_id: string;
  name: string;
  name_en?: string | null;
  summary?: string | null;
  summary_en?: string | null;
  ability?: string | null;
  ability_en?: string | null;
  score_sources?: FactionNote[];
  starting_differences?: FactionNote[];
}

export interface GlossaryTerm {
  term_id: string;
  source_term: string;
  source_language: string;
  term_ko: string;
  term_en: string;
  category: "component" | "action" | "track" | "phase" | "resource" | "rule" | "faction";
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

export interface FactionAid {
  faction_id: string;
  turn_checklist?: string[];
  turn_checklist_en?: string[];
  scoring?: string | null;
  scoring_en?: string | null;
  resource_economy?: ResourceFlowItem[];
}

export interface PlayerAidCard {
  turn_checklist: string[];
  turn_checklist_en?: string[];
  goal_and_scoring: string;
  goal_and_scoring_en?: string | null;
  resource_economy: ResourceFlowItem[];
  faction_aids?: FactionAid[];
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
  pdf?: "base" | "expansion";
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

export type ZoneRole =
  | "info"
  | "cost"
  | "reward"
  | "effect"
  | "track"
  | "slot"
  | "supply"
  | "action_space"
  | "region"
  | "display"
  | "decor";
export type ZoneValueType =
  | "number"
  | "icons"
  | "icon_number"
  | "text"
  | "color"
  | "slots"
  | "none";
export type AnatomyClass = "card" | "player_board" | "board" | "track_board";
export type SceneType = "component_focus" | "table" | "action_flow" | "track" | "anatomy" | "concept";
export type IconLegendKind = "resource" | "action" | "condition" | "timing" | "score" | "other";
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
  parent_zone_id?: string | null;
  label: string;
  label_en?: string | null;
  short?: string | null;
  short_en?: string | null;
  role: ZoneRole;
  rect: [number, number, number, number];
  rotate?: 0 | 90 | 180 | 270;
  order?: number;
  explain?: boolean;
  path?: [number, number][] | null;
  note?: string | null;
  note_en?: string | null;
  value_type?: ZoneValueType;
  example?: unknown;
  example_en?: unknown;
  icon_ids?: string[];
  slot_count?: number | null;
  slot_shape?: string | null;
  accepts?: string[];
  capacity_note?: string | null;
  capacity?: number | null;
  cost?: unknown;
  reward?: unknown;
  track_id?: string | null;
  track_label?: string | null;
  track_label_en?: string | null;
  track_group_id?: string | null;
  branches?: Record<string, unknown>[];
  topology?: TrackTopology | null;
  repeat_count?: number | null;
  player_counts?: number[] | null;
  linked_node_id?: string | null;
  rule_page?: number | null;
  needs_review?: boolean;
}

export interface TrackHint {
  track_id: string;
  topology: TrackTopology;
  rect: [number, number, number, number];
  path?: [number, number][];
}

export interface FaceDiff {
  face_id: string;
  label: string;
  label_en?: string | null;
  player_counts?: number[] | null;
  zones_changed?: string[];
  note?: string | null;
  note_en?: string | null;
}

export interface FactionZoneValue {
  zone_id: string;
  note?: string | null;
  note_en?: string | null;
}

export interface FactionDiff {
  faction_id: string;
  zone_values?: FactionZoneValue[];
}

export interface ComponentLayout {
  component_id?: string | null;
  ref_id?: string | null;
  anatomy_class?: AnatomyClass;
  shape: IconShape;
  aspect?: number | null;
  dominant_colors?: string[];
  appearance?: string | null;
  appearance_en?: string | null;
  component_rect?: [number, number, number, number];
  crop_issue?: string | null;
  zones?: ComponentZone[];
  tracks?: TrackHint[];
  faces?: FaceDiff[];
  variants?: FactionDiff[];
  confidence?: number;
}

export interface IconLegendEntry {
  icon_id: string;
  label: string;
  label_en?: string | null;
  kind?: IconLegendKind;
  meaning?: string | null;
  meaning_en?: string | null;
  appearance?: string | null;
  rule_page?: number | null;
  needs_review?: boolean;
}

export interface TrackEdge {
  from_cell: number;
  to_track_id: string;
  to_cell?: number;
  label?: string | null;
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
  label?: string | null;
  label_en?: string | null;
  component_id?: string | null;
  group_id?: string | null;
  topology: TrackTopology;
  wraps?: boolean;
  cell_count_stated?: number | null;
  cells: TrackCell[];
  edges?: TrackEdge[];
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

export type ExpansionKind = "expansion" | "promo" | "edition";

export interface ExpansionSummary {
  expansion_id: string;
  kind?: ExpansionKind;
  title_ko: string;
  title_en?: string | null;
  status?: "ready" | "pending" | "unprocessed" | "needs_rebase";
  player_counts_added?: number[];
  description_ko?: string | null;
  description_en?: string | null;
}

export interface ExpansionChangeSummaryItem {
  step_id: string;
  chapter_id?: ChapterId | null;
  kind: "added" | "modified" | "removed" | "player_count" | "mode";
  summary_ko: string;
  summary_en?: string | null;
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

export type ComponentKind =
  | "board"
  | "player_board"
  | "tile"
  | "card"
  | "deck"
  | "token"
  | "cube"
  | "meeple"
  | "marker"
  | "die";

export type ComponentRole =
  | "main_board"
  | "player_board"
  | "supply"
  | "deck"
  | "market"
  | "track_marker"
  | "scoring";

export interface IconVariant {
  variant_id: string;
  label: string;
  label_en?: string | null;
  color_hex?: string | null;
  count?: number | null;
  count_formula?: string | null;
  count_by_players?: Record<string, number> | null;
}

export interface GridLayout {
  rows: number;
  cols: number;
  with_deck?: boolean;
}

export interface Faces {
  front_label: string;
  front_label_en?: string | null;
  back_label: string;
  back_label_en?: string | null;
  front_color_hex?: string | null;
  back_color_hex?: string | null;
}

export interface ComponentIcon {
  shape: IconShape;
  color_hex?: string | null;
  player_color?: boolean;
  label: string;
  label_en?: string | null;
  variants?: IconVariant[];
  layout?: GridLayout | null;
  stack?: boolean;
  faces?: Faces | null;
}

export interface GameComponentSpec {
  component_id: string;
  label: string;
  label_en?: string | null;
  kind: ComponentKind;
  role: ComponentRole;
  default_zone: TableZone;
  per_player?: boolean;
  quantity?: number | null;
  quantity_formula?: string | null;
  ref_id?: string | null;
  summary?: string | null;
  summary_en?: string | null;
  appearance?: string | null;
  appearance_en?: string | null;
  source_page?: number | null;
  icon?: ComponentIcon | null;
  has_anatomy?: boolean;
}

export type MutationVerb = "consume" | "gain" | "move" | "place" | "flip" | "reserve" | "draw";

export interface ComponentMutation {
  verb: MutationVerb;
  target_component_id?: string | null;
  target_label?: string;
  target_label_en?: string | null;
  variant_id?: string | null;
  amount?: number | null;
  amount_formula?: string | null;
  amount_note?: string | null;
  amount_note_en?: string | null;
  from_zone?: TableZone | null;
  to_zone?: TableZone | null;
  from_component_id?: string | null;
  from_zone_id?: string | null;
  to_component_id?: string | null;
  to_zone_id?: string | null;
}

export interface PieceAt {
  component_id: string;
  variant_id?: string | null;
  at?: string;
  amount?: number;
}

export interface StepScene {
  type: SceneType;
  focus_component_ids?: string[];
  zone_ids?: string[];
  focus_zone_ids?: string[];
  track_id?: string | null;
  from_cell?: number | null;
  to_cell?: number | null;
  before?: PieceAt[];
}

export interface ActionVariant {
  label: string;
  label_en?: string | null;
  mutation_indexes: number[];
  rule_note?: string | null;
  rule_note_en?: string | null;
}

export interface GameModeSpec {
  mode_id: string;
  title: string;
  title_en?: string | null;
  min_players: number;
  max_players: number;
  description?: string | null;
  description_en?: string | null;
}

export interface SlideStep {
  step_id: string;
  title: string;
  title_en?: string | null;
  player_counts?: number[] | null;
  mode_ids?: string[];
  factions?: string[] | null;
  subtitle_dense: string;
  subtitle_dense_en?: string | null;
  subtitle_concise: string;
  subtitle_concise_en?: string | null;
  linked_node_ids: string[];
  overlay_refs: OverlayRef[];
  action_arrows?: ActionArrow[];
  mutations?: ComponentMutation[];
  action_variants?: ActionVariant[];
  scene?: StepScene | null;
  camera_focus?: CameraFocus | null;
  rulebook_page?: number | null;
  diagram_scope?: "cumulative" | "standalone";
  origin?: string;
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
  mode?: "base" | "expansion";
  base_game_id?: string | null;
  expansion_kind?: ExpansionKind | null;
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
  mode?: "base" | "expansion";
  base_game_id?: string | null;
  expansion_kind?: ExpansionKind | null;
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
  modes?: GameModeSpec[];
  playing_time_minutes?: number | null;
  weight?: number | null;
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

export interface ReviewNote {
  step_id?: string | null;
  node_id?: string | null;
  component_id?: string | null;
  zone_id?: string | null;
  page_number?: number | null;
  reason: string;
}

export interface GameRecipe extends GameSummary {
  official_pdf: OfficialPdfInfo;
  glossary?: GlossaryTerm[];
  components?: GameComponentSpec[];
  chapters: ChapterSlide[];
  player_aid?: PlayerAidCard | null;
  component_layouts?: Record<string, ComponentLayout>;
  icon_legend?: IconLegendEntry[];
  tracks?: TrackSpec[];
  review_notes?: (ReviewNote | string)[];
  coverage?: Array<string | Record<string, string>>;
  active_expansions?: string[];
  expansion_changes?: ExpansionChangeSummaryItem[];
  recipe_version: string;
}

export interface DevRecipeSaveResponse {
  saved: boolean;
  game_id: string;
  recipe_version: string;
}
