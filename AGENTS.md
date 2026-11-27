# boardgame_rule 에이전트 공통 지침

- 이 파일은 모든 에이전트(Claude Code · Codex · Gemini · 작업 에이전트)가 따르는 **작업 절차**입니다. `CLAUDE.md`는 이 파일을 불러옵니다.
- 코드 · 데이터 작성 규칙은 [`GEMINI.md`](GEMINI.md)와 [`docs/FILE_CONVENTIONS.md`](docs/FILE_CONVENTIONS.md)를 따릅니다.
- 이 파일과 다른 문서가 충돌하면 이 파일의 절차를 따르고, 내용(정책 · 숫자)은 §2의 스펙을 따릅니다.
- 최종 갱신: 2026-11-27

---

<rules name="information-first">

## 1. 정보 탐색 제1원칙

**모든 작업은 문서 확인에서 시작합니다.** 기억 · 대화 요약 · 추측으로 판단하지 않습니다. 긴 세션은 요약되면서 세부 결정이 빠지므로, 기억에 있는 결론도 문서로 다시 확인합니다.

1. **[`docs/README.md`](docs/README.md)를 먼저 읽습니다.** 문서 목록과 각 문서의 상태(현재 기준 · 기록용)가 있습니다.
2. **주제 키워드로 스펙을 `grep` 합니다.** 대상은 `docs/specs/`, `deploy/README.md`, `docs/architecture.md`입니다. 키워드 하나로 안 잡히면 동의어 · 영문 · 파일명으로 2~3번 더 찾습니다(예: `Windows`, `윈도우`, `msvcrt`, `deploy/windows`).
3. **결정 이력을 찾습니다(싼 것부터).**
   - Tier 1: `docs/reviews/work_order_*.md` · `qa*_review_*.md`(현재 지시서), `docs/worklog/*.md`(Decision Log)
   - Tier 2: `docs/reviews/`의 나머지(기록용, 당시 기준)
   - Tier 3: 세션 원본 `~/.claude/projects/-Users-hyunho-jeong----boardgame-rule/*.jsonl`. 전체를 읽지 말고 `grep -l "<키워드>"`로 파일을 좁힌 뒤 필요한 부분만 봅니다.
4. **우선순위:** 현재 코드 실측 > 스펙(`docs/specs/`) > 지시서 · 리뷰 · 작업 로그 > 세션 기록. 세션 기록에만 있는 결정을 찾으면 해당 스펙에 날짜와 함께 옮겨 적습니다.

</rules>

<rules name="sources-of-truth">

## 2. 기준 문서

| 주제 | 기준 문서 |
|---|---|
| 정책 · 숫자(등급, 한도, 비용, 광고, 운영, 보안) | `docs/specs/entry_flow_search_first.md` |
| A2UI 도식(장면 · 아이콘 · 해부도 · 데이터 계약) | `docs/specs/a2ui_spec.md` + 캔버스 "A2UI 도식" 페이지(`docs/design/canvas/`) |
| 확장 · 후속 질문 캐시 | `docs/specs/expansion_and_followup_design.md` |
| 구현 인계 | `docs/specs/implementation_handoff.md` |
| 디자인 캔버스 결정 | `docs/specs/canvas_notes.md` |
| 배포 · 서버 | `deploy/README.md`, `docs/architecture.md` |
| 생성 프롬프트 | `backend/prompts/*.yaml` (내용을 바꾸면 `version`을 올림) |
| 에이전트 스킬 | `.claude/skills/` (dig · why · spec-first · explain-diff · plain-doc · refine). 산출물은 `.claude/out/{스킬}/`(커밋 안 함) |

**자주 놓친 전제 (근거와 함께, 판단 전에 확인):**
- 집 서버는 **Mac 노트북 또는 Windows 데스크탑**입니다. Windows 스크립트는 `deploy/windows/*.ps1`에 있습니다(`deploy/README.md` "Windows" 절, `docs/architecture.md`). 플랫폼 전용 코드(`fcntl` 등)는 양쪽에서 돌아야 합니다.
- 운영은 **API 키 직접 호출**입니다. 구독 CLI · 서브에이전트 방식은 개발과 혼자 테스트에만 씁니다(`entry_flow_search_first.md` §8.2, §12).
- 서버는 룰북 PDF를 보관하지 않습니다. 생성용 임시 파일은 바로 지웁니다(§6).
- 가이드 화면은 도식만 씁니다. 실물 크롭은 화면에 쓰지 않습니다(§6, `a2ui_spec.md` §1).

