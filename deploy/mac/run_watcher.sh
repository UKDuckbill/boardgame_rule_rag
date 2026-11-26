#!/bin/bash
# 룰북 생성·답변 큐 처리기 (macOS). 기본 설치에는 포함되지 않습니다 (README '작업 큐' 참고).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
set -a; . <(grep -E '^(APP_ENV|INTERNAL_API_TOKEN|GRAPH_BACKEND|DATABASE_URL|DATA_DIR|PROMPTS_DIR)=' deploy/server.env); set +a
PYTHONPATH=backend exec uv run --no-dev python -m app.agent.watcher --base-url http://127.0.0.1:8000
