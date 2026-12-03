#!/usr/bin/env bash
# One-step rollback for Viral Video Engine macOS LaunchAgents.
#
# Usage:
#   ./schedules/undo-launchagent.sh --brand utlyze-receipts
#   ./schedules/undo-launchagent.sh --brand camille-momtok

set -euo pipefail

BRAND="utlyze-receipts"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --brand) BRAND="$2"; shift 2 ;;
    -h|--help)
      sed -n '2,6p' "$0"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1
      ;;
  esac
done

LABEL="com.viral-video-engine.${BRAND}"
AGENTS_DIR="${HOME}/Library/LaunchAgents"
PARKED_DIR="${AGENTS_DIR}/parked"
PLIST_PATH="${AGENTS_DIR}/${LABEL}.plist"
UID_NUM="$(id -u)"

launchctl bootout "gui/${UID_NUM}/${LABEL}" 2>/dev/null || true

if [[ -f "${PLIST_PATH}" ]]; then
  mkdir -p "${PARKED_DIR}"
  TS="$(date +%Y%m%d-%H%M%S)"
  mv "${PLIST_PATH}" "${PARKED_DIR}/${LABEL}.${TS}.plist"
  echo "Stopped ${LABEL} and parked plist at ${PARKED_DIR}/${LABEL}.${TS}.plist"
else
  echo "No active plist found at ${PLIST_PATH} (already stopped or never installed)."
fi
