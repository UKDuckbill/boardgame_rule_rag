# 디자인 캔버스 내보내기

- 원본: https://claude.ai/artifact/ChQ4xpU5hZUYNtKkqjbS1j (버전 `1795747316-fc40`)
- 이 폴더는 **자동 생성**입니다. 직접 고치지 말고 캔버스를 고친 뒤 다시 내보냅니다(아래 절차).
- 보드 원본: `*.dc.html`(브라우저로 바로 열림, `_runtime/` 사용) · 이미지: `shots/{페이지}/{보드}.png`
- 기준 문서: A2UI는 `docs/specs/a2ui_spec.md`, 정책은 `docs/specs/entry_flow_search_first.md`. 캔버스와 다르면 스펙이 우선입니다.

## 일반 사용자 (`user`)

| 보드 | 파일 | 크기 | 이미지 |
|---|---|---|---|
| 01 홈 — 검색 + 룰북 업로드 | `Main.dc.html` | 390×844 | [보기](shots/user/Main.png) |
| 02 홈 — 검색 결과 | `Search.dc.html` | 390×844 | [보기](shots/user/Search.png) |
| 03 설명 만들기 요청됨 (비동기 처리) | `Processing.dc.html` | 390×844 | [보기](shots/user/Processing.png) |
| 04 완성된 룰북 열기 — 짧은 광고 + 확장 · 인원 · 목적 | `AdGate.dc.html` | 390×860 | [보기](shots/user/AdGate.png) |
| 05 마이페이지 | `MyPage.dc.html` | 390×1250 | [보기](shots/user/MyPage.png) |
| 06 마이페이지 › 해본 게임 | `MyPlayed.dc.html` | 390×844 | [보기](shots/user/MyPlayed.png) |
| 09 가이드 — 아는 게임 비교 자막 | `GuideAnchor.dc.html` | 390×844 | [보기](shots/user/GuideAnchor.png) |
| 12 룰 질문 채팅 (세로 시트) | `QaSheet.dc.html` | 390×844 | [보기](shots/user/QaSheet.png) |
| 13 플레이 요약표 | `PlayerAid.dc.html` | 390×844 | [보기](shots/user/PlayerAid.png) |
| 16 가로 — 룰 질문 패널 | `QaPanelLand.dc.html` | 844×390 | [보기](shots/user/QaPanelLand.png) |
| 17 업로드 세부 상태 (이름 힌트 · 오류 · 같은 게임 확인) | `UploadStates.dc.html` | 1250×844 | [보기](shots/user/UploadStates.png) |
| 19 B·C안 — 상단 배너 광고 | `GuideBanner.dc.html` | 390×844 | [보기](shots/user/GuideBanner.png) |
| 20 후원하기 — 월 1,900원 · 3,900원 | `Support.dc.html` | 390×844 | [보기](shots/user/Support.png) |
| 23 로그인 (Google · 손님) | `Login.dc.html` | 390×844 | [보기](shots/user/Login.png) |
| 24 이용 한도 안내 (손님 · 회원 · 후원) | `LimitGate.dc.html` | 390×844 | [보기](shots/user/LimitGate.png) |

**메모 원문**

- **홈 원칙 (모바일 우선)** (`s1`)
  · 입력창 하나 + 작은 보조 링크 'PDF 바로 올리기' (큰 버튼 아님)
  · 카탈로그 필터·히어로 문구 제거 (검색만)
  · 우측 상단 마이페이지 아이콘만
  · 검색 결과가 없으면 그 자리에서 업로드로 연결
- **가이드 원칙 (탐스크식)** (`s2`)
  · 위: 6챕터 진행 바, 인원수 칩
  · 기물·보드: 가운데 크게 + 수량 배지
  · 행동: 아이콘이 공급처 → 내 앞으로 이동
  · 아래: 큰 자막 (상세/간결) + 아는 게임 비교 한 줄
  · 질문하기는 아래 시트로
  · 휴대폰을 눕히면 가로 전체화면
- **가로 전체화면** (`s4`)
  · 무대가 화면 전체, 크롬은 겹쳐서 표시
  · 좌우 끝을 누르면 이전/다음
  · 질문하기는 오른쪽 패널, 무대는 왼쪽으로 줄어듦
  · 몇 초 지나면 위쪽 바가 자동으로 사라짐
  · 가로 화면은 모든 사용자 기본 기능 (확정). 후원 혜택은 광고 제거 · 하루 한도 · 우선 처리
