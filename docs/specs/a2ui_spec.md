# A2UI 도식 스펙 (v0.2, 2026-11-27)

- **범위:** 가이드 장면의 도식(무대) 그리기, 그 데이터 계약, 생성 파이프라인에 대한 요구.
- **정답 순서:** 이 문서 → 캔버스 "A2UI 도식" 페이지 → `entry_flow_search_first.md` §10. 정책과 숫자는 `entry_flow_search_first.md`가 정답입니다.
- **디자인:** https://claude.ai/artifact/ChQ4xpU5hZUYNtKkqjbS1j, 페이지 "A2UI 도식". 저장소 사본은 `docs/design/canvas/`(이미지 `shots/a2ui/`)입니다.
- **근거:**
  - `docs/reviews/a2ui_gap_20261127.md`(디자인 대조)
  - `docs/reviews/a2ui_independent_review_20261127.md`(독립 리뷰. 아래 "리뷰 반영" 표시는 이 문서의 항목 번호)
- **v0.2 변경:** 독립 리뷰 S1~S11을 반영했습니다.
  - 렌더러: DOM/SVG 장면별
  - 원본 하나 원칙: 이동은 `mutations`, 그리기는 `icon`
  - 구역 이름 통일: `to_zone_id`
  - 모양 어휘 하나 + 고쳐 받기
  - 레시피 단계 분할
  - 옛 레시피 변환
  - 범위: 카드 + 보드 · 개인 보드 해부도(큰 구역만), 하위 구역은 나중

---

## 1. 원칙

1. **장면마다 다른 그림.** 스텝의 `scene.type`이 그리는 방식을 정합니다(§3). 모든 장면을 전체 테이블로 줄여 그리지 않습니다.
2. **도식만.** 화면에 실물 PDF 크롭을 쓰지 않습니다. 실물 단서는 생김새 한 줄(`appearance`)과 룰북 p.N(`source_page`)입니다. 크롭은 생성 단계의 근거로만 씁니다.
3. **같은 사실은 한 곳에만.**
   - 이동 · 배치 → `mutations[]`
   - 그리는 법 → `components[].icon`
   - 구역 → 해부도 `component_layouts[component_id].zones`
   - 생김새 → `components[].appearance`
   - 다른 필드에 같은 값을 다시 적지 않습니다(리뷰 S5 · S6).
4. **읽을 수 있는 크기.** 축소 비율로 크기를 정하지 않습니다.

   | 요소 (390px 세로) | 최소 |
   |---|---|
   | 칩 · 토큰 | 40px |
   | 카드 높이 | 56px |
   | 큐브 · 마커 | 24px |
   | 아이콘 안 글자 | 11px |
   | 캡션 | 13px |
   | 터치 영역 | 44px |

   한 줄에 다 안 들어가면 줄이지 말고 줄을 바꾸거나 "+N"으로 접습니다. 무대 폭 358px 기준으로 칩 6개, 카드 5열(덱 + 4장)이 들어갑니다.
5. **세 구역.** 중앙(메인 보드 · 공용 시장 · 공용 덱), 공급처, 내 영역. 기물은 구역 경계를 넘지 않습니다. 다른 플레이어는 "같은 배치" 표시로 대신합니다.
6. **어느 장면에서나 누르면 설명.** 기물 · 구역을 누르면 팝오버에 이름 · 수량 · 역할 한 줄(`summary`) · 생김새 · 구역 뜻 · p.N이 나옵니다.
7. **배치는 데이터로 계산합니다.**
   - 격자는 `icon.layout`, 줄 순서는 `icon.variants` 순서, 테이블은 구역별 흐름 배치를 따릅니다.
   - 좌표를 LLM이나 백엔드 해결기에서 받지 않습니다. `placement.x/y/w/h`, `layout_solver.py`, `action_arrows`는 도식 화면에서 쓰지 않습니다(리뷰 S9).

## 2. 렌더링 구조 (리뷰 §3)

