# Spec Review: boardgame_rule Cross-Document & Spec-vs-Implementation Consistency

> **대상 문서**: `GEMINI.md`, `docs/architecture.md`, `docs/FILE_CONVENTIONS.md`, `docs/SUBAGENT_QA_WORKFLOW.md` 및 구현 스키마/데이터/테스트 전반
> **모드**: Cross-document & Spec-vs-Implementation Review (`spec-review`)
> **리뷰어**: Spec Consistency Reviewer Subagent (`d5b99f60`) + 후속 반영 검증
> **일시**: 2026-11-23

---

## Verdict

- **초기 리뷰 판정**: **REVISE BEFORE USE** (테스트 실패 2건, 서브에이전트 CLI/큐 불일치, 데이터 무결성 2건, 오프라인 JSON/문서 드리프트)
- **로컬 PoC 고도화 반영 후 상태**: **H1~H4, M1~M5, L2~L4 해소 완료** → 로컬 PoC 게이트 전체 통과 (`H5` 외부 LLM/YAML 로더 연동 및 `L1` 미세 optionality 정리는 외부 API 연동 Phase로 유지)

---

## Findings & Resolution Status

### CRITICAL
- 없음.

### HIGH

1. **H1 [RESOLVED] `test_queue_and_streaming_e2e.py` Pydantic v2 필수 필드 누락 (`backend/tests/test_queue_and_streaming_e2e.py`)**
   - *초기 문제*: 신규 추가된 `test_file_queue_and_broker_hardening`·`test_watcher_subagent_cmd_runs_nonblocking_without_shell` 에서 `AnswerPayload` (`judge_passed`, `ai_disclosure`) 및 `QueryPayload` (`slide_id`) 누락.
   - *해결*: 두 테스트를 실제 스키마와 stdlib stub 스크립트로 보완해 `pytest` 전체 통과.

