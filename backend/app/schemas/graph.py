from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class NodeType(StrEnum):
    """Ontology node categories in the Hybrid GraphRAG schema."""

    CANONICAL_MECHANIC = "CanonicalMechanic"
    GAME_MECHANIC = "GameMechanic"
    COMPONENT = "Component"
    SETUP_STEP = "SetupStep"
    EXCEPTION_RULE = "ExceptionRule"
    RULING = "Ruling"
    RULE_CHUNK = "RuleChunk"


class EdgeType(StrEnum):
    """Ontology edge categories with explicit semantic roles."""

    IMPLEMENTS = "IMPLEMENTS"
    OVERRIDES = "OVERRIDES"
    CLARIFIES = "CLARIFIES"
    SIMILAR_TO = "SIMILAR_TO"
    DEPENDS_ON = "DEPENDS_ON"
    GROUNDED_IN = "GROUNDED_IN"


class GraphNode(BaseModel):
    """Typed LPG node stored in GraphRepository."""

    node_id: str
    node_type: NodeType
    game_id: str | None = None
    title: str
    title_en: str | None = None
    description: str
    description_en: str | None = None
    canonical_mechanic_id: str | None = None
    player_counts: list[int] | None = None
    page_number: int | None = Field(default=None, ge=1)
    source_url: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    def localized_title(self, locale: str = "ko") -> str:
        if locale == "en":
            raw = self.title_en or self.metadata.get("title_en")
            if isinstance(raw, str) and raw.strip():
                return raw
        return self.title

    def localized_description(self, locale: str = "ko") -> str:
        if locale == "en":
            raw = self.description_en or self.metadata.get("description_en")
            if isinstance(raw, str) and raw.strip():
                return raw
        return self.description


class GraphEdge(BaseModel):
    """Typed directed relationship between two ontology nodes."""

    source_id: str
    target_id: str
    edge_type: EdgeType
    similarity: float | None = Field(default=None, ge=0.0, le=1.0)
    delta_note: str | None = None
    delta_note_en: str | None = None
    player_counts: list[int] | None = None


class ReviewNote(BaseModel):
    """Structured QA/verification note emitted during ingestion or calibration."""

    step_id: str | None = None
    node_id: str | None = None
    component_id: str | None = None
    zone_id: str | None = None
    page_number: int | None = Field(default=None, ge=1)
    reason: str = Field(min_length=1)


class GameOntologyBundle(BaseModel):
    """Per-game ontology JSON bundle loaded into local GraphRepository."""

    game_id: str
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    review_notes: list[ReviewNote | str] = Field(default_factory=list)
