# Boardgame Ontology Assistant Architecture (Local PoC)

## 1. Local Q&A Queue + FastAPI Endpoints
1. Frontend/client calls `POST /api/v1/qa/ask` with `game_id`, `player_count`, `slide_id`, `linked_node_ids`, `density_mode`, `locale` (`"ko" | "en"`), `player_profile`, `question`, and `recent_history`.
2. FastAPI validates the request with Pydantic v2 (`AskQuestionRequest`), generates `query_id`, and atomically writes `data/queue/inbox/{query_id}.tmp` -> `data/queue/inbox/{query_id}.json`.
3. Client opens SSE stream `GET /api/v1/qa/{query_id}/stream` (or polls `GET /api/v1/qa/{query_id}`).
4. `app.agent.watcher` (Watchdog observer or external subagent via `--subagent-cmd`) detects the file in `inbox/`, claims it atomically into `processing/`, runs 1-hop `OVERRIDES`/`CLARIFIES` Hybrid GraphRAG + `JudgeValidator` localized to `payload.locale` (selecting `*_en` recipe/ontology/delta fields and `reason_en`/`notice_en` when `locale == "en"`, and scoping `TwoStageSemanticCache` by `locale` + English/Korean negation checks), writes `outbox/{query_id}.json`, and streams chunks to `POST /api/v1/internal/qa/{query_id}/stream` or `POST /api/v1/internal/qa/{query_id}/complete` (protected by `X-Internal-Token`).
5. `QaStreamBroker` broadcasts incoming chunks over the client's SSE connection in real time (`event: chunk` -> `event: complete`), and keeps bounded LRU history in memory.
6. Users submit thumbs up/down feedback via `POST /api/v1/qa/{query_id}/feedback` (routed to `cache_candidates/` or `review_queue/`).
7. Additional REST endpoints: `GET /health` (DB ping + queue depth telemetry), `GET /api/v1/games`, `GET /api/v1/recipes/{game_id}?player_count=`, `POST /api/v1/games/recommend`, `POST /api/v1/games/anchors` (`SlideViewer` inline `SIMILAR_TO` analogy banner), and local-only (`APP_ENV=local`) `GET /api/v1/dev/rulebooks/{game_id}` & `PUT /api/v1/dev/recipes/{game_id}` (atomic recipe save + live reload).
8. Per-client sliding-window rate limiting (`SlidingWindowRateLimiter`) guards `POST /api/v1/qa/ask` and `POST /api/v1/games/recommend`. Production deployments MUST sit behind a reverse proxy setting `--proxy-headers --forwarded-allow-ips=<trusted-proxy-ip-or-cidr>` (never `*`); **프록시 없이 공개 배포 금지** (direct exposure without a trusted proxy collapses client IPs or allows `X-Forwarded-For` spoofing).

## 2. Pilot Games & Anchor Clusters
- Engine Building / Resource Conversion: `splendor` <-> `century_spice_road`
- Bag Building / Push Your Luck: `orleans` <-> `quacks_of_quedlinburg`
- Terra Mystica Lineage Heavy Euro: `gaia_project` <-> `age_of_innovation`

## 3. Frontend Architecture (Next.js App Router + BYOD PWA)
- **SEO Routes (Server Components)**:
  - `/` (`frontend/src/app/page.tsx`): Dynamic SSR game catalog reading from FastAPI (`GET /api/v1/games`) with local JSON fallback.
  - `/games/[slug]` (`frontend/src/app/games/[slug]/page.tsx`): Per-game SEO metadata + SSR initial recipe hydration into `BoardgameWorkspace`.
  - `/sitemap.xml` & `/robots.txt`: Dynamic search-engine discovery for all games.
