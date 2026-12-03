#!/usr/bin/env bash
# One-Click Plug-and-Play Installer — Utlyze "Receipts" Daily 5-Videos/Day + YouTube Hub Pipeline
#
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/CryptoJym/viral-video-engine/main/scripts/setup-utlyze.sh | bash
#
# Optional flags / env overrides:
#   --dry-run                Print every step without installing packages or mutating files
#   --dir <path>             Custom install directory (default: $HOME/viral-video-engine)
#   INSTALL_DIR=<path>       Same as --dir
#   SKIP_BREW=1              Skip Homebrew/system package installation

set -euo pipefail

BRAND_ID="utlyze-receipts"
BRAND_LABEL="Utlyze Receipts (12:00 PM Daily 5-Videos/Day + 16:9 Flagship YouTube Hub)"
REPO_URL="${REPO_URL:-https://github.com/CryptoJym/viral-video-engine.git}"
INSTALL_DIR="${INSTALL_DIR:-${HOME}/viral-video-engine}"
DRY_RUN="${DRY_RUN:-0}"
SKIP_BREW="${SKIP_BREW:-0}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN="1"; shift ;;
    --dir) INSTALL_DIR="$2"; shift 2 ;;
    --skip-brew) SKIP_BREW="1"; shift ;;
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

log() { printf '\n==> %s\n' "$*"; }
note() { printf '    %s\n' "$*"; }
run_step() {
  if [[ "${DRY_RUN}" == "1" ]]; then
    printf '    [dry-run] %s\n' "$*"
  else
    "$@"
  fi
}

OS_NAME="$(uname -s)"
log "Viral Video Engine — One-Click Setup for ${BRAND_LABEL}"
note "OS: ${OS_NAME} | Target folder: ${INSTALL_DIR} | Dry-run: ${DRY_RUN}"

