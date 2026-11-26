# 수정 요청서: 외부 코드 리뷰 검증 결과 + 추가 의견 (LLM 연동 전 1차 안정화)

- 작성: Claude (Claude Code) · 2026-11-23 19:18
- 대상: Gemini(Antigravity) 작업 에이전트
- 입력 문서: 외부 세션 리뷰 「코드 리뷰 최종 정리 및 수정 작업 지시서 (LLM 연동 전 1차 안정화)」
- 검증 기준: **커밋 `45b627a`** + 작성 시점의 미커밋 변경 6개 파일
  (`queue.py`, `retriever.py`, `watcher.py`, `routes_internal.py`, `test_graph_and_judge.py`, `test_queue_and_streaming_e2e.py`)
- 검증 방법: HEAD 코드 직접 확인(`git show HEAD:…`), PDF 페이지 수 측정(PyMuPDF), HEAD 스냅샷 프로덕션 빌드를 Playwright로 실행해 화면 확인

> 요약: 외부 리뷰 항목 대부분은 유효합니다. 다만 **3건은 HEAD에서 이미 해결**되었고, **2건은 원인 진단이 틀렸으며**, **4건은 지금 미커밋 상태로 작업 중**입니다. 아래 표의 "판정"을 기준으로 작업해 주시고, 이미 해결된 항목은 다시 손대지 마세요. 외부 리뷰에 없던 요청 7건(§3)을 추가했습니다.

---

## 1. 외부 리뷰 항목별 검증 결과

판정 기호: ✅ 유효 · 🟡 부분 유효 / 방향 수정 필요 · 🔄 작업 중(미커밋) · ☑️ 이미 해결(재작업 불필요) · ❌ 진단 오류

### 1.1 "반영 완료 확인" 항목

| 항목 | 판정 | 근거 |
|---|---|---|
| retriever 조건부 예외 라벨 + 핵심 요약 | ☑️ | `retriever.py:21-26` `_scope_tag`, `:102-104` |
| watcher 인스턴스 잠금 | ☑️ | `watcher.py:211` `fcntl.flock(LOCK_EX\|LOCK_NB)` |
| 인원수 변경 시 슬라이드 유지 | ☑️ | 브라우저 확인: 혁신의 시대 5인→3인 전환 후에도 "게임 세팅" 슬라이드 유지 |
| 앵커 칩 스타일 분리 | ☑️ | 화면에 "오를레앙 (해봄)"이 별도 스타일로 표시 |
| QaDrawer 마크다운·이력·"형식 검증 통과" | ☑️ | `QaDrawer.tsx:82`(qaTurns), `:293` |
| 센추리 캐러밴 10개 한도 문장 | ☑️ | 문장은 수정됨. 단 페이지 번호 문제는 §1.5 참고 |

### 1.2 P0 · 캐시 (리뷰 2.1)

| 항목 | 판정 | 근거와 코멘트 |
|---|---|---|
| 캐시 키/1차 필터에서 profile 제거 | 🟡 | `cache.py:49`, `:202` 확인. **방향 수정 필요**: "비유 없는 순수 규칙 답변으로 공유"는 UX 퇴행입니다. 아래 R-1 방식으로 해 주세요 |
| 멀티턴 질의 캐시 제외 | 🔄🟡 | 미커밋 `watcher.py`는 `put` 쪽만 막고 `lookup`은 그대로입니다. 가드를 `cache.py`의 `lookup`/`put` **안쪽**에 두세요 (helper·promote 경로도 같이 막힘) |
| 실시간 즉시 적재 제한 | 🔄 | 미커밋 `allow_realtime_cache_put=False`. 생성자 인자 말고 `Settings` 필드로 노출해 주세요 |
| `_PHASE_KEYWORDS` 보강 | ✅ | 2차 검증은 키워드 집합이 **정확히 일치**해야 통과합니다(`q_phases != entry.phases`). 키워드를 늘리면 오적중은 줄지만 적중률도 떨어지니 R-1의 회귀 세트로 함께 검증해 주세요. "획득"보다 **부정어("없", "못", "않", "안 ")** 가 의미를 더 크게 뒤집습니다 |

### 1.3 P0 · 큐 (리뷰 2.2)