- **DOM/SVG, 장면별 렌더러, 공통 부품 하나.**
  - `SceneStage`가 `scene.type`으로 `ComponentFocus` · `TableScene` · `ActionFlow` · `Anatomy` · `TrackScene` · `ConceptScene` 중 하나를 고릅니다.
  - 모든 렌더러는 기물을 `Piece`(SVG) 하나로 그립니다. 지금 두 갈래인 `IconKit.tsx`와 캔버스 `drawCanvasIconKit`는 `Piece`로 합칩니다.
- **960×560 캔버스 + 카메라(`TabletopStage`)는 쓰지 않습니다.** 이 방식은 390px에서 글자가 3.5px로 줄어들어(리뷰 S1) 무엇을 해도 읽을 수 없습니다. `PdfCanvasOverlay.tsx`(사용처 없음)도 지웁니다.
- **화면 틀(390×844):**
  - 위: 나가기 · 게임 이름 · 인원 칩 · 6챕터 바 · "N. 챕터 · 장면 i / n"
  - 가운데: 무대(330~470px)
  - 아래: 큰 자막(상세 / 간결) · 질문 · 이전 / 다음
- **무대 아래 누적 기물 목록은 없앱니다.** 전체 목록은 오른쪽 위 "배치된 기물 (N)" 팝오버로 옮깁니다.
- **가로(14 · 15):** 무대가 화면 전체. 행동 장면은 왼쪽에 맥락(진열), 오른쪽에 행동을 두는 2단 구성입니다. 해부도 · 트랙도 가로에서 그립니다.
- **애니메이션:**
  - 이동 하나 = {기물, 갈래, 개수, 출발 상자, 도착 상자}. 출발 · 도착 요소의 화면 좌표를 재서 곡선으로 옮깁니다.
  - 개수만큼 0.15초 간격으로 반복하고 도착 상태를 남깁니다. "다시 보기"는 시작 상태로 되돌립니다.
  - `prefers-reduced-motion`이면 화살표와 결과만 보여 줍니다.
- **상태 누적(리뷰 S9):**
  - 2장 세팅과 `table` 장면만 앞 스텝의 `place`를 쌓습니다. `action_flow` · `concept` · `anatomy`는 자기 시작 상태(`scene.before`)를 가진 독립 장면입니다.
  - 테이블 자리는 구성물 id 순으로 정렬한 뒤 구역별로 흘려 배치합니다. 스텝 순서가 바뀌어도 자리가 바뀌지 않게 하기 위해서입니다.

## 3. 장면 종류 (`SlideStep.scene`)

```python
class StepScene(BaseModel):
    type: Literal["component_focus","table","action_flow","track","anatomy","concept"]
    focus_component_ids: list[str] = []        # 최대 3
    zone_ids: list[str] = []                   # anatomy: 이 장면에서 짚을 구역
    focus_zone_ids: list[str] = []             # "{component_id}#{zone_id}"
    track_id: str | None = None                # 트랙 참조는 track_id 하나로 (리뷰 S8)
    from_cell: int | None = None; to_cell: int | None = None
    before: list[PieceAt] = []                 # 시작 상태 {component_id, variant_id, at, amount}

class ActionVariant(BaseModel):              # SlideStep.action_variants (08 상단 탭)
    label: str; label_en: str | None = None
    mutation_indexes: list[int]                # 이 갈래의 이동 = 이 스텝 mutations 의 부분집합
    rule_note: str | None = None; rule_note_en: str | None = None   # "보유 한도 10개"
```

