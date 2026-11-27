# 독립 리뷰 — feat/ui-redesign (2026-11-27)

- 대상: 브랜치 `feat/ui-redesign` 디스크 상태(미커밋 변경 포함, HEAD=4f346c6)
- 기준 문서: `docs/specs/entry_flow_search_first.md` > `implementation_handoff.md` > `canvas_notes.md` > `docs/plans/ui_redesign_plan.md` > 디자인 캔버스 zip
- 방식: 읽기 전용. 코드/데이터/설정 수정 없음.

**Progress:** 완료 (A · B · C · 기존 리뷰 대조).

## 0. 검증 실행 결과 (2026-11-27, 디스크 상태 기준)

| 검사 | 결과 |
|---|---|
| `uv run pytest -q backend/tests` | **71 passed**, skip 0 (Postgres 통합 테스트도 실행됨) |
| `uv run ruff check backend` | **1 error** — `backend/app/schemas/qa.py:97` E501(107>100). handoff의 "`make lint` 통과" 기준 깨짐 |
| `pnpm exec tsc --noEmit` | **1 error** — `frontend/src/components/SlideViewer/SlideViewer.tsx:662` TS2345 (`string \| undefined` → `string`) |
| `pnpm exec eslint .` | 통과 |
| `pnpm test` | 15 passed |
| e2e (Playwright) | 실행 안 함 (서버 기동 금지 조건) |


## A. 계획 적합성 표

상태: ✅ 일치 · 🟡 부분 · 🔴 어긋남 · ⬜ 없음

