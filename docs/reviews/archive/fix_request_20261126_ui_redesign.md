# 수정 요청서: `feat/ui-redesign` 리뷰 결과 (2026-11-26)

- 대상: 구현 에이전트
- 리뷰 범위: `6ac0fa9..4f346c6` (Phase 1~7, 73개 파일)
- 기준 문서: `docs/specs/entry_flow_search_first.md`(정답), `docs/specs/implementation_handoff.md`
- 커밋 전에는 사람에게 확인합니다. 아래 P0을 먼저 끝내고 보고해 주세요.

---

## P0 — 바로 고칠 것 (비용 · 정책 위반)

### P0-1. 답변 · 생성 모델이 Haiku 4.5로 설정됨 (비용 10배)
- **현재:** `backend/app/core/config.py`의 `llm_qa_model`, `llm_ingest_model`이 `"claude-haiku-4-5-20251001"`입니다. `backend/app/agent/llm_client.py`의 `_MODEL_PRICING_PER_MILLION_USD["haiku"]`도 `(1.00, 5.00, 1.25, 0.10)`입니다.
- **스펙:** 7.1 · 8.3. 답변 모델 기준은 **Claude Haiku 5.5, 입력 $0.10 · 출력 $0.50 / 100만 토큰**이고, 질문 1회 최대 1.75원입니다. 지금 설정이면 최대 17.5원이 되어, 후원 1이 하루 25회를 쓰면 월 약 13,000원(후원료 1,900원)입니다.
- **수정:**
  - 두 모델 ID를 `claude-haiku-5-5`로 바꿉니다.
  - 단가표를 모델 ID 기준으로 정확히 구분합니다. "haiku" 부분 일치는 쓰지 않고, 모르는 모델이면 예외를 내거나 가장 비싼 단가로 기록합니다.
  - 단가 출처(공식 가격표 확인일)를 주석으로 남깁니다.
- **완료 조건:**
  - 입력 5,000 · 출력 1,500 토큰 호출의 추정 원가가 약 1.75원으로 기록되는지 확인하는 테스트.
  - 모델 ID가 바뀌면 단가도 바뀌는지 확인하는 테스트.

### P0-2. 질문 답변(Q&A)에 상위 모델 재시도가 붙어 있음
- **현재:** `AnthropicLlmClient.generate_qa_answer_with_escalation()`이 판정 실패 시 `llm_escalation_model`(Sonnet 4.5)로 한 번 더 호출합니다. 질문 1회 최대 비용이 약 52원 늘어나는데, 횟수 차감은 1회뿐입니다.
- **스펙:** 7.5. 상위 모델 재시도는 **룰북 생성의 판정 실패 단계 하나에만** 허용합니다. 질문은 1.75원 상한을 지킵니다.
- **수정:**
  - Q&A 경로에서 재시도를 제거합니다.
  - 판정에 실패하면 지금처럼 `/fail` 콜백으로 실패 처리하고 횟수를 돌려줍니다.
  - 재시도 기능은 생성(ingest) 경로에서만 쓰도록 이름과 설정을 나눕니다(예: `llm_ingest_escalation_model`).
- **완료 조건:** 판정 실패 Q&A가 LLM을 정확히 1번만 호출하고 횟수가 환불되는지 확인하는 테스트(`MockTransport` 호출 수 검사).

### P0-3. 등급별 하루 한도 숫자가 스펙과 다름
- **현재:** `backend/app/core/accounts.py`의 `TIER_POLICY`가 회원 (5, 3), 후원 1 (25, 5), 후원 2 (40, 10)입니다. 화면 문구도 같은 숫자를 코드에 직접 적었습니다.
  - `frontend/src/app/login/page.tsx`: "하루 5회", "하루 3회"
  - `frontend/src/app/support/page.tsx`: "룰북 올리기 하루 5회 / 10회"
  - `frontend/src/app/limit-gate/page.tsx`: "하루 5번"
