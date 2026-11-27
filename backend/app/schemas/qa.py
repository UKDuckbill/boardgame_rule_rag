from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class DensityMode(StrEnum):
    """Subtitle & Q&A verbosity toggle."""

    DENSE = "dense"
    CONCISE = "concise"


Locale = Literal["ko", "en"]


class SkillLevel(StrEnum):
    """Two-tier user familiarity for analogy anchor selection."""

    PLAYED = "played"
    MASTERED = "mastered"


class PlayedGameEntry(BaseModel):
    """User's prior game experience from onboarding tabs or BGG/BG Stats CSV."""

    game_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=200)
    bgg_id: int | None = Field(default=None, ge=0)
    original_name: str | None = Field(default=None, max_length=200)
    in_catalog: bool = True
    skill_level: SkillLevel = SkillLevel.PLAYED
    play_count: int = Field(default=1, ge=0, le=100_000)


class ChatTurn(BaseModel):
    """Recent Q&A turn attached for conversational disambiguation."""

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class QueryPayload(BaseModel):
    """Structured Q&A request persisted atomically to data/queue/inbox/."""

    query_id: str = Field(min_length=1, max_length=128)
    created_at: datetime
    game_id: str = Field(min_length=1, max_length=128)
    edition: str = Field(default="base", min_length=1, max_length=64)
    expansion_ids: list[str] = Field(default_factory=list, max_length=24)
    player_count: int = Field(ge=1, le=12)
    slide_id: str = Field(min_length=1, max_length=128)
    linked_node_ids: list[str] = Field(default_factory=list, max_length=32)
    density_mode: DensityMode = DensityMode.DENSE
    locale: Locale = "ko"
    player_profile: list[PlayedGameEntry] = Field(default_factory=list, max_length=100)
    question: str = Field(min_length=1, max_length=1000)
    recent_history: list[ChatTurn] = Field(default_factory=list, max_length=20)


class AskQuestionRequest(BaseModel):
    """Client-facing Q&A submission payload."""

    game_id: str = Field(min_length=1, max_length=128)
    edition: str = Field(default="base", min_length=1, max_length=64)
    expansion_ids: list[str] = Field(default_factory=list, max_length=24)
    player_count: int = Field(ge=1, le=12)
    slide_id: str = Field(min_length=1, max_length=128)
    linked_node_ids: list[str] = Field(default_factory=list, max_length=32)
    density_mode: DensityMode = DensityMode.DENSE
    locale: Locale = "ko"
    player_profile: list[PlayedGameEntry] = Field(default_factory=list, max_length=100)
    question: str = Field(min_length=1, max_length=1000)
    recent_history: list[ChatTurn] = Field(default_factory=list, max_length=20)


class AskQuestionResponse(BaseModel):
    """Immediate acceptance response returning stream subscription URL or sync cache hit."""

    query_id: str
    status: Literal["queued", "completed"]
    stream_url: str
    answer: "AnswerPayload | None" = None


class Citation(BaseModel):
    """Verifiable rulebook page or official FAQ reference."""

    source_type: Literal["rulebook", "official_faq", "ruling"]
    label: str
    page_number: int | None = Field(default=None, ge=1)
    url: str | None = None


class StructuredAnswer(BaseModel):
    """Structured Q&A explanation: Conclusion -> Other Counts -> Mechanics / Anchor / Delta."""

    conclusion: str | None = None
    other_count_notes: list[str] = Field(default_factory=list)
    anchor: str | None = None
    anchor_game_id: str | None = None
    anchor_similarity: float | None = Field(default=None, ge=0.0, le=1.0)
    mechanics: str = ""
    delta: str | None = None
    used_history: bool = False
    resolved_question: str | None = None


class AiDisclosureMeta(BaseModel):
    """2026 AI Basic Act transparency metadata."""

    generated_by_ai: bool = True
    notice_ko: str
    notice_en: str | None = None
    locale: Locale = "ko"
    generated_at: datetime
    model_or_worker: str


class AnswerPayload(BaseModel):
    """Validated final Q&A response saved to outbox/ and streamed to UI."""

    query_id: str
    game_id: str
    edition: str = "base"
    expansion_ids: list[str] = Field(default_factory=list)
    player_count: int = Field(ge=1, le=12)
    structured: StructuredAnswer
    rendered_markdown: str
    citations: list[Citation] = Field(default_factory=list)
    used_node_ids: list[str] = Field(default_factory=list)
    judge_passed: bool
    judge_reasons: list[str] = Field(default_factory=list)
    condition_label_ko: str = ""
    condition_label_en: str = ""
    cache_hit: bool = False
    cache_source: str | None = None
    ai_disclosure: AiDisclosureMeta


class StreamChunkPayload(BaseModel):
    """Chunk pushed by local subagent/watcher to internal streaming callback."""

    query_id: str = Field(min_length=1, max_length=128)
    seq: int = Field(ge=0)
    delta: str = Field(default="", max_length=65_536)
    is_final: bool = False
    answer: AnswerPayload | None = None


class FeedbackPayload(BaseModel):
    """User thumbs up/down signal triggering flywheel quarantine or promotion."""

    rating: Literal["up", "down"]
    comment: str | None = Field(default=None, max_length=500)


class FeedbackResponse(BaseModel):
    """Result of recording user feedback."""

    query_id: str
    recorded: bool
    routed_to: Literal["review_queue", "cache_candidate"]


class SlideAnchorRequest(BaseModel):
    """Request payload to resolve per-node SIMILAR_TO analogy anchors for a game."""

    game_id: str = Field(min_length=1, max_length=64)
    node_ids: list[str] = Field(default_factory=list, max_length=128)
    player_profile: list[PlayedGameEntry] = Field(default_factory=list, max_length=100)
    locale: Locale = "ko"


class SlideAnchorItem(BaseModel):
    """Cross-game analogy card rendered inline inside SlideViewer for known games."""

    source_node_id: str
    anchor_game_id: str
    anchor_game_title: str
    anchor_node_id: str
    anchor_node_title: str
    similarity: float = Field(ge=0.0, le=1.0)
    delta_note: str | None = None


class InternalAck(BaseModel):
    """Acknowledgment returned by internal worker callback endpoints."""

    ok: bool
    query_id: str
    is_final: bool


def sanitize_answer_for_client(answer: AnswerPayload) -> AnswerPayload:
    """Strip unverified answer body before sending over SSE/HTTP when Judge fails."""
    if answer.judge_passed:
        return answer
    return answer.model_copy(
        update={
            "structured": StructuredAnswer(),
            "rendered_markdown": "",
            "citations": [],
            "used_node_ids": [],
        }
    )