| # | 영역 | 상태 | 근거 (file:line) | 스펙 |
|---|---|---|---|---|
| A1 | 홈 검색 우선 (01) | 🟡 | 검색창 1개 + 보조 텍스트 링크 `SearchFirstHome.tsx:115-146` ✅. 그러나 캔버스 메모의 "히어로 문구 제거"와 달리 h1 히어로 유지 `SearchFirstHome.tsx:109-113` | 스펙 2장, canvas_notes 홈 원칙 |
| A2 | 다국어 · 초성 · 자모 · 오타 검색 (02) | 🟡 | 정규화(NFKC·악센트·가나 통일) `search.ts:90-105`, 최대 5개 `SearchFirstHome.tsx:51`, 인기도 정렬 `search.ts:296-299` ✅. 빠진 것: 일치한 별칭 표시(`matchedText` 계산만 하고 안 씀 `search.ts:290` / `SearchFirstHome.tsx:193`), "이걸 찾으셨나요?" 후보 없음, 로마자 키 생성 없음(데이터 `names[]` 의존), 이름 종류 정렬에서 `official` 우대 없음 `search.ts:272`, 매칭 순서가 스펙(오타 → 초성)과 반대(초성 680 > 오타 450) `search.ts:219-246` | 3.2, 3.5 |
| A3 | 결과 없음 → 업로드 카드 · 룰북 찾는 곳 | 🟡 | 업로드 카드와 검색어 힌트 채움 `SearchFirstHome.tsx:226-241,273`, `RulebookUploadEntry.tsx:96-103` ✅. "룰북 찾는 곳"이 **이미 있는 다른 게임**의 링크 4개를 보여 줌 `SearchFirstHome.tsx:56-69` (검색한 게임과 무관). 검색 실패 기록 `routes_auth.py:343-360` ✅ | 2장, 3.4, 6장 |
| A4 | 업로드 · 중복 확인 (17) · 03 대기 화면 | 🟡 | SHA 일치 즉시 열기 `routes_rulebooks.py:249-268`, LLM 전 제목/앞쪽 텍스트 중복 후보 → `duplicate_confirm` `routes_rulebooks.py:270-291`, 우회 `X-Allow-Duplicate` ✅, 03 "N번째 · N×5분" `routes_rulebooks.py:510-533`, `RulebookUploadEntry.tsx:302-303` ✅. 어긋남: `/resolve`가 파일명·제목만 같아도 확인 없이 바로 엶 `routes_rulebooks.py:72-100`, `RulebookUploadEntry.tsx:196-206` (스펙은 "지문 일치만 바로"). "다른 판본"을 골라도 바뀐 점만이 아니라 전체 생성. **한글 파일명/힌트면 업로드 자체가 실패**(B1) | 2장, 7.5, 10장 |
| A5 | 등급 · 하루 한도 숫자 | ✅ | 회원 10/1, 후원1 25/1, 후원2 40/3, 손님 0/0 `config.py:58-63`, `accounts.py:32-51`; 서버 설정값 ✅; KST 자정 `accounts.py:81-91`; 원자적 증가 `accounts.py:692-715`. 단 `docs/architecture.md:15`는 `member 5/3, supporter_1 25/5, supporter_2 40/10`로 **문서가 틀림** | 7.1, 7.5, handoff 2 |
| A6 | 한도 차감 규칙 (세지 않는 것) | 🟡 | 캐시 적중 미차감(API 단) `routes_qa.py:80-90` ✅, 이미 있는 게임 미차감 ✅, 파이프라인 예외 환불 `routes_rulebooks.py:331-337` ✅. 어긋남: 업로드 **생성 실패 환불 경로 없음**(B4), judge 실패 답은 LLM을 불렀는데 환불(B3), 워커 측 캐시 적중은 커밋됨 `watcher.py:150-155` | 7.2, 7.5 |
| A7 | 분당 제한 5회 | ✅ | `config.py:39`, `routes_qa.py:42-46`, 업로드도 같은 값 `routes_rulebooks.py:216-220` | 7.2 |
| A8 | LLM 모델 · 토큰 상한 | 🟡 | Haiku 5.5 `config.py:48`, 입력 ≤5,000 / 출력 ≤1,500 (설정 상한 `le=`) `config.py:51-52`, Q&A 상위 모델 승격 없음 `llm_client.py:562-598` ✅. 단 입력 토큰은 **문자 수 추정치**로만 자름 `llm_client.py:42-48` (실제 토크나이저 · `count_tokens` 없음) → 상한 보장 아님(미검증) | 7.1, handoff 2 |
| A9 | 룰북 생성 비용 상한 · 승격 1단계 | ⬜ | `llm_ingest_*`, `llm_ingest_escalation_model` 설정만 있고 사용하는 코드 없음 (grep 0건). 생성은 여전히 `agy` CLI `backend/scripts/run_agy_ingest.py:176-213`. 상한 초과 → 사람 검수 대기열도 없음 | 7.5, 8.2, 8.3 |
| A10 | 토큰 사용 기록 | 🟡 | `llm_usage.jsonl` 기록 `llm_client.py:340-345` ✅. 그러나 `AccountStore.record_llm_usage`/`llm_usage_logs` 테이블은 **아무도 호출 안 함**(sink 미연결 `llm_client.py:379-382`), 사용자별 월 업로드 비용 화면 없음 | 8.5, 7.5 모니터링 |
| A11 | 질문 캐시 키 · 완전 일치 | ✅ | NFC + 공백 제거만 `cache.py:81-87`; 키 = 게임·판본·정렬된 확장·인원·밀도·언어·장면·질문 `cache.py:100-109`; 후속 질문 재사용 안 함 `cache.py:384`, `routes_qa.py:81` | 8.4, handoff 2 |
| A12 | 답변 흐름 · 조건 태그 · 남은 횟수 | 🟡 | 동기 캐시 → 손님 차단 → 예약 → 큐 `routes_qa.py:80-137` ✅, 조건 태그 `QaDrawer.tsx:364`, 남은 횟수 `QaDrawer.tsx:613-618` ✅. 단 프론트가 **매 질문에 `recent_history`를 보냄** `QaDrawer.tsx:212` → 세션 두 번째 질문부터 캐시 조회 자체를 건너뜀(B6). `/qa/cached`(24)는 밀도 조건 미필터 `cache.py:433-440` | 8.1, 8.4, 7.2 |
| A13 | 시작 전 선택 (04) | 🟡 | 인원 · 목적(setup/full/summary) · 확장 토글 UI ✅ `PreStartSheet.tsx`. 확장 **내용 합성 없음**: 스키마에 변경 목록 · 장면 출처 필드 없음 `schemas/recipe.py:293-299`, "바뀐 점만"은 `player_counts`/노드 id 문자열 포함으로 거르는 휴리스틱 `SlideViewer.tsx:98-108`, "확장" 배지 없음. 6개 게임 확장 모두 `pending`. 5인 해제가 `"herb_witches"` 하드코딩 `PreStartSheet.tsx:51-58`. 확장 업로드 버튼은 일반 업로드로 연결(확장 모드 표시 없음) | 4장, 5장 |
| A14 | 가이드 세로/가로 · 단일 스토어 | ✅ | `GuideSessionStore`로 상태 보존, 회전 시 자동 가로 `SlideViewer.tsx:221-230`, 상단 바 자동 숨김 `SlideViewer.tsx:239-242`, 가로 Q&A 패널 `BoardgameWorkspace.tsx:229` | canvas 가로, 10장 |
| A15 | 비교 자막 (09) | 🟡 | [비유 숨기기]/[이 비유가 맞지 않아요] 버튼 ✅. 그러나 "맞지 않아요"는 **로컬 상태만 바꾸고 서버(D3)로 안 보냄**, 화면엔 "신고됨" 표시 `SlideViewer.tsx:741-749` | 10장 (09) |
| A16 | 트랙 · 아이콘 키트 · 카드 구역 (18·21·22·13b) | 🟡 | `readable=false` 추측 금지 `schemas/recipe.py`(TrackCell validator), `TrackKit.tsx:54-113`, 칸 팝오버 ✅, 도식 전환 `CardAnatomy.tsx:95` ✅. 빠진 것: 숫자 호 화살표(+3) · 칸 눈금 · 카메라 추적 · 미니맵 없음(`TrackKit.tsx` grep 0건), 양면 토큰 뒤집기 미확인. **6개 게임 모두 `tracks`=0, `component_layouts`=0** → 실제 화면에 트랙/카드 구역이 한 번도 안 뜸 | 캔버스 트랙 원칙, 10장 |
| A17 | 광고 | 🟡 | `ADS_ENABLED` 끔이 기본 `config.py:66`, 후원자 끔 `accounts.py:104-108`, 배너 · 프리롤(15초/5초 건너뛰기/2시간) `AdSlots.tsx` ✅. 어긋남: `/me` 응답 형식이 스펙 9.2(`banner`, `preroll{max_seconds,…,fill_timeout_ms}`)와 다름 `schemas/auth.py:27-32` → 숫자가 클라이언트 하드코딩; 회원 쿨다운을 서버가 아닌 localStorage로만 `AdSlots.tsx:50-58`; 3초 미충전 시 건너뛰기 없음(지금은 가짜 15초 블록) | 9장 |
| A18 | 마이페이지 · 해본 게임 · 후원 · 로그인 · 한도 안내 | 🟡 | 등급 배지 · 남은 횟수 · 해본 게임 동기화 `routes_auth.py:322-340`, 후원 가격은 서버 `/tiers` 사용 ✅, 결제는 미연동(예상된 범위). 손님 → 가입 시 IndexedDB 이전(7.4) 확인 못함 | 7.4, 05/06/20/23/24 |
| A19 | 개발자 화면 (D1~D3) | 🔴 | `/dev` 페이지에 **접근 제한 없음** `frontend/src/app/dev/page.tsx:11-29` (누구나 열림, 데스크톱 전용도 아님). 백엔드 `/rulebooks/jobs`가 heartbeat · `last_events` 같은 내부 정보를 공개 API로 내보냄 `routes_rulebooks.py:749-781`. D3(판정 결과 · 피드백 큐), 비용 모니터링 없음 | canvas 개발자 모드 |
| A20 | 생성 파이프라인 (룰북 → 레시피/온톨로지) | 🟡 | 결정론적 Stage 0..6 + 검증 `run_pipeline.py:447`, 재시작 시 복원 `routes_rulebooks.py:536-576`, 우선순위 큐 `watcher.py:314-335` ✅. LLM 단계는 `agy` CLI(구독/개인 계정) — 스펙 8.2상 사용자 업로드에 쓰면 안 되는 경로. 실패 시 무한 재시도 가능성(B5) | 8.2, 8.3, 7.5 |
| A21 | 배포 · 보안 (prod 가드 · dev 경로) | 🟡 | 기본 `APP_ENV=production`, 기본 토큰 거부 `config.py:90-108`, dev 라우터는 local에서만 mount `main.py:93-95` + 의존성 가드 `routes_dev.py:13-19`, 터널이 internal/dev/admin/docs 차단 ✅. 구멍: **`DELETE /api/v1/rulebooks/{id}` 무인증 공개**(B2), OAuth `state` 미검증(B8), `GOOGLE_OAUTH_CLIENT_ID` 없으면 ID 토큰 aud 검사 생략(B7), `deploy/server.env.example`에 `AUTH_SESSION_SECRET`·Google·Anthropic 키 없음 → 예시대로 띄우면 기동 실패(B10) | handoff 4, deploy/README |
| A22 | 문구 사전 · 금지 항목 | ✅ | `messages.ts` ko/en, "마스터/해봄", 추천 · 기본 인원 설정 재도입 없음(grep 0건) | handoff 2 문구 |