| type | 디자인 | 그리는 법 |
|---|---|---|
| `component_focus` | 07 · 14 | `focus_component_ids`의 기물만 크게. `layout`이면 줄마다 덱 + 공개 장수, 줄 i = `variants[i]` 색. 배지 "4장 × 3줄" |
| `table` | 11 · A5 | 세 구역. 세팅 누적에서는 이전 기물을 45% 불투명도 · 라벨 숨김으로, 현재 스텝 기물을 또렷하게 + 지시선 캡션("라운드 마커 → 라운드 트랙 1칸") |
| `action_flow` | 08 · 15 | 그 스텝 `mutations` 중 출발 ≠ 도착인 것을 그립니다. 출발 상자는 위, 도착 상자는 아래. 상자는 구역(공급처 · 내 앞) 또는 구성물 구역(`comp#zone`). 흐름이 둘이면(낸다 + 가져온다) 상자 둘을 위아래로 둡니다. `action_variants`는 탭, `rule_note`는 도착 상자 모서리 |
| `anatomy` | 13b · A6 · A7 | §5. 고른 구역 외에는 어둡게 처리(스포트라이트), 칩은 짧은 이름, 제목은 "① 위치 · 이름", 본문은 뜻. 이전 / 다음이 구역 단위로 넘깁니다(**스텝 안 하위 단계**: 진행률 · 이어 보기 · 질문 문맥에 구역 번호를 함께 저장) |
| `track` | 21 · 22 | 펼친 띠, 칸은 우리가 그림, 구석 미니맵, 숫자 호 화살표(+3). 긴 트랙은 카메라가 따라감. `scene.type == "track"`일 때만 트랙을 보여 줍니다 |
| `concept` | A0 | 그 개념 기물만 단독으로 |

- **08에 아직 디자인이 없는 행동:** 내고 받기, 보드 칸에 놓기, 뒤집기, 플레이어 사이 이동. 위 "상자 둘" 규칙으로 그리되 **디자인 보드 추가가 필요합니다**(§10).
- **부품이 많은 게임의 `table`:** 구성물이 12종을 넘으면 구역마다 접어 "+N"으로 보여 주고, 누르면 펼칩니다.

## 4. 구성물 (`GameRecipe.components[]`) — 그리기의 유일한 원본

```python
class IconVariant(BaseModel):
    variant_id: str; label: str; label_en: str | None = None; color_hex: str | None = None
    count: int | None = None; count_formula: str | None = None
    count_by_players: dict[str, int] | None = None     # {"2": 4, "3": 5, "4": 7} (일차식이 아닐 때)

class ComponentIcon(BaseModel):
    shape: IconShape                    # 어휘는 §7-3 한 곳
    color_hex: str | None = None; player_color: bool = False
    label: str; label_en: str | None = None     # 아이콘 안 글자(한글 1~4 · 영문 1~8 권장)
    variants: list[IconVariant] = []
    layout: GridLayout | None = None    # {rows, cols, with_deck}. 줄 i = variants[i]
    stack: bool = False
    faces: Faces | None = None          # {front_label, back_label, front_color_hex, back_color_hex}

class GameComponentSpec:                # 기존 + 아래
    icon: ComponentIcon | None = None
    summary: str | None = None; summary_en: str | None = None   # 역할 한 줄(팝오버)
    appearance: str | None = None; appearance_en: str | None = None
    source_page: int | None = None
    has_anatomy: bool = False
```

- **지울 것:**
  - `display_pattern`, `display_count`: `icon`에서 계산합니다.
  - `short_label`: `icon.label`과 겹칩니다.
  - `board_zones`, `BoardZone`, `RelBox`: 해부도로 대체합니다(리뷰 S4 · S6).
- **옛 데이터:** `overlay_refs[].fallback_icon`은 옛 레시피 읽기 전용입니다. `icon`이 없을 때만 쓰고, 갈래 없는 단색으로 그리며 긴 라벨은 캡션으로 옮깁니다.
- **플레이어 색:** 화면 고정 팔레트입니다(P1 빨강 · P2 파랑 · P3 초록 · P4 노랑 · P5 보라, 디자인 18). 레시피에 적지 않습니다.

## 5. 구성물 해부도 (`GameRecipe.component_layouts[component_id]`)

| `anatomy_class` | 대상 | 구역 | 화면 | 이번 범위 |
|---|---|---|---|---|
| `card` | 카드 · 타일 · 작은 토큰 | 3~6개, 1단계 | 13b | **예** |
| `player_board` | 개인 · 세력 보드 | 큰 구역 3~7 + 하위 | A6 | **예 — 큰 구역만**(`max_depth=1`) |
| `board` | 메인 · 공용 보드 · 지도 | 큰 구역 4~10 + 하위, 반복 칸은 `repeat_count` | A7 미니맵 + 확대 | **예 — 큰 구역만**(`max_depth=1`) |
| `track_board` | 트랙이 주인인 보드 | 트랙 1 + 특수 표시 | 21 · 22 | 트랙과 함께 |

