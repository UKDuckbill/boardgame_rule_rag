from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from app.api.dependencies import AppContainer
from app.core.accounts import AccountStore
from app.core.config import Settings

_QUEUE_BUCKETS = (
    "inbox",
    "processing",
    "outbox",
    "archive",
    "review_queue",
    "cache_candidates",
)


def _clear_directory_entries(directory: Path, *, keep_names: set[str] = frozenset()) -> int:
    if not directory.is_dir():
        return 0
    removed = 0
    for item in directory.iterdir():
        if item.name in keep_names or item.name.startswith("."):
            continue
        if item.is_dir():
            shutil.rmtree(item)
        else:
            item.unlink()
        removed += 1
    return removed


def reset_qa_filesystem(
    settings: Settings,
    *,
    clear_uploads: bool = True,
    clear_queue: bool = True,
    clear_expansions: bool = False,
    clear_promoted_cache: bool = False,
) -> dict[str, Any]:
    """Remove local QA/test artifacts without altering curated recipes, ontology, or raw PDFs."""
    if settings.app_env not in {"local", "test"}:
        raise RuntimeError("QA reset is forbidden outside APP_ENV=local|test")

    queue_dir = settings.queue_dir
    removed_upload_ids: list[str] = []
    removed_queue_files = 0
    removed_expansions = 0

    if clear_uploads:
        uploads_dir = queue_dir / "uploads"
        if uploads_dir.is_dir():
            for entry in sorted(uploads_dir.iterdir()):
                if entry.name.startswith(".") or entry.name == "_metrics.json":
                    continue
                if entry.is_dir():
                    removed_upload_ids.append(entry.name)
                    shutil.rmtree(entry)
                else:
                    entry.unlink()
            metrics_path = uploads_dir / "_metrics.json"
            if metrics_path.is_file():
                metrics_path.write_text(
                    '{"avg_duration_seconds": null, "sample_count": 0}\n',
                    encoding="utf-8",
                )

    if clear_queue:
        for bucket in _QUEUE_BUCKETS:
            removed_queue_files += _clear_directory_entries(queue_dir / bucket)
        usage_log = queue_dir / "llm_usage.jsonl"
        if usage_log.is_file():
            usage_log.unlink()
            removed_queue_files += 1
        if clear_promoted_cache:
            promoted = queue_dir / "promoted_cache.json"
            if promoted.is_file():
                promoted.unlink()
                removed_queue_files += 1

    if clear_expansions and settings.expansions_dir.is_dir():
        removed_expansions = _clear_directory_entries(settings.expansions_dir)

    return {
        "removed_upload_ids": removed_upload_ids,
        "removed_queue_files": removed_queue_files,
        "removed_expansions": removed_expansions,
    }


def reset_qa_accounts(account_store: AccountStore) -> dict[str, int]:
    """Reset all test accounts, daily quotas, played games, and search/LLM telemetry."""
    return account_store.reset_all()


def reset_qa_container_state(
    container: AppContainer,
    *,
    clear_uploads: bool = True,
    clear_queue: bool = True,
    clear_accounts: bool = True,
    clear_expansions: bool = False,
    clear_cache: bool = False,
) -> dict[str, Any]:
    """Reset both on-disk QA traces and live AppContainer runtime state in local/test mode."""
    if container.settings.app_env not in {"local", "test"}:
        raise RuntimeError("QA reset is forbidden outside APP_ENV=local|test")

    non_curated_ids = [
        recipe.game_id
        for recipe in container.recipes.list_recipes()
        if not container.recipes.is_curated_file(recipe.game_id)
    ]
    stored_non_curated = [
        gid
        for gid in container.graph_repo.list_stored_game_ids()
        if not container.recipes.is_curated_file(gid)
    ]
    fs_report = reset_qa_filesystem(
        container.settings,
        clear_uploads=clear_uploads,
        clear_queue=clear_queue,
        clear_expansions=clear_expansions,
        clear_promoted_cache=clear_cache,
    )
    purge_ids = sorted(
        set(non_curated_ids) | set(stored_non_curated) | set(fs_report["removed_upload_ids"])
    )
    deleted_graph_nodes = 0
    for gid in purge_ids:
        stats = container.graph_repo.delete_game(gid)
        deleted_graph_nodes += int(stats.get("deleted_nodes", 0))
    pruned_orphans = container.graph_repo.prune_age_orphans()

    curated_count = container.recipes.reload()
    account_counts = (
        reset_qa_accounts(container.accounts) if clear_accounts else {}
    )
    cleared_stream = container.broker.clear()

    if clear_cache and container.semantic_cache is not None:
        container.semantic_cache._entries.clear()  # noqa: SLF001
        for gid in container.graph_repo.list_stored_game_ids():
            container.graph_repo.delete_semantic_cache(gid)

    return {
        "reset": True,
        "curated_recipes_loaded": curated_count,
        "purged_upload_games": purge_ids,
        "deleted_graph_nodes": deleted_graph_nodes,
        "pruned_age_orphans": pruned_orphans,
        "cleared_stream_entries": cleared_stream,
        "filesystem": fs_report,
        "accounts": account_counts,
    }
