from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, model_validator

IconShape = Literal[
    "card",
    "tile",
    "token",
    "board",
    "cube",
    "meeple",
    "card_square",
    "card_std",
    "card_large",
    "card_small",
    "card_tarot",
    "card_mini",
    "card_diamond",
    "tile_square",
    "tile_hex",
    "tile_rect",
    "tile_round",
    "tile_circle",
    "token_chip",
    "chip",
    "coin",
    "coin_pile",
    "pawn",
    "disc",
    "track_board",
    "player_board",
    "die",
    "dice",
    "bag",
    "first_player",
]
ZoneRole = Literal["info", "cost", "reward", "effect", "track", "slot", "supply", "decor"]
TrackTopology = Literal["line", "loop", "spiral", "rondel", "parallel", "branch"]
CellSpecial = Literal["start", "end", "bonus", "threshold", "none"]


class ChapterId(StrEnum):
    """Standardized 6 chapters (TAMSK pedagogy order) for every boardgame guide."""

    OVERVIEW = "overview"
    SETUP = "setup"
    CORE_CONCEPTS = "core_concepts"
    ROUND_FLOW = "round_flow"
    CORE_ACTIONS = "core_actions"
    END_GAME = "end_game"


class AsymmetryLevel(StrEnum):
    """Player asymmetry tier controlling personal-board and faction branching."""

    SYMMETRIC = "symmetric"
    VARIABLE_POWERS = "variable_powers"
    ASYMMETRIC = "asymmetric"


class FactionSpec(BaseModel):
    """Distinct playable faction used by asymmetric games for setup/action filtering."""

    faction_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=80)
    name_en: str | None = Field(default=None, max_length=80)
    summary: str | None = Field(default=None, max_length=240)
    summary_en: str | None = Field(default=None, max_length=240)


class GlossaryTerm(BaseModel):
    """Cross-lingual terminology mapping locking canonical terms from any source PDF language."""

    term_id: str = Field(min_length=1, max_length=96)
    source_term: str = Field(min_length=1, max_length=120)
    source_language: str = Field(default="en", min_length=2, max_length=16)
    term_ko: str = Field(min_length=1, max_length=120)
    term_en: str = Field(min_length=1, max_length=120)
    category: Literal["component", "action", "track", "phase", "resource", "rule"] = "component"
    search_aliases: list[str] = Field(default_factory=list)
    forbidden_terms: list[str] = Field(default_factory=list)


class ResourceFlowItem(BaseModel):
    """Single key resource entry mapping where it is gained (sources) and spent (sinks)."""

    resource: str = Field(min_length=1, max_length=64)
    resource_en: str | None = Field(default=None, max_length=64)
    sources: list[str] = Field(min_length=1)
    sources_en: list[str] = Field(default_factory=list)
    sinks: list[str] = Field(min_length=1)
    sinks_en: list[str] = Field(default_factory=list)


class PlayerAidCard(BaseModel):
    """End-of-guide cheat sheet summarizing turn actions, scoring goal, and resource flow."""

    turn_checklist: list[str] = Field(min_length=1)
    turn_checklist_en: list[str] = Field(default_factory=list)
    goal_and_scoring: str = Field(min_length=1)
    goal_and_scoring_en: str | None = None
    resource_economy: list[ResourceFlowItem] = Field(default_factory=list)


class BlendMode(StrEnum):
    """Canvas composite mode for cropped PDF regions."""

    NORMAL = "normal"
    MULTIPLY = "multiply"


class TableZone(StrEnum):
    """Semantic zones on the virtual top-down tabletop canvas."""

    CENTER = "center"
    SUPPLY = "supply"
    PLAYER_1 = "player_1"
    PLAYER_2 = "player_2"
    PLAYER_3 = "player_3"
    PLAYER_4 = "player_4"
    PLAYER_5 = "player_5"
    ALL_PLAYERS = "all_players"