| 항목 | 판정 | 근거와 코멘트 |
|---|---|---|
| `cleanup_old_files()` 스케줄 연결 | 🔄 | 미커밋 `watcher.py`에 시작 시 1회 + 24시간 주기로 들어가 있음. 커밋만 하면 됩니다 |
| 깨진 JSON 격리 | 🔄 | 미커밋 `queue.py`에 `.corrupt.json` 이동 + quarantine이 들어가 있음. 테스트와 함께 커밋해 주세요 |
| complete/quarantine 중복 호출 일원화 | 🟡 | 중복은 사실입니다(HEAD `watcher.py:98,106,111` + `routes_internal.py`). 미커밋 변경은 **API 콜백만 완료를 처리**하게 바꿨는데, 콜백 POST가 실패하면 outbox가 영영 안 써지고 `processing/`에 남습니다. R-2 참고 |

### 1.4 P0 · 보안/검증 (리뷰 2.3, 2.4)

| 항목 | 판정 | 근거와 코멘트 |
|---|---|---|
| dev 라우터 이중 방어 | 🟡 | 이미 `main.py:62`에서 `app_env == "local"`일 때만 마운트합니다. 진짜 위험은 **`config.py:18` `app_env` 기본값이 `"local"`** 이라서 `APP_ENV`를 빠뜨린 배포가 dev 쓰기 엔드포인트(`PUT /api/v1/dev/recipes`)를 노출한다는 점입니다. R-3 참고 |
| Judge 출처 실존 교차 검증 | ✅ | `judge.py:33` 빈 배열만 확인 |
| Rate limit 프록시 신뢰 설정 | 🟡 | 설명이 반만 맞습니다. uvicorn 기본값은 127.0.0.1의 `X-Forwarded-For`만 신뢰하므로, **로컬에서는 우회 가능**(실측: 30회 후 429, XFF 변조 시 400 통과)하지만 Docker에서는 XFF를 무시합니다. 대신 **리버스 프록시 뒤에서는 모든 사용자가 프록시 IP 하나로 묶여 전체 합산 30회/분**이 됩니다. R-4 참고 |
| Delta 섹션 lead_node 중복 | ✅ | HEAD `retriever.py` Delta 루프에 `lead_id` 체크 없음. 주의: Judge의 `missing_exception`은 예외 **title이 본문에 있는지**를 봅니다. 핵심 요약 줄에 title이 들어가므로 통과는 하겠지만 테스트로 고정해 주세요 |
| `GAME_TITLE_KO` 하드코딩 제거 | 🔄🟡 | 미커밋 `load_game_titles_map()`이 `Path(__file__).parents[3]/"data"/"recipes"`를 **직접 읽습니다**. `GEMINI.md` §1-4(파일 시스템 직접 결합 금지)와 `Settings.recipes_dir`를 우회합니다. 컨테이너의 recipe repository나 `GraphRepository`에서 주입받도록 바꿔 주세요 |

### 1.5 P1/P2 · 프론트엔드·데이터·테스트 (리뷰 3, 4)

