# 작업 로그 및 설계/구현 선택 기록 — UI/아키텍처 개편 (`feat/ui-redesign`)

본 문서는 `feat/ui-redesign` 브랜치의 Phase별 실제 변경 이력, 검증 결과, 그리고 구현 중 내린 설계/트레이드오프 **선택 기록(Decision Log)** 을 누적 기록합니다.

---

## 작업 로그 (Work Log)

### [2026-11-26] Phase 1 — 기준선 정리 및 브랜치 분기 (`완료`)
- **작업 내용**:
  - `.gitignore`에 `/*.zip` 규칙 추가 (디자인 시안 zip 바이너리 커밋 방지).
  - [`docs/specs/entry_flow_search_first.md`](../specs/entry_flow_search_first.md) 및 [`docs/specs/implementation_handoff.md`](../specs/implementation_handoff.md)를 `develop` 커밋 `6ac0fa9`로 확정 후 `feat/ui-redesign` 브랜치 생성.
  - 아키텍처·백엔드 리뷰(`afbd12b0`)와 프론트엔드·UI 스펙 리뷰(`88f6e34b`) 결과를 반영해 [`docs/plans/ui_redesign_plan.md`](../plans/ui_redesign_plan.md) 수립.

### [2026-11-26] Phase 2 — 스키마 승격 · 캐시 조건 격리 · API-Key LLM & 토큰 상한 (`완료`)
- **변경/추가 파일**:
  - `backend/app/schemas/recipe.py`: `IconShape`, `ZoneRole`, `TrackTopology`, `CellSpecial`, 확장된 `FallbackIconSpec` (`IconSpec` 별칭), `ComponentZone`, `TrackHint`, `ComponentLayout`, `TrackCell`(`readable=False` 시 `value!=None` 차단 validator 포함), `TrackSpec`, `GameNameEntry`, `RulebookSourceLink`, `ExpansionSummary` 정식 스키마 승격 및 `GameSummary`/`GameRecipe` 필드 확장(`edition`, `names`, `rulebook_sources`, `expansions`, `view_count`, `component_layouts`, `tracks`).
  - `backend/app/schemas/qa.py`, `backend/app/schemas/__init__.py`: `QueryPayload`, `AskQuestionRequest`, `AnswerPayload`에 `edition`, `expansion_ids`, `condition_label_ko`, `condition_label_en`, `cache_hit` 추가 및 심볼 export 동기화.
  - `backend/app/core/config.py`: `rate_limit_qa_per_minute` 기본값 `5` 하향, Anthropic API 설정 및 Q&A 토큰 상한(`llm_qa_max_input_tokens=5000`, `llm_qa_max_output_tokens=1500`, `llm_usd_to_krw=1400.0`) 추가.
  - `backend/app/ingestion/component_layout.py`: 중복 로컬 스키마 정의 제거 및 `fill_sequential_values()`에서 `readable=False` 칸 추측 채우기 제거.
  - `backend/app/agent/retriever.py`, `backend/app/agent/cache.py`: `format_condition_labels()` 추가(예: `3인 · 기본판 기준` / `3인 · 확장 1종 포함`), `make_cache_id()` 및 `CacheEntry` 키를 `(game_id, edition, sorted(expansion_ids), player_count, density_mode, locale, linked_node_ids, question_norm)`로 격리, 캐시 히트 시 `cache_hit=True` 및 조건 태그 주입.
  - `backend/app/agent/llm_client.py`, `backend/app/agent/watcher.py`: `estimate_tokens()`, `QaPromptBudgeter`(우선순위 기반 `≤ 5,000` 토큰 컷), `LlmUsageLogger`(`llm_usage.jsonl` 토큰/KRW 원가 기록), `AnthropicLlmClient`(프롬프트 캐싱 + `max_tokens ≤ 1,500` + Judge 실패 시 1회 에스컬레이션) 구현 및 `LocalQaProcessor` 연결.
  - `frontend/src/types/recipe.ts`, `frontend/src/types/qa.ts`, `docs/architecture.md`: 백엔드 스키마·아키텍처 변경분 1:1 동기화.
  - `backend/tests/test_component_layout.py`, `backend/tests/test_graph_and_judge.py`, `backend/tests/test_llm_budget_and_usage.py`: 비판독 트랙 추측 금지, 판본/확장 캐시 격리 및 조건 태그, 80,000자 히스토리 5,000토큰 상한, `MockTransport` 기반 1,500토큰 출력 상한·비용 로깅·1회 에스컬레이션 테스트 추가.