**집계:** ✅ 6 · 🟡 14 · 🔴 1 · ⬜ 1 (22개 영역)

> 참고: 리뷰 도중(09:36 KST) `backend/app/agent/cache.py`, `llm_client.py`가 다른 작업으로 수정됨. 해당 파일 줄 번호는 몇 줄 어긋날 수 있음(함수 위치 기준으로 확인).

## B. 코드 리뷰 발견 사항

심각도: **H**(바로 고쳐야 함) · **M** · **L**. 검증: ✔ = 코드 경로를 끝까지 읽어 확인, ◐ = 그럴듯하지만 실행으로 확인 못함.

### B1 [H ✔] 한글 파일명 · 한글 게임 이름 힌트면 업로드가 브라우저에서 바로 실패
- 위치: `frontend/src/lib/api.ts:272` (`X-Rulebook-Filename`), `:278` (`X-Title-Hint`)
- HTTP 헤더 값은 ISO-8859-1만 허용. `fetch`가 `TypeError: Cannot convert argument to a ByteString`를 던짐(Node `new Headers({"X-Title-Hint":"스플렌더"})`로 재현).
- 시나리오: 사용자가 "스플렌더 확장" 검색 → 결과 없음 → 업로드 카드(검색어가 힌트로 자동 입력 `RulebookUploadEntry.tsx:96-103`) → PDF 선택 → "설명 만들기" → 요청이 서버에 가지도 않고 오류 문구. 파일명이 `스플렌더_룰북.pdf`여도 같음. 한국어 사용자 주 동선이 막힘.
- 고칠 방향: 헤더는 `encodeURIComponent` 후 서버에서 `unquote`, 또는 multipart/JSON 필드로 옮김.

