#!/bin/bash
# launchd 등록 해제 (서버 내리기).
for label in com.boardgame.api com.boardgame.tunnel com.boardgame.watcher; do
  launchctl bootout "gui/$(id -u)/$label" 2>/dev/null && echo "해제: $label"
  rm -f "$HOME/Library/LaunchAgents/$label.plist"
done
