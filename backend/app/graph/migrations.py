from __future__ import annotations

import logging
from collections.abc import Iterable

import psycopg

logger = logging.getLogger(__name__)

# Required columns for public.semantic_cache and core runtime tables.
REQUIRED_SEMANTIC_CACHE_COLUMNS: tuple[str, ...] = (
    "cache_id",
    "game_id",
    "edition",
    "expansion_ids",
    "player_count",
    "density_mode",
    "locale",
    "linked_node_ids",
    "question_norm",
    "numeric_tokens",
    "answer_json",
    "embedding",
    "hit_count",
    "slide_id",
    "cache_source",
)

REQUIRED_TABLES: tuple[str, ...] = (
    "semantic_cache",
    "users",
    "daily_quotas",
    "quota_reservations",
    "user_played_games",
    "llm_usage_logs",
    "search_miss_logs",
    "schema_migrations",
)

_MIGRATIONS: tuple[tuple[int, str, tuple[str, ...]], ...] = (
    (
        1,
        "v1_semantic_cache_scope_columns",
        (
            "ALTER TABLE public.semantic_cache "
            "ADD COLUMN IF NOT EXISTS edition TEXT NOT NULL DEFAULT 'base';",
            "ALTER TABLE public.semantic_cache "
            "ADD COLUMN IF NOT EXISTS expansion_ids TEXT[] NOT NULL DEFAULT '{}';",
            "ALTER TABLE public.semantic_cache "
            "ADD COLUMN IF NOT EXISTS density_mode TEXT NOT NULL DEFAULT 'dense';",
            "ALTER TABLE public.semantic_cache "
            "ADD COLUMN IF NOT EXISTS locale TEXT NOT NULL DEFAULT 'ko';",
            "CREATE INDEX IF NOT EXISTS idx_semantic_cache_scope "
            "ON public.semantic_cache (game_id, edition, player_count, density_mode, locale);",
        ),
    ),
    (
        2,
        "v2_auth_quotas_and_telemetry_tables",
        (
            """
            CREATE TABLE IF NOT EXISTS public.users (
                user_id TEXT PRIMARY KEY,
                google_sub TEXT UNIQUE,
                email TEXT,
                display_name TEXT NOT NULL,
                avatar_url TEXT,
                tier TEXT NOT NULL DEFAULT 'member',
                ads_removed_forever BOOLEAN NOT NULL DEFAULT FALSE,
                ui_locale TEXT NOT NULL DEFAULT 'ko',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """,
            """
            CREATE TABLE IF NOT EXISTS public.daily_quotas (
                user_id TEXT NOT NULL REFERENCES public.users(user_id) ON DELETE CASCADE,
                kst_date DATE NOT NULL,
                qa_used INTEGER NOT NULL DEFAULT 0,
                upload_used INTEGER NOT NULL DEFAULT 0,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY (user_id, kst_date)
            );
            """,
            """
            CREATE TABLE IF NOT EXISTS public.quota_reservations (
                reservation_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES public.users(user_id) ON DELETE CASCADE,
                kst_date DATE NOT NULL,
                kind TEXT NOT NULL,
                resource_id TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'reserved',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                UNIQUE (kind, resource_id)
            );
            """,
            """
            CREATE TABLE IF NOT EXISTS public.user_played_games (
                user_id TEXT NOT NULL REFERENCES public.users(user_id) ON DELETE CASCADE,
                game_id TEXT NOT NULL,
                skill_level TEXT NOT NULL DEFAULT 'played',
                play_count INTEGER NOT NULL DEFAULT 1,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY (user_id, game_id)
            );
            """,
            """
            CREATE TABLE IF NOT EXISTS public.llm_usage_logs (
                id BIGSERIAL PRIMARY KEY,
                recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                purpose TEXT NOT NULL,
                query_id TEXT,
                game_id TEXT NOT NULL,
                model TEXT NOT NULL,
                input_tokens INTEGER NOT NULL DEFAULT 0,
                output_tokens INTEGER NOT NULL DEFAULT 0,
                cache_creation_tokens INTEGER NOT NULL DEFAULT 0,
                cache_read_tokens INTEGER NOT NULL DEFAULT 0,
                estimated_cost_usd REAL NOT NULL DEFAULT 0,
                estimated_cost_krw REAL NOT NULL DEFAULT 0
            );
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_llm_usage_recorded_at
                ON public.llm_usage_logs (recorded_at DESC);
            """,
            """
            CREATE TABLE IF NOT EXISTS public.search_miss_logs (
                id BIGSERIAL PRIMARY KEY,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                query_text TEXT NOT NULL,
                locale TEXT NOT NULL DEFAULT 'ko',
                result_count INTEGER NOT NULL DEFAULT 0
            );
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_search_miss_created_at
                ON public.search_miss_logs (created_at DESC);
            """,
        ),
    ),
    (
        3,
        "v3_y4_played_games_cache_meta_and_hnsw",
        (
            "ALTER TABLE public.daily_quotas "
            "ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();",
            "ALTER TABLE public.quota_reservations "
            "DROP CONSTRAINT IF EXISTS quota_reservations_kind_resource_id_key;",
            "DROP INDEX IF EXISTS public.idx_quota_reservations_resource;",
            "CREATE INDEX IF NOT EXISTS idx_quota_reservations_resource "
            "ON public.quota_reservations (kind, resource_id);",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_quota_reservations_active_unique "
            "ON public.quota_reservations (kind, resource_id) "
            "WHERE status = 'reserved';",
            "ALTER TABLE public.user_played_games "
            "ADD COLUMN IF NOT EXISTS title TEXT;",
            "ALTER TABLE public.user_played_games "
            "ADD COLUMN IF NOT EXISTS bgg_id INTEGER;",
            "ALTER TABLE public.user_played_games "
            "ADD COLUMN IF NOT EXISTS original_name TEXT;",
            "ALTER TABLE public.user_played_games "
            "ADD COLUMN IF NOT EXISTS in_catalog BOOLEAN NOT NULL DEFAULT TRUE;",
            "ALTER TABLE public.semantic_cache "
            "ADD COLUMN IF NOT EXISTS slide_id TEXT;",
            "ALTER TABLE public.semantic_cache "
            "ADD COLUMN IF NOT EXISTS resolved_question TEXT;",
            "ALTER TABLE public.semantic_cache "
            "ADD COLUMN IF NOT EXISTS cache_source TEXT NOT NULL DEFAULT 'exact';",
            "CREATE INDEX IF NOT EXISTS idx_semantic_cache_slide "
            "ON public.semantic_cache (game_id, slide_id);",
            "CREATE INDEX IF NOT EXISTS idx_ontology_nodes_embedding_hnsw "
            "ON public.ontology_nodes USING hnsw (embedding vector_cosine_ops);",
            "CREATE INDEX IF NOT EXISTS idx_semantic_cache_embedding_hnsw "
            "ON public.semantic_cache USING hnsw (embedding vector_cosine_ops);",
            "DROP INDEX IF EXISTS public.idx_semantic_cache_lookup;",
        ),
    ),
)


