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
- **커밋**: `fef8401` (`feat/ui-redesign`).

### [2026-11-26] Phase 3 — Auth(Google OAuth+손님) · KST 원자적 쿼터 · `/api/v1/me` · 동기 캐시 분기 · 우선순위 큐 (`완료`)
- **변경/추가 파일**:
  - `backend/app/schemas/auth.py`, `backend/app/schemas/__init__.py`, `frontend/src/types/auth.ts`: `AccountTier`, `UserProfile`, `AdPolicy`, `QuotaSnapshot`, `MeResponse`, `QuotaReservation`, `PlayedGamesSyncRequest`, `SearchMissRequest` 정의 및 동기화.
  - `backend/app/schemas/qa.py`, `backend/app/schemas/recipe.py`, `frontend/src/types/qa.ts`, `frontend/src/types/recipe.ts`: `AskQuestionResponse.answer`, `DuplicateCandidate`, `RulebookUploadResponse.duplicate_confirm`, `RulebookJobStatusResponse.queue_position`/`estimated_wait_minutes` 추가.
  - `backend/app/core/config.py`, `deploy/cloudflared/config.example.yml`: `ads_enabled=False`, Google OAuth/HMAC 세션 시크릿 설정 및 프로덕션 기본 시크릿 거부 validator 추가, Cloudflared `^/api/v1/admin/` 404 차단 추가.
  - `docker/postgres/init.sql`, `backend/app/graph/base.py`, `backend/app/graph/postgres_repo.py`: `semantic_cache` 조건 컬럼(`edition`, `expansion_ids`, `density_mode`, `locale`) + 단건 `get_semantic_cache_record(cache_id)` 추가, `users`, `daily_quotas`, `quota_reservations`, `user_played_games`, `llm_usage_logs`, `search_miss_logs` DDL 추가.
  - `backend/app/core/accounts.py`: `AccountStore` 추상화 + `InMemoryAccountStore` / `PostgresAccountStore` 구현 (KST 자정 기준 일일 한도 `guest: 0/0`, `member: 5/3`, `supporter_1: 25/5`, `supporter_2: 40/10`, 원자적 예약/커밋/날짜 고정 환불, HMAC-SHA256 쿠키 토큰).
  - `backend/app/api/routes_auth.py`, `backend/app/api/dependencies.py`, `backend/app/main.py`: `/api/v1/me`, `/api/v1/auth/google/*`, `/api/v1/auth/dev-login`(production 404), `/api/v1/auth/logout`, `/api/v1/me/played-games`, `/api/v1/search/miss` 등록 및 재시작 시 calibrated 업로드 자동 복구(`restore_calibrated_uploads_sync`).
  - `backend/app/api/routes_qa.py`, `backend/app/api/routes_internal.py`, `backend/app/agent/watcher.py`, `backend/app/agent/cache.py`, `backend/app/feedback/promote_cache.py`: `POST /api/v1/qa/ask` 동기 캐시 히트 선행 분기(손님 허용, 0차감), 캐시 미스 시 `401 login_required` / `429 daily_quota_exceeded`, 실패·Judge 불합격 시 `/fail` 콜백 환불, `promote_cache.py` 정규화 키 일치.
  - `backend/app/api/routes_rulebooks.py`: PyMuPDF 앞 1~2페이지 텍스트+파일명+제목 힌트 기반 선제 중복 판별(`duplicate_confirm`, 토큰/쿼터 0소모, `X-Allow-Duplicate: true` 우회), 후원2 우선순위(`priority DESC, created_at ASC`) 큐 적재 및 `queue_position`/`estimated_wait_minutes` 계산.
  - `backend/tests/test_auth_and_quotas.py`, `backend/tests/test_queue_and_streaming_e2e.py`: 티어/광고/손님 캐시 vs 미스, 8동시 요청 경합, KST 자정 경계 환불 멱등성, 중복 확인->우회->우선순위 큐->재시작 복구 테스트 추가.
- **검증 결과 (2026-11-26 최신 실행)**:
  - 백엔드: `make lint && uv run python backend/scripts/audit_checks.py && uv run pytest -v` -> **63 passed, 3 skipped** (PostgreSQL 통합 테스트 3건 skip).
  - 프론트엔드: `cd frontend && pnpm lint && pnpm typecheck && pnpm test && pnpm build` -> lint 0 error, typecheck 0 error, **10/10 pass**, `next build` 성공.
- **커밋**: `d534071` (`feat/ui-redesign`).