- **범위 결정(사용자, 2026-11-27):** 메인 보드 구역 설명이 필요하므로 **보드 · 개인 보드 해부도도 이번 범위**입니다. 리뷰(§6)가 지적한 좌표 · 비용 위험은 이렇게 줄입니다.
  - **큰 구역만(`max_depth=1`).** 큰 구역은 좌표가 ±0.05 틀려도 짚는 곳이 크게 어긋나지 않습니다. 하위 구역(칸 단위)과 그 구역을 가리키는 `to_zone_id`는 D1 좌표 보정(해부도 rect 편집)과 토큰 측정 뒤에 `max_depth=2`로 엽니다.
  - 보드는 게임당 메인 보드 + 개인 보드 + 공용 보드 최대 3종, 카드는 최대 5종입니다(합 8종 이하).
  - 화면은 A7(미니맵 + 큰 구역 확대) · A6(개인 보드 스포트라이트)입니다. 큰 구역을 확대했을 때의 내용은 구역의 `note` · `example` · `slot_count`로 그립니다.

```python
class ComponentZone(BaseModel):          # 기존 + 아래
    zone_id: str; parent_zone_id: str | None = None
    label: str                             # 위치 말 "왼쪽 위"
    short: str                             # 이름 "점수" (1~4자 권장)
    role: Literal["info","cost","reward","effect","track","slot","supply","action_space","region","display","decor"]
    rect: tuple[float, float, float, float]; order: int; explain: bool = True
    note: str | None = None                # 뜻 문장(해요체)
    value_type: Literal["number","icons","icon_number","text","color","slots","none"] = "none"
    example: Any | None = None             # 도식에 채워 그릴 예시 값: "1" 또는 [{icon_id, amount}] (리뷰 S8)
    icon_ids: list[str] = []
    slot_count: int | None = None; slot_shape: str | None = None; accepts: list[str] = []; capacity_note: str | None = None
    track_id: str | None = None; track_label: str | None = None; track_group_id: str | None = None
    branches: list[dict] = []; topology: str | None = None; path: list[tuple[float, float]] | None = None
    repeat_count: int | None = None; player_counts: list[int] | None = None
    linked_node_id: str | None = None; rule_page: int | None = None; needs_review: bool = False

class ComponentLayout(BaseModel):        # 키 = component_id. 지금 필수인 ref_id 는 선택으로 (recipe.py:260)
    component_id: str; ref_id: str | None = None
    anatomy_class: Literal["card","player_board","board","track_board"]
    shape: IconShape; aspect: float | None = None; dominant_colors: list[str] = []
    zones: list[ComponentZone] = []
    faces: list[FaceDiff] = []; variants: list[FactionDiff] = []
    confidence: float = 0.0

class IconLegendEntry(BaseModel):        # GameRecipe.icon_legend
    icon_id: str; label: str; label_en: str | None = None
    kind: Literal["resource","action","condition","timing","score","other"]
    meaning: str | None = None; appearance: str | None = None; rule_page: int | None = None; needs_review: bool = False
```

- **질문 답변:** 현재 장면 구성물의 구역 `note`와 `icon_legend`를 검색 문맥에 넣습니다.
- **트랙:** `TrackSpec`에 `label` · `label_en` · `component_id` · `group_id` · `edges`(갈림길)를 추가합니다. `track_id` 하나로 구역 · 장면 · 칸 데이터를 잇습니다.

## 6. 이동과 놓기 (`ComponentMutation`) — 유일한 원본

```python
class ComponentMutation:                 # 기존 + 아래
    amount: int | None                     # 숫자만. 설명은 amount_note
    amount_note: str | None = None; amount_note_en: str | None = None
    variant_id: str | None = None          # icon.variants 의 갈래
    from_component_id: str | None = None; from_zone_id: str | None = None   # 출발 (+ 기존 from_zone)
    to_component_id: str | None = None;   to_zone_id: str | None = None     # 도착 (+ 기존 to_zone)
```

