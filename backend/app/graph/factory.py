from app.core.config import Settings
from app.graph.base import GraphRepository
from app.graph.memory_repo import InMemoryGraphRepository
from app.graph.postgres_repo import PostgresGraphRepository


def build_graph_repository(settings: Settings) -> GraphRepository:
    """Construct configured GraphRepository adapter (In-Memory or PostgreSQL AGE+pgvector)."""
    if settings.graph_backend == "postgres":
        return PostgresGraphRepository(dsn=settings.database_url)
    return InMemoryGraphRepository.from_directory(settings.ontology_dir)
