from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import httpx

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.accounts import PostgresAccountStore  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.qa_reset import reset_qa_filesystem  # noqa: E402
from app.graph.postgres_repo import PostgresGraphRepository  # noqa: E402


def run_reset_cli(
    *,
    base_url: str = "http://127.0.0.1:8000",
    clear_uploads: bool = True,
    clear_queue: bool = True,
    clear_accounts: bool = True,
    clear_expansions: bool = False,
    clear_cache: bool = False,
) -> dict[str, object]:
    """Reset local QA traces across filesystem, Postgres account/graph tables, and running API."""
    settings = get_settings()
    if settings.app_env not in {"local", "test"}:
        raise RuntimeError("Refusing to run QA reset outside APP_ENV=local|test")

    fs_report = reset_qa_filesystem(
        settings,
        clear_uploads=clear_uploads,
        clear_queue=clear_queue,
        clear_expansions=clear_expansions,
        clear_promoted_cache=clear_cache,
    )

    pg_counts: dict[str, int] = {}
    if clear_accounts:
        try:
            pg_store = PostgresAccountStore(settings.database_url, settings=settings)
            pg_counts = pg_store.reset_all()
        except Exception as exc:
            pg_counts = {"skipped_or_unavailable": 1}
            print(f"[reset-qa] Postgres account reset skipped ({exc})", file=sys.stderr)

    pg_graph_report: dict[str, object] = {}
    if clear_uploads:
        try:
            pg_repo = PostgresGraphRepository(settings.database_url)
            purged_db_games: list[str] = []
            for gid in pg_repo.list_stored_game_ids():
                if not (settings.recipes_dir / f"{gid}.json").is_file():
                    pg_repo.delete_game(gid)
                    purged_db_games.append(gid)
            if clear_cache:
                for gid in pg_repo.list_stored_game_ids():
                    pg_repo.delete_semantic_cache(gid)
            pruned_orphans = pg_repo.prune_age_orphans()
            pg_graph_report = {
                "purged_games": purged_db_games,
                "pruned_age_orphans": pruned_orphans,
            }
        except Exception as exc:
            pg_graph_report = {"skipped_or_unavailable": str(exc)}
            print(f"[reset-qa] Postgres graph sweep skipped ({exc})", file=sys.stderr)

    live_api_report: dict[str, object] | None = None
    target_url = f"{base_url.rstrip('/')}/api/v1/dev/reset-qa"
    try:
        with httpx.Client(timeout=5.0, trust_env=False) as client:
            resp = client.post(
                target_url,
                json={
                    "clear_uploads": clear_uploads,
                    "clear_queue": clear_queue,
                    "clear_accounts": clear_accounts,
                    "clear_expansions": clear_expansions,
                    "clear_cache": clear_cache,
                },
            )
            if resp.status_code == 200:
                live_api_report = resp.json()
    except httpx.HTTPError:
        live_api_report = None

    return {
        "ok": True,
        "filesystem": fs_report,
        "postgres": pg_counts,
        "postgres_graph": pg_graph_report,
        "live_api": live_api_report,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Reset post-QA user sessions, uploads, and queues")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--keep-uploads", action="store_true")
    parser.add_argument("--keep-queue", action="store_true")
    parser.add_argument("--keep-accounts", action="store_true")
    parser.add_argument("--include-expansions", action="store_true")
    parser.add_argument("--clear-cache", action="store_true")
    args = parser.parse_args()

    result = run_reset_cli(
        base_url=args.base_url,
        clear_uploads=not args.keep_uploads,
        clear_queue=not args.keep_queue,
        clear_accounts=not args.keep_accounts,
        clear_expansions=args.include_expansions,
        clear_cache=args.clear_cache,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
