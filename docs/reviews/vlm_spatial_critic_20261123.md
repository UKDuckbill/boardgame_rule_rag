# Set-of-Mark VLM Spatial Critic Verification Report (`boardgame_rule`)

> **검증 방식**: `SpatialReflectionEngine.render_set_of_mark()` 기반 Set-of-Mark(0.0~1.0 격자 + 번호 박스) VLM 시각 점검 + Playwright 다인원(최소/최대 인원수) 실렌더 테이블탑 캔버스 교차 검수
> **점검 기준**: [spatial_critic.yaml](../../backend/prompts/spatial_critic.yaml) (`경계 이탈`, `과도한 겹침 IoU > 0.35`, `배경 오인`) + 다인원 `all_players` 좌석 복제 충돌 점검
> **일시**: 2026-11-23

---

## 1. Set-of-Mark & 다인원 라이브 테이블탑에서 탐지·수정된 결함

| 게임 | 탐지 단계 | 발견된 결함 (VLM 시각 판독 근거) | 적용된 수정 |
|---|---|---|---|
| **에이지 오브 이노베이션** (`age_of_innovation`) | SoM (`p1`) & 5P 테이블탑 | ① `aoi_ref_player_*` 상단 경계(`y=0.462`)가 뒤쪽 4겹 쌓인 회색 보드 띠를 일부 포함 ② 5인 풀 테이블탑에서 `2P`/`5P` 개인 보드가 `메인 지형 보드`·`혁신 디스플레이`를 덮고 `1P` 배지(`종족+궁전`)가 가려짐 | `source_bbox` 상단을 `y=0.492, h=0.152` 로 조여 전면 사막 보드만 분리 + 중앙 보드군을 안전 영역(`x in [0.26, 0.73]`, `y in [0.30, 0.71]`) 내 `w=0.26`/`0.18`/`0.19` 및 개인 보드 `w=0.16, h=0.14` 로 재정렬 |
| **가이아 프로젝트** (`gaia_project`) | SoM (`p3`) & 2P/4P 테이블탑 | ① 2인·4인 테이블탑에서 `3P` 종족 보드가 `연구 트랙 보드` 상단을 가리고 `2P`/`4P` 보드가 양쪽 공유 보드와 충돌 ② `점수 & 부스터 보드`가 `연구 트랙 보드` 하단과 겹침 | `gp_ref_map_2p` 좌측 클리핑 여유 조정(`x=0.585, h=0.232`), 공유 보드와 `all_players` 종족 보드를 안전 영역 기준으로 분리해 2~4인 전 좌석 겹침 `0` 달성 |
| **오를레앙** (`orleans`) | 4P 테이블탑 | 4인 세팅에서 `2P`/`4P` 개인 행동 보드가 `지도 & 추종자 시장` 좌측과 `공익 사업 보드` 우측을 가림 | `orl_ref_board_*` (`x=0.40, w=0.26`)·`orl_ref_deeds_*` (`x=0.64, w=0.18`)·개인 보드 (`w=0.16, h=0.14`)로 좌석 여유 확보 |
| **돌팔이 약장수** (`quacks_of_quedlinburg`) | 4P 테이블탑 | 4인 세팅에서 `2P`/`4P` 개인 솥 보드가 `중앙 점수 & 턴 트랙 보드` 및 `재료 책자 7권` 양쪽 가장자리와 겹침 | 중앙 보드(`x=0.39, w=0.25`)·책자(`x=0.63, w=0.20`)·개인 솥 보드(`w=0.16, h=0.14`)로 분리 및 `qck_ref_books` 상단 여백(`y=0.300`) 확보 |
| **센추리: 향신료의 길** (`century_spice_road`) | SoM (`p0`) | `cen_ref_spices_*` 하단 `"Tumeric"` 라벨 끝단이 경계선에 걸려 반절림 | `y=0.256, h=0.252` 로 확장해 `"Cinnamon"`~`"Tumeric"` 4종 라벨 모두 온전하게 포함 |

---

## 2. 회귀 잠금 및 검증 게이트 결과

- **정량 불변식 테스트 추가**: [test_recipes_and_ontology.py](../../backend/tests/test_recipes_and_ontology.py) `test_tabletop_placements_and_source_boxes_do_not_collide()`
  - 동일 페이지·동일 인원수 내 `source_bbox` 간 `IoU <= 0.35` 강제 (`SpatialReflectionEngine` 임계치 일치)
  - 전 파일럿 6종 게임 × 모든 `supported_player_counts`(2~5인)에 대해 `all_players` 좌석 복제 포함 테이블탑 컴포넌트 간 겹침 `IoU <= 0.01` 강제
- **최종 게이트 통과 기록 (수정 반영 후 실행)**:
  - `make format && make lint && make audit`: 통과 (`AUDIT FINDINGS (0)`, ESLint/TypeScript 통과)
  - `uv run pytest -v`: **26 passed** (실제 PDF 픽셀 밀도 + SoM `IoU` + 다인원 테이블탑 충돌 + PostgreSQL 통합 테스트 포함)
  - `cd frontend && pnpm test`: **5 passed**
  - `cd frontend && pnpm test:e2e`: **8 passed, 2 skipped**
  - Set-of-Mark 9개 페이지 PNG 및 최소/최대 인원수(2P vs 4P/5P) 실브라우저 테이블탑 PNG 직접 시각 확인 완료