- `to_board_zone`은 `to_zone_id`로 이름을 바꿉니다(리뷰 S4). 값은 `to_component_id` 해부도의 `zone_id`입니다.
- 자막의 인원 토큰 `{qty:component_id}`는 현재 인원의 값(`count_by_players` → `amount_formula` → `amount` 순)으로 바꿉니다. 바꿀 수 없으면 숨기고 경고합니다.
- 이동 바의 라벨은 `→ {to_component_id의 label}`(+ 구역 short)입니다. 출발 기물 이름을 목적지로 쓰지 않습니다.
- `scene.moving`, `scene.from/to`, `action_arrows`는 **두지 않습니다.** `action_arrows`는 옛 레시피 읽기 전용입니다.

## 7. 생성 파이프라인

### 7-1. 단계와 프롬프트

```
용어집 → 카탈로그 → [해부도(card · board · player_board, 큰 구역만) → 트랙 칸] → 온톨로지 → 구성물(4a) → 레시피(4b, 챕터별) → 판정
```

| 단계 | 프롬프트 | 출력 | 지금 코드 |
|---|---|---|---|
| 카탈로그 | `ingest_catalog` 1.6 | 외형, 아이콘 초안(`fallback_icon` + variants · layout · stack · faces), `needs_anatomy` · `anatomy_class` | 호출됨 |
| 해부도 | `ingest_component_layout` 2.2 (`max_depth`) | §5, 아이콘 사전 누적(순서대로 호출) | **호출 안 됨** → 연결 |
| 트랙 칸 | `ingest_track_cells` 0.1 | `tracks[].cells` | **호출 안 됨**. 트랙 선택 · 이미지 수집 코드가 먼저 필요 |
| 구성물(4a) | **`ingest_components` 1.0 (신규)** | `components[]`(§4) | 신규 |
| 레시피(4b) | `ingest_recipe` 1.8 | 챕터별 스텝, `scene`, `mutations`, `action_variants`, coverage | 호출됨 → 챕터별로 나눠 호출 |

### 7-2. 레시피 단계 예산 (리뷰 S2)
- 지금은 출력 4,096토큰 한 번에 6챕터를 받고, 입력을 자릅니다(카탈로그 3,500자, 온톨로지 6,000자, `llm_ingest.py:311-329`).
- **바꿀 것:**
  - 4a(구성물)와 4b(스텝)로 나눕니다.
  - 4b는 `chapter_ids`로 챕터를 나눠 부르고 코드가 합칩니다(예: [overview, setup] / [core_concepts, round_flow] / [core_actions, end_game]).
  - 입력은 자르지 말고 필요한 필드만 추려 넣습니다.
  - `max_tokens`는 실측으로 정합니다.
- 레시피 입력 `components_json`은 4a 결과에 구성물별 `anatomy_zones: [{zone_id, short, role}]`를 붙인 것입니다. 지금 코드는 용어집의 `components`를 넣고 있습니다(`llm_ingest.py:305-307`).

### 7-3. 모양 어휘 하나 + 고쳐 받기 (리뷰 S7)
- **어휘:** 프롬프트의 `{icon_shape_vocab}`에 코드가 넣습니다. 프롬프트에 직접 적지 않습니다. 값은 `IconShape`의 아래 부분집합입니다.
  `card_square · card_std · card_large · card_small · card_diamond · tile_square · tile_hex · tile_rect · tile_round · chip · coin · cube · meeple · pawn · disc · first_player · die · bag · board · player_board · track_board`
- **고쳐 받기:** 아이콘 · 해부도 필드는 `GameRecipe.model_validate` 전에 정리합니다. 표시용 값 때문에 레시피 전체를 실패시키지 않습니다.

  | 받은 값 | 고치는 법 |
  |---|---|
  | 모르는 모양 | `kind` 기준 기본 모양으로 바꾸고 검수 메모 |
  | 긴 `label` | 캡션으로 넘기고 아이콘 라벨은 앞 4자 |
  | 모르는 `icon_id` · `zone_id` | 버리고 검수 메모 |

  `Literal` · `max_length`는 이 정리 뒤에만 겁니다.

