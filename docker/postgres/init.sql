CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS age;

LOAD 'age';
SET search_path = ag_catalog, "$user", public;

SELECT create_graph('boardgame_graph');

CREATE TABLE IF NOT EXISTS public.ontology_nodes (
    node_id TEXT PRIMARY KEY,
    node_type TEXT NOT NULL,
    game_id TEXT,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    canonical_mechanic_id TEXT,
    player_counts INTEGER[],
    page_number INTEGER,
    source_url TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    embedding vector(1536)
);

CREATE INDEX IF NOT EXISTS idx_ontology_nodes_game_id ON public.ontology_nodes (game_id);
CREATE INDEX IF NOT EXISTS idx_ontology_nodes_embedding_hnsw
    ON public.ontology_nodes USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS public.semantic_cache (
    cache_id TEXT PRIMARY KEY,
    game_id TEXT NOT NULL,
    edition TEXT NOT NULL DEFAULT 'base',
    expansion_ids TEXT[] NOT NULL DEFAULT '{}',
    player_count INTEGER NOT NULL,
    density_mode TEXT NOT NULL DEFAULT 'dense',
    locale TEXT NOT NULL DEFAULT 'ko',
    linked_node_ids TEXT[] NOT NULL,
    question_norm TEXT NOT NULL,
    numeric_tokens TEXT[] NOT NULL DEFAULT '{}',
    answer_json JSONB NOT NULL,
    embedding vector(1536),
    hit_count INTEGER NOT NULL DEFAULT 1,
    slide_id TEXT,
    resolved_question TEXT,
    cache_source TEXT NOT NULL DEFAULT 'exact',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_semantic_cache_scope
    ON public.semantic_cache (game_id, edition, player_count, density_mode, locale);
CREATE INDEX IF NOT EXISTS idx_semantic_cache_slide
    ON public.semantic_cache (game_id, slide_id);
CREATE INDEX IF NOT EXISTS idx_semantic_cache_embedding_hnsw
    ON public.semantic_cache USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS public.qa_feedback_logs (
    query_id TEXT PRIMARY KEY,
    game_id TEXT NOT NULL,
    rating TEXT NOT NULL,
    judge_passed BOOLEAN NOT NULL,
    comment TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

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

CREATE TABLE IF NOT EXISTS public.daily_quotas (
    user_id TEXT NOT NULL REFERENCES public.users (user_id) ON DELETE CASCADE,
    kst_date DATE NOT NULL,
    qa_used INTEGER NOT NULL DEFAULT 0,
    upload_used INTEGER NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, kst_date)
);

CREATE TABLE IF NOT EXISTS public.quota_reservations (
    reservation_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES public.users (user_id) ON DELETE CASCADE,
    kst_date DATE NOT NULL,
    kind TEXT NOT NULL,
    resource_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'reserved',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_quota_reservations_resource
    ON public.quota_reservations (kind, resource_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_quota_reservations_active_unique
    ON public.quota_reservations (kind, resource_id)
    WHERE status = 'reserved';
CREATE INDEX IF NOT EXISTS idx_quota_reservations_user_date_status
    ON public.quota_reservations (user_id, kst_date, status);

CREATE TABLE IF NOT EXISTS public.user_played_games (
    user_id TEXT NOT NULL REFERENCES public.users (user_id) ON DELETE CASCADE,
    game_id TEXT NOT NULL,
    skill_level TEXT NOT NULL,
    play_count INTEGER NOT NULL DEFAULT 1,
    title TEXT,
    bgg_id INTEGER,
    original_name TEXT,
    in_catalog BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, game_id)
);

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
    estimated_cost_usd DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    estimated_cost_krw DOUBLE PRECISION NOT NULL DEFAULT 0.0
);

CREATE TABLE IF NOT EXISTS public.search_miss_logs (
    id BIGSERIAL PRIMARY KEY,
    query_text TEXT NOT NULL,
    locale TEXT NOT NULL DEFAULT 'ko',
    result_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
