# 파일 추가 및 업데이트 상세 규칙 (`FILE_CONVENTIONS.md`)

새 기능, 새 보드게임 데이터, 새 스키마를 추가하거나 기존 파일을 수정할 때 따르는 실무 체크리스트입니다.

---

## 1. 신규 보드게임 추가 절차 (`data/recipes/` + `data/ontology/`)

1. **파일 생성**
   - `data/recipes/{game_id}.json`
   - `data/ontology/{game_id}.json`
   - (`game_id`는 영문 `snake_case`, `slug`는 `kebab-case`)
2. **레시피 필수 항목 확인**
   - `supported_player_counts`, `bgg_id`, `canonical_mechanics`, `official_pdf` 메타데이터 입력
   - `chapters` 배열에 아래 6개 `chapter_id`(탐스크 룰 설명 표준 순서)를 순서대로 모두 포함:
     1. `overview` (1. 게임 개요)
     2. `setup` (2. 게임 세팅: 메인 → 개인 → 초기 배치)
     3. `core_concepts` (3. 기본 개념)
     4. `round_flow` (4. 라운드 진행: 수입→행동→정리 전체 뼈대)
     5. `core_actions` (5. 세부 행동)
     6. `end_game` (6. 잔룰 & 게임 종료)
   - 각 `step`은 `subtitle_dense`(꼼꼼하게)와 `subtitle_concise`(핵심만 빠르게)를 모두 작성
   - 인원수별 분기가 있는 스텝은 `player_counts: [2]` 또는 `[3, 4]` 지정 (전 인원 공통이면 생략/`null`)
   - 시각 장면의 단일 진실 원천(SoT)은 `components[].icon` · `component_layouts` · `icon_legend` · `steps[].scene` ([`docs/specs/a2ui_spec.md`](specs/a2ui_spec.md))이며, 가이드 화면에는 `placement` 좌표나 실물 크롭을 사용하지 않는다.
   - 생성 · HITL 검증용 근거 좌표(`source_bbox`, `rect`)에는 `0.0 ~ 1.0` 정규화 비율과 `0-based page_index`를 사용한다.
3. **온톨로지 필수 항목 확인**
   - 노드 ID 접두사 규칙: `{약어}:{유형}:{식별자}` (예: `wings:mech:bird_play`)
   - 기존 `data/ontology/00_canonical_mechanics.json`에 없는 신규 표준 메커니즘이 필요할 때만 `cm:{name}` 추가
   - 예외 규칙(`ExceptionRule`)은 대상 `GameMechanic`에 `OVERRIDES` 엣지로 연결
   - 공식 FAQ(`Ruling`)는 `CLARIFIES` 엣지로 연결하고 가능한 경우 `source_url` 기입
   - 모든 핵심 노드는 `GROUNDED_IN` 엣지로 `page_number`가 있는 `RuleChunk`에 연결
   - 타 게임과 비유 연결(`SIMILAR_TO`) 시 `similarity`와 `delta_note`를 함께 작성
4. **상세 고도화(`recipe_version >= 2.0.0`) & QA 체크리스트 준수**
   - 드래프트, 시작 자원, 초기 배치, A2UI v0.2 장면 완전성, `ko`/`en` 이중언어 필드는 [`docs/RECIPE_QA_CHECKLIST.md`](RECIPE_QA_CHECKLIST.md) 및 [`docs/specs/a2ui_spec.md`](specs/a2ui_spec.md) 를 따른다.
   - `recipe_version >= 2.0.0` 레시피는 `test_recipes_and_ontology.py` 에서 한·영 누락 및 A2UI/변이 계약을 자동 검증한다.
5. **자동 검증 실행**
   ```bash
   PYTHONPATH=backend uv run pytest backend/tests/test_recipes_and_ontology.py -v
   cd frontend && pnpm test
   ```

---

## 2. 백엔드 모듈 / API / 스키마 추가 및 수정 절차 (`backend/`)

1. **새 Pydantic 스키마 추가/수정 시**
   - `backend/app/schemas/`에 추가 후 `backend/app/schemas/__init__.py`에 export
   - 프론트엔드 `frontend/src/types/`(Phase 2 생성 이후) 동시 업데이트
2. **새 API 엔드포인트 추가/수정 시**
   - `Depends(...)`는 반드시 `Annotated[..., Depends(...)]` 별칭 패턴 사용 (Ruff `B008` 준수)
   - 내부 콜백용 엔드포인트는 `verify_internal_token` 의존성 필수 부착
   - `docs/architecture.md`의 엔드포인트/흐름 설명 갱신
   - `backend/tests/`에 통합 테스트 추가
3. **새 프롬프트 템플릿 추가/수정 시**
   - `backend/prompts/{name}.yaml`에 `version`, `name`, `description` 포함
   - 수정 시 `version` 값 상향(예: `"1.0"` -> `"1.1"`)
4. **코드 변경 후 검증**
   ```bash
   make lint && PYTHONPATH=backend uv run python backend/scripts/audit_checks.py && DATABASE_URL="postgresql://postgres:postgres@localhost:5432/boardgame" uv run pytest -v
   ```

---

## 3. 커밋 전 금지 파일 점검 체크리스트

- [ ] `data/raw_rulebooks/` 내 PDF 파일이 Git에 스테이징되지 않았는가?
- [ ] `data/queue/` 내 런타임 질의/응답 JSON이 Git에 스테이징되지 않았는가?
- [ ] `.env` 파일이나 API 키가 코드·설정·테스트에 하드코딩되지 않았는가?
- [ ] `git diff` 내 불필요한 대용량 원문 룰북 텍스트 복붙이 없는가?