| 항목 | 판정 | 근거와 코멘트 |
|---|---|---|
| 좌석 배지 가림 | ☑️ (시각) / ✅ (그리기 순서) | HEAD 5인 화면에서 배지가 보드 밖에 있어 가림 없음(좌석 재배치로 해결). 그리기 순서는 여전히 배지가 먼저(`TabletopStage.tsx:118`)라 방어 차원에서만 바꾸면 됩니다. 우선순위 낮음 |
| 모바일 390px 판독성, pdfScale | ✅ | 390px에서 라벨 판독 불가 재확인. `pdfScale` 3.5(`TabletopStage.tsx:146`) 확인 |
| 크롭 뷰 겹침 = `placement.scale > 1.0` 탓 | ❌ ☑️ | 전체 레시피의 `scale`은 0.92/0.95/1.0뿐이라 상한 1.0은 아무것도 바꾸지 않습니다. 겹침은 HEAD에서 **이미 해소**됐습니다(센추리 5인 크롭 뷰 확인). 새 문제는 반대 방향입니다: 크롭이 너무 작고 빈 공간이 많아 판독이 어렵습니다. R-6 참고 |
| QaDrawer 자동 스크롤·피드백 버튼 비활성화 | ✅ | `QaDrawer.tsx:305-324` 제출 후에도 버튼 활성. 👍 다음 👎를 누르면 cache_candidates와 review_queue 양쪽에 기록됩니다 |
| `parseBgStatsExport` JSON.parse 예외 처리, "6종" 문구 | ✅ | `csv-import.ts:189`(try 없음), `:156` |
| 추천 목록 자기 자신 제외 | ☑️ | 이미 `BoardgameWorkspace.tsx:112`에서 `exclude_game_ids`로 보내고 결과도 필터링합니다. **재작업 불필요** |
| 센추리 페이지 번호 통일 | ✅ (범위 더 큼) | 로컬 센추리 PDF는 **2쪽**인데 노드 5개가 p.3/p.4를 인용합니다(6종 중 유일). R-5 참고 |
| caravan OVERRIDES 확장, `market_acquire` canonical 누락 | ✅ | `century_spice_road.json:41-46`(canonical 없음), `:109`(OVERRIDES 1개뿐) |
| 나머지 5종 Exception/Ruling 룰북 대조 | ✅ | |
| placement·좌석 배지 충돌 테스트 추가 | ☑️🟡 | 이미 `test_recipes_and_ontology.py:175`에 좌석 배지·크롭 뷰 IoU 테스트가 있습니다. 단 **프론트 레이아웃을 파이썬으로 다시 구현**했고 상수가 다릅니다(`seat_h = 34/540` vs 캔버스 높이 `560`, `TabletopStage.tsx:75`). R-6 참고 |
| Postgres + AGE E2E 1회 실행 | 🟡 | 테스트(`test_postgres_integration.py`)와 CI 잡(`ci.yml:28` postgres-integration)이 이미 있습니다. 로컬은 DB가 없으면 skip됩니다. "새로 작성"이 아니라 **최근 CI 잡 통과 여부 확인 + 로그 첨부**로 충분합니다 |

---

## 2. 작업 요청 (우선순위 순)

### P0 — 반드시 처리

**R-1. 시맨틱 캐시: 사실(Fact)과 개인화(Anchor) 분리**
- 문제: 캐시 히트 시 `best_entry.answer.model_copy(update={"query_id": …})`(`cache.py` lookup 마지막 줄)로 **원래 사용자의 비유와 `ai_disclosure.generated_at`이 그대로** 나갑니다. profile을 키에서 빼기만 하면, B 사용자가 해 본 적 없는 게임으로 비유한 A의 답을 받게 됩니다.
- 요청:
  1. 캐시 키와 1차 필터: `game_id`, `player_count`, `density_mode`, `linked_node_ids`, 정규화 질문. **profile 제외**.
  2. 캐시에는 `mechanics`, `delta`(앵커 차이점 줄 제외), `citations`, `used_node_ids`만 저장합니다.
  3. 히트 시 현재 사용자의 profile로 `SIMILAR_TO` 앵커를 다시 조회해 anchor와 앵커 delta를 붙이고, 그 결과를 **Judge에 다시 통과**시킵니다(그래프 조회라 비용이 낮음).
  4. `ai_disclosure.generated_at`을 갱신하고, 캐시에서 나온 답임을 표시합니다(예: `model_or_worker="semantic-cache"` 또는 `cache_hit: true`).
  5. `recent_history`가 비어 있지 않으면 `lookup`/`put` 모두 `cache.py` 내부에서 건너뜁니다.
- 테스트: 같은 질문 + 다른 profile 두 사용자 → 히트하고 **각자 다른 anchor**. 멀티턴 → 미적재. 부정어·숫자·시점이 다른 질문 쌍(최소 10쌍) → 미적중 회귀 세트.