class TableLayer(StrEnum):
    """Rendering Z-order layer on the virtual tabletop."""

    BOARD = "board"
    ZONE = "zone"
    PIECE = "piece"
    TOKEN = "token"


class ActionArrow(BaseModel):
    """Directional movement/flow indicator between tabletop zones."""

    from_zone: TableZone
    to_zone: TableZone
    label: str = Field(min_length=1, max_length=40)
    label_en: str | None = Field(default=None, max_length=60)


class CameraFocus(BaseModel):
    """Automatic step camera focus/zoom onto a specific board, zone, or track."""

    target_ref_id: str | None = None
    target_zone: TableZone | None = None
    zoom: float = Field(default=2.0, ge=1.0, le=3.5)
    dim_others: bool = True


class NormalizedBBox(BaseModel):
    """Page-normalized bounding box (0.0..1.0) independent of render DPI."""

    page_index: int = Field(ge=0)
    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    w: float = Field(gt=0.0, le=1.0)
    h: float = Field(gt=0.0, le=1.0)
    blend_mode: BlendMode = BlendMode.MULTIPLY


class CanvasPlacement(BaseModel):
    """Target placement on the 2D interactive setup/slide board canvas."""

    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    w: float | None = Field(default=None, gt=0.0, le=1.0)
    h: float | None = Field(default=None, gt=0.0, le=1.0)
    scale: float = Field(default=1.0, gt=0.0, le=5.0)
    highlight: bool = True
    zone: TableZone = TableZone.CENTER
    layer: TableLayer = TableLayer.PIECE
    persist: bool = True
    count_badge: str | None = Field(default=None, max_length=24)
    count_badge_en: str | None = Field(default=None, max_length=32)


class FallbackIconSpec(BaseModel):
    """Deterministic component icon specification used by IconKit and no-PDF fallback."""

    shape: IconShape
    color_hex: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    short_label: str = Field(min_length=1, max_length=24)
    short_label_en: str | None = Field(default=None, max_length=32)
    quantity_label: str | None = Field(default=None, max_length=24)
    quantity_label_en: str | None = Field(default=None, max_length=32)
    dominant_colors: list[str] = Field(default_factory=list)
    appearance_ko: str | None = Field(default=None, max_length=160)
    appearance_en: str | None = Field(default=None, max_length=160)
    is_double_sided: bool = False
    back_label: str | None = Field(default=None, max_length=24)
    back_label_en: str | None = Field(default=None, max_length=32)
    slot_count: int | None = Field(default=None, ge=1, le=50)
    slot_shape: str | None = Field(default=None, max_length=32)


IconSpec = FallbackIconSpec


class ComponentZone(BaseModel):
    """One explainable region inside a component, normalized to the component crop."""

    zone_id: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=48)
    label_en: str | None = Field(default=None, max_length=64)
    role: ZoneRole
    rect: tuple[float, float, float, float] = Field(description="x, y, w, h in 0..1 of crop")
    rotate: Literal[0, 90, 180, 270] = 0
    order: int = 0
    explain: bool = True
    path: list[tuple[float, float]] | None = Field(
        default=None, description="Ordered sample points for curved/spiral tracks"
    )
    note: str | None = Field(default=None, max_length=240)
    note_en: str | None = Field(default=None, max_length=240)


class TrackHint(BaseModel):
    """Coarse track locus flagged during Stage 2.5 layout analysis."""

    track_id: str = Field(min_length=1, max_length=64)
    topology: TrackTopology
    rect: tuple[float, float, float, float]
    path: list[tuple[float, float]] = Field(default_factory=list)


class ComponentLayout(BaseModel):
    """VLM-produced structure of one component type (card, board, tile, token)."""

    ref_id: str = Field(min_length=1, max_length=96)
    shape: IconShape
    dominant_colors: list[str] = Field(default_factory=list)
    component_rect: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0)
    crop_issue: str | None = Field(default=None, max_length=64)
    zones: list[ComponentZone] = Field(default_factory=list)
    tracks: list[TrackHint] = Field(default_factory=list)
    confidence: float = 0.0