- **Client Boundary (`'use client'`)**:
  - `AssistantContext`: Maintains `game_id`, `player_count`, `current_slide`, `linked_node_ids`, `density_mode`, `locale` (`"ko" | "en"`, persisted in `localStorage` and synced with `<html lang>`), and `player_profile` (persisted in IndexedDB via `frontend/src/lib/idb.ts`). `LanguageToggle` (`KO | EN`) switches UI labels, recipe chapters/subtitles, tabletop canvas component labels/badges/arrows, Q&A answers, and recommendations together.
  - `TabletopStage` & `PdfCanvasOverlay`: Primary virtual tabletop stage (`TabletopStage.tsx` + `tabletop-scene.ts`) renders multi-board layouts, seat-replicated (`all_players`) player pieces, persistent accumulation across setup steps, multi-tile individual component crops (`OverlayRef.sub_crops` + `sub_crop_cols` via shared `computeSubCropCells` grid), `ActionArrow`, and `CameraFocus` zoom/pan; the `"rulebook"` tab isolates `PdfCanvasOverlay` (`pdfjs-dist` Web Worker `/pdf.worker.min.mjs`, normalized `0.0..1.0` BBox crop) with `FallbackIconSpec` fallback. Each recipe records its edition `official_pdf.reference_filename` & `total_pages` to bound rulebook page citations.
  - `SlideViewer`: Subtitle-only (no TTS) 6-chapter PPT viewer (`overview` -> `setup` -> `core_concepts` -> `round_flow` -> `core_actions` -> `end_game`) with `player_count` filter and `dense`/`concise` subtitle toggle.
  - `OnboardingPanel` & `QaDrawer`: BGG/BGStats CSV/JSON onboarding import + recommendation launcher, contextual Q&A SSE (`Anchor -> Mechanics -> Delta` + citations + `AiDisclosureBadge`), and feedback submission.
  - **Phase 3 Headless Modules & Minimal Verification UI**:
    - `frontend/src/lib/csv-import.ts` & `useOnboardingProfile`: Pure BGG Collection CSV / BG Stats JSON & CSV parser + 2-tier (`mastered` / `played`) profile merging.
    - `frontend/src/lib/bbox-math.ts`, `useByodPdf`, & `useHitlEditor`: Pure normalized `0..1` BBox drag/nudge math + shared BYOD PDF LRU cache + `HitlEditorPanel` exporting calibrated `{game_id}.json`.

## 4. Offline Ingestion & Hybrid Postgres Backend (Phase 4)
- **Ingestion Pipeline (`backend/app/ingestion/`)**:
  - `pdf_parser.py` (`RulebookPdfParser`): Column-aware reading-order text extraction, chapter/player-count hint detection, embedded raster image, vector drawing cluster, and glossary extraction.
  - `ontology_ext.py` & `recipe_scaffolder.py`: Korean/English exception & ruling candidate extraction + collision-safe 6-chapter `GameRecipe` draft scaffolding (`build_draft_recipe`).
  - `spatial_ref.py` (`SpatialReflectionEngine`): Set-of-Mark grid rendering + geometric Critic reflection loop (max 2 retries) + background-agnostic `detect_grid_sub_crops` tile/card grid slicer for universal N-of-M `sub_crops` extraction.
  - `wikidata_etl.py`: CC0 Wikidata SPARQL query via `wdt:P2339` (BoardGameGeek ID).
  - `run_pipeline.py`: CLI (`PYTHONPATH=backend uv run python -m app.ingestion.run_pipeline --game splendor --draft-dir ... --bgg-id ...`).
- **Database, Embeddings & Two-Stage Cache**:
  - `docker-compose.yml` (`postgres` default service + `--profile full` multi-service stack with `backend/Dockerfile` & `frontend/Dockerfile`) + `docker/postgres/Dockerfile`: PostgreSQL 16 with `pgvector` + `Apache AGE` (`boardgame_graph`), switchable via `GRAPH_BACKEND=postgres`.
  - `backend/app/graph/embeddings.py` (`LocalFeatureEmbedder`, 1536-dim) & `PostgresGraphRepository`: Persists `vector(1536)` embeddings into `ontology_nodes` & `semantic_cache`, runs hybrid lexical + `pgvector` cosine retrieval, and persists/reloads `semantic_cache` hits & entries.
  - `backend/app/agent/cache.py` & `backend/app/feedback/promote_cache.py`: Context pre-filter + hybrid sequence/vector similarity + numeric/phase verifier cache and batch flywheel promotion (`promoted_cache.json` + Postgres sync).
- **PWA Offline & Subagent Integration**:
  - `frontend/public/sw.js` + `frontend/src/components/PwaRegister.tsx`: Offline-capable Service Worker caching static shells and recipes (excluding `/api/v1/qa/*` SSE streams), paired with IndexedDB full-recipe fallback (`slot 0`).
  - `backend/scripts/subagent_qa_helper.py`: CLI bridge (`inspect` / `submit`) allowing Antigravity subagents to handle `inbox/` queries directly before external LLM API wiring.

## 5. Deferred Pre-Launch Cutover (Phase 5)
- External LLM/VLM API integrations (wiring `OPENAI_API_KEY`/`COHERE_API_KEY`, runtime YAML prompt loader for `qa_anchor_answer.yaml`/`qa_judge.yaml`/`spatial_critic.yaml`, multi-turn `recent_history` LLM prompt injection, LLM-as-a-Judge semantic hallucination checking, and VLM auto-refinement loop) are intentionally deferred until pre-launch service cutover.
