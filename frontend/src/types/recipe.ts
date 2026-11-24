export type ChapterId =
  "overview" | "setup" | "core_concepts" | "round_flow" | "core_actions" | "end_game";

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
  total_pages?: number | null;
  notes?: string | null;
  notes_en?: string | null;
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
  canonical_mechanics: string[];
  tagline_ko: string;
  tagline_en?: string | null;
}

export interface GameRecipe extends GameSummary {
  official_pdf: OfficialPdfInfo;
  chapters: ChapterSlide[];
  recipe_version: string;
}

export interface DevRecipeSaveResponse {
  saved: boolean;
  game_id: string;
  recipe_version: string;
}