class TrackCell(BaseModel):
    """One space on a track. Position on screen is computed deterministically by renderer."""

    i: int = Field(ge=0, description="0-based order along the track direction")
    value: int | None = Field(default=None, description="Number printed on the cell, if any")
    icons: list[str] = Field(default_factory=list)
    special: CellSpecial = "none"
    readable: bool = Field(default=True, description="False when occluded or too blurry")
    center: tuple[float, float] | None = Field(
        default=None, description="Rough crop-normalized center, only for minimap/highlight"
    )
    source_image: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _enforce_no_guessed_unreadable_value(self) -> "TrackCell":
        if not self.readable and self.value is not None:
            raise ValueError("Unreadable track cell must not guess or hold a numeric value")
        return self


class TrackSpec(BaseModel):
    """Ordered cells of one track; unrolled into a strip for explanation."""

    track_id: str = Field(min_length=1, max_length=64)
    topology: TrackTopology
    wraps: bool = False
    cell_count_stated: int | None = Field(
        default=None, description="Cell count stated in rulebook text, used for cross-checks"
    )
    cells: list[TrackCell] = Field(default_factory=list)


class GameNameEntry(BaseModel):
    """Language-agnostic search alias entry for a game."""

    text: str = Field(min_length=1, max_length=160)
    lang: str = Field(min_length=2, max_length=16)
    kind: Literal["primary", "official", "alias", "romanized", "misspelling"] = "official"


class RulebookSourceLink(BaseModel):
    """External publisher or community link where a user can obtain a PDF rulebook."""

    url: str = Field(min_length=1, max_length=500)
    lang: str = Field(default="en", min_length=2, max_length=16)
    source_type: Literal["publisher", "bgg", "community"] = "publisher"
    label: str = Field(min_length=1, max_length=120)


class ExpansionSummary(BaseModel):
    """Available or pending expansion descriptor attached to a base game."""

    expansion_id: str = Field(min_length=1, max_length=96)
    title_ko: str = Field(min_length=1, max_length=120)
    title_en: str | None = Field(default=None, max_length=120)
    status: Literal["ready", "pending", "unprocessed"] = "ready"


class OverlayRef(BaseModel):
    """BBox crop reference + target canvas placement + fallback spec."""

    ref_id: str
    component_id: str
    label: str
    label_en: str | None = None
    source_bbox: NormalizedBBox
    sub_crops: list[NormalizedBBox] = Field(default_factory=list)
    sub_crop_cols: int | None = Field(default=None, ge=1, le=10)
    placement: CanvasPlacement
    fallback_icon: FallbackIconSpec


class SlideStep(BaseModel):
    """Single subtitle-driven step inside a chapter slide."""

    step_id: str
    title: str
    title_en: str | None = None
    player_counts: list[int] | None = None
    factions: list[str] | None = None
    subtitle_dense: str = Field(min_length=1)
    subtitle_dense_en: str | None = Field(default=None, min_length=1)
    subtitle_concise: str = Field(min_length=1)
    subtitle_concise_en: str | None = Field(default=None, min_length=1)
    linked_node_ids: list[str] = Field(default_factory=list)
    overlay_refs: list[OverlayRef] = Field(default_factory=list)
    action_arrows: list[ActionArrow] = Field(default_factory=list)
    camera_focus: CameraFocus | None = None
    rulebook_page: int | None = Field(default=None, ge=1)


class ChapterSlide(BaseModel):
    """One of the 6 standard chapters containing player-filterable steps."""

    chapter_id: ChapterId
    title: str
    title_en: str | None = None
    summary: str
    summary_en: str | None = None
    steps: list[SlideStep]


