#!/bin/bash
set -euo pipefail
PAUSED="$HOME/Library/LaunchAgents/com.utlyze.channel-designer.plist.paused-20261207"
PLIST="$HOME/Library/LaunchAgents/com.utlyze.channel-designer.plist"
if [ -f "$PAUSED" ]; then
  mv "$PAUSED" "$PLIST"
fi
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "Resumed com.utlyze.channel-designer"