**R-2. 큐 상태 전이 책임: "답을 만든 쪽이 상태를 바꾼다"**
- 권장: **워커(또는 subagent helper)가 `complete_query`/`quarantine_review`를 소유**하고, 내부 API(`routes_internal.py`)는 **브로커 방송만** 합니다. 파일 큐는 워커 쪽 자원이고, 콜백 실패와 상관없이 결과가 디스크에 남습니다.
- 미커밋 방향(API가 소유)을 유지하려면, 워커가 콜백 실패 시 직접 `complete_query`로 폴백하고, `processing/`에 일정 시간 이상 남은 파일을 다시 처리하거나 격리하는 로직이 필요합니다.
- 함께 고칠 것: 리뷰 큐 파일명이 `review/{query_id}.json` 하나라서, Judge 실패 격리 후 👎 피드백이 오면 **같은 파일을 덮어씁니다**. 접미사(`.judge.json` / `.feedback.json`)로 분리해 주세요.
- 테스트: 콜백 서버 다운 상태에서도 outbox 생성, 중복 호출 시 review 파일 1개 유지.

**R-3. 설정은 안전한 쪽을 기본값으로 (fail-closed)**
- `config.py:18` `app_env` 기본값을 `"production"`으로 바꾸고, `.env.example`/`Makefile local-*`에서 `APP_ENV=local`을 명시하세요.
- `app_env != "local"`인데 `INTERNAL_API_TOKEN`이 기본값(`dev-local-internal-token-change-me`)이면 **기동을 거부**하세요. 지금 `docker-compose.yml`은 `APP_ENV` 기본값이 `production`인데 토큰은 기본값을 씁니다.
- 리뷰가 요청한 라우터 `dependencies` 수준의 환경 검사는 위 두 가지 다음에 추가하면 됩니다.
- 완료 기준: `APP_ENV` 미설정 / `production`에서 `/api/v1/dev/*` → 404, 기본 토큰이면 기동 실패.

**R-4. Rate limit 키와 프록시 신뢰**
- uvicorn 실행부(Dockerfile, compose)에 `--proxy-headers --forwarded-allow-ips=<프록시 IP 또는 서브넷>`을 명시하고, 그 값을 환경변수로 받게 하세요. `*`는 금지입니다.
- 로컬 개발(`make local-api`)은 현재처럼 두되, README/architecture에 "프록시 없이 공개 배포 금지"를 적어 주세요.

**R-5. 룰북 페이지 참조 정합성**
- 센추리: 로컬 PDF(`century_spice_road_en.pdf`)는 2쪽입니다. 1쪽은 Setup·Play/Acquire/Rest/Score, 2쪽은 Caravan limit·Game End입니다. 이 판본 기준으로 노드 `page_number`, `cen:chunk:p*`의 id와 번호, 레시피 슬라이드의 `p.N` 표시를 통일하세요. 현재 `cen:chunk:p3`의 `page_number`가 2라서 id가 오해를 부릅니다.
- 게임별로 **기준 판본**(파일명, 총 쪽수)을 레시피 메타(`official_pdf` 등)에 기록하세요.
- 테스트: `page_number <= 기준 판본 쪽수`(메타값으로 CI에서 검사), PDF가 있으면 실제 쪽수와 일치하는지 검사(없으면 skip).
- 참고: 6종 측정 결과, 범위를 벗어난 인용은 센추리 5건뿐입니다.

### P1 — 이번 사이클 내 처리

**R-6. 레이아웃 검증을 "실제 렌더 코드"로 하기**
- 지금 파이썬 테스트는 좌석·보드 배치를 다시 구현했고 캔버스 높이 상수도 다릅니다(540 vs 560). 배치 계산을 `tabletop-scene.ts`와 크롭 뷰의 **순수 함수**로 분리하고, `frontend/tests/`(node --test)에서 그 함수의 출력 사각형으로 IoU를 검증하세요. 파이썬 테스트는 데이터 불변식(source_bbox IoU 등)만 남기면 됩니다.
- 크롭 뷰: 겹침은 해결됐지만 크롭이 작아 판독이 어렵습니다. 크롭 개수에 따라 그리드 칸을 나누고, 칸 안에서 비율을 유지한 채 최대로 키우는 방식을 권합니다.

**R-7. 모바일 테이블탑**
- 리뷰 3.1 제안대로 하되, 캔버스 라벨 폰트를 키우는 것만으로는 390px에서 한계가 있습니다. **선택한 기물 정보를 캔버스 아래 DOM 목록으로 함께 표시**하는 쪽을 우선하세요(접근성·검색에도 유리).
- `pdfScale` 상한은 `devicePixelRatio`와 뷰포트 폭으로 계산하세요(모바일 ≤ 2.0).

