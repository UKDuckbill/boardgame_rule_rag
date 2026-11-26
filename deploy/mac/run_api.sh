#!/bin/bash
# API 서버 실행 (macOS). launchd 가 호출하지만 터미널에서 직접 실행해도 됩니다.
# caffeinate -s: 전원이 연결된 동안 시스템 잠자기를 막습니다(배터리일 때는 막지 않음).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
[ -f deploy/server.env ] || { echo "deploy/server.env 가 없습니다. server.env.example 을 복사해 채우세요." >&2; exit 1; }
exec /usr/bin/caffeinate -s uv run --no-dev uvicorn app.main:app \
  --app-dir backend --env-file deploy/server.env \
  --host 127.0.0.1 --port 8000 \
  --proxy-headers --forwarded-allow-ips 127.0.0.1