### [2026-11-26] Phase 4 — 검색 우선 홈(`01/02`) · 다국어/초성·자모 검색 · 중복 확인(`17`) · `03` 5분 ETA (`완료`)
- **변경/추가 파일**:
  - `data/recipes/*.json`: 6개 파일럿 게임(`splendor`, `century_spice_road`, `orleans`, `quacks_of_quedlinburg`, `gaia_project`, `age_of_innovation`)에 `edition="base"`, 다국어/오타/일본어 포함 `names[]`, 출판사·BGG 공식 링크 `rulebook_sources[]` 적재.
  - `frontend/src/lib/search.ts`, `frontend/tests/search.test.ts`: NFKC/악센트 제거/가나 통일/한글 초성(`ㅅㅍㄹㄷ`)·자모 분해(`스ㅍ`)·제한적 Damerau-Levenshtein 오타 보정 검색 엔진(LLM 0호출, 최대 5건, 하이라이트 인덱스) 구현 및 테스트.
  - `frontend/src/lib/api.ts`, `frontend/src/context/AssistantContext.tsx`, `frontend/src/lib/messages.ts`, `frontend/src/app/globals.css`: `ApiError` 및 `credentials: "include"` 적용, `fetchMe`/`devLogin`/`logout`/`logSearchMiss`/`me`/판본·확장 상태 추가, `01/02/17/03` 전 UI 문구 `messages.ts` (`ko`/`en`) 사전 등록.
  - `frontend/src/components/SearchFirstHome.tsx`, `frontend/src/components/RulebookUploadEntry.tsx`, `frontend/src/app/page.tsx`: 홈(`01`) 56px 업로드 버튼 제거 후 검색창 1개 + 보조 링크 구성, 검색 결과(`02`) 0건 시 힌트 자동 채움 업로드 & "룰북 찾는 곳" 링크 + `search/miss` 기록, 업로드 시트·중복 확인(`17`: 즉시 열기 vs 다른 판본/새로 만들기)·전용 대기 뷰(`03`: 대기열 `N번째 · 약 N×5분`, 광고 및 개발자 내부 상태 비노출) 구현. 기존 `HomeHero.tsx`, `CatalogBrowser.tsx` 제거.
- **검증 결과 (2026-11-26 최신 실행)**:
  - 백엔드 레시피: `uv run pytest backend/tests/test_recipes_and_ontology.py -v` -> **9 passed**.
  - 프론트엔드: `cd frontend && pnpm lint && pnpm typecheck && pnpm test && pnpm build` -> lint 0 error, typecheck 0 error, 단위 테스트 **11/11 pass**, `next build` 성공.
- **커밋**: `2ff0ece` (`feat(frontend): search-first home (01/02), multilingual chosung search, duplicate confirm (17), and 5m wait view (03)`).

### [2026-11-26] Phase 5 & Phase 6 — 시작 전 선택(`04`) · 단일 스토어(`GuideSessionStore`) · `IconKit`/`TrackKit`/`CardAnatomy` · 가이드/Q&A 개편 (`완료`)
- **변경/추가 파일**:
  - `data/recipes/quacks_of_quedlinburg.json`, `splendor.json`, `orleans.json`: `expansions[]` 메타데이터(`herb_witches` `ready` 등) 추가 및 `GameRecipe` 검증 통과.
  - `frontend/src/components/PreStartSheet.tsx`, `frontend/src/components/Ads/AdSlots.tsx`: 시작 전 선택(`04`) 구현(미리보기 탭 제외, 확장 아코디언 + `기본+확장`/`바뀐 점만` 토글 + 5인 확장 동적 인원 + 모드 ID `'summary'` 통일 + `ADS_ENABLED=false` 기본 비노출 광고 스텁).
  - `frontend/src/context/GuideSessionStore.tsx`, `frontend/src/app/layout.tsx`: 세로 ↔ 가로 전체화면 및 Q&A 대화/챕터/스텝/비유 숨김 상태를 초기화 없이 보존하는 게임별 단일 상태 스토어 구축.
  - `frontend/src/lib/track-math.ts`, `frontend/src/components/CanvasOverlay/IconKit.tsx`, `TrackKit.tsx`, `CardAnatomy.tsx`, `TabletopStage.tsx`, `frontend/tests/track_and_icon_kit.test.ts`: 결정론적 기물 도식 렌더러(`IconKit`), 나선/순환/띠 트랙 언롤링(`TrackKit`, `readable=false` 시 `?` + `"룰북에서 직접 확인해 주세요"` 불변식), 구역 해부(`CardAnatomy`) 구현 및 단위 테스트 추가.
  - `frontend/src/components/SlideViewer/SlideViewer.tsx`, `BoardgameWorkspace.tsx`, `QaDrawer.tsx`: 6대 챕터 `#F2B33D` 진행 바, 전원 개방 가로 전체화면 모드(`GuideActionLand`), 비유 카드 유사도 `%`/개발자 `linked_node_ids` 제거 및 `[비유 숨기기]`/`[이 비유가 맞지 않아요]` 추가, Q&A 동기 캐시 히트 즉시 렌더링 + `edition`/`expansion_ids` 전달 + 조건 태그 + 남은 횟수 표시.
