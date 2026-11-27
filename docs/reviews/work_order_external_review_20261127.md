# 작업 지시서: 외부 리뷰(AI Studio) 반영 (2026-11-27)

- **근거:** 사용자가 전달한 외부 리뷰 내역서(main 예전 스냅샷 기준). C가 로컬 `feat/ui-redesign`과 하나씩 대조해, 이미 반영된 것은 뺐습니다.
- **스펙:** `docs/specs/entry_flow_search_first.md` §6(임시 파일 삭제) · §7.5(우회 막기 · 예산 차단) · §12(보안 · 권한 경계, 신규).
- **원칙:** 기능을 바꾸지 않는 수정입니다. 항목마다 테스트를 하나 이상 더해 주세요.
- **이미 반영돼 있어 하지 않을 것:**
  - 한글 파일명 헤더 디코딩
  - 삭제 API 소유자 검사
  - 작업 목록 본인만 조회
  - 영문 검색 토큰
  - 서버 레시피 파일 폴백
- **하지 않을 것:** AI Studio 실행 설정 4개 파일(`package.json` · eslint · next.config · NODE_ENV). 로컬 pnpm 환경과 충돌합니다.

## A. 바로 (작은 수정)

| # | 파일 | 지금 | 바꿀 것 |
|---|---|---|---|
| A1 | `backend/app/api/routes_rulebooks.py:234` | `await request.body()`로 전부 읽은 뒤 50MB 검사 | `Content-Length`가 상한을 넘으면 413으로 먼저 막고, `request.stream()`으로 받으며 누적이 상한을 넘으면 끊고 413 |
| A2 | `backend/app/api/routes_qa.py:306` | 피드백 API에 횟수 제한 없음 | 질문과 같은 `container.limiter`로 `feedback:{client_host}`(로그인이면 `feedback:{user_id}`) 분당 제한. 설정값 `rate_limit_feedback_per_minute` |
| A3 | `backend/app/api/rate_limit.py` | 키별 `deque`가 줄지 않음 | 버킷 수가 `max_buckets`(기본 4096)를 넘으면 창 밖 기록만 남은 버킷을 정리. 정리는 잠금 안에서 |
| A4 | `backend/app/agent/watcher.py` ~`:440-455` | 교정이 실패하면 `awaiting_subagent`로 되돌려 무한 재시도 | 작업 JSON에 `retry_count` · `retry_after`(지수 대기: 1 · 4 · 16분). 3회를 넘기면 `status: "failed"` + 사유. 대기 중인 작업은 `retry_after` 전에는 건너뜀 |
| A5 | `backend/app/agent/watcher.py:150` · `:165` · `:188` · `:193` | `_sync_dynamic_game`, `semantic_cache.lookup/put`를 이벤트 루프에서 직접 실행 | `asyncio.to_thread`로 넘김 |
| A6 | 같은 파일 `:3` · `:516-528` | `import fcntl`(Windows에서 기동 실패) | **Windows 서버 가능성에 대비합니다.** `fcntl`이 없으면 `msvcrt.locking`으로 같은 비차단 배타 잠금을 씁니다. 잠금 함수 둘(`_try_lock` · `_unlock`)로 감싸고, 두 경로 모두 테스트합니다(`fcntl` 없는 환경은 monkeypatch) |
| A7 | `frontend/src/components/QaDrawer/QaDrawer.tsx:235` | `recent_history: qaHistory.slice(-4)`의 `content`를 자르지 않음 → 백엔드 4,000자 제한(`schemas/qa.py:41`)에 걸려 422 | 항목마다 `content`를 3,500자로 자름 |
| A8 | `backend/app/graph/postgres_repo.py:381` · `:405` · `:469` · `:574-577` | AGE agtype을 `.strip('"')`로 해석(이스케이프 · 숫자 · null이 깨짐) | `_parse_agtype_str()`: `json.loads`로 읽고, 실패하면 원문. 5곳 모두 교체 |
| A9 | `backend/app/graph/seed_postgres.py:16`, `postgres_repo.py:217` | 재시드가 `load_bundle`이라 지운 · 이름 바꾼 노드가 남음. `sync_bundle`은 `game_id = %s`만 봐서 공용 묶음(`game_id IS NULL`)을 다루지 못함 | 재시드를 `sync_bundle`로. `bundle.game_id`가 공용(`__canonical__` · None)이면 `game_id IS NULL` 조건으로 비교 · 정리 |
| A10 | `backend/app/agent/cache.py:102` | `linked_node_ids` 중복이 캐시 키를 바꿈 | `sorted(set(...))` |
| A11 | `backend/app/main.py:126-136` | `/health`가 큐 개수 · 실행 환경 · 스키마 누락을 그대로 노출 | `APP_ENV=production`이면 `{"status"}`만. `X-Internal-Token`이 맞으면 지금처럼 전체 |