def _exec_statements(cur: psycopg.Cursor[object], statements: Iterable[str]) -> None:
    for stmt in statements:
        cur.execute(stmt)


def ensure_postgres_schema(dsn: str) -> list[int]:
    """Apply idempotent schema migrations and record applied versions in `schema_migrations`."""
    applied_now: list[int] = []
    with psycopg.connect(dsn, connect_timeout=5) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS public.schema_migrations (
                    version INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                """
            )
            cur.execute("SELECT version FROM public.schema_migrations;")
            already = {int(row[0]) for row in cur.fetchall()}

            for version, name, statements in _MIGRATIONS:
                # Execute idempotent DDL even if version was pre-recorded in case of manual drift,
                # then ensure migration version row exists cleanly.
                _exec_statements(cur, statements)
                if version not in already:
                    cur.execute(
                        """
                        INSERT INTO public.schema_migrations (version, name)
                        VALUES (%s, %s)
                        ON CONFLICT (version) DO NOTHING;
                        """,
                        (version, name),
                    )
                    applied_now.append(version)
        conn.commit()
    if applied_now:
        logger.info("Applied PostgreSQL schema migrations: %s", applied_now)
    return applied_now


def inspect_postgres_schema(dsn: str) -> tuple[bool, list[str]]:
    """Verify required tables and `semantic_cache` columns exist in public schema."""
    missing: list[str] = []
    with psycopg.connect(dsn, connect_timeout=5) as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public';
            """
        )
        tables = {str(row[0]) for row in cur.fetchall()}
        for table in REQUIRED_TABLES:
            if table not in tables:
                missing.append(f"table:{table}")

        cur.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'semantic_cache';
            """
        )
        cols = {str(row[0]) for row in cur.fetchall()}
        for col in REQUIRED_SEMANTIC_CACHE_COLUMNS:
            if col not in cols:
                missing.append(f"semantic_cache.{col}")
    return len(missing) == 0, missing
