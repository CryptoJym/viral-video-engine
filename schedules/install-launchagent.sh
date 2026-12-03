#!/usr/bin/env bash
# Portable macOS LaunchAgent installer for Viral Video Engine.
#
# Usage:
#   ./schedules/install-launchagent.sh --brand utlyze-receipts --hour 12 --minute 0
#   ./schedules/install-launchagent.sh --brand camille-momtok --hour 8 --minute 0 --mode draft
#   ./schedules/install-launchagent.sh --brand utlyze-receipts --hour 12 --minute 0 --stage-only
#
# Rollback:
#   ./schedules/undo-launchagent.sh --brand <brand>

set -euo pipefail

BRAND="utlyze-receipts"
HOUR="12"
MINUTE="0"
MODE="draft"
FLAGSHIP="0"
STAGE_ONLY="0"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --brand) BRAND="$2"; shift 2 ;;
    --hour) HOUR="$2"; shift 2 ;;
    --minute) MINUTE="$2"; shift 2 ;;
    --mode) MODE="$2"; shift 2 ;;
    --flagship-youtube) FLAGSHIP="1"; shift ;;
    --stage-only) STAGE_ONLY="1"; shift ;;
    -h|--help)
      sed -n '2,12p' "$0"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1
      ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
PYTHON_BIN="$(command -v python3)"

if [[ ! -f "${REPO_DIR}/brands/${BRAND}/brand.json" ]]; then
  echo "Error: brand config not found at ${REPO_DIR}/brands/${BRAND}/brand.json" >&2
  exit 1
fi

case "${MODE}" in
  draft) MODE_FLAG="--draft" ;;
  schedule) MODE_FLAG="--schedule" ;;
  dry-run) MODE_FLAG="--dry-run" ;;
  *)
    echo "Error: --mode must be one of draft | schedule | dry-run" >&2
    exit 1
    ;;
esac

LABEL="com.viral-video-engine.${BRAND}"
AGENTS_DIR="${HOME}/Library/LaunchAgents"
LOG_DIR="${REPO_DIR}/logs"
PLIST_PATH="${AGENTS_DIR}/${LABEL}.plist"

mkdir -p "${AGENTS_DIR}" "${LOG_DIR}"

EXTRA_ARGS=""
if [[ "${FLAGSHIP}" == "1" ]]; then
  EXTRA_ARGS="      <string>--flagship-youtube</string>"
fi

cat > "${PLIST_PATH}" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
  <dict>
    <key>Label</key>
    <string>${LABEL}</string>
    <key>WorkingDirectory</key>
    <string>${REPO_DIR}</string>
    <key>ProgramArguments</key>
    <array>
      <string>${PYTHON_BIN}</string>
      <string>${REPO_DIR}/pipeline/run_daily.py</string>
      <string>--brand</string>
      <string>${BRAND}</string>
      <string>${MODE_FLAG}</string>
${EXTRA_ARGS}
    </array>
    <key>StartCalendarInterval</key>
    <dict>
      <key>Hour</key>
      <integer>${HOUR}</integer>
      <key>Minute</key>
      <integer>${MINUTE}</integer>
    </dict>
    <key>StandardOutPath</key>
    <string>${LOG_DIR}/${BRAND}-stdout.log</string>
    <key>StandardErrorPath</key>
    <string>${LOG_DIR}/${BRAND}-stderr.log</string>
    <key>EnvironmentVariables</key>
    <dict>
      <key>PATH</key>
      <string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
    </dict>
  </dict>
</plist>
EOF

# Remove blank lines inside ProgramArguments if --flagship-youtube was omitted
sed -i '' '/^[[:space:]]*$/d' "${PLIST_PATH}" 2>/dev/null || true

echo "Wrote LaunchAgent plist: ${PLIST_PATH}"
echo "Schedule: daily at $(printf '%02d:%02d' "${HOUR}" "${MINUTE}") local time (mode=${MODE})"

if [[ "${STAGE_ONLY}" == "1" ]]; then
  echo "Staged only (--stage-only). Not loaded into launchd."
  exit 0
fi

UID_NUM="$(id -u)"
launchctl bootout "gui/${UID_NUM}/${LABEL}" 2>/dev/null || true
launchctl bootstrap "gui/${UID_NUM}" "${PLIST_PATH}"
echo "Loaded LaunchAgent: ${LABEL}"
echo "Undo anytime with: ${REPO_DIR}/schedules/undo-launchagent.sh --brand ${BRAND}"