### B2 [H ✔] `DELETE /api/v1/rulebooks/{game_id}` 무인증 · 외부 공개
- 위치: `backend/app/api/routes_rulebooks.py:800-842` (의존성 없음), 터널 설정 `deploy/cloudflared/config.example.yml`은 이 경로를 막지 않음
- 시나리오: 누구나 `GET /api/v1/rulebooks/jobs`(역시 공개, `:749`)로 업로드 게임 id 목록을 얻고 `DELETE`를 반복 → 회원이 올린 모든 게임의 레시피 · 온톨로지 노드 · 캐시 · 업로드 폴더가 지워짐. curated 파일만 보호됨(`:807`).
- 고칠 방향: admin/dev 전용으로 내리거나(`/api/v1/dev/` 또는 internal 토큰), 최소한 업로더 본인 + 관리자만.

### B3 [M ✔] judge 실패 답은 LLM 비용이 들었는데 횟수를 환불 → 하루 한도 우회
- 위치: `backend/app/agent/watcher.py:177-188` (실패 답도 outbox·스트림으로 사용자에게 전달 후 `/fail` 호출), `backend/app/api/routes_internal.py:48-53, 75-80`
- 시나리오: 숫자·근거가 컨텍스트에 없는 질문(judge가 떨어뜨리기 쉬운 질문)을 반복하면 매번 Haiku 호출 + 답 표시, 횟수는 0. 분당 5회 제한만 남아 계정당 하루 최대 7,200회 ≈ 12,600원(1.75원 기준) — 스펙 7.1 "한도만큼만 쓰게 해서 과다 사용을 막는다"는 전제가 깨짐.
- 스펙 공백: 7.2는 "새로 LLM을 호출한 질문만 센다"고만 하고 judge 실패를 정의하지 않음(C 참고). 스펙 문장대로면 차감이 맞음.