2. **H2 [RESOLVED] `watcher.py --subagent-cmd` ↔ `subagent_qa_helper.py` ↔ `docs/SUBAGENT_QA_WORKFLOW.md` 계약 불일치**
   - *초기 문제*: `watcher` 가 먼저 `processing/` 으로 이동시키는데 `subagent_qa_helper.py` 가 `inbox/` 만 조회해 충돌, `InMemoryGraphRepository` 직접 결합, CLI 예시의 `PYTHONPATH=backend` 및 `--base-url`·JSON 스키마 누락.
   - *해결*:
     - [subagent_qa_helper.py](file:///Users/hyunho.jeong/개인/boardgame_rule/backend/scripts/subagent_qa_helper.py): `build_graph_repository(settings)` 로 전환, `inbox/` + `processing/` 폴백 지원, `--base-url` 옵션 추가.
     - [SUBAGENT_QA_WORKFLOW.md](file:///Users/hyunho.jeong/개인/boardgame_rule/docs/SUBAGENT_QA_WORKFLOW.md) & [architecture.md](file:///Users/hyunho.jeong/개인/boardgame_rule/docs/architecture.md): `PYTHONPATH=backend`, 제출 JSON 스키마, `--base-url` 반영.

3. **H3 [RESOLVED] 온톨로지·레시피 데이터 무결성 및 테스트 공백**
   - *초기 문제*: `data/recipes/orleans.json` 이 참조하는 `cm:worker_placement` 가 `data/ontology/00_canonical_mechanics.json` 에 미등록; `data/ontology/century_spice_road.json` 에 테스트용 `similarity: 0.42` 엣지 혼입; `test_recipes_and_ontology.py` 가 이를 검사하지 않음.
   - *해결*:
     - [00_canonical_mechanics.json](file:///Users/hyunho.jeong/개인/boardgame_rule/data/ontology/00_canonical_mechanics.json): `cm:worker_placement` 추가.
     - [century_spice_road.json](file:///Users/hyunho.jeong/개인/boardgame_rule/data/ontology/century_spice_road.json): `< 0.72` 테스트 엣지 제거 후 [test_graph_and_judge.py](file:///Users/hyunho.jeong/개인/boardgame_rule/backend/tests/test_graph_and_judge.py) 인메모리 픽스처로 격리.
     - [test_recipes_and_ontology.py](file:///Users/hyunho.jeong/개인/boardgame_rule/backend/tests/test_recipes_and_ontology.py): `cm:*` 실존, `ExceptionRule`/`Ruling` 근거, `SIMILAR_TO >= 0.72` 검증 추가.

4. **H4 [RESOLVED] 오프라인 `GameRecipe` / `SlideStep` JSON ↔ TypeScript 계약 불일치**
   - *초기 문제*: `server-recipes.ts` 가 `recipe_version`, `overlay_refs` 등이 생략된 로컬 JSON을 그대로 `as GameRecipe` 로 단언.
   - *해결*: [server-recipes.ts](file:///Users/hyunho.jeong/개인/boardgame_rule/frontend/src/lib/server-recipes.ts) 에 `hydrateRecipeDefaults` 를 도입해 SSR/폴백 로드 시 `recipe_version`, `linked_node_ids`, `overlay_refs`, `action_arrows` 기본값 정규화.

5. **H5 [OPEN — LLM 연동 Phase 대상] `backend/prompts/*.yaml` 런타임 미사용 및 Judge/Synthesizer 세부 괴리**
   - `backend/prompts/qa_judge.yaml` 은 `Anchor -> Mechanics -> Delta` 순서를 명시하나 `JudgeValidator` 는 `Anchor`·`Mechanics` 순서만 검증; 외부 LLM API 연결 시 `Settings.prompts_dir` 기반 로더 결합 필요.

### MEDIUM

- **M1 [RESOLVED] 스키마 SoT & `__init__.py` export**
  - `RecommendRequest`, `RecommendationItem`, `InternalAck` 를 [qa.py](file:///Users/hyunho.jeong/개인/boardgame_rule/backend/app/schemas/qa.py) 로 이관하고 [backend/app/schemas/__init__.py](file:///Users/hyunho.jeong/개인/boardgame_rule/backend/app/schemas/__init__.py) 에 export 완료. 프론트엔드 [qa.ts](file:///Users/hyunho.jeong/개인/boardgame_rule/frontend/src/types/qa.ts) 에 `RecommendRequest`, `SseChunkEvent`, `SseTimeoutEvent` 반영.
- **M2 [RESOLVED] `docs/architecture.md` 엔드포인트·`TabletopStage` 드리프트**
  - [architecture.md](file:///Users/hyunho.jeong/개인/boardgame_rule/docs/architecture.md) 에 전체 11개 엔드포인트, `recent_history`, `TabletopStage`, `OnboardingPanel`, `QaStreamBroker` LRU 바운드 반영.
- **M3 [RESOLVED] `TwoStageSemanticCache` 런타임 적재/조회 및 DB 피드백 루프 연결**
  - [cache.py](file:///Users/hyunho.jeong/개인/boardgame_rule/backend/app/agent/cache.py) 에 `density_mode`/`profile_games` 프리필터 및 `load_promoted_file` 추가, [watcher.py](file:///Users/hyunho.jeong/개인/boardgame_rule/backend/app/agent/watcher.py) 기동 시 `promoted_cache.json` 로드 및 `judge_passed` 완료 응답 캐시 적재(`put`), [routes_qa.py](file:///Users/hyunho.jeong/개인/boardgame_rule/backend/app/api/routes_qa.py) 에서 Postgres `qa_feedback_logs` 동시 기록 연동.
- **M4 [RESOLVED] `BoardgameWorkspace` 이중 호출 제거 및 `QaDrawer` 게임 전환 리셋**
  - [BoardgameWorkspace.tsx](file:///Users/hyunho.jeong/개인/boardgame_rule/frontend/src/components/BoardgameWorkspace.tsx) `selectedCount` 단일 `useEffect` 로 인원수 전환 시 중복 fetch 제거, [QaDrawer.tsx](file:///Users/hyunho.jeong/개인/boardgame_rule/frontend/src/components/QaDrawer/QaDrawer.tsx) `game_id` 변경 시 이력·상태 리셋 반영.
- **M5 [RESOLVED] `Annotated[..., Header/Query]` 일관성 및 `submit_feedback` 404 가드**
  - [dependencies.py](file:///Users/hyunho.jeong/개인/boardgame_rule/backend/app/api/dependencies.py), [routes_games.py](file:///Users/hyunho.jeong/개인/boardgame_rule/backend/app/api/routes_games.py) `Annotated` 별칭 통일, [routes_qa.py](file:///Users/hyunho.jeong/개인/boardgame_rule/backend/app/api/routes_qa.py) 에서 미존재 `query_id` 피드백 `404` 차단.

### LOW

- **L1** `backend/app/schemas/*.py` 기본값 vs `frontend/src/types/*.ts` required 미세 차이
- **L2 [RESOLVED]** [QaDrawer.tsx](file:///Users/hyunho.jeong/개인/boardgame_rule/frontend/src/components/QaDrawer/QaDrawer.tsx) 유사도 `0` (`null`/`undefined` 명시 검사) 보정
- **L3 [RESOLVED]** [postgres_repo.py](file:///Users/hyunho.jeong/개인/boardgame_rule/backend/app/graph/postgres_repo.py) 추천 사유의 한국어 `CanonicalMechanic.title` 조회 및 [promote_cache.py](file:///Users/hyunho.jeong/개인/boardgame_rule/backend/app/feedback/promote_cache.py) `atomic_write_json` 적용
- **L4 [RESOLVED]** `git init -b main` 초기화 및 `Makefile` `audit` 타깃 편입 완료
