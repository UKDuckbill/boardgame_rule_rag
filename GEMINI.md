# Boardgame Assistant 프로젝트 지침 (`GEMINI.md`)

본 문서는 `boardgame_rule` 워크스페이스에서 파일을 **신규 추가**하거나 **기존 파일을 수정**할 때 모든 개발자 및 AI 에이전트가 반드시 준수해야 하는 프로젝트 규칙이다.

상세 체크리스트와 예시 스키마는 [`docs/FILE_CONVENTIONS.md`](docs/FILE_CONVENTIONS.md) 를 참조한다.
작업 절차(정보 탐색 · 기준 문서 · 판정 규칙 · 문서 최신화 · 역할 · Git)는 [`AGENTS.md`](AGENTS.md) 를 먼저 따른다.

---

## 1. Python & 백엔드 규칙 (`backend/`)

1. **실행 및 패키지 관리**: Python 실행은 `uv run`, 의존성 추가는 `uv add` 만 사용한다.
2. **린트/포맷**: Ruff 단일 도구 (`make lint`, `make format`), 줄 길이 제한 `100`자, 모든 함수 시그니처에 명시적 타입 힌트 필수.
3. **스키마 우선 & 단일 진실 원천**:
   - 모든 API·큐 입출력은 `backend/app/schemas/` 의 Pydantic v2 모델로 검증한다.
   - `backend/app/schemas/` 변경 시 프론트엔드 TypeScript 타입(`frontend/src/types/`), DB 스키마(`backend/app/graph/migrations.py` & `docker/postgres/init.sql`), [`docs/architecture.md`](docs/architecture.md) 를 같은 작업에서 동기화한다.
   - 새 API·저장소·파이프라인 함수 추가 전 공개 시그니처와 인자 순서·계약 표를 먼저 확정한다.
4. **추상화 계층 및 실환경(Postgres+AGE) 동등성 준수**:
   - 큐 작업은 `QueueInterface` (`backend/app/agent/queue.py`), 그래프/검색/시맨틱 캐시 작업은 `GraphRepository` (`backend/app/graph/base.py`)를 통해서만 수행한다. 라우터나 워커에서 파일 시스템/DB에 직접 결합하지 않는다.
   - 인메모리 Mock 테스트 통과에만 의존하지 말고(`Mock Green 맹신 금지`), Postgres 제약(`UNIQUE`, `NOT NULL`), Apache AGE 그래프↔SQL 동기화, 다중 프로세스(API↔Watcher) 캐시 무효화까지 함께 검증한다.
5. **원자적 파일 쓰기 (Atomic Write)**:
   - 큐/아티팩트 JSON 생성 시 반드시 `.tmp` 파일에 쓰기 완료 후 `os.replace()` 로 `.json` 확장자로 이동한다 (`atomic_write_json` 재사용).
6. **프롬프트 분리 & 버전 계약 관리**:
   - LLM/Judge 프롬프트는 파이썬 코드 내부에 하드코딩하지 않고 `backend/prompts/*.yaml` 에 분리한다. 내용 변경 시 `version` 필드를 반드시 올리고, `inputs`·출력 JSON 계약이 파이썬 호출자·Pydantic 스키마와 1:1 일치하는지 검증한다.
7. **최소 변경 & 원인 우선**:
   - 리팩토링 목적 외 불필요한 공백·포맷 변경을 피하고, 버그 수정 전 `Root cause: X because Y` 한 줄로 근본 원인을 규명한다.

---

## 2. 게임 레시피 & 온톨로지 데이터 규칙 (`data/recipes/`, `data/ontology/`)

1. **네이밍 & 경로**:
   - `game_id`: 영문 `snake_case` (예: `century_spice_road`), 파일명: `{game_id}.json`.
   - `slug`: URL용 `kebab-case` (예: `century-spice-road`).
   - 온톨로지 노드 ID: `{게임약어}:{유형}:{키}` (예: `spl:mech:take_gems`) 또는 글로벌 표준 메커니즘 `cm:{mechanic}` (`data/ontology/00_canonical_mechanics.json` 기준).