### B4 [M ✔] 업로드 생성 실패 시 업로드 횟수가 환불되지 않음
- 위치: 환불 엔드포인트 `routes_internal.py:121-133`는 있으나 호출하는 곳이 없음(`grep internal/rulebooks` → `complete`만: `watcher.py:434`, `scripts/subagent_ingest_helper.py:161`). 실패 경로 `watcher.py:404-430`은 상태만 `awaiting_subagent`로 되돌림.
- 시나리오: 회원(하루 1권)이 올린 룰북이 서브에이전트에서 실패 → 오늘 업로드 1/1 소진 상태로 남음. 스펙 7.5 · handoff "생성 실패는 세지 않음", 10장 "실패한 요청은 빼지 않아요" 문구와 반대.

### B5 [M ◐] 업로드 생성 실패 시 무한 재시도 루프 가능
- 위치: `watcher.py:404-415, 420-428` → `atomic_write_json`(`queue.py:41-53`, tmp 후 `os.replace`) → `_UploadsEventHandler.on_moved`가 `.job.json`을 다시 스케줄 `watcher.py:474-476`
- 시나리오: 실패 시 job을 `awaiting_subagent`로 다시 쓰는 것 자체가 파일 이동 이벤트를 만들어 같은 작업을 다시 실행. `_in_flight` 해제(`finally`)가 이벤트 도착보다 먼저면 백오프 · 횟수 제한 없이 반복(CLI/LLM 비용 계속 발생). 재시도 횟수 필드도 없음. 이벤트 타이밍 의존이라 실행으로 확인 못함.

### B6 [M ✔] 세션 두 번째 질문부터 캐시를 아예 안 봄
- 위치: `frontend/src/components/QaDrawer/QaDrawer.tsx:212` (`recent_history: qaHistory.slice(-4)` 항상 전송) + `backend/app/api/routes_qa.py:81`, `cache.py` `lookup()` 첫 줄(`if query.recent_history: return None`)
- 시나리오: 손님이 "자주 묻는 질문" 버튼으로 캐시된 질문 1개를 보고, 두 번째 캐시된 질문을 누르면 로그인 안내가 뜸. 회원은 같은 질문이 캐시에 있어도 매번 차감 · LLM 호출. 스펙 8.1의 "답변 은행 먼저" 효과가 첫 질문에만 남음.
- 고칠 방향: 독립 질문(FAQ 버튼, 장면 바뀜)에는 history를 비워 보내거나, "후속 질문" 판정을 명시.

