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
    player_count INTEGER NOT NULL,
    linked_node_ids TEXT[] NOT NULL,
    question_norm TEXT NOT NULL,
    numeric_tokens TEXT[] NOT NULL DEFAULT '{}',
    answer_json JSONB NOT NULL,
    embedding vector(1536),
    hit_count INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_semantic_cache_lookup
    ON public.semantic_cache (game_id, player_count);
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