- **검증 결과 (2026-11-26 최신 실행)**:
  - 백엔드: `make lint && uv run python backend/scripts/audit_checks.py && uv run pytest -v` -> **63 passed, 3 skipped**.
  - 프론트엔드: `cd frontend && pnpm lint && pnpm typecheck && pnpm test && pnpm build` -> lint 0 error, typecheck 0 error, **12/12 pass**, `next build` 성공.
- **커밋**: `29594c7` (`feat: add Phase 5-6 pre-start selector, unified guide store, deterministic kits, and redesigned QA drawer`).

### [2026-11-26] Phase 7 — MyPage(`05/06`) · Support(`20`) · Login(`23`) · LimitGate(`24`) · Dev(`D1~D3`) · NFD 한글 검색 수정 & 격리 E2E (`완료`)
- **변경/추가 파일**:
  - `frontend/src/app/mypage/page.tsx` (`05`), `frontend/src/app/mypage/played/page.tsx` & `frontend/src/components/MyPlayedClient.tsx` (`06`: `"마스터"`/`"해봄"` 2단 탭, BGG/BGStats 가져오기 통합), `frontend/src/app/support/page.tsx` (`20`), `frontend/src/app/login/page.tsx` (`23`), `frontend/src/app/limit-gate/page.tsx` (`24`, 미리보기 탭 제외), `frontend/src/app/dev/page.tsx` (`D1~D3`).
  - `frontend/src/lib/search.ts`, `frontend/tests/search.test.ts`: `normalizeSearchText()`에서 `NFD` 액센트 제거 후 `.normalize("NFC")` 재결합 + 단독 `NFKC`/`NFD` 선행·중성 자모(`\u1100-\u1112`, `\u1161-\u1175`)를 호환 자모(`CHOSUNG`/`JUNGSUNG`)로 복원하고, `scoreCandidate()`에 `qCompact`/`cCompact` 공백 조기 가드 추가 (한글 음절 분해 및 초성 검색 `0`건/전게임 오매칭 회귀 차단).
  - `frontend/e2e/assistant.spec.ts`: 개편된 검색-우선 홈(`01/02`, `"ㅅㅍㄹㄷ"` -> 스플렌더), `04` (`Quacks` 5인 확장·요약표 모드), `07~16` (`gaia-project` `혁신의 시대` 비유 · 가로 전체화면 · Q&A 턴 보존), 모바일 `390px` 가로 넘침/금지어(`"잘 앎"`, `"기본 인원"`) 회귀 검증으로 전면 개편.
  - `docs/architecture.md`, `docs/plans/ui_redesign_plan.md`: 신규 프론트엔드 라우트 및 Phase 7 완료 상태 동기화.
