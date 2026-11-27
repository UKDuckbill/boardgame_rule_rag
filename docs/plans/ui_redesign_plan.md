# UI/아키텍처 개편 통합 작업 계획 (`feat/ui-redesign`)

기준 문서:
- [`docs/specs/implementation_handoff.md`](../specs/implementation_handoff.md) (정책·우선순위·제약)
- [`docs/specs/entry_flow_search_first.md`](../specs/entry_flow_search_first.md) (기능·정책·숫자 정답)
- 디자인 캔버스: `보드게임 룰 가이드 UI 개편안-project.zip` (`01~24`, `D1~D3`)

---

## 0. 에이전트 설계 리뷰 핵심 요약

### 1) 아키텍처·백엔드 리뷰 (`Architecture & Backend Planner`)
- **동기 캐시 분기 선행 필수**: `POST /api/v1/qa/ask`가 캐시 검사 없이 `inbox/`에 바로 적재하면 손님(캐시 허용/LLM 차단)과 회원(캐시 미차감/미스 시 일일 한도 원자적 예약·실패 환불)이 분리되지 않으므로, API 진입단에서 정확 일치 캐시를 먼저 조회한다.
- **자정 경계 롤백 방어**: `quota_reservations(reservation_id, user_id, kst_date, kind, status)` 원장을 두어 KST 자정 전후 실패 시에도 예약된 날짜 행만 정확히 환불한다.
- **`semantic_cache` 1,000건 메모리 제한 해소 및 조건 격리**: `edition`, `expansion_ids`, `density_mode`, `locale` 컬럼·인덱스를 추가하고 Postgres 직접 조회로 확장한다.
- **토큰 상한 코드 강제**: 질문 1회 입력 `≤ 5,000`토큰 / `max_tokens ≤ 1,500`을 `QaPromptBudgeter` + `AnthropicLlmClient`에서 강제하고, `llm_usage_logs` 및 `llm_usage.jsonl`에 토큰/KRW 추정 원가를 기록한다.
- **트랙/컴포넌트 추측 금지 불변식**: `TrackCell`에서 `readable=False`이면 숫자 값을 허용하지 않고(`value=None`), `fill_sequential_values()`에서도 미판독 칸을 추측해 메우지 않는다.
- **업로드 영속성·우선순위·보안**: 재시작 시 `uploads/*/calibrated` 재적재, `(priority DESC, created_at ASC)` 우선순위 큐, Q&A 분당 제한 기본값 `5`, Cloudflared `/api/v1/admin/*` 404 차단을 적용한다.

### 2) 프론트엔드·UI 스펙 리뷰 (`UI & Design Spec Reviewer`)
- **스펙 우선(캔버스 교정) 항목**:
  - `01 홈`: 56px 노란 Primary 업로드 CTA 제거 -> 검색창 1개 + 보조 업로드 텍스트 링크.
  - `02 검색`: 다국어·초성·자모 매칭(최대 5개) + 결과 없음 시 업로드 힌트 카드 노출.
  - `03 처리 대기`: 대기 광고 슬롯 및 내부 디버그(`AGY`, `heartbeat`, `last_events`) 제거 -> `N번째 · 약 N×5분` 안내만 표시(디버그는 `/dev/jobs` `D2`).
  - `04`/`24` 시안 확인용 점선 `미리보기 탭` 제외. `04` 요약 모드 ID `'summary'` 통일.
  - `14~16 가로 전체화면`: 모든 사용자 기본 기능 제공(후원자 게이트 제거). `09`에 `[비유 숨기기]`/`[이 비유가 맞지 않아요]` 추가, 일반 사용자 화면에서 유사도 `%`·`linked_node_ids`·삭제 버튼 제거.
  - `12`/`16` 질문창 근처 남은 횟수 표기, 답변 카드 조건 태그(`3인 · 기본판 기준`) 및 "AI가 만든 답변" 표기 필수. `21/22`에서 `readable === false` 칸은 `?` 점선 및 "룰북에서 직접 확인해 주세요" 안내.
- **단일 상태 스토어 & 반응형**: 세로 ↔ 가로 전체화면 전환 시 `guideMode`, `activeStepId`, `playerCount`, `selectedExpansions`, `qaOpen`, `qaTurns`를 단일 `GuideSessionStore`로 보존. 모바일 `390px` 가로 넘침 `0` 및 최소 `44px` 터치 영역 보장.

---

## 1. 7단계 실행 로드맵

| 단계 | 범위 | 핵심 산출물 | 상태 |
|---|---|---|---|
| **Phase 1** | 기준선 정리 & 브랜치 분기 | `.gitignore`(`/*.zip`), `docs/specs/*` 커밋(`develop` `6ac0fa9`), `feat/ui-redesign` 분기 | 완료 |
| **Phase 2** | 스키마 승격 · 정확 일치 캐시 격리 · API-Key LLM/토큰 상한 | `recipe.py`, `qa.py`, `config.py`, `component_layout.py`, `cache.py`, `retriever.py`, `llm_client.py`, `watcher.py`, FE types, `architecture.md` | **완료 (`fef8401`)** |
| **Phase 3** | Auth(Google OAuth+손님) · KST 원자적 쿼터 · `/api/v1/me` · 동기 캐시 분기 · 우선순위 큐 | `auth.py`, `accounts.py`, `init.sql`, `routes_auth/qa/rulebooks/internal`, Cloudflared `/api/v1/admin/*` 차단 | **완료 (`d534071`)** |
| **Phase 4** | 검색 우선 홈(`01/02`) · 다국어/초성·자모 검색 · 중복 확인(`17`) · `03` 5분 ETA | `search.ts`, 6개 파일럿 `names[]`/`rulebook_sources[]`, `SearchFirstHome`, `RulebookUploadEntry` (`17`/`03`), `api.ts`/`AssistantContext` | **완료 (`2ff0ece`)** |
| **Phase 5** | 시작 전 선택(`04`) · 확장 델타 합성 · 조건 격리 완성 | `PreStartSheet`(`04`), `AdSlots` (`ADS_ENABLED=false` 제어), `quacks`/`splendor`/`orleans` 확장 메타, 확장/판본 Q&A 전달 | **완료 (`29594c7`)** |
| **Phase 6** | 결정론적 `IconKit`/`TrackKit`/`CardAnatomy` & 가이드(`07~16`, `18`, `21`, `22`) | `GuideSessionStore` (세로↔가로 단일 스토어), `IconKit`, `TrackKit` (`track-math.ts`), `CardAnatomy`, `SlideViewer`/`QaDrawer` 개편 | **완료 (`29594c7`)** |
| **Phase 7** | `MyPage`(`05/06`) · 광고 스텁(`ADS_ENABLED=false`) · `Support`(`20`)/`Login`(`23`)/`LimitGate`(`24`) · `/dev/*`(`D1~D3`) · 격리 E2E(`3001/8001`) | 전 화면 완성, `search.ts` NFC/초성 수정, E2E 스위트(`3001/8001`), 390px 모바일/44px 터치 검증 | **완료** |
| **Phase 8** | 1차 QA 피드백 반영(`qa_feedback_20261126_web.md`: P0-1~P0-5, P1-1~P1-6, P2) | `PDF 파서/공간 정제/모드·상태변화 스키마`, `Fit-All 카메라 + Canvas IconKit`, `동적 API host + 쿠키 정합성`, `PreStart/SlideViewer 슬림화 + 뷰 전환`, `해본 게임 분리 임포트`, `스플렌더 오탈get/게스트 Q&A` | **완료** |
