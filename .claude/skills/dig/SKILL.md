---
name: dig
description: 소스코드를 깊게 파서 "X 가 어떻게 동작하나"에 답한다 — 서브시스템 구조·런타임 흐름·코드 위치·함정을 시니어 온보딩 수준으로 설명. 코드 변경 전 지형 파악, "이건 어디에 둬야 하나"·"어느 레이어 소관인가" 같은 배치 질문에도 쓴다. spec-first 의 bug-fix·feature 플레이북 1단계. "어떻게 동작해", "코드 파봐", "흐름 따라가 줘", "how does X work", "dig", "/dig" 요청 시 사용. 동기·이력("왜 이렇게 짰나")은 why 스킬.
---

# dig — 코드 깊게 파기

pstack `how` 스킬(cursor/plugins, MIT) 이식. 서브에이전트 프롬프트 2종은 원문 그대로 `references/` 에 있다.

## 0. 문서 먼저

코드를 열기 전에 `AGENTS.md` §1 정보 탐색 순서를 따른다: `docs/README.md` → 주제 키워드로 `docs/specs/`·`deploy/README.md`·`docs/architecture.md` grep(동의어·영문·파일명으로 2~3번) → 필요하면 `docs/reviews/work_order_*.md`·`docs/worklog/*.md`. 찾은 문서 경로는 탐색자 프롬프트의 각도 설명에 넣는다. 문서 서술과 코드가 다르면 **코드가 이긴다** — 다른 곳을 Gotchas 에 적고 작업 끝에 해당 스펙(`docs/specs/`)을 고친다(`AGENTS.md` §4).

## 1. 복잡도 판정

범위가 애매하면 해석을 한 줄로 밝히고 진행한다.

- **단순** (모듈 하나·유틸 하나·"함수 X 는 어떻게 동작해"): 탐색자 없이 설명자 1명이 탐색과 설명을 한 번에. `references/explainer-prompt.md` 에서 Explorer Findings 절을 빼고 쓴다. → 4단계
- **복잡** (여러 파일·서비스에 걸친 서브시스템, 횡단 기능, 아키텍처 개관): → 2단계

애매하면 단순 쪽.

## 2. 탐색 (복잡만)

질문을 서로 겹치지 않는 각도 2~4개로 쪼갠다(예: FastAPI 라우트(`backend/app/`) / 생성 파이프라인·프롬프트(`backend/prompts/`) / 큐·watcher / Next.js 화면(`frontend/`)). 각도마다 `references/explorer-prompt.md` 를 채워 **한 메시지에서 동시에** 스폰한다.
- Claude: `subagent_type: Explore`, `model: sonnet` / Gemini(Antigravity): `invoke_subagent(TypeName="research", Model="inherit")`
- 결과가 6KB 를 넘을 수 있으면 scratchpad 파일로 Write 하고 경로만 회신하게 지시

## 3. 종합 (복잡만)

탐색자가 모두 돌아오면 설명자 1명을 `references/explainer-prompt.md` + 전체 탐색 결과로 스폰한다. Claude `model: opus` / Gemini `invoke_subagent(TypeName="self", Model="inherit")` (또는 메인이 직접 종합). 설명자는 모순을 코드를 직접 읽어 해소한다.

## 4. 제시

설명자 출력을 그대로 내놓는다. 명료화·대화 맥락 보강 수준의 가벼운 편집만 하고 다시 쓰지 않는다. 섹션 = Overview / Key Concepts / How It Works / Where Things Live / Gotchas (해당 없으면 생략). 한국어로 옮겨 제시한다.

## 경계

| 질문 | 스킬 |
|---|---|
| 지금 코드가 어떻게 동작하나 | **dig** |
| 왜 이렇게 만들어졌나, 무엇을 버렸나 | why |
| 이 diff·PR 이 무엇을 바꿨나 + 이해 검증 퀴즈 | explain-diff |
| 이 변경이 맞나 | code-review |