- **격리 E2E 검증 결과 (`localhost:3001`/`8001`, `/tmp/e2e-data`)**:
  - `cd frontend && PLAYWRIGHT_BASE_URL=http://localhost:3001 pnpm exec playwright test --reporter=list` -> **6 passed, 2 skipped, 0 failed** (11.3s; 모바일 프로젝트의 데스크톱 전용 2건은 의도적 skip).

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
| **DEC-007** | 서명된 HMAC-SHA256 무상태 세션 쿠키 vs DB 세션 테이블 | `AUTH_SESSION_SECRET` 서명 쿠키(`HttpOnly`, `SameSite=Lax`)에 `uid`+`exp` 저장 + DB `users` 조회 | 별도 `sessions` 테이블 매 요청 쓰기는 로컬/테스트 I/O와 만료 정리 부담을 늘림 | 서버 재시작·스케일아웃에도 무상태 검증 가능하며, 쿠키 탈취·변조 시 상수시간 `hmac.compare_digest`로 거부 |
| **DEC-008** | 업로드 중복 확인 시 SHA-256 일치와 제목 유사 일치 분리 | `/api/v1/rulebooks/upload`는 `pdf_sha256` 완전 일치만 즉시 `cache_hit=True`로 통과시키고, 파일명/제목/앞페이지 텍스트 매칭은 `status="duplicate_confirm"` 반환 | `title_hint` 일치를 `cache_hit=True`로 바로 처리하면 다른 판본·확장 PDF 업로드 시 스펙 §2.5(`17`)의 판본·새로만들기 선택 경로가 막힘 | 동일 파일은 0초 재사용, 다른 판본/새 파일만 확인 UI(`17`) + `X-Allow-Duplicate: true` 우회 보장 |
| **DEC-009** | Postgres 동적 컬럼 f-string 제거 | `PostgresAccountStore`의 `qa_used`/`upload_used` 업데이트를 `if kind == "qa": ... else: ...` 명시적 리터럴 SQL 분기로 작성 | `f"SET {col} = ..."` 형태는 화이트리스트여도 Bandit `S608` 정적 감사를 유발하고 유지보수 시 실수 여지가 있음 | Audit Finding `0` 유지 및 SQL 인젝션 가능성 원천 차단 |
| **DEC-010** | 기존 E2E 테스트의 인증 처리 방식 | 비인증 `POST /api/v1/qa/ask`(미스)와 `/upload`는 `401 login_required`로 fail-closed 유지하고, 기존 E2E 테스트가 `/api/v1/auth/dev-login`(`production`에서는 `404`)으로 로그인하도록 테스트를 갱신 | `app_env="test"`일 때 인증을 우회하면 프로덕션 인증·쿼터 경계 버그를 테스트가 놓치게 됨 | 프로덕션 동일 보안 경계를 테스트에서도 그대로 검증 |
| **DEC-011** | `01 홈`에서 대형 업로드 CTA 제거 및 검색 중심 단일 동선 (**보류 — 사람 결정 대기**) | 캔버스 `Main.dc.html`의 56px 노란 "룰북 PDF 올리기" 버튼 대신 검색창 + 보조 텍스트 링크만 배치해 두었으나, 캔버스 메모(홈 원칙)와 상충하여 **보류(사람 결정 대기)** 상태로 전환 (`design_gap_20261126.md` 참조) | 56px CTA를 두면 검색 없이 업로드로 빠져 중복 업로드 위험이 있으나, 업로드 발견성 저하 우려도 있어 최종 결정 대기 | `entry_flow_search_first.md` vs `canvas_notes.md` 확정 전까지 현 UI 유지 |
| **DEC-012** | 클라이언트 검색 엔진에 LLM/백엔드 왕복 배제 | 카탈로그 `names[]` + 초성/자모 분해 + 악센트/가나 정규화 + Damerau-Levenshtein을 브라우저 메모리(`search.ts`)에서 `<10ms` 실행 | 매 키 입력마다 API나 LLM을 호출하면 100ms 응답 제한을 넘기고 서버 부하/비용을 유발함 | `<=100ms` 즉각 반응 및 오프라인 검색 보장 |
| **DEC-013** | 업로드 확인/대기 UI에서 기존 `HomeHero`·`CatalogBrowser` 제거 | `/` 페이지에서 기존 그리드 카탈로그·영구 드롭존을 제거하고 모달 시트(`UploadSheet` `17`) + 전체 화면 대기(`ProcessingView` `03`)로 통합 | 구 카탈로그 그리드와 병존 시 검색-우선 UX 및 모바일 뷰포트(`390px`) 밀도가 무너짐 | Phase 7 E2E에서 새 검색-우선 플로우로 셀렉터 갱신 예정 |
| **DEC-014** | `track-math.ts` 순수 로직 분리 | `TrackKit.tsx`에서 `formatTrackCellDisplay`/`layoutTrackStrip` 순수 함수를 `frontend/src/lib/track-math.ts`로 분리 | Node.js 네이티브 `--test` TS 스트리퍼는 `.tsx` JSX 임포트를 직접 실행하지 못함 | 브라우저 JSX와 Node 단위 테스트 양쪽에서 동일 불변식 검증 가능 |
| **DEC-015** | `PreStartSheet` 직접 링크 우회(`?skip_gate=1`) 허용 + 기본 진입 게이트 유지 | `/games/[slug]` 기본 진입 시 `04` 선택 게이트를 표시하되 `?skip_gate=1` 또는 `session.preStartDone` 시 가이드 직행 | 항상 게이트를 건너뛰면 확장/인원/모드 선택 스펙이 무력화되고, 우회 경로가 없으면 딥링크·공유 URL이 불편함 | 일반 검색 진입은 `04` 흐름 준수, 딥링크/재진입 편의 확보 |
| **DEC-016** | `GuideSessionStore` per-game 불변 상태 관리 | `SlideViewer`와 `QaDrawer`의 `useState`를 제거하고 `GuideSessionProvider`가 `game_id`별 `activeStepId`, `qaTurns`, `isLandscapeFullscreen`을 보관 | 컴포넌트 로컬 `useState`에 두면 세로↔가로 전체화면 전환 또는 조건부 마운트 시 스텝·Q&A 이력이 초기화됨 | 세로↔가로 전환 및 Q&A 드로어 열기/닫기 시 상태 100% 유지 |
| **DEC-017** | `normalizeSearchText()` NFD→NFC 재결합 및 NFKC/NFD 자모 복원 | `NFD` 액센트 제거 직후 `.normalize("NFC")`로 한글 완성형 음절을 복원하고, standalone `\u1100-\u1112`/`\u1161-\u1175`를 호환 자모(`CHOSUNG`/`JUNGSUNG`)로 매핑 + `!qCompact \|\| !cCompact` 가드 추가 | `NFKC`가 호환 자모 `"ㅅㅍㄹㄷ"`를 `\u1109..`로 변환하고 `NFD`가 한글을 풀면서 `foldCompact`가 한국어·초성을 모두 `""`로 소거해 전 게임 동일 점수(1000) 또는 초성 0건 버그 발생 | 한글(`가이아`), 초성(`ㅅㅍㄹㄷ`), 프랑스어(`Orléans`) 동시 검색 100% 정확도 확보 |
| **DEC-018** | 로컬 개발용 계정 전환 버튼 SSR 하이드레이션 분리 | `/login`, `/mypage`, `/support`의 `isLocalHost` 판정을 초기 `useState(false)` + `useEffect` 내부 `window.location.hostname` 검사로 분리 | 렌더 중 `typeof window !== "undefined"` 분기만 쓰면 SSR(`false`)과 CSR(`localhost` `true`) 간 React 하이드레이션 불일치 경고 발생 | 프로덕션(`non-localhost`) 노출 차단과 SSR 무결성 동시 만족 |
| **DEC-019** | Q&A 호스트 정합성 및 쿠키 설정 | `getApiBaseUrl()`이 브라우저 호스트명(`window.location.hostname`)을 동적으로 따르고, `Settings`에 `auth_session_cookie_domain`/`samesite` + 교차 도메인 `Origin` 검증 추가 | `localhost` ↔ `127.0.0.1` 교차 호출 시 `SameSite=Lax` 세션 쿠키 누락으로 로그인 직후에도 401/미차감 발생 | 동일 호스트 쿠키 유지 + 실서버 서브도메인(`app.<domain>`) 확장 가능 |
| **DEC-020** | 룰북 크롭 페이지 매칭 ±1 엄격화 및 임시 라벨·제목 줄·포함률(≥0.70) 차단 | `pdf_parser.py`에 헤더/푸터·제목 줄(`GAME COMPONENTS`/`SETUP` 등)·경고 박스 필터 추가, `spatial_ref.py` containment `>= 0.70` 병합, `recipe_scaffolder.py` 임시 라벨(`도표 #n`, `p.N 구성 요소 n`) 생성 중단 및 `weight=None` | 이름 없는 크롭에 임시 라벨을 붙이면 4~6장 무도표 슬라이드까지 크롭이 새고 "GAME COMPONENTS" 제목 줄이 통과함 | 이름 없는 크롭은 레시피 연결 제외, `verify_recipe_and_ontology`에서 임시 라벨·0.70 포함률 중복 오류로 차단 |
| **DEC-021** | 게임 모드(`modes`) 및 상태 변화(`mutations`) 1급 스키마 편입 | `GameModeSpec`, `ComponentMutation`, `amount_formula`를 Pydantic v2 및 TypeScript에 추가하고 프롬프트·파서·`SlideViewer` 수식 평가기(`evaluateAmountFormula`) 연결 | 1인 솔로/2인 대립/3~5인 팀전 구분 및 인원별 토큰 개수 공식이 텍스트에만 묻혀 UI에서 계산·필터되지 않음 | `PreStartSheet` 모드 배지 및 슬라이드 기물 조작 뱃지 동적 계산 |
| **DEC-022** | 1페이지 테이블 Fit-All 카메라 + 고품질 Canvas IconKit | Step 0(`activeIndex === 0`)에서 `computeFitAllCamera`로 모든 좌석/배치물 100% 수용, 자동 줌 상한 `2.2` 캡, `drawCanvasIconKit()` 벡터 아이콘 렌더 및 `"검수 필요"` 참조 비노출 | 초기 카메라 과도 확대(`zoom=2.0`)로 주변 좌석·공급처가 잘리고 텍스트 크롭이 보드 위에 억지로 얹힘 | 데스크톱·모바일 첫 장면 한눈에 조망 가능 및 전 파일럿 게임 비클리핑 단위 검증 통과 |
| **DEC-023** | 가이드 상단 크롬 슬림화 및 챕터별 기본 뷰 규칙 (`F-5` 확정) | `SlideViewer` 상단 중복 바 제거 및 단일 요약 칩 유지. 기본 뷰: **1장(`overview`)/무기물 스텝 = `"실물 보기"`**, **2장(`setup`) = `"테이블"`(누적 배치)**, **3~6장 = `"테이블"` + `mutations` 애니메이션**(실물 크롭은 `"실물 보기"` 토글/근거 칩으로 열람) | 3~6장에서 크롭이 있을 때 실물 보기를 기본으로 두면 캔버스 메모의 "행동 애니메이션은 항상 아이콘으로" 원칙과 어긋남 | 1장 개요/무기물 스텝의 빈 테이블 방지 + 2~6장 테이블/애니메이션 일관성 확립 |
| **DEC-024** | BGG/BG Stats 해본 게임 분리 임포트 & 게스트 Q&A 비오류 전환 | `csv-import.ts`가 카탈로그 외 게임도 `in_catalog: false`로 보관하고 확장 포함 옵션·제외 사유 집계, `MyPlayedClient`는 활성 탭 항목만 표시 + 카탈로그 검색 추가; `QaDrawer`는 게스트 질문 버블 보존 및 중립 로그인 카드 표시 | 카탈로그 6종 외 모든 게임이 폐기되고 미등록 게임까지 목록이 뒤덮였으며, 게스트 추천 질문 클릭 시 빨간 오류 박스로 즉시 401 노출 | 개인 라이브러리 완전 보존 + 차분한 게스트 캐시/로그인 유도 UX 확립 |
| **DEC-025** | API Q&A 단일 호출 무에스컬레이션 + 서브에이전트 `review` 60초 1회 보류 | `AnthropicLlmClient`는 Q&A 실패 시 재시도/Sonnet 에스컬레이션 없이 단일 호출 후 즉시 실패 처리해 쿼터 환불(`DEC-004`에서 전환). 반대로 개발용 `subagent_qa_helper.py`만 Judge 실패 시 `processing/{qid}.review.json`에 `60초` 1회 재작성 대기(`review`) 후 미제출/재실패 시 최종 실패+환불 | API 모드 Q&A에서 Sonnet 에스컬레이션은 토큰·비용을 급증시킴; 반면 서브에이전트 수동 작성에서는 단발 JSON 오기입 1회를 구제할 수 있음 | 프로덕션 Q&A 원가 상한 보호 + 서브에이전트 1회 교정 기회 제공 |
| **DEC-026** | §2-1/§2-2 A2UI 구성물·결론 우선 계약 및 E2E `DATA_DIR` 격리 | `GameRecipe.components[]` + `SlideStep.mutations[place]`로 크롭 유무와 무관한 누적 테이블 렌더링, `StructuredAnswer.conclusion` / `other_count_notes` 필수 결론 렌더링; 격리 E2E는 `QUEUE_DIR`(Pydantic 미지원) 대신 `DATA_DIR` 전체를 `/tmp/e2e-data-*`로 분리 | `overlay_refs` 크롭에만 의존하면 크롭 누락 게임(예: World Order 1~23스텝)의 테이블이 비고, `QUEUE_DIR`만 넘기면 `data/queue/inbox`가 E2E 질문으로 오염됨 | 크롭 없는 23스텝 4인 세팅도 완벽히 그려지며 공유 큐(`data/queue/inbox`) 무오염 유지 |