### 7-4. 옛 레시피 6권 (리뷰 S10)
- 화면에서 매번 추정하지 않습니다. **재생성을 기본으로** 합니다(6권뿐이고 새 프롬프트가 필요).
- 재생성 전까지는 한 번만 돌리는 변환 스크립트로 `scene`을 써 넣습니다. 기준은 **챕터가 아니라 스텝 내용**입니다.

  | 스텝 내용 | scene |
  |---|---|
  | 출발 ≠ 도착인 mutation이 있음 | `action_flow` |
  | 새 구성물 1~2개를 놓음 | `component_focus` |
  | 새 구성물 3개 이상, 또는 그 밖 | `table`(현재 스텝 기물 강조) |
  | 3장 | `concept` |

- 참고: 5장 스텝에 mutation이 없는 게임이 3개(가이아 · 오를레앙 · 크베들린부르크)라서, 변환만으로는 08 장면이 나오지 않습니다.

## 8. 판정 (자동 검사)

| 검사 | 수준 |
|---|---|
| `amount`가 숫자가 아님 | 오류 |
| `to_zone_id` · `from_zone_id` · `focus_zone_ids`가 해부도에 없음 | 오류 |
| `action_variants.mutation_indexes`가 범위를 벗어남 | 오류 |
| `variant_id`가 그 구성물 `icon.variants`에 없음 | 오류 |
| `icon_ids`가 `icon_legend`에 없음, `accepts`가 `components[]`에 없음 | 경고 + 버림 |
| 자막 · 라벨에 색 · 레벨 이름이 나오는데 `icon.variants`가 비어 있음 | 경고 |
| `action_flow` 장면에 출발 ≠ 도착인 mutation이 없음 | 경고 |
| `explain` 구역의 `note` 채움률 70% 미만 | 경고 |
| 자막에 바꿀 수 없는 `{qty:}` 토큰, 인원 분기 문장 | 경고 |

## 9. 만드는 순서와 완료 기준 (리뷰 §5)

1. **`Piece`(SVG)와 `components[].icon` 스키마.** 디자인 18의 카드 색 띠 · 칩 · 큐브 · 미플 · 더미 · 양면을 그립니다.
2. **`ComponentFocus`(07)와 `ActionFlow`(08).** **손으로 쓴 스플렌더 기준 JSON**(`frontend/e2e/fixtures/a2ui_splendor.json` 권장)으로 디자인과 나란히 맞춥니다. LLM 품질과 렌더러 품질을 분리해서 봅니다.
3. **`TableScene`(11 · A5)과 옛 레시피 변환 스크립트.**
4. **해부도 단계 연결(카드 + 보드 · 개인 보드 큰 구역) + `Anatomy`(13b · A6 · A7).** 메인 보드 큰 구역 설명은 1장 개요의 `anatomy` 장면으로 넣습니다.
5. **트랙(21 · 22).** 트랙 선택 · 이미지 수집 코드가 먼저입니다.
6. **레시피 단계 분할(§7-2) + 6권 재생성.**
7. **보드 하위 구역(`max_depth=2`)과 `to_zone_id`.** D1 해부도 rect 보정과 토큰 측정 뒤입니다.

**완료 기준**
- `docs/reviews/a2ui_compare/` 4장면을 같은 조건으로 다시 찍어 디자인과 같은 구성인지 확인합니다(기물 수 · 색 · 배치 · 글자 크기). 1~2단계는 기준 JSON으로, 6단계 뒤에는 생성 데이터로 확인합니다.
- 스플렌더 개발 카드 해부도가 13b의 4구역(점수 · 보너스 · 비용 · 그림)과 예시 값으로 나와야 합니다.
- 메인 보드가 있는 게임(World Order 또는 가이아)의 1장에 메인 보드 큰 구역 설명(A7 방식)이 나와야 합니다.
- 390px에서 §1-4의 최소 크기를 지켜야 합니다.

## 10. 열린 항목

- **디자인 보드 필요:**
  - 08 변형(내고 받기, 보드 칸에 놓기, 뒤집기, 플레이어 사이 이동)
  - 부품이 많은 게임의 11(접기)
  - 강한 비대칭의 세력 보드
- 04 광고 → 선택 화면 분리 보드(메모만 고침)
- 보드 해부도의 좌표 정확도(Haiku). D1 보정 범위는 측정 후 정합니다.
