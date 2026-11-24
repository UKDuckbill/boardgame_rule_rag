# Boardgame Assistant 프로젝트 지침 (`GEMINI.md`)

본 문서는 `boardgame_rule` 워크스페이스에서 파일을 **신규 추가**하거나 **기존 파일을 수정**할 때 모든 개발자 및 AI 에이전트가 반드시 준수해야 하는 프로젝트 규칙이다.

상세 체크리스트와 예시 스키마는 [`docs/FILE_CONVENTIONS.md`](docs/FILE_CONVENTIONS.md) 를 참조한다.

---

## 1. Python & 백엔드 규칙 (`backend/`)

1. **실행 및 패키지 관리**: Python 실행은 `uv run`, 의존성 추가는 `uv add` 만 사용한다.
2. **린트/포맷**: Ruff 단일 도구 (`make lint`, `make format`), 줄 길이 제한 `100`자, 모든 함수 시그니처에 명시적 타입 힌트 필수.
3. **스키마 우선 & 단일 진실 원천**:
   - 모든 API·큐 입출력은 `backend/app/schemas/` 의 Pydantic v2 모델로 검증한다.
   - `backend/app/schemas/` 변경 시 프론트엔드 TypeScript 타입(`frontend/src/types/`)과 [`docs/architecture.md`](docs/architecture.md) 를 같은 작업에서 동기화한다.
4. **추상화 계층 준수**:
   - 큐 작업은 `QueueInterface` (`backend/app/agent/queue.py`), 그래프/검색 작업은 `GraphRepository` (`backend/app/graph/base.py`)를 통해서만 수행한다. 라우터나 워커에서 파일 시스템/DB에 직접 결합하지 않는다.
5. **원자적 파일 쓰기 (Atomic Write)**:
   - 큐/아티팩트 JSON 생성 시 반드시 `.tmp` 파일에 쓰기 완료 후 `os.replace()` 로 `.json` 확장자로 이동한다 (`atomic_write_json` 재사용).
6. **프롬프트 분리 & 버전 관리**:
   - LLM/Judge 프롬프트는 파이썬 코드 내부에 하드코딩하지 않고 `backend/prompts/*.yaml` 에 분리한다. 내용 변경 시 `version` 필드를 반드시 올린다.

---

## 2. 게임 레시피 & 온톨로지 데이터 규칙 (`data/recipes/`, `data/ontology/`)

1. **네이밍 & 경로**:
   - `game_id`: 영문 `snake_case` (예: `century_spice_road`), 파일명: `{game_id}.json`.
   - `slug`: URL용 `kebab-case` (예: `century-spice-road`).
   - 온톨로지 노드 ID: `{게임약어}:{유형}:{키}` (예: `spl:mech:take_gems`) 또는 글로벌 표준 메커니즘 `cm:{mechanic}`.
2. **6대 챕터 & 자막 전용(No TTS) 준수**:
   - 모든 레시피는 탐스크(TAMSK) 룰 설명 순서를 표준화한 `overview`, `setup`, `core_concepts`, `round_flow`, `core_actions`, `end_game` 6대 챕터 순서를 모두 포함해야 한다.
   - 모든 `SlideStep` 은 `subtitle_dense` 와 `subtitle_concise` 를 모두 채워야 하며, TTS 관련 필드는 도입하지 않는다.
3. **참조 무결성 & 근거 강제**:
   - 레시피의 모든 `linked_node_ids` 는 `data/ontology/*.json` 에 실존해야 한다.
   - 핵심 규칙·예외 노드는 `GROUNDED_IN` 엣지로 `page_number` 가 명시된 `RuleChunk` 에 연결한다.
   - `SIMILAR_TO` 엣지 추가 시 `similarity`(0.0~1.0)와 `delta_note` 를 함께 기입하며, 임계치(`0.72`) 미만 비유 생성을 금지한다.
4. **정규화 BBox 규칙**:
   - 모든 `source_bbox`, `placement` 좌표는 픽셀 단위가 아닌 페이지 기준 정규화 비율(`0.0 ~ 1.0`)과 `0-based page_index` 만 사용한다.
5. **저작권 & 민감 파일 금지**:
   - `data/recipes/` 및 `data/ontology/` 에 룰북 원문 장문 복붙 금지(요약·구조화 설명만 허용).
   - `data/raw_rulebooks/`, `data/queue/`, `.env` 는 절대 Git에 커밋하지 않는다.

---

## 3. 프론트엔드 규칙 (`frontend/` · Next.js App Router)

1. **포매터/린터**: ESLint + Prettier 준수.
2. **상태 계약 유지**: 현재 `game_id`, `player_count`, `current_slide`, `linked_node_ids`, `density_mode` 전역 컨텍스트 계약을 유지해 Q&A 요청 스키마를 보장한다.
3. **SEO vs BYOD 경계**: 게임 카탈로그 및 소개 페이지는 Next.js SSR/Metadata 로 SEO를 지원하고, 로컬 PDF.js + Canvas 처리 컴포넌트는 `'use client'` 경계 내부에 격리한다.

---

## 4. 변경 완료 전 필수 검증 게이트

파일 추가 또는 수정 후 작업을 마치기 전 반드시 아래 검사를 실행해 통과해야 한다:
- **백엔드/데이터 변경 시**: `make lint && make test` (`uv run ruff check backend && uv run pytest -v`)
- **프론트엔드 변경 시**: `cd frontend && pnpm lint && pnpm typecheck && pnpm build` (구성 후 적용)
- **Git 규칙**: Conventional Commits (`feat:`, `fix:`, `refactor:`, `docs:`, `chore:`) 준수.