- **검증 결과 (2026-11-26 최신 실행)**:
  - 백엔드: `make lint && uv run python backend/scripts/audit_checks.py && uv run pytest -v` -> **58 passed, 3 skipped** (PostgreSQL 통합 테스트 3건은 로컬 `TEST_DATABASE_URL` 미설정으로 skip).
  - 프론트엔드: `cd frontend && pnpm lint && pnpm typecheck && pnpm test && pnpm build` -> lint 0 error, typecheck 0 error, 단위 테스트 **10/10 pass**, `next build` 성공.

---

## 설계 및 구현 선택 기록 (Decision Log)

| ID | 주제 | 선택안 | 검토한 대안 & 기각 이유 | 근거/영향 |
|---|---|---|---|---|
| **DEC-001** | `QueryPayload.edition` 기본 타입 | `str = Field(default="base")` 유지 + `format_condition_labels()`에서 `"", "base", "default"`를 `"기본판 기준"`/`"Base game"`으로 정규화 | `edition: str \| None = None`으로 변경하면 기존 API·캐시 호출자 직렬화 호환이 깨지고 캐시 키가 `None` vs `"base"`로 이원화될 위험이 있음 | 백엔드·프론트 계약 단순화, `cache.py` 키 일관성 유지 |
| **DEC-002** | `AnthropicLlmClient` HTTP 클라이언트 계층 | 이미 설치된 `httpx.AsyncClient`로 Messages API 직접 호출 (`transport` 주입 지원) | 공식 `anthropic` Python SDK 신규 의존성 추가는 `pyproject.toml`/오프라인 환경 부담이 크고, `httpx.MockTransport` 기반 결정적 테스트가 더 깔끔함 | 런타임 의존성 `0`개 추가, 타임아웃·헤더·JSON 계약을 직접 통제 |
| **DEC-003** | 입력 토큰 `5,000` 컷 트리밍 전략 | 우선순위 기반 보존: ① 시스템 프롬프트·질문·`OVERRIDE`/`RULING` -> ② `ANCHOR` -> ③ `PRIMARY`/`CHUNK` -> ④ `recent_history`(최신 턴 우선, 넘치면 구버전 턴부터 절삭) | 앞부분/뒷부분 단순 문자열 자르기는 `OVERRIDE` 예외 규칙을 잘라내어 Judge 실패 및 오답을 유발함 | `qa_judge` 예외 커버리지 유지 + 비ASCII 한글 보수적 계수(`1.25x`)로 5,000토큰 상한 절대 준수 |
| **DEC-004** | LLM 응답 구조 vs Judge 근거 검증 결합 | LLM은 `{"mechanics", "delta", "used_node_ids"}` JSON만 생성하고, `anchor`·`citations`·조건 태그·`Anchor -> Mechanics -> Delta` 마크다운 직렬화는 `retriever`의 결정적 헬퍼를 재사용 | LLM에게 최종 마크다운과 페이지 인용 전체를 자유 생성시키면 없는 페이지 번호 환각·순서 역전·`used_node_ids` 누락이 잦음 | `"used_node_ids"`가 JSON에 명시되면 그대로 `JudgeValidator`에 전달해 누락 시 `Sonnet` 1회 에스컬레이션 트리거, 미명시 자유 텍스트 fallback만 context IDs 보완 |
| **DEC-005** | `TrackCell` 비가독 숫자 방어 계층 | `TrackCell` Pydantic `@model_validator`에서 `not self.readable and self.value is not None` 시 `ValueError` 발생 + `fill_sequential_values()`의 미판독 칸 자동 채우기 제거 | 프론트엔드 UI에서만 `?`로 가리면 API/DB/JSON 파일에 추측 값이 오염되어 재사용 시 거짓 규칙 노출 위험 | 데이터 생성(Ingestion)·검증·저장 전 계층에서 `"모르면 추측 금지"` 스펙 원천 봉쇄 |
| **DEC-006** | `LlmUsageLogger` 저장 위치 (Phase 2 -> Phase 3 이행) | Phase 2에서는 `settings.queue_dir / "llm_usage.jsonl"` append-only 원장 + `sink` 콜백 훅 우선 구현 | Phase 3 DB 마이그레이션(`llm_usage_logs` 테이블) 전까지 Postgres 미연결 환경에서도 토큰/KRW 단가 측정 및 단위 테스트 가능 | Phase 3에서 `sink` 또는 리포지토리에 `llm_usage_logs` DB 적재만 바로 연결 가능 (`data/queue/`는 `.gitignore` 대상) |
