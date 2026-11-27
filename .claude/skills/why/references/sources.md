# 증거 출처표 (boardgame_rule)

pstack `why` 의 7범주를 이 프로젝트 환경으로 바꿨다. 조사자 1명 = 출처 1개. 출처를 넘나드는 단서는 쫓지 말고 Additional Leads 로 넘긴다. 순서는 `AGENTS.md` §1 과 같다(싼 것부터).

| # | 범주 | 출처 | 무엇에 강한가 | 조회 방법 |
|---|---|---|---|---|
| 1 | 소스 이력 | git + `gh` (GitHub `UKDuckbill/boardgame_rule_rag`, 기본 브랜치 `main`) | 구현 시점, PR 본문·리뷰에 남은 근거 | `git log --follow -p -- <file>` · `git log -S '<문자열>'` / `-G '<regex>'` · `git blame -L a,b <file>` · 커밋의 `(#N)` → `gh pr view N --json title,body,comments,reviews` · `gh api --paginate repos/UKDuckbill/boardgame_rule_rag/pulls/N/comments` (인라인 리뷰) |
| 2 | 스펙·구조 문서 | `docs/README.md` → `docs/specs/*.md`(정책 기준 `entry_flow_search_first.md`, A2UI 기준 `a2ui_spec.md`) · `deploy/README.md` · `docs/architecture.md` | 적힌 설계 근거, 「(결정 YYYY-MM-DD)」 태그, 취소선으로 남은 폐기안 | `grep -rn "<키워드>" docs/specs/ deploy/README.md docs/architecture.md` — 동의어·영문·파일명으로 2~3회 |
| 3 | 작업 로그 (Tier 1) | `docs/worklog/*.md` (Decision Log) · `docs/reviews/work_order_*.md` · `qa*_review_*.md` | 단계별 설계·구현 선택과 검증 결과, 현재 지시 | `grep -n "<키워드>" docs/worklog/*.md docs/reviews/work_order_*.md docs/reviews/qa*_review_*.md` |
| 4 | 리뷰 기록 (Tier 2) | `docs/reviews/` 나머지 (감사·외부 리뷰·갭 분석) | 왜 미루거나 기각했는지, 당시 판정 | `grep -rln "<키워드>" docs/reviews/` — 기록용이라 당시 기준, 이후 스펙이 뒤집었는지 확인 |
| 5 | 세션 원본 (Tier 3) | `~/.claude/projects/-Users-hyunho-jeong----boardgame-rule/*.jsonl` | 문서에 안 남은 논의·폐기 경위 | 전체 읽기 금지. `grep -l "<키워드>"` 로 파일을 좁힌 뒤 필요한 부분만 |
| 6 | Claude 메모리 | `~/.claude/projects/-Users-hyunho-jeong----boardgame-rule/memory/` (`MEMORY.md` 색인) | 사용자 선호, 계획만 하고 안 만든 것 | `grep -rn "<키워드>" <메모리 폴더>` — 메모리는 기억이지 근거가 아니다. 찾으면 코드·문서로 다시 확인 |

## 늘 비는 곳 (「공백」으로 명시, 생략 사유가 아니다)

- **관측성·에러 추적** (운영 로그·메트릭): 방어 코드(재시도·타임아웃·null 가드)의 동기를 런타임 기록으로 확인할 수 없다. 집 서버 로그가 필요하면 사용자에게 요청할 수 있다고 적는다
- **대화 밖 결정**: 사용자가 머릿속으로만 정한 것. 사용자에게 물어볼 질문으로 남긴다

## 방어 코드일 때

대상이 재시도·타임아웃·rate limit·feature flag·null 가드처럼 보이면 1·3 조사자에게 추가 지시: 「hotfix·revert·장애·오류」 키워드, `revert` 뒤 `re-apply` 커밋 쌍, 같은 날 들어간 커밋을 찾는다.
