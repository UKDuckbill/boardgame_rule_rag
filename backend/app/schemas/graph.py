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
    description: str
    canonical_mechanic_id: str | None = None
    player_counts: list[int] | None = None
    page_number: int | None = Field(default=None, ge=1)
    source_url: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class GraphEdge(BaseModel):
    """Typed directed relationship between two ontology nodes."""

    source_id: str
    target_id: str
    edge_type: EdgeType
    similarity: float | None = Field(default=None, ge=0.0, le=1.0)
    delta_note: str | None = None
    player_counts: list[int] | None = None


class GameOntologyBundle(BaseModel):
    """Per-game ontology JSON bundle loaded into local GraphRepository."""

    game_id: str
    nodes: list[GraphNode]
    edges: list[GraphEdge]
