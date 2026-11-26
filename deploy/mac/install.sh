#!/bin/bash
# launchd 에 API · 터널(· 선택: 큐 처리기)을 등록합니다. 로그인하면 자동 시작, 죽으면 재시작.
#   ./deploy/mac/install.sh               API + 터널
#   ./deploy/mac/install.sh --with-watcher  큐 처리기까지
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
AGENTS="$HOME/Library/LaunchAgents"
LOGS="$ROOT/deploy/logs"
mkdir -p "$AGENTS" "$LOGS"
command -v uv >/dev/null || { echo "uv 가 PATH 에 없습니다" >&2; exit 1; }
command -v cloudflared >/dev/null || { echo "brew install cloudflared 를 먼저 실행하세요" >&2; exit 1; }
UV_DIR="$(dirname "$(command -v uv)")"
CF_DIR="$(dirname "$(command -v cloudflared)")"
[ -f "$ROOT/deploy/server.env" ] || { echo "deploy/server.env 가 없습니다" >&2; exit 1; }
[ -f "$ROOT/deploy/cloudflared/config.yml" ] || { echo "deploy/cloudflared/config.yml 가 없습니다" >&2; exit 1; }
chmod +x "$ROOT"/deploy/mac/*.sh

write_agent() { # label script
  local label="$1" script="$2" plist="$AGENTS/$1.plist"
  cat > "$plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$ROOT/deploy/mac/$script</string></array>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>$UV_DIR:$CF_DIR:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin</string></dict>
  <key>WorkingDirectory</key><string>$ROOT</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>10</integer>
  <key>StandardOutPath</key><string>$LOGS/$label.log</string>
  <key>StandardErrorPath</key><string>$LOGS/$label.err.log</string>
</dict></plist>
PLIST
  launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$plist"
  echo "등록: $label"
}

write_agent com.boardgame.api run_api.sh
write_agent com.boardgame.tunnel run_tunnel.sh
if [ "${1:-}" = "--with-watcher" ]; then write_agent com.boardgame.watcher run_watcher.sh; fi
echo "로그: $LOGS   상태: launchctl list | grep com.boardgame"
