# Boardgame Ontology Assistant Architecture (Local PoC)

## 1. Local Q&A Queue + FastAPI Endpoints
1. Frontend/client calls `POST /api/v1/qa/ask` with `game_id`, `player_count`, `edition`, `expansion_ids`, `slide_id`, `linked_node_ids`, `density_mode`, `locale` (`"ko" | "en"`), `player_profile`, `question`, and `recent_history`.
2. FastAPI validates the request with Pydantic v2 (`AskQuestionRequest`), generates `query_id`, and atomically writes `data/queue/inbox/{query_id}.tmp` -> `data/queue/inbox/{query_id}.json`.
3. Client opens SSE stream `GET /api/v1/qa/{query_id}/stream` (or polls `GET /api/v1/qa/{query_id}`).
4. `app.agent.watcher` (`LocalQaProcessor`, calling `AnthropicLlmClient` with `QaPromptBudgeter` capped at `5,000` input / `1,500` output tokens + `LlmUsageLogger` when `ANTHROPIC_API_KEY` is set, or falling back to local deterministic GraphRAG / `--subagent-cmd`) detects the file in `inbox/`, claims it atomically into `processing/`, checks `TwoStageSemanticCache` partitioned strictly by `(game_id, edition, sorted(expansion_ids), player_count, density_mode, locale, linked_node_ids, normalize_question(question))`, runs 1-hop `OVERRIDES`/`CLARIFIES` Hybrid GraphRAG + `JudgeValidator` (with at most 1 escalation attempt to `llm_escalation_model`), attaches condition tags (`condition_label_ko` / `condition_label_en` and `cache_hit`) onto `AnswerPayload`, writes `outbox/{query_id}.json`, and streams chunks to `POST /api/v1/internal/qa/{query_id}/stream` or `POST /api/v1/internal/qa/{query_id}/complete` (protected by `X-Internal-Token`).
5. `QaStreamBroker` broadcasts incoming chunks over the client's SSE connection in real time (`event: chunk` -> `event: complete`), and keeps bounded LRU history in memory.
6. Users submit thumbs up/down feedback via `POST /api/v1/qa/{query_id}/feedback` (routed to `cache_candidates/` or `review_queue/`).
7. Additional REST endpoints: `GET /health`, `GET /api/v1/me` (authoritative tier, KST daily quota snapshot, and `ADS_ENABLED`-gated `AdPolicy`), `POST /api/v1/auth/google/*` & `POST /api/v1/auth/logout` (plus `local`/`test`-only `POST /api/v1/auth/dev-login` disabled in production), `GET/PUT /api/v1/me/played-games`, `POST /api/v1/search/miss`, `GET /api/v1/games`, `GET /api/v1/recipes/{game_id}?player_count=`, `POST /api/v1/rulebooks/resolve`, `POST /api/v1/rulebooks/upload` (SHA-256 instant match or pre-LLM PyMuPDF duplicate check returning `duplicate_confirm` with 0 quota spent, priority queue ordered by `(-priority, created_at)`), `GET /api/v1/rulebooks/jobs/{game_id}` (queue position + `queue_position * 5` min ETA), `POST /api/v1/internal/rulebooks/{game_id}/complete|fail`, `DELETE /api/v1/rulebooks/{game_id}`, `POST /api/v1/games/anchors`, and local-only `GET /api/v1/dev/*`. Calibrated uploads under `data/queue/uploads/` are automatically restored into live catalog/graph on API startup.
8. Per-client sliding-window rate limiting (`SlidingWindowRateLimiter`) plus KST atomic daily quota reservations (`AccountStore` / `quota_reservations`: `guest` cache-only `0/0`, `member` `5/3`, `supporter_1` `25/5`, `supporter_2` `40/10` with exact `kst_date` rollback on failures) guard Q&A and uploads. Production deployments MUST sit behind Cloudflare Tunnel blocking `/api/v1/internal/*`, `/api/v1/dev/*`, `/api/v1/admin/*`, and API docs, with `--proxy-headers --forwarded-allow-ips=<trusted-proxy-ip-or-cidr>` (never `*`).

## 2. Pilot Games & Anchor Clusters
- Engine Building / Resource Conversion: `splendor` <-> `century_spice_road`
- Bag Building / Push Your Luck: `orleans` <-> `quacks_of_quedlinburg`
- Terra Mystica Lineage Heavy Euro: `gaia_project` <-> `age_of_innovation`