### B7 [M ✔] Google ID 토큰의 audience 검사가 설정 누락 시 꺼짐
- 위치: `backend/app/api/routes_auth.py:91` (`if expected_client_id and …`), `:259-263` (`/auth/google/verify`는 client id가 없어도 id_token 경로를 받음)
- 시나리오: `GOOGLE_OAUTH_CLIENT_ID`가 비어 있으면(배포 예시 `deploy/server.env.example`에 이 키가 없음) **다른 앱용으로 발급된 피해자의 Google ID 토큰**으로 피해자 계정에 로그인 가능. 또 `email_verified`를 보지 않는데 `is_admin`은 email로 정함(`accounts.py:348`) — 지금 `is_admin`은 화면 메뉴만 바꾸므로 영향은 작음.
- 고칠 방향: client id 없으면 verify 엔드포인트 501, aud 항상 검사, `email_verified` 확인.

### B8 [M ✔] OAuth `state`를 만들고 검증하지 않음 (로그인 CSRF)
- 위치: `routes_auth.py:197-208`(state 생성, 저장 안 함), `:211-216`(callback이 state 파라미터를 받지도 않음)
- 시나리오: 공격자가 자기 계정의 `code`로 콜백 URL을 피해자에게 열게 하면 피해자가 공격자 계정으로 로그인 → 피해자의 해본 게임 동기화 · 업로드가 공격자 계정에 쌓임.

### B9 [M ✔] 같은 PDF를 다시 올리면 업로드 예약이 UNIQUE 충돌로 500
- 위치: `routes_rulebooks.py:293-300` (`resource_id=game_id`, game_id = 이름 + sha 앞 8자로 결정론적), `backend/app/graph/migrations.py:84-94` (`UNIQUE (kind, resource_id)`), `accounts.py:717-726`
- 시나리오 (Postgres): (a) 생성 실패로 환불된 뒤 같은 PDF 재업로드, (b) 아직 처리 중인(카탈로그에 없는) 같은 PDF를 다른 회원이 올림 → `INSERT quota_reservations`가 UniqueViolation → 500. (b)는 SHA 일치 검사가 카탈로그만 보기 때문(`:250-257`)에 생김. InMemory 저장소는 반대로 dict를 덮어써 첫 사용자의 예약이 사라짐(`accounts.py:397`). 또 `docker/postgres/init.sql:79-91`에는 UNIQUE가 없어 두 스키마가 서로 다름(init.sql로 만든 DB에선 충돌 대신 예약 2건 → 환불 시 한 명만 되돌려짐).
- 고칠 방향: resource_id를 업로드 요청마다 고유하게(job id), 처리 중 같은 SHA는 기존 job으로 연결.

### B10 [M ✔] 배포 예시대로 띄우면 API가 기동 실패
- 위치: `deploy/server.env.example` (`AUTH_SESSION_SECRET`, `GOOGLE_OAUTH_CLIENT_ID/SECRET`, `ANTHROPIC_API_KEY`, `ADS_ENABLED` 없음) vs `backend/app/core/config.py:101-107` (production에서 기본 세션 secret이면 예외)
- 영향: fail-closed라 보안상은 안전하지만, 문서대로 하면 기동 실패 · Google 로그인 없음 · LLM 없음(로컬 결정론 합성으로 폴백 `watcher.py:158-167`).

### B11 [L ✔] "이 비유가 맞지 않아요"가 서버로 안 감
- 위치: `frontend/src/components/SlideViewer/SlideViewer.tsx:741-749` — 로컬 `flaggedAnchorIds`만 갱신하고 "신고됨"을 표시. D3 대기열 · SIMILAR_TO 개선(스펙 10장)으로 이어지지 않음. 사용자에게 사실과 다른 피드백.