- **스펙:** 7.1 · 7.5.

  | 등급 | 새 질문 | 룰북 업로드 |
  |---|---|---|
  | 손님 | 0 | 0 |
  | 회원 | **하루 10** | **하루 1** |
  | 후원 1 | 하루 25 | **하루 1** |
  | 후원 2 | 하루 40 | **하루 3** · 우선 처리 |

- **수정:**
  - 숫자를 위 표대로 고칩니다.
  - 한도를 코드 상수가 아니라 **서버 설정값**(`Settings`, 환경변수)으로 옮깁니다. 배포 없이 바꿀 수 있어야 합니다(인계 메모 2장).
  - 로그인 · 후원 · 한도 안내 화면은 숫자를 직접 적지 않습니다. 현재 사용자 한도는 `/api/v1/me`에서, 등급표는 서버가 내려주는 값(예: `/api/v1/tiers`)에서 받아 `messages.ts`의 자리표시자로 채웁니다.
- **완료 조건:**
  - 등급별 한도 테스트를 스펙 숫자로 갱신합니다.
  - 설정값을 바꾸면 `/api/v1/me`와 화면에 반영되는지 확인하는 테스트.
  - `frontend/src`에서 한도 숫자가 하드코딩되어 있지 않은지 확인하는 검사를 추가합니다.

### P0-4. 기존 Postgres에 새 스키마가 적용되지 않음 (캐시 · 계정 동작 안 함)
- **현재:** 새 칼럼(`semantic_cache.edition`, `expansion_ids`, `density_mode`, `locale`)과 새 테이블(`users`, `daily_quotas`, `quota_reservations`, `user_played_games`, `llm_usage_logs`, `search_miss_logs`)이 `docker/postgres/init.sql`에만 있습니다. 이 파일은 볼륨을 처음 만들 때만 실행됩니다.
- **재현:**
  1. 기존 볼륨으로 `docker compose up -d postgres`를 실행합니다.
  2. `uv run pytest backend/tests/test_postgres_integration.py`를 돌립니다.
  3. 결과: `test_postgres_pgvector_embeddings_and_persistent_semantic_cache`가 `assert hit is not None`에서 실패합니다.
  4. 로그: `Direct semantic cache lookup failed`. 원인은 칼럼 없음입니다.
- **추가 문제:** `TwoStageSemanticCache.lookup()`이 이 오류를 경고 한 줄로 삼켜서, 운영에서는 캐시가 조용히 꺼집니다.
- **수정:**
  - 멱등 마이그레이션을 추가합니다(예: `backend/app/graph/migrations.py`, 서버 시작 시 실행). 내용은 `ALTER TABLE ... ADD COLUMN IF NOT EXISTS ...`, `CREATE TABLE/INDEX IF NOT EXISTS ...`, 스키마 버전 기록입니다.
  - 시작 시 필수 칼럼이 없으면 `/health`를 `degraded`로 보고합니다.
  - 캐시 조회 실패는 계속 숨기지 말고, 횟수를 세어 `/health`와 로그에 드러냅니다.
- **완료 조건:**
  - **구 스키마 DB 위에서** 마이그레이션을 적용한 뒤 Postgres 연결 테스트 4개가 모두 통과합니다.
  - 마이그레이션을 두 번 실행해도 오류가 나지 않습니다.
  - 보고서에 "Postgres 테스트 skip"이 아니라 실제 실행 결과를 적습니다.

---

## P1 — 배포 전에 고칠 것