2. **6대 챕터 · A2UI v0.2 도식 · 자막 전용(No TTS) 준수**:
   - 모든 레시피는 탐스크(TAMSK) 룰 설명 순서를 표준화한 `overview`, `setup`, `core_concepts`, `round_flow`, `core_actions`, `end_game` 6대 챕터 순서를 모두 포함해야 한다.
   - 모든 `SlideStep` 은 `subtitle_dense` 와 `subtitle_concise` 를 모두 채워야 하며, TTS 관련 필드는 도입하지 않는다.
   - 시각 장면의 단일 진실 원천은 `components[].icon` · `component_layouts` · `icon_legend` · `steps[].scene` (`docs/specs/a2ui_spec.md`) 이며, `overlay_refs` 나 `placement` 좌표로 가이드 화면을 배치하지 않는다.
3. **참조 무결성 & 근거 강제**:
   - 레시피의 모든 `linked_node_ids` 는 `data/ontology/*.json` 에 실존해야 한다.
   - 핵심 규칙·예외 노드는 `GROUNDED_IN` 엣지로 `page_number` 가 명시된 `RuleChunk` 에 연결한다.
   - `SIMILAR_TO` 엣지 추가 시 `similarity`(0.0~1.0)와 `delta_note` 를 함께 기입하며, 임계치(`0.72`) 미만 비유 생성을 금지한다.
   - AGE 그래프에 엣지 적재 시 양 끝 `node_id` 가 `public.ontology_nodes` 에 실존할 때만 연결해 SQL 없는 고아 정점을 만들지 않는다.
4. **정규화 BBox 규칙**:
   - (2026-11-27) 가이드 화면은 순수 DOM/SVG 도식만 쓰므로 `placement` 좌표는 화면 배치에 쓰지 않는다(`docs/specs/a2ui_spec.md` §1-7). 아래 규칙은 생성·HITL 단계의 근거 크롭 · 해부도 `rect` 에만 적용한다.
   - 모든 `source_bbox`, `rect` 좌표는 픽셀 단위가 아닌 페이지 기준 정규화 비율(`0.0 ~ 1.0`)과 `0-based page_index` 만 사용한다.
5. **저작권 & 민감 파일 금지**:
   - `data/recipes/` 및 `data/ontology/` 에 룰북 원문 장문 복붙 금지(요약·구조화 설명만 허용).
   - `data/raw_rulebooks/`, `data/queue/`, `.env*` 는 절대 Git에 커밋하지 않는다.

---

## 3. 프론트엔드 규칙 (`frontend/` · Next.js App Router)

1. **포매터/린터**: ESLint + Prettier 준수.
2. **상태 계약 유지**: 현재 `game_id`, `player_count`, `current_slide`, `linked_node_ids`, `density_mode` 전역 컨텍스트 계약을 유지해 Q&A 요청 스키마를 보장한다. (`expansion_ids` 등 게임별 세션 상태는 게임 전환 시 격리 유지)
3. **SEO vs HITL 경계**: 게임 카탈로그 및 소개 페이지는 Next.js SSR/Metadata 로 SEO를 지원하고, 일반 사용자 가이드 경로(`/games/[slug]`)에서는 불필요한 로컬 PDF.js 워커·`/api/v1/dev/rulebooks/*` 요청을 발생시키지 않으며 HITL 도구(`?hitl=1`)만 `'use client'` 동적 경계 내부에 격리한다.

---

## 4. 변경 완료 전 필수 검증 게이트

파일 추가 또는 수정 후 작업을 마치기 전 반드시 아래 검사를 실행해 통과해야 하며, 결과 보고 시 검증 등급(`live-verified` / `unit-test-verified` / `type-check-only` / `blocked` / `failed`)을 명시한다:
- **백엔드/데이터/프롬프트 변경 시**: `make lint && PYTHONPATH=backend uv run python backend/scripts/audit_checks.py && DATABASE_URL="postgresql://postgres:postgres@localhost:5432/boardgame" uv run pytest -v` (프롬프트↔호출자 계약 테스트 포함)
- **프론트엔드 변경 시**: `cd frontend && pnpm lint && pnpm typecheck && pnpm test && NEXT_DIST_DIR=".next-build" pnpm build` (UI/흐름 변경 시 `pnpm test:e2e` 포함, `tsconfig.json` 등 빌드 부산물 원상복구)
- **QA 정리 & Git 규칙**: `reset_qa_state.py` 로 QA 상태 초기화 후 Conventional Commits (`feat:`, `fix:`, `refactor:`, `docs:`, `chore:`) 준수.
