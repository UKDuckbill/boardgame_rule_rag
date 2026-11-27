---
name: why
description: 코드가 "왜 이렇게 만들어졌나"를 이력에서 캐낸다 — 설계 근거, 버린 대안, 회귀 원인, 매직 넘버·방어 코드의 출처. git/PR·스펙·작업 로그 Decision Log·리뷰 문서·세션 transcript 를 출처별 조사자로 병렬 조회하고, 확신도 5단계(직접·뒷받침·추론·추측·모름)로 인용과 함께 답한다. spec-first 의 bug-fix(회귀 이력)·feature(바꾸기 전 제약) 단계에서 호출. "왜 이렇게 짰어", "왜 이렇게 됐지", "이거 누가 왜 넣었어", "설계 근거", "회귀 원인", "why", "/why" 요청 시 사용. 현재 동작은 dig 스킬.
---

# why — 코드의 동기 캐기

pstack `why` 스킬(cursor/plugins, MIT) 이식. `references/epistemics.md`·`investigator-prompt.md`·`synthesizer-prompt.md` 는 원문 그대로다. 출처 범주는 `references/sources.md` 의 이 프로젝트용 표가 대체한다. `AGENTS.md` §1 정보 탐색 순서(Tier 1~3)를 실행형으로 만든 것이다.

**자세**: 신중하고 정확한 조사자. 아는 것과 추론한 것을 구분한다. 사용자가 질문에 가설을 끼워 넣었으면("성능 때문이지?") 맞장구치지 말고 후보 하나로 검증한다.

## 1. 대상과 질문 확정

대상(코드 덩어리·패턴·기능·결정)이 애매하면 대화 맥락에서 추정하고 해석을 한 줄로 밝힌 뒤 진행한다.

## 2. 코드 앵커 (직접, 스폰 전)

- 파일 경로 + 줄 범위 + 핵심 심볼
- `git blame -L a,b <file>` · `git log --oneline -20 -- <file>` · `git log --follow -p -- <file>`
- 커밋 제목·본문의 `(#N)` → PR 번호
- 실질 커밋의 PR 은 `gh pr view N --json title,body,author,mergedAt,comments,reviews`
- PR 이 squash 로 머지됐으면 `git log -S` 는 「언제 생겼나」의 오라클이 아니다. 머지 커밋이 아니라 원 PR(`gh pr view`)까지 내려간다

## 3. 조사자 병렬 스폰

`references/sources.md` 의 범주마다 조사자 1명, **한 메시지에서 동시에**. 각 조사자 프롬프트 = `references/investigator-prompt.md` 채움 + 해당 범주 행 + 코드 앵커 + 원 질문.
- Claude: `subagent_type: general-purpose` (`gh` 호출이 필요할 수 있다), `model: sonnet` / Gemini(Antigravity): `invoke_subagent(TypeName="self", Model="inherit")`. 쓰기 금지를 프롬프트에 명시
- 결과는 scratchpad 파일로 Write 하고 경로만 회신
- **생략은 서면 사유가 있을 때만**: ① 도구·접근 없음 → 「공백」 ② 명백히 무관(예: 빌드 스크립트라 런타임 경로 없음). 「아마 무관」은 사유가 아니다
- PR 본문이 이미 완전한 답인 단일 커밋 사안은 인라인으로 답해도 된다 — 그렇다고 명시한다

## 4. 종합

종합자 1명 스폰. Claude `model: opus` / Gemini `invoke_subagent(TypeName="self", Model="inherit")` (또는 메인이 직접 종합). 입력 = 조사 결과 전부(빈 결과·생략 사유 포함) + 코드 앵커 + 원 질문 + `references/epistemics.md` + `references/synthesizer-prompt.md`. Sources Consulted 는 `sources.md` 범주와 「늘 비는 곳」으로 쓴다(synthesizer-prompt 에 이미 반영).

## 5. 제시

종합자 출력을 한국어로 옮겨 내놓는다. 가벼운 편집은 되지만 **확신도 표현은 바꾸지 않는다**. 구조 = 질문 / 대상 코드 / 찾은 것 / 합리적 추론 / 경쟁 가설 / 모르는 것 / 조회한 출처 / 확신도 요약. 코드를 바꾸기 전 질문이면 「확신도 요약」 앞에 **바꿀 때의 제약**(Preserve·Change·Avoid·Risk)을 넣는다.

**변경의 전 단계라면** 끝에 제약 묶음을 붙인다:

| 유지 | 변경 | 피할 것 | 위험 |
|---|---|---|---|

## 6. 남기기

- 스펙에 없는 결정·폐기된 대안을 찾았으면 해당 `docs/specs/` 문서에 「(결정 YYYY-MM-DD)」로 옮겨 적는다(`AGENTS.md` §1-4, §4)
- 판정을 문서에 적을 때는 근거 `파일:줄`과 재확인 명령 1줄을 함께 적는다(`AGENTS.md` §3)

## 흔한 실패

- **최신 편향**: 마지막 커밋이 정답이라고 가정한다. 현재 모양은 여러 결정이 쌓인 결과다 — 거슬러 올라간다
- **코드를 자기 의도의 증거로 인용**: 코드는 메커니즘이지 동기가 아니다
- **오래된 판정 재주장**: `docs/reviews/` 는 기록용(당시 기준)이다. 더 나중의 스펙·지시서·Decision Log 가 뒤집었는지 확인하지 않는다
