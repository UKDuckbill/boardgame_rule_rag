# 보드게임 레시피·온톨로지 QA 체크리스트 (`RECIPE_QA_CHECKLIST.md`)

> 《혁신의 시대(Age of Innovation)》 전수 QA 과정에서 실제로 발생했던 콘텐츠 누락·BBox 크롭·UI 겹침 이슈를 재발 방지용 체크리스트로 정리한 문서입니다.
> 신규 게임 추가 또는 기존 게임(`recipe_version >= 2.0.0`) 고도화 시 **작성 완료 전 반드시 전 항목을 점검**합니다.

---

## 1. 룰북 전수 통독 및 콘텐츠 누락 방지 체크리스트

공식 룰북(PDF)의 **첫 페이지부터 부록(Appendix) 마지막 페이지까지** 목차 단위로 대조하며 아래 항목이 빠지지 않았는지 확인합니다.

- [ ] **초기 드래프트 / 세력·보드 분배 규칙**: 공용 보드 배치만 적고 *표준 분배 vs 드래프트 변형* (선택 순서, 시계/반시계, 변형 시 타일 즉시 장착 여부 등)을 건너뛰지 않았는가?
- [ ] **시작 자원 명시**: 종족/팩션/기획 보드 등에 표기된 *시작 자원(코인, 도구, 카드, 트랙 초기 전진, 특수 파워 배분 예외)*을 구체 수치와 함께 적었는가?
- [ ] **초기 기물 배치 순서 & 특수 시작 예외**: 초기 작업장/일꾼/영토 배치가 *스네이크 순서(선→끝 후 끝→선 역순)*인지 여부와 예외 종족·세팅을 포함했는가?
- [ ] **공용 보조 컴포넌트 설명**: 턴 순서 보드(홀/짝 라운드 열), 중립 건물, 다리(Bridge), 부속 기물 등 서브 메커니즘과 획득 시점 제약을 설명했는가?
- [ ] **인원수별 분기 및 전용 규칙**: `2인 전용 더미/오토마`, `2~3인 vs 4~5인` 양면 보드, 인원별 타일 수량(`인원+1`, `인원+3` 등)을 `player_counts` 분기와 함께 반영했는가?
- [ ] **정리(Phase III / Cleanup) 전체 단계 & 마지막 라운드 예외**: 자원/코인 누적, X-토큰/마커 제거, 타일 뒤집기 순서 및 *최종 라운드 생략 규칙*을 명시했는가?
- [ ] **종료 점수 & 동점 처리 (Tie-breaker)**: 영역/트랙/잔여 자원 환산 비율(예: `5코인 = 1점`), `0레벨 무득점` 같은 하한 예외, 동점 처리 규칙까지 포함했는가?
- [ ] **부록(Appendix) 제한 조건**: 특정 라운드 배치 금지, 선착순 1명 제한, 1회성/라운드당 1회 제한 등을 `ExceptionRule` 또는 `Ruling` 노드로 추출했는가?

---

## 2. 한/영(`ko`/`en`) 이중언어 동기화 체크리스트

`recipe_version >= 2.0.0` 레시피는 [test_recipes_and_ontology.py](file:///Users/hyunho.jeong/개인/boardgame_rule/backend/tests/test_recipes_and_ontology.py) 의 자동 게이트(`test_v2_detailed_recipes_bilingual_and_overlay_completeness`)로 검사됩니다.

- [ ] **레시피 메타**: `tagline_en`, `official_pdf.notes_en` 작성
- [ ] **챕터·스텝**: 모든 챕터의 `title_en`, `summary_en` + 모든 스텝의 `title_en`, `subtitle_dense_en`, `subtitle_concise_en` 작성
- [ ] **컴포넌트·화살표**: 모든 `overlay_refs`의 `label_en`, `count_badge_en`, `fallback_icon.short_label_en`/`quantity_label_en` 및 `action_arrows[].label_en` 작성
- [ ] **온톨로지**: `nodes[]`의 `title_en`, `description_en`과 `SIMILAR_TO` 엣지의 `delta_note_en` 작성

---

## 3. 컴포넌트 오버레이(`overlay_refs`) & `source_bbox` 품질 기준

1. **전 챕터 커버리지 (빈 크롭 뷰 방지)**
   - [ ] `setup` 첫 스텝에만 보드를 올리고 나머지 스텝/챕터를 비워 두지 않았는가?
   - [ ] `overview`, `setup`(드래프트·개인 세팅·초기 배치 포함), `round_flow`, `core_actions`, `cleanup`, `end_game` **모든 챕터에 최소 1개 이상의 `overlay_refs`** 를 연결해, 사용자가 어느 슬라이드에서 `룰북 원본 크롭 뷰`를 열어도 관련 컴포넌트가 바로 보이도록 구성했는가?
2. **`COMPONENTS` 페이지 우선 크롭 & 텍스트 혼입 방지**
   - [ ] 본문 설명 페이지(`p.19` 등)의 작은 예제 이미지를 억지로 잘라 주변 설명 글자나 `APPENDIX` 제목이 함께 잘려 들어오지 않았는가? 가능한 한 **컴포넌트 일람 페이지(`COMPONENTS`)** 에서 깨끗한 기물/타일 이미지만 분리 크롭한다.
   - [ ] PDF 위에 BBox 사각형을 직접 그려 캡션 글자 침범·윗칸 잘림 여부를 사전 확인한다.
3. **동일 컴포넌트 = 동일 `ref_id` 재사용**
   - [ ] `test_source_bboxes_do_not_collide`가 동일 페이지 내 서로 다른 `ref_id` 간 IoU `<= 0.35`를 강제하므로, 후속 스텝에서 기존 보드·타일을 다시 강조할 때는 **새로운 `ref_id`를 만들지 말고 동일 `ref_id`를 재사용**한다.

---

## 4. 2D 테이블탑 레이아웃 & 라벨 겹침 방지 기준 (`2P~N인`)

1. **중앙 보드 하단 한계선 준수 (`y <= 0.65`)**
   - `all_players` 개인 보드는 `1P` 하단 `y=0.82`에 배치되므로, 중앙 공용 보드·타일은 `y <= 0.65` 위로 유지해 `1P` 상단 배지(`종족+궁전` 등)와 겹치지 않게 한다.
2. **2~5인 공통 안전 코너 활용 (`persist: false`)**
   - 전 인원수 좌석 배치를 피하는 외곽 4개 안전 포켓 `(0.16, 0.365)`, `(0.84, 0.365)`, `(0.17, 0.81)`, `(0.83, 0.81)` 에 단계별 일시(`persist: false`) 컴포넌트를 배치한다.
3. **라벨 길이 분리 (`label` vs `count_badge`)**
   - 캔버스 위 라벨 박스는 좌우 인접 보드와 겹칠 수 있으므로 `label`은 간결하게(`한글 8자 / 영문 14자 내외`) 유지하고, 수량/인원/예외 정보(`#17+인원+1`, `1~3인면`, `Lv.8 열쇠`)는 `count_badge`로 분리한다.
4. **자동 검증 + Playwright 시각 QA**
   - [ ] `cd frontend && pnpm test` (`tabletop_layout.test.ts` 전 인원수 겹침 `IoU <= 0.01`) 통과
   - [ ] `uv run pytest backend/tests/test_recipes_and_ontology.py -v` 통과
   - [ ] Playwright로 최소 1회 실제 렌더링(`테이블탑 뷰 2인·최대인원`, `룰북 원본 크롭 뷰`, `KO/EN 전환`) 스크린샷을 확인해 라벨 가림 및 BBox 잘림이 없는지 최종 점검한다.
