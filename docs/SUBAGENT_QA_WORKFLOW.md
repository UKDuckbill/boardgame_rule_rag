# Subagent Q&A Workflow (Before External LLM API Wiring)

외부 LLM API(OpenAI/Gemini 등)를 직접 연결하기 전까지, 로컬 환경에서는 아래 2가지 방식 중 하나로 `data/queue/inbox/` 질의를 처리할 수 있습니다.

## 1. Antigravity 서브에이전트 직접 처리 모드 (추천 · 무료 LLM 추론 대체)
`make local-watcher` 를 끄고, 사용자가 브라우저에서 질문을 보낸 뒤 서브에이전트가 직접 `inbox/` 를 읽어 답변을 작성·스트리밍합니다:

1. 대기 질의 + GraphRAG 컨텍스트 조회:
   ```bash
   PYTHONPATH=backend uv run python backend/scripts/subagent_qa_helper.py inspect
   ```
2. 서브에이전트가 조회된 `primary_nodes`, `override_exceptions`, `clarifying_rulings`, `anchor_match`, `rule_chunks` 를 근거로 아래 스키마의 `/tmp/answer.json` 을 작성한 뒤 제출:
   ```json
   {
     "query_id": "<inbox query_id>",
     "mechanics": "정석 규칙 요약",
     "anchor": "(선택) 유사도 >= 0.72 일 때 비유 설명",
     "anchor_game_id": "(선택) 앵커 게임 ID",
     "anchor_similarity": 0.85,
     "delta": "(선택) 앵커 게임과의 핵심 차이점/예외",
     "citations": []
   }
   ```
   ```bash
   PYTHONPATH=backend uv run python backend/scripts/subagent_qa_helper.py submit --json-file /tmp/answer.json --base-url http://127.0.0.1:8000
   ```
3. `submit` 명령은 `inbox/` 또는 `processing/` 상태의 질의를 조회해 `JudgeValidator` 검증 → `data/queue/outbox/` 원자적 저장 → `POST /api/v1/internal/qa/{query_id}/stream` 청크 전송을 수행해 브라우저 SSE UI를 즉시 완료시킵니다.

## 2. 자동 데몬 워커 모드 (`make local-watcher`)
- `watchdog` 가 `data/queue/inbox/` 를 실시간 감시해 GraphRAG 규칙 합성기(`LocalGraphRagSynthesizer`)로 즉시 답변을 스트리밍합니다.
- `PYTHONPATH=backend uv run python -m app.agent.watcher --subagent-cmd "..."` 옵션을 주면 새 파일 감지 시 외부 서브에이전트 명령을 비동기(`create_subprocess_exec`, `shell=False`)로 실행합니다.