class OfficialPdfInfo(BaseModel):
    """Publisher official rulebook PDF metadata for BYOD guidance."""

    publisher: str
    language: str = "ko"
    official_url: str | None = None
    cors_friendly: bool = False
    reference_filename: str | None = None
    pdf_sha256: str | None = None
    total_pages: int | None = Field(default=None, ge=1)
    notes: str | None = None
    notes_en: str | None = None


class GameSummary(BaseModel):
    """Lightweight catalog summary for SEO listing & language-agnostic search."""

    game_id: str
    slug: str
    title_ko: str
    title_en: str
    bgg_id: int
    wikidata_qid: str | None = None
    edition: str = "base"
    supported_player_counts: list[int] = Field(min_length=1)
    weight: float = Field(ge=1.0, le=5.0)
    asymmetry_level: AsymmetryLevel = AsymmetryLevel.SYMMETRIC
    factions: list[FactionSpec] = Field(default_factory=list)
    canonical_mechanics: list[str]
    tagline_ko: str
    tagline_en: str | None = None
    names: list[GameNameEntry] = Field(default_factory=list)
    rulebook_sources: list[RulebookSourceLink] = Field(default_factory=list)
    expansions: list[ExpansionSummary] = Field(default_factory=list)
    view_count: int = Field(default=0, ge=0)


class GameRecipe(BaseModel):
    """Full curated non-copyrighted recipe for a boardgame."""

    game_id: str
    slug: str
    title_ko: str
    title_en: str
    bgg_id: int
    wikidata_qid: str | None = None
    edition: str = "base"
    supported_player_counts: list[int] = Field(min_length=1)
    weight: float = Field(ge=1.0, le=5.0)
    asymmetry_level: AsymmetryLevel = AsymmetryLevel.SYMMETRIC
    factions: list[FactionSpec] = Field(default_factory=list)
    canonical_mechanics: list[str]
    tagline_ko: str
    tagline_en: str | None = None
    names: list[GameNameEntry] = Field(default_factory=list)
    rulebook_sources: list[RulebookSourceLink] = Field(default_factory=list)
    expansions: list[ExpansionSummary] = Field(default_factory=list)
    official_pdf: OfficialPdfInfo
    glossary: list[GlossaryTerm] = Field(default_factory=list)
    chapters: list[ChapterSlide]
    player_aid: PlayerAidCard | None = None
    component_layouts: dict[str, ComponentLayout] = Field(default_factory=dict)
    tracks: list[TrackSpec] = Field(default_factory=list)
    recipe_version: str = "1.0.0"

    def filter_for_player_count(
        self,
        player_count: int,
        faction_id: str | None = None,
    ) -> "GameRecipe":
        """Return a copy filtered by player_count and optional asymmetric faction_id."""
        if player_count not in self.supported_player_counts:
            raise ValueError(
                f"Player count {player_count} is not supported for {self.game_id}. "
                f"Supported: {self.supported_player_counts}"
            )
        if faction_id is not None and self.factions:
            valid_factions = {f.faction_id for f in self.factions}
            if faction_id not in valid_factions:
                raise ValueError(
                    f"Unknown faction_id='{faction_id}' for {self.game_id}. "
                    f"Supported: {sorted(valid_factions)}"
                )
        filtered_chapters: list[ChapterSlide] = []
        for chapter in self.chapters:
            matching_steps = [
                step
                for step in chapter.steps
                if (step.player_counts is None or player_count in step.player_counts)
                and (faction_id is None or step.factions is None or faction_id in step.factions)
            ]
            filtered_chapters.append(chapter.model_copy(update={"steps": matching_steps}))
        return self.model_copy(update={"chapters": filtered_chapters})

    def to_summary(self) -> GameSummary:
        """Convert recipe into lightweight catalog summary."""
        return GameSummary(
            game_id=self.game_id,
            slug=self.slug,
            title_ko=self.title_ko,
            title_en=self.title_en,
            bgg_id=self.bgg_id,
            wikidata_qid=self.wikidata_qid,
            edition=self.edition,
            supported_player_counts=self.supported_player_counts,
            weight=self.weight,
            asymmetry_level=self.asymmetry_level,
            factions=self.factions,
            canonical_mechanics=self.canonical_mechanics,
            tagline_ko=self.tagline_ko,
            tagline_en=self.tagline_en,
            names=self.names,
            rulebook_sources=self.rulebook_sources,
            expansions=self.expansions,
        )


