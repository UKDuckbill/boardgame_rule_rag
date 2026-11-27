import json
from pathlib import Path

from app.core.config import get_settings
from app.graph.postgres_repo import PostgresGraphRepository
from app.schemas.graph import GameOntologyBundle


def seed_all_ontology_bundles(dsn: str, ontology_dir: Path) -> int:
    """Sync all JSON ontology bundles into PostgreSQL + Apache AGE and prune orphan vertices."""
    repo = PostgresGraphRepository(dsn=dsn)
    count = 0
    for path in sorted(ontology_dir.glob("*.json")):
        raw = json.loads(path.read_text(encoding="utf-8"))
        bundle = GameOntologyBundle.model_validate(raw)
        repo.sync_bundle(bundle)
        count += 1
    repo.prune_age_orphans()
    return count


def main() -> None:
    settings = get_settings()
    loaded = seed_all_ontology_bundles(settings.database_url, settings.ontology_dir)
    print(f"Seeded {loaded} ontology bundles into PostgreSQL.")


if __name__ == "__main__":
    main()
