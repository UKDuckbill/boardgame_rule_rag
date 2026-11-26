#!/bin/bash
# Cloudflare Tunnel 실행 (macOS).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
exec cloudflared tunnel --no-autoupdate --config "$ROOT/deploy/cloudflared/config.yml" run