</rules>

<rules name="verdicts">

## 3. 판정 규칙

- **"넘김 · 필요 없음 · 이미 결정됨 · 범위 밖"이라고 할 때는 근거 `파일:줄`을 같이 적습니다.** 근거를 못 찾으면 그 항목은 "넘김"이 아니라 **"확인 필요"**입니다.
- 외부 리뷰 · 제안을 분류할 때는 항목마다 위 §1의 2~3단계를 거칩니다. "서버는 macOS라서 필요 없음"처럼 문서와 다른 전제로 판단하지 않습니다.
- **판정 옆에 재확인 명령을 한 줄 적습니다.** 결론을 뒤집을 수 있는 명령과 읽는 법입니다(예: `grep -n "Windows" deploy/README.md` → 결과가 있으면 Windows 지원 대상).
- **비판적 시선:** 티켓 · 지시서 · 프롬프트 초안 · 기존 스펙의 가정("구현돼 있다", "필요하다")을 그대로 받지 않습니다. 착수 전에 현재 코드 · 스키마 · API 계약으로 확인하고, 충돌이 보이면 `파일:줄`과 함께 먼저 알립니다.
- **Mock Green 맹신 금지 & Deep Dependency Tracing:** 인메모리 단위 테스트 통과만으로 완료라고 하지 않습니다. 실제 DB 제약(`NOT NULL`, `UNIQUE`, Postgres + Apache AGE), Null/Empty 직렬화, 설정 주입 · 래퍼 계층 · Rate Limit 우회 · Spec Cross-Validation 까지 추적합니다. 동일 영역 지적이 반복되면 국소 땜질을 멈추고 불변식/데이터 흐름을 재설계합니다.
- **검증 등급 명시:** 결과 보고 시 `live-verified` · `unit-test-verified` · `type-check-only` · `blocked` · `failed` 중 어디까지 확인했는지, 실제 데이터 · 실제 화면 · 실제 생성 결과로 확인한 것과 미확인 항목을 구분해 보고합니다.
- **원인 규명 먼저 & 멈춤 신호:** 버그를 고치기 전에 `Root cause: X because Y` 한 줄로 원인을 확정합니다. 동일 접근이 2회 연속 실패하거나 우회책이 필요해지면 멈추고 근거와 함께 보고합니다.
- **최소 변경 원칙:** 리팩토링 작업이 아닌 이상 의미 없는 공백 · 포맷 변경을 섞지 않습니다.
- **설계 시점 모양 먼저 (Signature Table First):** 새 API 엔드포인트 · 저장소 메서드 · 파이프라인 함수를 추가하기 전에 공개 시그니처와 인자 순서 · 입출력 계약 표를 먼저 정하고 기존 계층과 일관성을 대조합니다.
- **질문 분류 & 판정 형식:** 실행 · 관찰로 확인할 수 있는 사실(동작, 레이아웃, 스키마, 에러)은 묻지 않고 직접 실험/실측으로 확정합니다. 사람에게는 제품 · 취향 · 커밋 약속(스키마/와이어/저장 형식) 결정만 권장안 · 증거(확인 vs 추론) · 위험 · 대안(`proceed` / `proceed with changes` / `stop`)과 함께 묻습니다.
- **한 마디 피드백 어휘 9종:** 사용자의 짧은 지시어는 즉시 해당 규칙으로 매핑합니다 — `"최소 diff"`(논리 문제 없으면 유지) · `"클래스로 고쳐"`(동일 결함 전수+소유자에서 수정) · `"공유 메커니즘"`(기존 단일 메커니즘 재사용) · `"막기 먼저"`(추측 분기 전 실패모드·비용 합의) · `"커밋 약속"`(컬럼·와이어·저장 형식은 증거만큼만) · `"증명해"`(실제 실행 결과 제시) · `"숫자 설명해"`(반복 실측 중앙값·편차·병목 비중 제시) · `"빼고 시작"`(죽은 코드·불필요 래퍼 먼저 제거) · `"원인 먼저"`(수정 전 `Root cause: X because Y` 1줄).

