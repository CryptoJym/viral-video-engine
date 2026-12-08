#!/usr/bin/env bash
# Wire (or unwind with --undo) the tracked fail-closed pre-push privacy hook.
set -euo pipefail
REPO_ROOT="$(git rev-parse --show-toplevel)"
cd "$REPO_ROOT"

if [ "${1:-}" = "--undo" ]; then
  git config --local --unset core.hooksPath 2>/dev/null || true
  echo "Unset local core.hooksPath (git hooks reverted to default .git/hooks)."
  exit 0
fi

chmod +x .githooks/pre-push
git config --local core.hooksPath .githooks
echo "Configured core.hooksPath=.githooks (1-step undo: ./scripts/install-git-hooks.sh --undo)"