---

## 3. 1차·2차 QA 반영 및 검증 로그 (2026-11-26 ~ 2026-11-27)

### 3-1. 1차 문서 이월·반영 대조표 (`F-1` 보완)
| 출처 | 항목 | 상태 | 주요 파일 | 검증 테스트 |
|---|---|---|---|---|
| `qa_feedback` | P0-1 크롭 매칭 / P0-2 줌 / P0-4 대체 컴포넌트 | 완료 (3차 P0-2·P1-7 통합) | `tabletop-scene.ts`, `spatial_ref.py`, `pdf_parser.py` | `test_ingestion_and_cache.py`, `tabletop_fit_all.test.ts` |
| `qa_feedback` | P1-1 가이드 구조 / P1-3 CSV 가져오기 / P1-5 추천 캐시 | 완료 (상단 슬림화, BGG `in_catalog`, 게스트 캐시 카드) | `SlideViewer.tsx`, `csv-import.ts`, `MyPlayedClient.tsx`, `QaDrawer.tsx` | `tabletop_fit_all.test.ts`, `assistant.spec.ts` |
| `design_gap` | A-1~A-4 (07 구조, 가로 자동전환, 12/24 시트, 홈 언어토글 제거) | 완료 | `SlideViewer.tsx`, `QaDrawer.tsx`, `SearchFirstHome.tsx` | `assistant.spec.ts` |
| `design_gap` | B (05 이어서 보기, 06 배지, 플레이 시간) / DEC-011 홈 업로드 | B 완료 / **DEC-011 보류(사람 결정 대기)** | `mypage/page.tsx`, `PreStartSheet.tsx`, `SearchFirstHome.tsx` | `assistant.spec.ts` |
| `fix_request` | P1-1 배포 쿠키 / P2 e2e 격리 | 완료 (`AUTH_SESSION_COOKIE_*`, `DATA_DIR` 격리) | `backend/app/core/config.py`, `deploy/README.md`, `run_e2e_isolated.zsh` | `test_auth_and_quotas.py`, `assistant.spec.ts` |