- **광고 운영 (확정)** (`s3`)
  · 상단 고정 배너 (19). 하단은 이전/다음 버튼 근처라 제외
  · 완성된 룰북을 열 때 짧은 광고: 최대 15초, 5초 뒤 건너뛰기, 같은 사람 2시간에 한 번 → 끝나거나 건너뛰면 04 선택 화면. 광고가 도는 동안 04를 조작하지 않음(광고 정책). 04에는 상단 배너만
  · 3초 안에 광고가 안 뜨면 그냥 넘어감
  · 후원하면 배너와 짧은 광고 모두 없음 (20)
  · 설명 재생 중 화면을 가리는 광고 없음 · 03 생성 요청 화면에도 광고 없음
- **등급 (확정)** (`s9`)
  · 손님: 검색 · 전체 설명 · 이미 있는 답만. 새 질문 · 업로드 불가
  · 회원(Google): 새 질문 하루 10회, 업로드 하루 1권
  · 후원 1 (월 1,900원): 광고 없음, 새 질문 하루 25회, 업로드 하루 1권
  · 후원 2 (월 3,900원): 광고 없음, 새 질문 하루 40회, 업로드 하루 3권 · 우선 처리
  · 한도는 모두 하루 단위, 자정 초기화. 월 한도 없음
  · 질문 한도는 매일 다 써도 후원료(실수령) 안에 들어가게 맞춤
  · 이미 있는 답(같은 질문)과 이미 있는 게임 업로드는 세지 않음

## 개발자 (`dev`)

| 보드 | 파일 | 크기 | 이미지 |
|---|---|---|---|
| D1 좌표 보정 (HITL) | `DevHitl.dc.html` | 1440×900 | [보기](shots/dev/DevHitl.png) |
| D2 룰북 생성 작업 모니터 | `DevJobs.dc.html` | 1440×900 | [보기](shots/dev/DevJobs.png) |
| D3 답변 검수 큐 | `DevQa.dc.html` | 1440×900 | [보기](shots/dev/DevQa.png) |

**메모 원문**

- **화면 분리 기준** (`s7`)
  · 일반 사용자: 검색, 업로드, 가이드, 질문, 마이페이지
  · 개발자: 좌표 보정, 작업 상태(heartbeat, job id, 검증 오류), 답변 검수(judge 결과, 피드백 큐), 노드 id 표시, 테스트 업로드 삭제
  · 진입: 개발자 계정으로 로그인했을 때만 마이페이지 맨 아래에 '개발자 모드' 메뉴 노출
  · 데스크톱 전용 레이아웃

## A2UI 도식 (`a2ui`)

| 보드 | 파일 | 크기 | 이미지 |
|---|---|---|---|
| A0 장면 종류 — 장면마다 다른 그림 | `A2uiScenes.dc.html` | 1440×1000 | [보기](shots/a2ui/A2uiScenes.png) |
| 07 기물 소개 (component_focus) | `GuideComponent.dc.html` | 390×844 | [보기](shots/a2ui/GuideComponent.png) |
| 08 행동 흐름 (action_flow) | `GuideAction.dc.html` | 390×844 | [보기](shots/a2ui/GuideAction.png) |
| A5 세팅 누적 — 3구역 · 지금 놓는 것만 또렷하게 (table) | `A2uiSetupStack.dc.html` | 390×844 | [보기](shots/a2ui/A2uiSetupStack.png) |
| 11 전체 테이블 + 기물 확대 (table) | `GuideFallback.dc.html` | 390×844 | [보기](shots/a2ui/GuideFallback.png) |
| 13b 카드 읽는 법 (anatomy · card) | `GuideCardAnatomy.dc.html` | 390×844 | [보기](shots/a2ui/GuideCardAnatomy.png) |
| A6 개인 보드 읽는 법 (anatomy · player_board) | `A2uiPlayerBoard.dc.html` | 390×844 | [보기](shots/a2ui/A2uiPlayerBoard.png) |
| A7 메인 보드 읽는 법 — 미니맵 + 확대 (anatomy · board) | `A2uiMainBoard.dc.html` | 390×844 | [보기](shots/a2ui/A2uiMainBoard.png) |
| 10 (폐기 2026-11-27) 룰북 원본 보기 — 실물 보기 제거로 쓰지 않음 | `GuideRulebook.dc.html` | 390×844 | [보기](shots/a2ui/GuideRulebook.png) |
| 14 가로 — 기물 소개 | `GuideComponentLand.dc.html` | 844×390 | [보기](shots/a2ui/GuideComponentLand.png) |
| 15 가로 — 행동 애니메이션 | `GuideActionLand.dc.html` | 844×390 | [보기](shots/a2ui/GuideActionLand.png) |
| 18 기물 아이콘 키트 | `IconKit.dc.html` | 1446×2720 | [보기](shots/a2ui/IconKit.png) |
| 21 트랙 — 펼쳐서 칩 전진·배치 | `TrackPlay.dc.html` | 390×1124 | [보기](shots/a2ui/TrackPlay.png) |
| 22 트랙 형태별 펼침 규칙 | `TrackKit.dc.html` | 1440×1572 | [보기](shots/a2ui/TrackKit.png) |