class DevRecipeSaveResponse(BaseModel):
    """Response payload after persisting a calibrated recipe in local dev mode."""

    saved: bool
    game_id: str
    recipe_version: str


class RulebookResolveRequest(BaseModel):
    """Lightweight fingerprint lookup checking whether a pre-built PPT recipe already exists."""

    filename: str = Field(min_length=1, max_length=255)
    pdf_sha256: str | None = Field(default=None, min_length=64, max_length=64)
    total_pages: int | None = Field(default=None, ge=1, le=500)
    title_hint: str | None = Field(default=None, max_length=200)


class RulebookResolveResponse(BaseModel):
    """Result of rulebook fingerprint lookup before deciding ad-wait vs instant load."""

    matched: bool
    game_id: str | None = None
    slug: str | None = None
    title_ko: str | None = None
    title_en: str | None = None
    estimated_wait_seconds: int = Field(default=0, ge=0)


class DuplicateCandidate(BaseModel):
    """Candidate existing game matched during pre-ingest duplicate check."""

    game_id: str
    slug: str
    title_ko: str
    title_en: str
    edition: str = "base"
    publisher: str | None = None
    match_reason: str = "title"


class RulebookUploadResponse(BaseModel):
    """Response after resolving, flagging duplicates, or queuing an uploaded PDF."""

    cache_hit: bool
    status: Literal["ready", "duplicate_confirm", "awaiting_subagent"] = "ready"
    status_url: str | None = None
    game_id: str
    slug: str
    title_ko: str
    title_en: str
    recipe_version: str
    verification_passed: bool = True
    pdf_sha256: str | None = None
    duplicate_candidates: list[DuplicateCandidate] = Field(default_factory=list)


class RulebookJobProgress(BaseModel):
    """Live telemetry for an asynchronous PDF calibration subagent job."""

    stage: str = "awaiting_subagent"
    message_ko: str = "서브에이전트 검수 대기 중입니다."
    message_en: str = "Queued for subagent calibration."
    started_at: float | None = None
    updated_at: float | None = None
    elapsed_seconds: float | None = None
    heartbeat_age_seconds: float | None = None
    is_alive: bool = False
    estimated_total_seconds: float | None = None
    avg_duration_seconds: float | None = None
    sample_count: int = 0
    total_pages: int | None = None
    current_turn: int | None = None
    last_events: list[str] = Field(default_factory=list)
    artifacts_ready: dict[str, bool] = Field(default_factory=dict)


class RulebookJobStatusResponse(BaseModel):
    """Live polling status for a subagent-calibrated PDF upload job."""

    game_id: str
    slug: str
    status: Literal["awaiting_subagent", "calibrating", "calibrated", "not_found"]
    title_ko: str | None = None
    title_en: str | None = None
    recipe_version: str | None = None
    verification_passed: bool = False
    verification_errors: list[str] = Field(default_factory=list)
    queue_position: int | None = Field(default=None, ge=1)
    estimated_wait_minutes: int | None = Field(default=None, ge=1)
    progress: RulebookJobProgress | None = None


class RulebookDeleteResponse(BaseModel):
    """Response after purging a dynamic/verification game from ontology, catalog, and uploads."""

    deleted: bool
    game_id: str
    deleted_nodes: int = 0
    deleted_edges: int = 0
    deleted_cache: int = 0
    removed_upload_dir: bool = False
