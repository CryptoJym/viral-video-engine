#!/usr/bin/env bash
# One-Click Plug-and-Play Installer — Camille Munday ("Anti-Aesthetic MomTok") Organic Pilot Kit
#
# Usage:
#   # From portable pilot bundle (recommended on Sam's MacBook — includes latest Dec 7-8 MOV/QC fixes):
#   ./scripts/setup-camille.sh --bundle /path/to/viral-video-engine-camille-pilot.tar.gz --dir ~/viral-video-engine
#
#   # Or directly from GitHub:
#   curl -fsSL https://raw.githubusercontent.com/CryptoJym/viral-video-engine/main/scripts/setup-camille.sh | bash
#
# Optional flags / env overrides:
#   --dry-run                Print every step without installing packages or mutating files
#   --dir <path>             Custom install directory (default: $HOME/viral-video-engine)
#   --bundle <tar.gz>        Extract from a local portable pilot tarball instead of git clone
#   --branch <name>          Git branch to checkout when cloning (default: main)
#   INSTALL_DIR=<path>       Same as --dir
#   SKIP_BREW=1              Skip Homebrew/system package installation

set -euo pipefail

BRAND_ID="camille-momtok"
BRAND_LABEL="Camille Munday (@camille_munday — Anti-Aesthetic MomTok Organic Pilot)"
REPO_URL="${REPO_URL:-https://github.com/CryptoJym/viral-video-engine.git}"
BRANCH="${BRANCH:-main}"
BUNDLE_PATH="${BUNDLE_PATH:-}"
INSTALL_DIR="${INSTALL_DIR:-${HOME}/viral-video-engine}"
DRY_RUN="${DRY_RUN:-0}"
SKIP_BREW="${SKIP_BREW:-0}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN="1"; shift ;;
    --dir) INSTALL_DIR="$2"; shift 2 ;;
    --bundle) BUNDLE_PATH="$2"; shift 2 ;;
    --branch) BRANCH="$2"; shift 2 ;;
    --skip-brew) SKIP_BREW="1"; shift ;;
    -h|--help)
      sed -n '2,18p' "$0"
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
log "Viral Video Engine — Organic Pilot Setup for ${BRAND_LABEL}"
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

# 2. Install from portable pilot bundle OR clone/update repo
if [[ -n "${BUNDLE_PATH}" ]]; then
  log "Extracting portable Camille pilot bundle ${BUNDLE_PATH} into ${INSTALL_DIR}..."
  run_step mkdir -p "${INSTALL_DIR}"
  run_step tar -xzf "${BUNDLE_PATH}" -C "${INSTALL_DIR}" --strip-components=1
elif [[ -d "${INSTALL_DIR}/.git" ]]; then
  log "Updating existing viral-video-engine checkout in ${INSTALL_DIR}..."
  run_step git -C "${INSTALL_DIR}" pull --ff-only
elif [[ -d "${INSTALL_DIR}" && -f "${INSTALL_DIR}/package.json" ]]; then
  log "Existing viral-video-engine folder detected at ${INSTALL_DIR}; skipping clone."
else
  log "Cloning viral-video-engine (${BRANCH}) into ${INSTALL_DIR}..."
  run_step git clone --branch "${BRANCH}" "${REPO_URL}" "${INSTALL_DIR}"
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

# 4. Install portable AI agent skills into ~/.agents/skills and ~/.claude/skills
log "Installing portable video automation skills..."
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
  note "[dry-run] Would copy skills from ${SKILLS_SRC} into ${AGENTS_SKILLS_DST} and ${CLAUDE_SKILLS_DST}"
fi

# 5. Prepare .env, Camille inbox, top-video reference folder, and organic hand-post pack dir
log "Preparing Camille organic inbox, top-video reference folder, and Ready-to-Post pack..."
run_step mkdir -p \
  "${INSTALL_DIR}/inbox/camille" \
  "${INSTALL_DIR}/inbox/camille/reference-top-videos" \
  "${INSTALL_DIR}/state/camille-pilot" \
  "${INSTALL_DIR}/logs" \
  "${HOME}/Pictures/Ready-to-Post-Camille"