### 3-2. 3차 작업 지시서 반영 내역 (`§5-2` 보안 + `P0`~`P2` 코드·데이터·UI)
- **§5-2 선행 보안 수정 (`S-1`, `S-2`, `S-8`)**:
  - `S-1`: `routes_rulebooks.py` `DELETE /api/v1/rulebooks/{game_id}` 에 `AuthenticatedUserDep` + 업로더 본인/관리자(`_is_admin_user`) 검증 적용(미인증 401, 타인 403), `GET /jobs` 소유자 필터링 및 비관리자 내부 오류/턴 로그 마스킹.
  - `S-2`: `api.ts` `X-Rulebook-Filename`·`X-Title-Hint` `encodeURIComponent` 인코딩 + `credentials: "include"` 보완, `routes_rulebooks.py` `unquote` 디코딩으로 한글 파일명·제목 업로드 100% 통과.
  - `S-8`: `schemas/qa.py`·`SlideViewer.tsx`·`tabletop-scene.ts` Ruff/TSC 기준선 0건 정리 및 `docs/architecture.md` 한도 수치(`10/1 · 25/1 · 40/3`) 동기화.
- **프롬프트 버전 (Claude 반영분, 직접 수정 없음)**: `qa_anchor_answer.yaml` **1.5**, `ingest_glossary.yaml` **1.3**, `ingest_catalog.yaml` **1.3**, `ingest_ontology.yaml` **1.2**, `ingest_recipe.yaml` **1.4**.
- **§2 스키마 & 백엔드 구현 (`P0-1`, `P0-4`, `P0-6`, `P1-1`, `P1-7`, `P1-8`)**:
  - `§2-1/2-2/2-3` 100% 일치 확정: `GameComponentSpec` (`GameRecipe.components[]`), `ComponentMutation` (`target_component_id`, `target_label=""` + `_require_target_identity`), `StructuredAnswer` (`conclusion`, `other_count_notes`, optional `mechanics`), `SlideStep.mode_ids`, `GameRecipe/GameOntologyBundle.review_notes[]`, `GameRecipe.coverage[]`, `weight` optional, `GlossaryTerm.category` `"faction"` 추가.
  - `data/recipes/*.json` 6개 커레이션 레시피 전체에 `components[]`·2장 `place` 변이 보강 및 미연결 Ruling 4건 연결 완료(`verify_recipe_and_ontology` 오류 0, 경고 0).
  - `pdf_parser.py` / `spatial_ref.py` / `recipe_scaffolder.py` / `run_pipeline.py`: 섹션 제목 배너 제외, 포함률 `>= 0.70` 중복 병합·검증, 임시 크롭 라벨 생성·검증 차단, `unlinked_exception_rule`/`SetupStep`/`GameMechanic`/`Ruling`·`modes` 정합성 오류화.
  - `ingestion/llm_ingest.py` (`P1-8`): API 키 설정 시 Stage 1~4 + Stage 2 SoM PNG 이미지 Vision 호출 및 토큰 단가 로깅 연결.
  - `retriever.py`, `judge.py`, `cache.py`, `llm_client.py`, `subagent_qa_helper.py`: `### 정석 동작` 고정 제목 제거, `empty_conclusion` 판정, 서브에이전트 `review` 상태 60초 1회 재작성 대기 후 만료/재실패 시 환불.
  - `routes_rulebooks.py` (`P0-4`, `P2-3`): `QUOTA_EXCEEDED`/`INVALID_FILE`(암호·손상·무텍스트·초과)/`SYSTEM_ERROR` 구조화 오류 + 실패 시 쿼터 미차감/환불, `awaiting_subagent` vs `calibrating` 진행률 일치화.