# 1. System toolchain (Homebrew on macOS, apt/manual guidance on Linux)
if [[ "${SKIP_BREW}" != "1" ]]; then
  if [[ "${OS_NAME}" == "Darwin" ]]; then
    if ! command -v brew >/dev/null 2>&1; then
      log "Installing Homebrew (macOS package manager)..."
      if [[ "${DRY_RUN}" == "1" ]]; then
        note "[dry-run] /bin/bash -c \"\$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)\""
      else
        NONINTERACTIVE=1 /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
        if [[ -x /opt/homebrew/bin/brew ]]; then
          eval "$(/opt/homebrew/bin/brew shellenv)"
        elif [[ -x /usr/local/bin/brew ]]; then
          eval "$(/usr/local/bin/brew shellenv)"
        fi
      fi
    else
      note "Homebrew already installed: $(command -v brew)"
    fi

    log "Ensuring core media & automation tools (git, python3, ffmpeg, node, pnpm, uv, rclone)..."
    MISSING_PKGS=()
    for pair in "git:git" "python3:python@3.12" "ffmpeg:ffmpeg" "node:node" "pnpm:pnpm" "uv:uv" "rclone:rclone"; do
      bin_name="${pair%%:*}"
      pkg_name="${pair##*:}"
      if ! command -v "${bin_name}" >/dev/null 2>&1; then
        MISSING_PKGS+=("${pkg_name}")
      else
        note "Found ${bin_name}: $(command -v "${bin_name}")"
      fi
    done
    if [[ ${#MISSING_PKGS[@]} -gt 0 ]]; then
      run_step brew install "${MISSING_PKGS[@]}"
    fi
  elif [[ "${OS_NAME}" == "Linux" ]]; then
    log "Checking Linux dependencies (git, python3, ffmpeg, node, pnpm, uv, rclone)..."
    if command -v apt-get >/dev/null 2>&1; then
      MISSING_APT=()
      for bin_name in git python3 ffmpeg rclone; do
        if ! command -v "${bin_name}" >/dev/null 2>&1; then
          MISSING_APT+=("${bin_name}")
        fi
      done
      if [[ ${#MISSING_APT[@]} -gt 0 ]]; then
        run_step sudo apt-get update
        run_step sudo apt-get install -y "${MISSING_APT[@]}"
      fi
    fi
    if ! command -v node >/dev/null 2>&1; then
      note "Node.js 22+ is missing. Install from https://nodejs.org or via nvm before rendering."
    fi
    if ! command -v pnpm >/dev/null 2>&1 && command -v npm >/dev/null 2>&1; then
      run_step npm install -g pnpm
    fi
    if ! command -v uv >/dev/null 2>&1; then
      if [[ "${DRY_RUN}" == "1" ]]; then
        note "[dry-run] curl -LsSf https://astral.sh/uv/install.sh | sh"
      else
        curl -LsSf https://astral.sh/uv/install.sh | sh
      fi
    fi
  fi
fi

# 2. Clone or update viral-video-engine repo
log "Cloning / updating viral-video-engine into ${INSTALL_DIR}..."
if [[ -d "${INSTALL_DIR}/.git" ]]; then
  run_step git -C "${INSTALL_DIR}" pull --ff-only
elif [[ -d "${INSTALL_DIR}" && -f "${INSTALL_DIR}/package.json" ]]; then
  note "Existing repo checkout detected at ${INSTALL_DIR}; skipping clone."
else
  run_step git clone "${REPO_URL}" "${INSTALL_DIR}"
fi

# 3. Install Node render engine dependencies (HyperFrames + Remotion + GSAP + TypeScript)
log "Installing HyperFrames, Remotion, and GSAP dependencies..."
if command -v pnpm >/dev/null 2>&1 && [[ -f "${INSTALL_DIR}/pnpm-lock.yaml" ]]; then
  run_step pnpm --dir "${INSTALL_DIR}" install
elif command -v npm >/dev/null 2>&1; then
  run_step npm --prefix "${INSTALL_DIR}" install --no-audit --no-fund
else
  note "Warning: npm/pnpm not found on PATH yet; install Node 22+ then run: npm --prefix \"${INSTALL_DIR}\" install"
fi

# 4. Install all 8 portable AI agent skills into BOTH Google Neon (~/.agents/skills) AND Claude Code (~/.claude/skills)
log "Installing all 8 custom video automation skills for Google Neon & Claude Code..."
AGENTS_SKILLS_DST="${HOME}/.agents/skills"
CLAUDE_SKILLS_DST="${HOME}/.claude/skills"
SKILLS_SRC="${INSTALL_DIR}/.agents/skills"

run_step mkdir -p "${AGENTS_SKILLS_DST}" "${CLAUDE_SKILLS_DST}"
if [[ -d "${SKILLS_SRC}" ]]; then
  INSTALLED_COUNT=0
  for skill_dir in "${SKILLS_SRC}"/*; do
    [[ -d "${skill_dir}" ]] || continue
    skill_name="$(basename "${skill_dir}")"
    run_step rm -rf "${AGENTS_SKILLS_DST:?}/${skill_name}" "${CLAUDE_SKILLS_DST:?}/${skill_name}"
    run_step cp -R "${skill_dir}" "${AGENTS_SKILLS_DST}/${skill_name}"
    run_step cp -R "${skill_dir}" "${CLAUDE_SKILLS_DST}/${skill_name}"
    INSTALLED_COUNT=$((INSTALLED_COUNT + 1))
  done
  note "Installed ${INSTALLED_COUNT} skills into ${AGENTS_SKILLS_DST} and ${CLAUDE_SKILLS_DST}"
else
  note "[dry-run] Would copy all 8 skills from ${SKILLS_SRC} into ${AGENTS_SKILLS_DST} and ${CLAUDE_SKILLS_DST}"
fi

# 5. Prepare .env and local inbox folder
log "Preparing .env config and inbox/utlyze/..."
run_step mkdir -p "${INSTALL_DIR}/inbox/utlyze" "${INSTALL_DIR}/logs"
if [[ ! -f "${INSTALL_DIR}/.env" && -f "${INSTALL_DIR}/.env.example" ]]; then
  run_step cp "${INSTALL_DIR}/.env.example" "${INSTALL_DIR}/.env"
  note "Created ${INSTALL_DIR}/.env from .env.example"
else
  note "Keeping existing ${INSTALL_DIR}/.env (not overwritten)"
fi

# 6. Run readiness doctor check for utlyze-receipts
log "Running pipeline readiness check (--doctor --brand ${BRAND_ID})..."
if [[ -f "${INSTALL_DIR}/pipeline/run_daily.py" ]]; then
  python3 "${INSTALL_DIR}/pipeline/run_daily.py" --doctor --brand "${BRAND_ID}"
else
  note "[dry-run] python3 \"${INSTALL_DIR}/pipeline/run_daily.py\" --doctor --brand ${BRAND_ID}"
fi

cat <<EOF

================================================================================
UTLYZE RECEIPTS SETUP COMPLETE! Next 3 quick steps:
================================================================================
1. Connect recording & cloud sources (optional):
   - Record raw 4K screen + camera bundles with Cap (https://cap.so), OR drop clips in:
     ${INSTALL_DIR}/inbox/utlyze/
   - Connect Google Drive via: rclone config (then set GDRIVE_RCLONE_REMOTES in .env)

2. Paste your API keys & Zernio account IDs into ${INSTALL_DIR}/.env:
   - ZERNIO_API_KEY       (https://zernio.com)
   - SUNRA_API_KEY / GEMINI_API_KEY (optional generative B-roll ladder)
   - BLUESKY_HANDLE & BLUESKY_APP_PASSWORD (optional >60s ATProto + .vtt video posts)
   - ZERNIO_ACCOUNT_{YOUTUBE,TIKTOK,INSTAGRAM,X,BLUESKY,LINKEDIN}

3. Test dry-run, then optionally arm the 12:00 PM daily scheduler (safe --draft default):
   python3 "${INSTALL_DIR}/pipeline/run_daily.py" --brand utlyze-receipts --flagship-youtube --dry-run
   "${INSTALL_DIR}/schedules/install-launchagent.sh" --brand utlyze-receipts --hour 12 --minute 0 --mode draft --flagship-youtube

   Undo scheduler anytime in one command:
   "${INSTALL_DIR}/schedules/undo-launchagent.sh" --brand utlyze-receipts

Open Google Antigravity (Neon Extra High Think) or Claude Code (Claude 5.5 MaxThink)
inside ${INSTALL_DIR} and say: "Build today's flagship YouTube video and 5 Receipts clips."
================================================================================
EOF
