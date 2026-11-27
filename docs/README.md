# 문서 안내

| 문서 | 내용 | 상태 |
|---|---|---|
| [specs/implementation_handoff.md](specs/implementation_handoff.md) | UI 개편 구현 시작 전에 읽을 인계 메모 | **먼저 읽기** |
| [specs/entry_flow_search_first.md](specs/entry_flow_search_first.md) | 검색 우선 진입, 확장 · 인원, 계정 · 등급 · 한도, 운영 · 비용, 광고, 화면 보완 | 정책과 숫자의 기준 |
| [specs/canvas_notes.md](specs/canvas_notes.md) | 디자인 캔버스 메모(홈 · 가이드 · 가로 · 광고 · 아이콘 · 트랙 · 등급 · 개발자 화면 원칙) | 캔버스 결정 사항 |
| [reviews/fix_request_20261126_ui_redesign.md](reviews/fix_request_20261126_ui_redesign.md) · [qa_feedback_20261126_web.md](reviews/qa_feedback_20261126_web.md) · [design_gap_20261126.md](reviews/design_gap_20261126.md) | 1차 구현 리뷰 · 웹 QA · 캔버스 대비 차이 | 처리 대기 |
| [reviews/work_order_3rd_20261127.md](reviews/work_order_3rd_20261127.md) · [ingest_prompt_update_20261127.md](reviews/ingest_prompt_update_20261127.md) | **3차 작업 지시서**(2차 QA 반영, Claude/구현 에이전트 역할 분리) · 룰북 생성 프롬프트 개선 | **현재 기준** |
| [reviews/work_order_external_review_20261127.md](reviews/work_order_external_review_20261127.md) | 외부 리뷰(AI Studio) 반영 지시서: 업로드 상한 · 횟수 제한 · 재시도 · Windows 잠금 · 임시 파일 삭제 · 운영 작업자 API 전환 | **현재 기준** |
| [plans/ui_redesign_plan.md](plans/ui_redesign_plan.md) | UI/아키텍처 개편 7단계 통합 작업 계획 (`feat/ui-redesign`) | 진행 중 |
| [worklog/2026-11-26_ui_redesign.md](worklog/2026-11-26_ui_redesign.md) | Phase별 작업 로그, 검증 결과, 설계/구현 선택 기록 (Decision Log) | 지속 업데이트 |
| [architecture.md](architecture.md) | 백엔드 · 프론트 구조, API, 배포 개요 | 현행 |
| [FILE_CONVENTIONS.md](FILE_CONVENTIONS.md) | 게임 데이터 · 스키마 · API · 프롬프트 추가 규칙 | 현행 |
| [RECIPE_QA_CHECKLIST.md](RECIPE_QA_CHECKLIST.md) | 레시피 품질 점검표 | 현행 |
| [SUBAGENT_QA_WORKFLOW.md](SUBAGENT_QA_WORKFLOW.md) | 큐 처리기 · 서브에이전트 답변 흐름 | 현행 (사용자 요청 처리는 API 키 전환 후, 스펙 8.2) |
| [../deploy/README.md](../deploy/README.md) | Vercel + 집 PC 백엔드(Cloudflare Tunnel), Mac · Windows 설정 | 현행 |
| [reviews/](reviews/) | 2026-11-23 감사 · 리뷰 기록 | 기록용 (당시 기준, 현재와 다를 수 있음) |

- 디자인 캔버스: https://claude.ai/artifact/ChQ4xpU5hZUYNtKkqjbS1j (내보내기 사본: 저장소 루트의 `보드게임 룰 가이드 UI 개편안-project.zip`)
- UI 참고 영상 프레임: `data/ui_reference/` (원본 영상은 `_source/`, 커밋 안 함)
- `reviews/qa3_review_20261127.md` — 3차 QA 검토: 담당 나누기(C / W) · 데이터 계약 §2-4 (2026-11-27)
- `reviews/a2ui_gap_20261127.md` — A2UI 도식: 디자인 캔버스 대조 · 장면 종류 · 아이콘 계약 (최우선, 2026-11-27)
- `specs/a2ui_spec.md` — **A2UI 도식 스펙**(장면 종류 · 아이콘 · 구성물 해부도 · 데이터 계약 · 판정 · 완료 기준). 캔버스 "A2UI 도식" 페이지와 짝 (2026-11-27)
- `design/canvas/` — **디자인 캔버스 내보내기**(보드 원본 `*.dc.html` · 보드별 이미지 `shots/` · 메모 원문 `README.md`). 자동 생성, 다시 내보내는 법은 그 README 끝 (2026-11-27)