### P1-1. 로그인 쿠키가 실제 배포 구조에서 전달되지 않음
- **현재:** `routes_auth.py`의 `set_cookie(..., samesite="lax")`입니다. 배포 구조는 프론트가 Vercel(`*.vercel.app`), API가 `api.<도메인>`이라 서로 다른 사이트입니다. 그래서 `credentials: "include"` 요청에 쿠키가 붙지 않고, 로그인이 풀린 것처럼 보입니다. 로컬(localhost끼리)에서는 드러나지 않습니다.
- **수정 (택 1, 권장은 A):**
  - **A.** Vercel에 `app.<도메인>` 사용자 도메인을 연결해 API와 같은 사이트로 둡니다. 쿠키는 `Lax` 유지, `Domain=.<도메인>`, `Secure`로 설정합니다.
  - **B.** `SameSite=None; Secure`로 바꾸고, 상태 변경 요청에 CSRF 방어를 추가합니다(이중 제출 토큰 또는 `Origin` 검사).
- 어느 쪽이든 `deploy/README.md` 1장과 `server.env.example`(`CORS_ORIGINS`, 쿠키 도메인)에 반영합니다.
- **완료 조건:** 프론트와 API 출처가 다른 조건(예: `127.0.0.1:3001` ↔ `localhost:8001`)의 e2e에서 로그인 상태가 유지됩니다.

### P1-2. 내용 없는 확장이 "사용 가능"으로 표시됨
- **현재:** `data/recipes/quacks_of_quedlinburg.json`의 `herb_witches`가 `status: "ready"`이지만, 실제 확장 설명(바뀐 점 · 추가 구성물)이 없습니다. 고르면 5인이 열리고 "바뀐 점 보기"가 나오는데, 기본판 설명만 나옵니다.
- **수정:**
  - 실제 설명 데이터가 생기기 전까지 `pending`으로 둡니다.
  - `ready`이면 확장 설명 데이터가 있어야 한다는 검증을 `test_recipes_and_ontology.py`에 추가합니다.

---

## P2 — 개선

1. **e2e 범위 복구:** 테스트가 9개에서 4개로 줄었습니다. 새 흐름 기준으로 다음을 다시 넣습니다.
   - 질문 SSE 스트리밍과 피드백
   - 동기 캐시 적중(손님)과 미스(로그인 안내)
   - PDF 업로드: 지문 일치 즉시 열기, 같은 게임 확인(17), 새로 만들기, 대기 화면(03)
   - 한 · 영 전환
   - 오프라인 캐시 레시피
2. **광고 스텁:**
   - 3초 안에 광고가 준비되지 않으면 바로 넘어가는 처리(`fill_timeout_ms`, 스펙 9.1 · 9.2)를 추가합니다.
   - 2시간 간격 기록은 회원이면 서버에 둡니다(손님만 기기 저장소).
3. **룰북 다운로드 링크 확인:** `rulebook_sources`의 출판사 · BGG 링크 12개가 실제로 열리는지 확인하고, 확인일을 남깁니다. 확인 못 한 링크는 넣지 않습니다.
4. **중복 판정 오탐 완화:** 앞쪽 페이지에 기존 게임 이름이 포함되기만 해도 후보가 됩니다(예: "Splendor Duel" → 스플렌더). 판정 기준을 조정합니다.
   - 단어 경계 기준으로 비교합니다.
   - 제목 위치(첫 페이지 상단, 큰 글씨)에 가중치를 줍니다.
   - 후보가 여럿이면 모두 보여 줍니다.
5. **API 호출 방식(DEC-002):** 직접 HTTP 호출을 유지한다면 `anthropic-version` 헤더와 프롬프트 캐싱 형식이 공식 문서와 맞는지 확인하고, 확인일을 주석에 남깁니다.

---

## 보고 형식

- 항목별 수정 파일과 테스트 이름을 적습니다.
- 백엔드 테스트는 **Postgres를 띄운 상태**로 돌린 결과를 적습니다.
- 숫자 정책(P0-1 ~ P0-3)은 "스펙 표 ↔ 코드 · 설정 값" 대조표를 첨부합니다.
- 리뷰에서 확인된 좋은 점(원자적 한도 차감과 환불, 손님 차단, 판본 · 확장 캐시 격리, 트랙 추측 금지, 토큰 상한, 초성 검색 수정)은 그대로 유지합니다.
