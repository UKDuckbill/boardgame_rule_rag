# Boardgame Ontology Assistant Architecture (Local PoC)

## 1. Local Q&A Queue + FastAPI Endpoints
1. Frontend/client calls `POST /api/v1/qa/ask` with `game_id`, `player_count`, `slide_id`, `linked_node_ids`, `density_mode`, `player_profile`, `question`, and `recent_history`.
2. FastAPI validates the request with Pydantic v2 (`AskQuestionRequest`), generates `query_id`, and atomically writes `data/queue/inbox/{query_id}.tmp` -> `data/queue/inbox/{query_id}.json`.
3. Client opens SSE stream `GET /api/v1/qa/{query_id}/stream` (or polls `GET /api/v1/qa/{query_id}`).
4. `app.agent.watcher` (Watchdog observer or external subagent via `--subagent-cmd`) detects the file in `inbox/`, claims it atomically into `processing/`, runs 1-hop `OVERRIDES`/`CLARIFIES` Hybrid GraphRAG + `JudgeValidator`, writes `outbox/{query_id}.json`, and streams chunks to `POST /api/v1/internal/qa/{query_id}/stream` or `POST /api/v1/internal/qa/{query_id}/complete` (protected by `X-Internal-Token`).
5. `QaStreamBroker` broadcasts incoming chunks over the client's SSE connection in real time (`event: chunk` -> `event: complete`), and keeps bounded LRU history in memory.
6. Users submit thumbs up/down feedback via `POST /api/v1/qa/{query_id}/feedback` (routed to `cache_candidates/` or `review_queue/`).
7. Additional REST endpoints: `GET /health`, `GET /api/v1/games`, `GET /api/v1/recipes/{game_id}?player_count=`, `POST /api/v1/games/recommend`, and local-only (`APP_ENV=local`) `GET /api/v1/dev/rulebooks/{game_id}`.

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
  - `AssistantContext`: Maintains `game_id`, `player_count`, `current_slide`, `linked_node_ids`, `density_mode`, and `player_profile` (persisted in IndexedDB via `frontend/src/lib/idb.ts`).
  - `TabletopStage` & `PdfCanvasOverlay`: Primary virtual tabletop stage (`TabletopStage.tsx` + `tabletop-scene.ts`) renders multi-board layouts, seat-replicated (`all_players`) player pieces, persistent accumulation across setup steps, `ActionArrow`, and `CameraFocus` zoom/pan; the `"rulebook"` tab isolates `PdfCanvasOverlay` (`pdfjs-dist` Web Worker `/pdf.worker.min.mjs`, normalized `0.0..1.0` BBox crop) with `FallbackIconSpec` fallback.
  - `SlideViewer`: Subtitle-only (no TTS) 6-chapter PPT viewer with `player_count` filter and `dense`/`concise` subtitle toggle.
  - `OnboardingPanel` & `QaDrawer`: BGG/BGStats CSV/JSON onboarding import + recommendation launcher, contextual Q&A SSE (`Anchor -> Mechanics -> Delta` + citations + `AiDisclosureBadge`), and feedback submission.
  - **Phase 3 Headless Modules & Minimal Verification UI**:
    - `frontend/src/lib/csv-import.ts` & `useOnboardingProfile`: Pure BGG Collection CSV / BG Stats JSON & CSV parser + 2-tier (`mastered` / `played`) profile merging.
    - `frontend/src/lib/bbox-math.ts`, `useByodPdf`, & `useHitlEditor`: Pure normalized `0..1` BBox drag/nudge math + shared BYOD PDF LRU cache + `HitlEditorPanel` exporting calibrated `{game_id}.json`.

## 4. Offline Ingestion & Hybrid Postgres Backend (Phase 4)
- **Ingestion Pipeline (`backend/app/ingestion/`)**:
  - `pdf_parser.py` (`RulebookPdfParser`): PyMuPDF text-block, embedded raster image, vector drawing cluster, and glossary extraction.
  - `spatial_ref.py` (`SpatialReflectionEngine`): Set-of-Mark grid rendering + geometric Critic reflection loop (max 2 retries).
  - `wikidata_etl.py`: CC0 Wikidata SPARQL query via `wdt:P2339` (BoardGameGeek ID).
  - `run_pipeline.py`: CLI (`PYTHONPATH=backend uv run python -m app.ingestion.run_pipeline --game splendor`).
- **Database & Two-Stage Cache**:
  - `docker-compose.yml` + `docker/postgres/Dockerfile`: PostgreSQL 16 with `pgvector` + `Apache AGE` (`boardgame_graph`), switchable via `GRAPH_BACKEND=postgres`.
  - `backend/app/agent/cache.py` & `backend/app/feedback/promote_cache.py`: Context pre-filter + numeric/phase verifier cache and batch flywheel promotion.
- **PWA Offline & Subagent Integration**:
  - `frontend/public/sw.js` + `frontend/src/components/PwaRegister.tsx`: Offline-capable Service Worker caching static shells and recipes (excluding `/api/v1/qa/*` SSE streams), paired with IndexedDB full-recipe fallback (`slot 0`).
  - `backend/scripts/subagent_qa_helper.py`: CLI bridge (`inspect` / `submit`) allowing Antigravity subagents to handle `inbox/` queries directly before external LLM API wiring.