- **프론트엔드 UX 구현 (`P0-2`, `P0-4`, `P0-5`, `P1-1`, `P1-4`, `P1-5`, `P1-6`, `P2-1`, `P2-2`, `P2-3`)**:
  - `tabletop-scene.ts`, `TabletopStage.tsx`, `PdfCanvasOverlay.tsx`, `SlideViewer.tsx`, `BoardgameWorkspace.tsx`: `components[]`+`place` 누적 테이블 렌더러, 1장/무기물 `"실물 보기"` 기본, 2×2 균등 캡션 그리드, 390px 상단 `"나가기"`·진행표시 및 여백 축소.
  - `RulebookUploadEntry.tsx`: 0회 선차단(파일 피커 열기 전) + 3분기 오류 시트(`QUOTA_EXCEEDED`/`INVALID_FILE`/`SYSTEM_ERROR`).
  - `QaDrawer.tsx`: 딤 배경, `max-h-[82dvh]` 내부 스크롤, 첫 질문 후 추천 칩 숨김, `"1회 사용 예정"` / `"답을 만들지 못했어요 · 횟수 미차감"` / `"저장된 답 · 미차감"`, `"룰북 n쪽"` 클릭 시 실물 보기 점프.
  - `mypage/page.tsx`, `limit-gate/page.tsx`: 프로필 아래 질문/업로드 2개 게이지, ` (member)` 제거, 상태 배지 통일(`대기열 N번째` vs `만드는 중 N%`), 후원자 `"후원 관리"`, `/limit-gate?kind=qa|upload` 단일 초과 항목 표시.