### B12 [L ✔] 개발자 화면 `/dev`가 공개
- 위치: `frontend/src/app/dev/page.tsx:11-29` (게이트 없음). `docs/architecture.md`의 "`/dev` (APP_ENV=local only)" 설명과 다름. 백엔드 `/rulebooks/jobs`도 공개라 업로드 제목 · 진행 이벤트가 누구에게나 보임.

### B13 [L ✔] 입력 5,000토큰 상한이 추정치 기반
- 위치: `llm_client.py` `estimate_tokens()`(한글 1.25/자, ASCII 4자/토큰) → `QaPromptBudgeter.build()` 마지막 자르기. 실제 토크나이저와 차이가 있으면 상한을 넘을 수 있고, 비용 근거(1.75원)가 흔들림. 측정(8.5) 전까지는 여유를 두거나 `count_tokens`로 검증 필요. 또 `call_messages()`가 모든 용도의 `max_tokens`를 `llm_qa_max_output_tokens`로 자름 → 나중에 생성 단계를 이 클라이언트로 옮기면 8,192 설정이 무시됨.

### B14 [L ✔] 기타
- 확장 선택이 데이터 근거 없이 조건 태그 · 캐시 키 · 프롬프트에만 반영됨: 클라이언트가 보낸 `edition`/`expansion_ids`를 레시피와 대조하지 않음 `routes_qa.py:63-69`. 지금은 모든 확장이 `pending`이라 UI에선 못 고르지만, API로는 아무 문자열이나 보낼 수 있음.
- `SlidingWindowRateLimiter`의 키가 지워지지 않음(IP별 deque 누적) `rate_limit.py:14` — 장기 실행 시 메모리 증가.
- `routes_internal.py:46-47` `if container.semantic_cache is not None: pass` — 죽은 코드(의도한 캐시 반영이 빠졌는지 확인 필요).
- `/health`가 `app_env`, 큐 개수를 공개 `main.py:97-128`.
- tsc 1건(`SlideViewer.tsx:662`), ruff 1건(`schemas/qa.py:97`) — handoff의 "lint 통과" 기준 미달.

**집계:** H 2 · M 8 · L 4 (B1~B14)


## C. 종합 판단

### C1. 진척도: 계획 대비 약 **65%**
- **잘 된 부분:** 서버가 정하는 등급 · 하루 한도(숫자 스펙과 일치), KST 원자적 예약/환불 원장, 완전 일치 캐시 키(확장 · 판본 포함), Q&A 토큰 상한과 승격 제거, 검색 우선 홈과 클라이언트 다국어 검색, 중복 확인 시트, 세로↔가로 단일 스토어, dev 라우터 fail-closed, 테스트 71/15 통과.
- **덜 된 부분:** 확장은 UI 껍데기만(변경 목록 스키마 · 합성 · 배지 없음), 생성 파이프라인은 아직 CLI 구독 경로(API 키 · 비용 상한 · 1단계 승격 없음), 트랙/카드 구역은 컴포넌트만 있고 6개 게임 데이터가 0건, 개발자 화면(D1~D3)은 공개된 한 페이지, 광고 응답 형식 · 서버 쿨다운 미구현. 계획표(`ui_redesign_plan.md`)는 Phase 1~8을 모두 "완료"로 적었지만 Phase 5(확장 델타 합성)와 Phase 7(D1~D3)은 실제로 부분 구현.