if [[ ! -f "${INSTALL_DIR}/inbox/camille/viewer-questions.txt" && -f "${INSTALL_DIR}/brands/camille-momtok/viewer-questions.example.txt" ]]; then
  run_step cp "${INSTALL_DIR}/brands/camille-momtok/viewer-questions.example.txt" "${INSTALL_DIR}/inbox/camille/viewer-questions.txt"
  note "Seeded ${INSTALL_DIR}/inbox/camille/viewer-questions.txt (edit with real top-video questions; zero paid keys needed)"
fi

if [[ ! -f "${INSTALL_DIR}/.env" && -f "${INSTALL_DIR}/.env.example" ]]; then
  run_step cp "${INSTALL_DIR}/.env.example" "${INSTALL_DIR}/.env"
  note "Created ${INSTALL_DIR}/.env from .env.example (optional — organic hand-post pilot needs ZERO paid API keys)"
else
  note "Keeping existing ${INSTALL_DIR}/.env (not overwritten)"
fi

# 6. Run readiness doctor check for camille-momtok
log "Running pipeline readiness check (--doctor --brand ${BRAND_ID})..."
if [[ -f "${INSTALL_DIR}/pipeline/run_daily.py" ]]; then
  python3 "${INSTALL_DIR}/pipeline/run_daily.py" --doctor --brand "${BRAND_ID}"
else
  note "[dry-run] python3 \"${INSTALL_DIR}/pipeline/run_daily.py\" --doctor --brand ${BRAND_ID}"
fi

cat <<BANNER_END

================================================================================
CAMILLE MOMTOK ORGANIC PILOT SETUP COMPLETE! (Zero scheduling APIs required)
================================================================================
Why organic local delivery?
  TikTok & Instagram throttle third-party scheduling APIs and TikTok Shop strips
  yellow-basket product anchors on API-flagged posts. Every edited clip lands
  directly in:
    - ${HOME}/Pictures/Ready-to-Post-Camille/   (MP4 + *-CAPTION.txt + TikTok Shop steps)
    - Apple Photos album 'Ready to Post - Camille' (iCloud-syncs to iPhone)

Next 4 quick steps:
1. Train on Camille's top-performing videos (zero paid keys):
   Drop 5-10 of Camille's top videos into:
     ${INSTALL_DIR}/inbox/camille/reference-top-videos/
   Run:
     python3 "${INSTALL_DIR}/pipeline/style_trainer.py" profile --brand camille-momtok
   Paste real viewer questions from her top 10 videos into:
     ${INSTALL_DIR}/inbox/camille/viewer-questions.txt

2. Drop raw footage into ${INSTALL_DIR}/inbox/camille/ (or connect Dropbox via rclone):
   rclone config create dropbox-camille dropbox

3. Run a safe dry-run, then render your first organic pack (draft/local-pack default):
   python3 "${INSTALL_DIR}/pipeline/run_daily.py" --brand camille-momtok --dry-run
   python3 "${INSTALL_DIR}/pipeline/run_daily.py" --brand camille-momtok --draft

4. Post organically & tag TikTok Shop products in 10 seconds:
   - Mobile (TikTok Shop): Open TikTok app -> + -> 'Ready to Post - Camille' album ->
     paste caption -> tap Add Link -> Product (or Save to Drafts).
   - Desktop organic upload (non-Shop): https://www.tiktok.com/tiktokstudio/upload
   - Log views & feedback so the engine adapts:
     python3 "${INSTALL_DIR}/pipeline/style_trainer.py" feedback --brand camille-momtok \\
       --clip-id slot-01 --format FORMAT_A --views 45000 --note "opener hit hard"

Optional daily scheduler (stays in safe --draft / local-pack mode) + 1-step undo:
   "${INSTALL_DIR}/schedules/install-launchagent.sh" --brand camille-momtok --hour 8 --minute 0 --mode draft
   Undo: "${INSTALL_DIR}/schedules/undo-launchagent.sh" --brand camille-momtok
================================================================================
BANNER_END