- **공유 큐 정리 및 격리 E2E 검증 (`F-7`)**:
  - 기존 잔여 E2E 테스트 질문 9건(`data/queue/inbox/`) 삭제 완료.
  - 백엔드 전체(Postgres 포함): `make lint && uv run python backend/scripts/audit_checks.py && DATABASE_URL="postgresql://postgres:postgres@localhost:5432/boardgame" uv run pytest -v` -> **75 passed, 0 failed**.
  - 프론트엔드 정적/단위/빌드: `pnpm lint && pnpm typecheck && pnpm test && pnpm build` -> **16/16 pass**, `next build` 성공.
- **문서·커밋 정책**: `git commit` 미실행 (사용자 확인 후 진행).


### 3-3. 3차 지시서 §5-3 (`X-1 ~ X-6`) 후속 구현 반영 내역

`docs/specs/expansion_and_followup_design.md`(v0.2) 및 `docs/reviews/work_order_3rd_20261127.md` §5-3 항목(`X-1 ~ X-6`)을 전체 구현·검증했다.

| ID | 구현 범위 | 핵심 변경 내용 |
|---|---|---|
| `X-1` | Judge 탈락 미전송 + 환불 일일 상한 | `sanitize_answer_for_client` 로 Judge 탈락 시 SSE/HTTP(`stream`·`complete`·`get_answer`·`watcher`·`subagent_qa_helper`)에서 답변 본문·구조·출처 비노출 처리(D3 `review_queue/*.judge.json` 에만 원문 보관), `QA_JUDGE_FAIL_REFUND_DAILY_CAP`(기본 5) 기준 `refunded_judge` 일일 상한 적용 |
| `X-2` | 후속 질문 문맥 + `used_history` 캐시 | `/qa/ask` 에서 `recent_history` 유무와 무관하게 시맨틱 캐시 조회 수행, `StructuredAnswer.used_history` 도입(`llm_client` JSON 계약 및 `subagent_qa_helper` 포함), `used_history=True` 인 답변만 캐시 저장 제외 |
| `X-3` | `ExpansionPatch` 스키마·저장 구조 | `NormalizedBBox.pdf`(`"base" \| "expansion"`), `SlideStep.origin`, `ExpansionSummary.status`(`needs_rebase` 추가)·`kind`·`player_counts_added`, `ExpansionPatch`/`PatchOp`(`insert`/`replace`/`remove`)/`ExpansionChangeSummaryItem`/`ExpansionOntologyDelta`/`ExpansionReviewNote` Pydantic v2 + TS 타입 동기화 및 `data/expansions/{base_game_id}/{expansion_id}.json` 저장 경로 추가 |
| `X-4` | 결정론적 확장 머저 + API | `backend/app/ingestion/expansion_merger.py` (`merge_expansions`, 충돌/의존성/스텝 누락 `needs_rebase` 판정 + `verify_recipe_and_ontology` 재검증), `RecipeCatalog` 패치 로딩·저장, `GET /api/v1/games` 실시간 상태 반영 및 `GET /api/v1/recipes/{game_id}?expansions=...` 머지 서빙 |
| `X-5` | 04·가이드·Q&A 확장 연동 | `PreStartSheet` 단일 확장 토글 + `player_counts_added` 동적 인원 확장 + `프로모`/`준비 중` 배지 + 기보유 게임 기본 `"바뀐 점만"` 선택, `SlideViewer` `origin !== "base"` `"확장"` 배지 및 `change_summary` 순서 `"바뀐 점만"` 필터, `format_condition_labels` 확장명 표기(`4인 · 약초 마녀들 적용`) + 확장 온톨로지 컨텍스트 병합 |
| `X-6` | 확장 룰북 업로드 모드 | `17` 중복 확인 시트에서 기존 게임의 확장/프로모/개정판 선택(`X-Upload-Mode`/`X-Base-Game-Id`/`X-Expansion-Kind`), `IngestionLlmRunner.run_expansion_patch_stage`(`ingest_expansion_patch.yaml` 11개 입력 전달) + 드래프트 스캐폴드 및 승격 시 `data/expansions/{base}/{exp}.json` 저장·본판 `ready` 반영 |
- `DEC-027` (`2026-11-27`): 검색 결과 없음(`02`) 화면에서 기존 게임 메타데이터(`rulebook_sources[]`)를 끌어다 보여주던 `"룰북 찾는 곳"` 영역이 미등록 게임 검색 맥락과 맞지 않아 [SearchFirstHome.tsx](file:///Users/hyunho.jeong/개인/boardgame_rule/frontend/src/components/SearchFirstHome.tsx) UI 및 [entry_flow_search_first.md](file:///Users/hyunho.jeong/개인/boardgame_rule/docs/specs/entry_flow_search_first.md) §6·[ui_redesign_plan.md](file:///Users/hyunho.jeong/개인/boardgame_rule/docs/plans/ui_redesign_plan.md) 기획에서 제거.