## 3. Frontend Architecture (Next.js App Router + BYOD PWA)
- **SEO Routes & UI Pages**:
  - `/` (`frontend/src/app/page.tsx`): Dynamic SSR game catalog reading from FastAPI (`GET /api/v1/games`) with local JSON fallback (`SearchFirstHome` `01/02`).
  - `/games/[slug]` (`frontend/src/app/games/[slug]/page.tsx`): Per-game SEO metadata + SSR initial recipe hydration into `BoardgameWorkspace` (preceded by `PreStartSheet` `04` unless `?skip_gate=1`).
  - `/mypage` (`05`), `/mypage/played` (`06`, `MyPlayedClient` with `"마스터"`/`"해봄"` 2-tier tabs and CSV/JSON import), `/support` (`20`), `/login` (`23`), `/limit-gate` (`24`), `/dev` (`D1~D3`, `APP_ENV=local` only).
  - `/sitemap.xml` & `/robots.txt`: Dynamic search-engine discovery for all games.
- **Client Boundary (`'use client'`)**:
  - `AssistantContext` & `GuideSessionStore`: `AssistantContext` maintains persistent `locale` (`"ko" | "en"`, persisted in `localStorage` and synced with `<html lang>`), `player_profile` (IndexedDB `idb.ts`), `me` session snapshot (`/api/v1/me`), and `byod_pdfs`/`component_crops` client-only caches. `GuideSessionProvider` keeps per-game `guideMode`, `activeStepId`, `playerCount`, `selectedExpansions`, `densityMode`, `qaOpen`, `qaTurns`, `hiddenAnalogies`, and `isLandscapeFullscreen` in a single store so Portrait <-> Landscape transitions never reset slide or Q&A state.
  - `SearchFirstHome` & `RulebookUploadEntry` (`/`): Client-side instant multilingual/chosung/jamo/typo search (`search.ts`, `NFD -> strip diacritics -> NFC -> compat jamo`), subtle secondary upload link opening `RulebookUploadEntry` (`17` duplicate check modal -> `03` 5m ETA queue view with no ads or dev internals).
  - `PreStartSheet` (`04`) & `AdSlots`: Pre-guide selector for player count (dynamic 5P unlock via `expansions[]`), expansion merge toggles (`기본+확장` / `바뀐 점만`), and learning mode (`setup` / `full` / `summary`); `AdBanner`/`AdPreroll` strictly gated by server `me.ads` (`ADS_ENABLED=false` default).
  - `TabletopStage`, `IconKit`, `TrackKit`, `CardAnatomy`, & `PdfCanvasOverlay`: Virtual tabletop (`TabletopStage.tsx`), deterministic component iconography (`IconKit.tsx`), unrolled track strips (`TrackKit.tsx` + `track-math.ts`, keeping `readable=false` cells as `?` without guessing), card zone anatomy (`CardAnatomy.tsx`), and isolated `PdfCanvasOverlay` (`pdfjs-dist` `/pdf.worker.min.mjs`, `0.0..1.0` BBox crop).
  - `SlideViewer` & `QaDrawer`: Subtitle-only (no TTS) 6-chapter PPT viewer, all-tier Landscape Fullscreen mode, analogy cards with `[비유 숨기기]`/`[이 비유가 맞지 않아요]` (hiding raw `%` and `linked_node_ids`), and contextual Q&A (`edition`/`expansion_ids` sync cache fast-path, remaining quota, condition tags, `AiDisclosureBadge`).
  - **Phase 3 Headless Modules & Minimal Verification UI**:
    - `frontend/src/lib/csv-import.ts` & `useOnboardingProfile`: Pure BGG Collection CSV / BG Stats JSON & CSV parser + 2-tier (`mastered` / `played`) profile merging.
    - `frontend/src/lib/bbox-math.ts`, `useByodPdf`, & `useHitlEditor`: Pure normalized `0..1` BBox drag/nudge math + shared BYOD PDF LRU cache + `HitlEditorPanel` exporting calibrated `{game_id}.json`.