## B. 운영 전 필수

| # | 내용 | 스펙 |
|---|---|---|
| B1 | **업로드 임시 파일 삭제.** 생성 완료 · 실패 직후 `uploads/{game_id}/{game_id}.pdf`, `_subagent_work/pages/*.png`, 크롭 원본을 지움. watcher의 정리 루프(`:556` 부근)에 "만든 지 1시간이 지난 임시 파일" 청소 추가. 레시피 · 온톨로지 · 지문은 남김. 지금은 지우는 코드가 없습니다 | §6 |
| B2 | **운영 생성 작업자를 API 직접 호출로.** `backend/scripts/run_agy_ingest.py`는 `--dangerously-skip-permissions` CLI 에이전트입니다. 운영(`APP_ENV=production`)에서는 이 경로를 막고 `llm_ingest.py` 단계 호출만 씁니다. 룰북 본문은 신뢰하지 않는 입력이라 도구 권한이 있는 에이전트에 넘기지 않습니다 | §12, §8.2 |
| B3 | **"아니오" 우회 막기.** 중복 확인에서 "아니오"를 눌러도 제목 · 출판사가 일치하고 앞쪽 텍스트 유사도가 0.9 이상이면, 기존 설명 열기를 먼저 보여 줌. 그래도 새로 만들면 업로드 1회로 세고 검수 표시 | §7.5 |
| B4 | ~~서비스 전체 예산 차단~~ **하지 않음(사용자 결정 2026-11-27)** | §7.5 |
| B5 | **일반 화면 정리.** 내부 노드 id, 좌표 보정 버튼, 작업자 로그 · 하트비트, 내부 명령어(`make local-watcher` 등)를 일반 화면에서 숨기고, 일반 화면이 `/api/v1/dev/*`를 부르지 않게 함. 3차 QA 항목과 겹치면 한 번에 | §12 |

## C. 나중 (운영 직전 또는 기능이 생길 때)

- `postgres_repo.py`
  - 커넥션 풀(`psycopg_pool`)
  - 반복 Cypher 조회(N+1)를 묶어서 처리
  - AGE 엣지의 인원 필터(메모리 저장소와 동작 맞추기)
- `idb.ts`: BYOD PDF · 크롭 캐시의 LRU 정리 + 용량 초과 안내. 기기에 PDF를 보관하는 기능이 들어갈 때 함께

## D. C(나)가 할 것 (참고)

- **완료:** 스펙 §6 · §7.5 · §12, 문서 4개의 로컬 절대 경로 정리.
- **A9 이후:**
  - `00_canonical_mechanics.json`(31종)을 재시드합니다.
  - AGE에 남은 고아 노드를 정리합니다. 지울 대상은 사용자 확인 뒤 지웁니다.
  - 빠진 `idx_ontology_nodes_embedding_hnsw` 인덱스가 필요한지 확인합니다.
- **레시피 6권:** 용어집 · 세력이 빈 문제는 새 프롬프트로 다시 생성할 때 같이 해결합니다(`a2ui_spec.md` §9 6단계).