**R-8. QaDrawer·CSV**
- 리뷰 3.3 그대로(자동 스크롤, 피드백 1회 제한, JSON.parse try/catch, "6종" 동적화). 추천 자기 제외는 **이미 완료**되었으니 손대지 마세요.

### P2 — 다음 사이클

**R-9. Judge 강화 범위 정리 (LLM 연동 대비)**
- 출처 교차 검증(리뷰 2.3) 외에, 현재 예외 반영 검사는 **예외 title 문자열 포함 여부**입니다. LLM이 바꿔 말하면 오탐이 나므로, 답변에 `used_node_ids`를 필수로 내게 하고 "적용 예외 노드 ⊆ used_node_ids"로 검사하는 쪽으로 옮겨 주세요.

**R-10. PDF.js 워커 누락 시 조용한 폴백**
- `frontend/public/pdf.worker.min.mjs`는 gitignore 대상이고 postinstall로 생성됩니다. 워커가 없으면(404) PDF 로드가 실패하고 **오류 표시 없이 도식 모드로 전환**됩니다. 실패 시 "룰북을 불러오지 못했습니다" 같은 안내를 띄우고, `next build` 전에 워커 파일이 있는지 확인하는 스크립트를 추가하세요.

---

## 3. 외부 리뷰에 없던 추가 요청 (요약)

| # | 내용 | 위치 |
|---|---|---|
| A1 | 캐시 히트 시 다른 사용자의 비유·생성 시각이 그대로 노출됨 | R-1 |
| A2 | API 단독 완료 방식의 콜백 실패 시 유실, review 파일 덮어쓰기 | R-2 |
| A3 | `app_env` 기본값 `local`(fail-open), 운영 기본 토큰 | R-3 |
| A4 | 프록시 뒤 전체 사용자 합산 rate limit | R-4 |
| A5 | 센추리 2쪽 PDF에 p.3/p.4 인용, 기준 판본 메타 부재 | R-5 |
| A6 | 충돌 테스트 상수 불일치(540/560), 파이썬 재구현 | R-6 |
| A7 | 미커밋 `load_game_titles_map()`의 추상화 우회 | §1.4 |
| A8 | PDF 워커 누락 시 무경고 폴백 | R-10 |

---

## 4. 완료 기준 (리뷰 §5 보완)

1. `make lint && make test`, `cd frontend && pnpm lint && pnpm typecheck && pnpm test && pnpm build` 모두 통과. 결과 요약을 커밋 메시지나 PR 본문에 첨부합니다.
2. `APP_ENV` 미설정 또는 `production`: `/api/v1/dev/*` → 404, 기본 내부 토큰이면 기동 실패.
3. profile이 다른 두 사용자의 같은 단일 턴 질문 → 캐시 히트, **각자 자기 앵커로 비유**. 멀티턴 질문 → 캐시 조회·적재 모두 없음. 미적중 회귀 세트 통과.
4. 내부 콜백 서버를 내린 상태에서 질의 → outbox 생성, `processing/` 잔류 없음.
5. 모든 게임의 `page_number`가 기준 판본 쪽수 이하(테스트로 강제).
6. UI 항목(모바일 테이블탑, 크롭 뷰, QaDrawer)은 **390px·1440px 스크린샷을 첨부**합니다. 지난번 "겹침 0" 보고가 테스트 범위 밖의 겹침을 놓쳤기 때문에, 자동 테스트 통과만으로 완료 처리하지 않습니다.

## 5. 작업 방식 요청

- 지금 미커밋 변경(§1의 🔄 항목)부터 테스트와 함께 **항목별 커밋**으로 정리한 뒤 다음 항목을 시작해 주세요. 리뷰·검증과 작업이 동시에 진행되면 기준 커밋이 계속 바뀝니다.
- 커밋은 Conventional Commits로, 한 커밋에 한 요청(R-n)을 담고 메시지에 R 번호를 적어 주세요.
- 이미 해결(☑️)로 판정된 항목은 다시 고치지 마세요. 판정에 이견이 있으면 이 폴더에 `RESPONSE.md`로 근거를 남겨 주세요.
- 룰북 PDF·크롭 이미지·스크린샷은 저장소에 커밋하지 마세요(`GEMINI.md` §2-5).