## 4. Offline Ingestion & Hybrid Postgres Backend (Phase 4)
- **Ingestion Pipeline (`backend/app/ingestion/`)**:
  - `pdf_parser.py` (`RulebookPdfParser`): Column-aware reading-order text extraction, chapter/player-count hint detection, embedded raster image, vector drawing cluster, and glossary extraction.
  - `prompt_loader.py` & `backend/prompts/ingest_*.yaml`: Versioned Stage 1~4 prompt loader (`ingest_glossary`, `ingest_catalog`, `ingest_ontology`, `ingest_recipe`).
  - `ontology_ext.py` & `recipe_scaffolder.py`: Korean/English exception & ruling candidate extraction + collision-safe 6-chapter `GameRecipe` draft scaffolding (`build_draft_recipe`).
  - `spatial_ref.py` (`SpatialReflectionEngine`): Set-of-Mark grid rendering + geometric Critic reflection loop (max 2 retries) + background-agnostic `detect_grid_sub_crops` tile/card grid slicer for universal N-of-M `sub_crops` extraction.
  - `layout_solver.py` (`solve_recipe_layout`): Deterministic 2P..5P tabletop coordinate solver (`center`, `supply`, `all_players`, asymmetric `player_1..player_5`, transient safe pockets) preventing UI overlap without asking LLMs to guess canvas coordinates.
  - `wikidata_etl.py`: CC0 Wikidata SPARQL query via `wdt:P2339` (BoardGameGeek ID).
  - `run_pipeline.py`: CLI (`PYTHONPATH=backend uv run python -m app.ingestion.run_pipeline --game splendor --stage-dir ... --bgg-id ...`) supporting resumable Stage 0..6 checkpoints (`run_checkpoint_pipeline`) and Stage 6 verification (`verify_recipe_and_ontology`).
- **Database, Embeddings & Two-Stage Cache**:
  - `docker-compose.yml` (`postgres` default service + `--profile full` multi-service stack with `backend/Dockerfile` & `frontend/Dockerfile`) + `docker/postgres/Dockerfile`: PostgreSQL 16 with `pgvector` + `Apache AGE` (`boardgame_graph`), switchable via `GRAPH_BACKEND=postgres`.
  - `backend/app/graph/embeddings.py` (`LocalFeatureEmbedder`, 1536-dim) & `PostgresGraphRepository`: Persists `vector(1536)` embeddings into `ontology_nodes` & `semantic_cache`, runs hybrid lexical + `pgvector` cosine retrieval, and persists/reloads `semantic_cache` hits & entries.
  - `backend/app/agent/cache.py` & `backend/app/feedback/promote_cache.py`: Context pre-filter + hybrid sequence/vector similarity + numeric/phase verifier cache and batch flywheel promotion (`promoted_cache.json` + Postgres sync).
- **PWA Offline & Subagent Integration**:
  - `frontend/public/sw.js` + `frontend/src/components/PwaRegister.tsx`: Offline-capable Service Worker caching static shells and recipes (excluding `/api/v1/qa/*` SSE streams), paired with IndexedDB full-recipe fallback (`slot 0`).
  - `backend/scripts/subagent_qa_helper.py`, `backend/scripts/subagent_ingest_helper.py`, and `backend/scripts/run_agy_ingest.py`: CLI bridges (`inspect` / `submit` / `cleanup`) plus `app.agent.watcher.LocalUploadProcessor` (`--ingest-subagent-cmd`) watching `data/queue/uploads/` so Antigravity subagents automatically pick up uploaded PDFs, calibrate Stage 1~4 bundles, and notify `/api/v1/internal/rulebooks/{game_id}/complete` without external paid LLM/VLM API calls.

## 5. Deferred Pre-Launch Cutover (Phase 5)
- Ingestion Stage 1~4 prompt specifications (`backend/prompts/ingest_glossary.yaml`, `ingest_catalog.yaml`, `ingest_ontology.yaml`, `ingest_recipe.yaml`) and Q&A/Critic templates (`qa_anchor_answer.yaml`, `qa_judge.yaml`, `spatial_critic.yaml`) are versioned in YAML; external LLM/VLM API integrations (wiring `OPENAI_API_KEY`/`COHERE_API_KEY`, runtime YAML prompt runner, LLM-as-a-Judge semantic hallucination checking, and VLM auto-refinement loop) remain cleanly decoupled until pre-launch service cutover.

## 6. Self-Hosted Deployment
- Frontend on Vercel (`games/[slug]` reads recipe files server-side, so static hosting such as GitHub Pages would need a rebuild per new game).
- Backend runs on a home machine (macOS launchd or Windows Task Scheduler), bound to `127.0.0.1:8000` with `APP_ENV=production`, behind a Cloudflare Tunnel; uvicorn trusts forwarded headers only from `127.0.0.1` so rate limits key on the real client IP. The tunnel returns 404 for `/api/v1/internal/*`, `/api/v1/dev/*` and the API docs. Setup and scripts: `deploy/README.md`.