</rules>

<rules name="doc-maintenance">

## 4. 문서 최신화

- 새 결정은 해당 스펙에 **"(결정 YYYY-MM-DD)"**를 붙여 적습니다. 대화에만 남기지 않습니다.
- 작업 중 스펙과 코드가 다른 곳을 찾으면 작업을 마친 뒤 스펙이나 지시서에 적습니다.
- 문서를 새로 만들면 `docs/README.md` 목록에 한 줄을 더합니다.
- 기존 스펙을 고칠 때는 새 문서를 만들지 말고 그 문서를 갱신합니다. 폐기한 내용은 지우지 말고 `~~취소선~~ (폐기 날짜: 이유)`로 남깁니다.
- 문서에 로컬 절대 경로(`/Users/...`)를 쓰지 않습니다. 저장소 기준 상대 경로를 씁니다.
- 디자인 캔버스를 고치면 `docs/design/canvas/`로 다시 내보냅니다(절차는 그 폴더의 README 끝).

</rules>

<rules name="roles">

## 5. 역할

- **C (Claude, 이 세션):** 스펙 · 프롬프트 · 리뷰 · 작업 지시서 작성. 생성 프롬프트(`backend/prompts/`)는 C가 직접 고칩니다.
- **W (작업 에이전트):** 코드 구현. 지시는 `docs/reviews/work_order_*.md`로 받습니다.
- 지시서의 항목은 C · W 담당을 표시합니다.

</rules>

<rules name="git">

## 6. Git · 파일

- 커밋 · 푸시는 사용자가 요청할 때만 합니다.
- 푸시는 사용자가 명시적으로 승인한 뒤에만 합니다. 브랜치는 `{type}/{설명}`(예: `feat/ui-redesign`)을 쓰고, 브랜치 전체를 한 커밋으로 squash 하지 않습니다.
- 커밋 금지: `data/raw_rulebooks/`, `data/queue/`, `.env*`, `deploy/server.env`, `deploy/cloudflared/config.yml`.
- 루트의 캔버스 내보내기 zip(`보드게임 룰 가이드 UI 개편안-project.zip`)은 옮기지 않습니다.
- Conventional Commits(`feat:` · `fix:` · `refactor:` · `docs:` · `chore:`).

</rules>

<rules name="verification">

## 7. 완료 전 검증 & 세션 마무리 게이트

- **결정론적 검증 스크립트 선실행:** 리뷰/커밋 전 아래 스크립트를 먼저 통과시킵니다.
  - 백엔드 · 데이터 · 프롬프트: `make lint && PYTHONPATH=backend uv run python backend/scripts/audit_checks.py && DATABASE_URL="postgresql://postgres:postgres@localhost:5432/boardgame" uv run pytest -v`. 프롬프트를 바꾸면 불러오기와 변수 치환·호출자 계약 일치를 확인합니다(`{key}` 단일 중괄호, 남은 변수 없음).
  - 프론트엔드: `cd frontend && pnpm lint && pnpm typecheck && pnpm test && NEXT_DIST_DIR=".next-build" pnpm build` (빌드 후 `frontend/tsconfig.json` 등 부산물 원상복구) 및 주요 흐름 변경 시 `pnpm test:e2e`.
- Python은 항상 `uv run`으로 실행합니다.
- **세션 마무리 게이트:** ① 변경된 사실에 맞춰 기준 문서(`docs/README.md`·관련 스펙) 최신화 ② 임시 테스트·스크린샷·감사 부산물 정리 ③ `APP_ENV=local PYTHONPATH=backend uv run python backend/scripts/reset_qa_state.py` 로 QA 흔적 초기화 ④ 검증 게이트 최종 재확인.

</rules>