**메모 원문**

- **A2UI 원칙 (2026-11-27)** (`s10`)
  · 장면 종류(scene.type)마다 다른 그림. 전체 테이블 축소를 모든 장면에 쓰지 않음
  · 세 구역(중앙 · 공급처 · 내 영역)은 서로 넘지 않음
  · 이전 단계 기물은 흐리게(45%) · 라벨 숨김, 지금 놓는 기물만 또렷하게 + 지시선
  · 누적 기물 목록은 '배치된 기물 (N)' 팝오버로
  · 카드 · 개인 보드 · 메인 보드 · 트랙 모두 '읽는 법'(구역별 뜻)
  · 어느 장면에서나 구역 · 기물을 누르면 뜻 · 생김새 · p.N
  · 칩 36~44px, 글자 11px 이상. 안 들어가면 줄이지 말고 카메라
  · A5~A7의 '예시 게임'은 가상의 게임입니다
  · 기준 문서: docs/specs/a2ui_spec.md
- **아이콘 키트 원칙 (2026-11-27 갱신)** (`s5`)
  · 룰북 처리 때 LLM이 구성물마다 모양 · 색 · 라벨(1~4자) · 갈래(variants) · 배치(layout) · 더미 · 양면을 고름
  · 갈래가 있으면 나눠 그림: 보석 5색 = 칩 5개, 개발 카드 = Lv.1~3 색 띠 × 4장
  · 라벨이 길면 아이콘 밖 캡션
  · 모든 장면(세팅 · 행동 · 테이블)은 항상 아이콘으로 그림
  · 실물 크롭은 화면에 쓰지 않음. 실물 단서는 생김새 한 줄 + 룰북 p.N
- **트랙 원칙 (범용)** (`s8`)
  · 트랙 위에 기물을 놓거나 옮기는 설명은 항상 펼친 띠에서. 칸은 우리가 그리므로 위치가 정확
  · 룰북 크롭은 화면에 쓰지 않음(생성 단계에서 칸 수 · 값을 읽는 근거로만)
  · 원래 보드와는 소개 때 한 번 '펼쳐지는' 전환 + 구석 미니맵(영역 단위)으로만 연결
  · 정해진 칸 수 이동: 숫자 호 화살표(+3) + 지나는 칸 눈금 1·2·3
  · 자유 이동: 숫자 없는 화살표
  · 긴 트랙은 줄이지 않고 카메라 창이 기물을 따라감
  · 원본에서 가져오는 건 칸 수·값·아이콘(정확해야 함). 좌표는 미니맵용 대략값

## 다시 내보내는 법

1. Claude에게 "캔버스 내보내기"를 요청합니다. Claude가 캔버스의 `project/` 파일을 모두 읽어 이 폴더에 덮어씁니다(`<script src="./support.js">` 한 줄은 zip 내보내기와 같게 `_runtime/` 세 줄로 바꿉니다).
2. `node docs/design/tools/render_canvas.mjs` — 모든 보드를 `shots/`로 다시 찍습니다(접두어를 주면 그 보드만).
3. `python3 docs/design/tools/build_index.py <버전 id>` — 이 README를 다시 만듭니다.
4. `docs/specs/canvas_notes.md`의 변경 이력에 한 줄 남깁니다.

- 루트의 `보드게임 룰 가이드 UI 개편안-project.zip`(최초 내보내기)은 옮기지 않습니다. `_runtime/`은 그 zip에서 가져왔습니다.
