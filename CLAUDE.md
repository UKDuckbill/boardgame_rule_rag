# boardgame_rule — Claude Code 지침

@AGENTS.md
@GEMINI.md

## Claude Code 전용

- **큐 처리(개발 · 혼자 테스트 전용):** 서브에이전트가 답을 주면 바로 `TaskStop`으로 멈추고 결과를 반영합니다. 테스트가 만든 요청(`테스트 질문 http://localhost…`, `mobile_chromium_*` · `desktop_chromium_*` 업로드)은 처리하지 않습니다.
- **디자인 캔버스 게시**는 사용자가 승인한 수정만 합니다. 보드 삭제는 하지 않고 사용자에게 맡깁니다.