### C2. 다음에 고칠 것 Top 5
1. **B2** `DELETE /api/v1/rulebooks/{id}` 인증 붙이기(관리자/업로더) + 터널 차단, `/rulebooks/jobs`의 내부 진행 정보 비공개화(B12 포함).
2. **B1** 업로드 헤더 인코딩(한글 파일명 · 힌트) — 한국어 사용자 업로드 동선이 지금 깨져 있음.
3. **한도 정확성 묶음:** B4(생성 실패 환불 호출 추가) · B9(예약 `resource_id`를 요청별 고유값으로, `init.sql`과 migrations의 UNIQUE 일치) · B3(judge 실패 차감 정책 결정 후 반영) · B5(실패 재시도 횟수/백오프).
4. **인증 하드닝:** B7(aud 항상 검사, `email_verified`), B8(OAuth `state` 쿠키 검증), B10(`server.env.example`에 필수 키 추가).
5. **공개 전 차단 항목(스펙 8.2):** 생성 경로를 API 키 단계 호출로 바꾸고 1권 토큰 상한 · 판정 실패 단계 1회 승격 · 사용량을 `llm_usage_logs`에 기록(A9 · A10). 함께 B6(두 번째 질문부터 캐시 미조회)도 손보면 비용 가정이 맞아짐.

### C3. 계획 문서 자체의 불일치 · 미정의
1. **judge 실패 답의 차감 규칙이 없음.** 7.2는 "새 LLM 호출만 센다", handoff는 "생성 실패는 안 센다" — judge 실패가 어느 쪽인지 정해야 함(B3).
2. **"이전 대화가 있는 후속 질문"의 정의가 없음.** 클라이언트가 늘 history를 붙이면 캐시가 첫 질문에만 동작(B6). 장면 전환 · FAQ 버튼은 독립 질문으로 볼지 명시 필요.
3. **6장 "룰북 찾는 곳"이 결과 없음 화면과 맞지 않음.** `rulebook_sources[]`는 이미 있는 게임의 메타데이터라, 결과가 없는(=모르는) 게임에는 보여 줄 링크가 없음. 일반 검색 링크(예: BGG 검색어 URL) 같은 대안이 필요.
4. **확장 · 인원수 데이터 설계가 비어 있음.** 4장 변경 목록 스키마, 5장 `player_count_variants`("별도 설계"), 7.5-4 "판본 차이만 생성", "확장 모드 업로드" 흐름이 모두 미정인데 계획표는 Phase 5 완료로 표시.
5. **9.2 광고 응답 형식**(`banner`, `preroll{…}`)과 구현(`banner_enabled/preroll_enabled/ads_enabled_flag`)이 다름 — 어느 쪽을 정본으로 할지 정리 필요.
6. **5,000토큰 상한의 측정 방법 미정.** 추정 함수로 자를지 실제 토크나이저로 검증할지 정해야 비용 계산(1.75원)이 성립(B13).
7. **문서 간 어긋남:** `docs/architecture.md:15`의 한도 숫자(5/3, 25/5, 40/10)와 "Q&A 1회 승격", "`/dev` local only" 서술이 코드와 다름. `canvas_notes.md` 홈 원칙("입력창 바로 아래 PDF 올리기 버튼")은 스펙(보조 링크)과 다른데 메모에 '스펙 우선' 표시만 있음. handoff 5절의 기준 통과 수치(백엔드 58 · 프론트 10)는 현재(71 · 15)와 다르고, lint 통과 기준은 지금 깨져 있음.
8. **회원 쿨다운 "서버(마지막 광고 시각)"** 저장 위치 · API가 스펙에 없음.

### C4. 기존 리뷰(docs/reviews/)와의 대조
- 이미 알려진 것: Q&A 상위 모델 재시도(`fix_request_20261126` P0-2, 현재 코드에서 해결됨), D1~D3가 `/dev` 한 페이지(`design_gap_20261126`), 업로드 취소 시 환불 검토(`qa_feedback_20261126_web`, 본 리뷰 B4와 관련되나 실패 환불 경로 누락 자체는 언급 없음).
- 새로 찾은 것으로 보이는 것: B1, B2, B3, B5, B6, B7, B8, B9, B10, B11, B13, A3(룰북 찾는 곳이 다른 게임 링크), A10(`llm_usage_logs` 미기록).
