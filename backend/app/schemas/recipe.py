from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class ChapterId(StrEnum):
    """Standardized 6 chapters (TAMSK pedagogy order) for every boardgame guide."""

    OVERVIEW = "overview"
    SETUP = "setup"
    CORE_CONCEPTS = "core_concepts"
    ROUND_FLOW = "round_flow"
    CORE_ACTIONS = "core_actions"
    END_GAME = "end_game"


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
    """Diagram fallback rendered when the user has not loaded a local PDF."""

    shape: Literal["card", "tile", "token", "board", "cube", "meeple"]
    color_hex: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    short_label: str = Field(min_length=1, max_length=24)
    short_label_en: str | None = Field(default=None, max_length=32)
    quantity_label: str | None = Field(default=None, max_length=24)
    quantity_label_en: str | None = Field(default=None, max_length=32)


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
    total_pages: int | None = Field(default=None, ge=1)
    notes: str | None = None
    notes_en: str | None = None


class GameSummary(BaseModel):
    """Lightweight catalog summary for SEO listing & onboarding."""

    game_id: str
    slug: str
    title_ko: str
    title_en: str
    bgg_id: int
    wikidata_qid: str | None = None
    supported_player_counts: list[int] = Field(min_length=1)
    weight: float = Field(ge=1.0, le=5.0)
    canonical_mechanics: list[str]
    tagline_ko: str
    tagline_en: str | None = None


class GameRecipe(BaseModel):
    """Full curated non-copyrighted recipe for a boardgame."""

    game_id: str
    slug: str
    title_ko: str
    title_en: str
    bgg_id: int
    wikidata_qid: str | None = None
    supported_player_counts: list[int] = Field(min_length=1)
    weight: float = Field(ge=1.0, le=5.0)
    canonical_mechanics: list[str]
    tagline_ko: str
    tagline_en: str | None = None
    official_pdf: OfficialPdfInfo
    chapters: list[ChapterSlide]
    recipe_version: str = "1.0.0"

    def filter_for_player_count(self, player_count: int) -> "GameRecipe":
        """Return a copy of the recipe with steps filtered for the requested player count."""
        if player_count not in self.supported_player_counts:
            raise ValueError(
                f"Player count {player_count} is not supported for {self.game_id}. "
                f"Supported: {self.supported_player_counts}"
            )
        filtered_chapters: list[ChapterSlide] = []
        for chapter in self.chapters:
            matching_steps = [
                step
                for step in chapter.steps
                if step.player_counts is None or player_count in step.player_counts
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
            supported_player_counts=self.supported_player_counts,
            weight=self.weight,
            canonical_mechanics=self.canonical_mechanics,
            tagline_ko=self.tagline_ko,
            tagline_en=self.tagline_en,
        )


class DevRecipeSaveResponse(BaseModel):
    """Response payload after persisting a calibrated recipe in local dev mode."""

    saved: bool
    game_id: str
    recipe_version: str
