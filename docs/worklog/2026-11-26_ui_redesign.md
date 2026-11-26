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
| **DEC-011** | `01 홈`에서 대형 업로드 CTA 제거 및 검색 중심 단일 동선 | 캔버스 `Main.dc.html`의 56px 노란 "룰북 PDF 올리기" 버튼 대신 스펙 우선 원칙에 따라 검색창 + 보조 텍스트 링크만 배치 | 56px CTA를 두면 검색 없이 업로드로 빠져 이미 구축된 게임 중복 업로드와 비용이 증가함 | `entry_flow_search_first.md` / `implementation_handoff.md` 스펙 1번 우선 준수 |
| **DEC-012** | 클라이언트 검색 엔진에 LLM/백엔드 왕복 배제 | 카탈로그 `names[]` + 초성/자모 분해 + 악센트/가나 정규화 + Damerau-Levenshtein을 브라우저 메모리(`search.ts`)에서 `<10ms` 실행 | 매 키 입력마다 API나 LLM을 호출하면 100ms 응답 제한을 넘기고 서버 부하/비용을 유발함 | `<=100ms` 즉각 반응 및 오프라인 검색 보장 |
| **DEC-013** | 업로드 확인/대기 UI에서 기존 `HomeHero`·`CatalogBrowser` 제거 | `/` 페이지에서 기존 그리드 카탈로그·영구 드롭존을 제거하고 모달 시트(`UploadSheet` `17`) + 전체 화면 대기(`ProcessingView` `03`)로 통합 | 구 카탈로그 그리드와 병존 시 검색-우선 UX 및 모바일 뷰포트(`390px`) 밀도가 무너짐 | Phase 7 E2E에서 새 검색-우선 플로우로 셀렉터 갱신 예정 |
| **DEC-014** | `track-math.ts` 순수 로직 분리 | `TrackKit.tsx`에서 `formatTrackCellDisplay`/`layoutTrackStrip` 순수 함수를 `frontend/src/lib/track-math.ts`로 분리 | Node.js 네이티브 `--test` TS 스트리퍼는 `.tsx` JSX 임포트를 직접 실행하지 못함 | 브라우저 JSX와 Node 단위 테스트 양쪽에서 동일 불변식 검증 가능 |
| **DEC-015** | `PreStartSheet` 직접 링크 우회(`?skip_gate=1`) 허용 + 기본 진입 게이트 유지 | `/games/[slug]` 기본 진입 시 `04` 선택 게이트를 표시하되 `?skip_gate=1` 또는 `session.preStartDone` 시 가이드 직행 | 항상 게이트를 건너뛰면 확장/인원/모드 선택 스펙이 무력화되고, 우회 경로가 없으면 딥링크·공유 URL이 불편함 | 일반 검색 진입은 `04` 흐름 준수, 딥링크/재진입 편의 확보 |
| **DEC-016** | `GuideSessionStore` per-game 불변 상태 관리 | `SlideViewer`와 `QaDrawer`의 `useState`를 제거하고 `GuideSessionProvider`가 `game_id`별 `activeStepId`, `qaTurns`, `isLandscapeFullscreen`을 보관 | 컴포넌트 로컬 `useState`에 두면 세로↔가로 전체화면 전환 또는 조건부 마운트 시 스텝·Q&A 이력이 초기화됨 | 세로↔가로 전환 및 Q&A 드로어 열기/닫기 시 상태 100% 유지 |
| **DEC-017** | `normalizeSearchText()` NFD→NFC 재결합 및 NFKC/NFD 자모 복원 | `NFD` 액센트 제거 직후 `.normalize("NFC")`로 한글 완성형 음절을 복원하고, standalone `\u1100-\u1112`/`\u1161-\u1175`를 호환 자모(`CHOSUNG`/`JUNGSUNG`)로 매핑 + `!qCompact \|\| !cCompact` 가드 추가 | `NFKC`가 호환 자모 `"ㅅㅍㄹㄷ"`를 `\u1109..`로 변환하고 `NFD`가 한글을 풀면서 `foldCompact`가 한국어·초성을 모두 `""`로 소거해 전 게임 동일 점수(1000) 또는 초성 0건 버그 발생 | 한글(`가이아`), 초성(`ㅅㅍㄹㄷ`), 프랑스어(`Orléans`) 동시 검색 100% 정확도 확보 |
| **DEC-018** | 로컬 개발용 계정 전환 버튼 SSR 하이드레이션 분리 | `/login`, `/mypage`, `/support`의 `isLocalHost` 판정을 초기 `useState(false)` + `useEffect` 내부 `window.location.hostname` 검사로 분리 | 렌더 중 `typeof window !== "undefined"` 분기만 쓰면 SSR(`false`)과 CSR(`localhost` `true`) 간 React 하이드레이션 불일치 경고 발생 | 프로덕션(`non-localhost`) 노출 차단과 SSR 무결성 동시 만족 |
