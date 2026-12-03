---
name: viral-video-orchestrator
description: Master 5-videos/day viral video pipeline orchestrator. Coordinates raw video intake (Cap, Downloads, Google Drive, Dropbox), privacy redaction, word-level cutting, 3-second hook scoring, save-worthy covers, B-roll fallback routing, hub-and-spoke YouTube launch, cross-platform scheduling via Zernio, and 1-step undo.
---

# Viral Video Orchestrator

Use this skill first for every daily production run inside `viral-video-engine`. It governs the end-to-end loop from raw footage to **1 flagship edited 16:9 YouTube video** (when enabled) plus **5 daily short-form clips** distributed across TikTok, Instagram Reels, YouTube Shorts, X, and Bluesky.

## Recommended Agent Settings

- **Google Neon:** Extra High Think (Antigravity / Gemini CLI) reading `.agents/skills/`
- **Claude 5.5:** MaxThink (Claude Code) reading `.claude/skills/`
- **Non-terminal creators:** Direct to `chatgpt-guide/CUSTOM-INSTRUCTIONS.md` and `chatgpt-guide/STEP-BY-STEP-TUTORIAL.md`

## Skill Loading Order

1. Read this skill (`viral-video-orchestrator`) first.
2. Load the active brand skill matching `--brand`:
   - `utlyze-receipts-video` for `brands/utlyze-receipts/brand.json`
   - `camille-momtok-pipeline` for `brands/camille-momtok/brand.json`
   - Or adapt `brands/example-creator/brand.json` for a new creator.
3. Load the platform skills for all enabled destinations:
   - `youtube-longform-launch`
   - `tiktok-funnel-edit`
   - `instagram-reels-edit`
   - `x-video-thread`
   - `bluesky-video-post`

## Preflight Gate (Always Run Before Editing or Paid APIs)

Run zero-spend validation first:

```bash
python3 pipeline/run_daily.py --doctor
python3 pipeline/run_daily.py --dry-run --brand <brand>
```

Stop and report in plain language if:
- `ffmpeg`, `ffprobe`, or Node renderers (`hyperframes` / `remotion`) are missing.
- `rclone` cloud remotes return expired OAuth (`invalid_grant`).
- Required `.env` keys (`ZERNIO_API_KEY`, etc.) are unset for `--draft` or `--schedule`.

## Daily 6-Stage Master Loop

### Stage 1: Idempotent Raw Intake (`pipeline/adapters/`)
- **Local & Cap (`local_cap.py`):** Scan `~/Downloads`, local inbox folder, and Cap raw bundles (`~/Library/Application Support/so.cap.desktop/recordings/*.cap`).
  - **Hard skip rule:** NEVER read a `.cap` bundle whose `recording-meta.json` has `status.status == "InProgress"`, has zero `segments`, or lives inside `.recovery-*` or `.upload-locks/`.
  - Prefer raw 4K60 `display.mp4` + separate `camera.mp4` + clean mic audio + `cursor.json`/`keyboard.bin` over 720p composite exports.
- **Cloud (`cloud_sync.py`):** Sync configured Google Drive or Dropbox remotes via `rclone` into local staging.
- **Deduplication:** Hash every candidate file (`SHA-256`) into `state/processed.json` so re-runs never duplicate or double-post old footage.

### Stage 2: Privacy Redaction & Leak Gate (`pipeline/redact.py`)
Run **before** any render or external upload:
- Apply configured FFmpeg screen masks (top-right macOS notification column, left app sidebars, browser tab strip, bookmarks bar) on screen recordings.
- Scan word transcripts and OCR frames against the brand's blocklist (client names, personal emails, account alerts, NDA terms).
- For creator/family brands, enforce the child-privacy gate (block school logos/uniforms, house numbers, street signs, license plates).
- **Hard fail rule:** Any blocked match halts that clip immediately. Never publish unredacted footage.

### Stage 3: Transcription, Cutting & Audio Normalization (`pipeline/transcribe_and_cut.py`)
- Generate word-level JSON timestamps via local `whisper`, `mlx-whisper` (Apple Silicon), or ElevenLabs Scribe.
- Trim dead lead-in so speech or physical action starts at **`<= 0.15s–0.25s`** (never keep 3–4 seconds of silent setup or "Hey guys, today...").
- Trim internal silences using the brand's `--gap` setting (`0.55s` default; `0.65s` warm conversational; **BYPASS silence cutting completely on Format C candid comedy**).
- Filter accidental retakes and false starts while keeping authentic human delivery.
- Normalize integrated audio loudness to **`-14 LUFS`** (`<= -1.5 dBTP` true peak) via FFmpeg `loudnorm`. Respect `voice_only: true` when set in `brand.json`.

### Stage 4: Atomize Into 5 Daily Clips + 3-Second Hooks + Saveable Covers (`pipeline/atomize.py`)

#### 3-Second Psychological Hook Rubric (Score Every Candidate Window 0–4)
Every short clip MUST fire all four layers in the first 3.0 seconds:
1. **0.00s Visual Disruptor:** Immediate frame-0 motion (4K punch-in, ember strike-through, physical prop lifted to camera, or mid-gesture close-up). Zero blank logo intros.
2. **0.00–0.40s Spoken First Word:** Start directly on the concrete claim, question, or tension. Strip "So,", "Hey guys,", and "In this video...".
3. **0.20–2.50s On-Screen Curiosity Gap:** 3–7 punchy words inside the safe zone so muted scrollers grasp the stake inside 1.2 seconds.
4. **By 3.00s Open Loop:** Name a payoff that resolves before the end-card ("...and the $500 chart proved the opposite"). Never cut off without resolving the loop.

Score transcript windows on: **(a) specific claim**, **(b) verifiable number or concrete stake**, **(c) visible proof artifact or prop**, **(d) emotional contrast or stereotype subversion**. Never pull a clip from the first 30 seconds of setup chatter in a long recording.

#### Save-Worthy Cover Anatomy (Refindable in <1 Second)
Every cover must let a viewer spot the exact video inside a grid of 40 saved thumbnails immediately:
- **Center-safe text box (`x: 90..990, y: 420..1500` on `1080×1920`):** Survives `9:16` Reels/TikTok/Shorts, `3:4` Instagram profile grid (`y: 240..1680`), `4:5` feed (`y: 285..1635`), and `1:1` legacy crops with zero clipped letters.
- **Scannable taxonomy:** Brand pillar badge + series number (tech/builder brands) OR Frame-0 searchable editorial serif title (lifestyle/creator brands).
- **Proof + face pairing:** Real visual proof (chart, terminal, comment sticker, or tangible prop) paired with an expressive human frame.

#### Flex & Fallback Rules (Reliably Hit 5 Value Videos/Day)
Never publish low-value filler just to hit a quota. Use this deterministic flex ladder when a day has limited new footage:
1. **Primary (1 long 5–20m recording):** Atomize into 5 distinct standalone story beats / pillars (each with its own hook and payoff).
2. **Flex 1 (1 medium 2–5m clip + short clips):** Slice 2–3 standalone beats from the medium clip + polish 2–3 short 7–20s clips as Micro-Hooks or Candid Comedy.
3. **Flex 2 (Only 1 short clip available today):** Pair today's fresh clip with up to 4 unused high-scoring windows from the last 7 days' backlog (tracked in `state/processed.json` with a 30-day no-repeat window) OR comment-reply / myth-flip reframes of proven winners.
4. **Flex 3 (Zero new raw footage and empty backlog):** Emit a structured `needs_footage` status in the run receipt and create **0** synthetic/filler posts.

### Stage 5: Full-Gamut Production Stack & B-Roll Fallback Ladder (`pipeline/broll/router.py` & `render/`)

Orchestrate the **Full-Gamut ("Go All Out") Production Stack** whenever a tool genuinely elevates retention and craft (while strictly honoring brand bans such as `camille-momtok`'s hard ban on synthetic AI life/kids B-roll):
- **HyperFrames (`render/hyperframes/<brand>/`):** Primary deterministic HTML + GSAP renderer for kinetic captions, pillar badges, native Comment-Reply stickers, and saveable covers (`npx hyperframes check --json` + `render`, always local — never paid cloud renders).
- **Remotion (`render/remotion/`):** React + TypeScript studio for custom modular compositions and `16:9` flagship thumbnails (`npx tsc --noEmit`).
- **Blender 3D:** Optional headless 3D sculptural scenes, product diagrams, and matte-lab objects for tech/builder explainers where real physical metaphors beat flat slides.
- **Sunra.ai (`seedance-2.5` / `seedance-2.5-flash` / `nano-banana-2.1`):** Primary low-cost generative B-roll and studio still engine for abstract ideas (max 1 B-roll insert per 20s; never cover spoken numbers; banned on real-life family/creator brands).
- **MotionMaxxing Craft Principles:** Film-grade kinetic timing, one cohesive brand motif (e.g., the Utlyze dot), clean overshoot easing, and zero AI-slop HUDs or generic slide-deck clutter.
- **Finished-Video-Review:** Independent frame-strip contact-sheet QA, loudness measurement, and cut-transition audit driving the mandatory **3-Loop Quality Refinement Standard** below.

**B-Roll Routing Fallback Ladder** (overridden by `broll_policy: "none"` in `brand.json`):
1. **Primary — Sunra.ai:** `seedance-2.5` (4–30s, 1080p/4K) or `seedance-2.5-flash` (fast/low-cost credits), plus `gemini-omni-1.2-flash` on Sunra.
2. **Fallback 1 — Direct Gemini Omni 1.2 Flash:** `models/gemini-omni-1.2-flash` via `google-genai >= 2.30.1` Python SDK (`GEMINI_API_KEY` from `.env`).
3. **Fallback 2 — Google Flow via CUA Driver:** Free, open-source separate browser control (`cua-driver`) driving Google Flow in an isolated browser window so it never hijacks the user's desktop.
4. **Fallback 3 — `none`:** Pure real footage + local HyperFrames/Remotion typography and screen punch-ins. **Mandatory `none`** for authentic life/family brands (`camille-momtok`).

### Stage 6: The 3-Loop Quality Refinement Standard, Hub-and-Spoke Publishing & 1-Step Undo (`pipeline/publish/`)

#### The 3-Loop Quality Refinement Standard (Kill P0 -> P1 -> P2, Then STOP at 3)
Never ship an unchecked first render, and never waste time chasing endless micro-tweaks. Run **at most 3 structured loops** using `finished-video-review` contact sheets (`0.0s`, `3.0s`, midpoint, cover PNG, end-card) and FFmpeg loudness metrics:

| Loop | Goal | Defect Classes Logged & Eliminated |
|---|---|---|
| **Loop 1 — First Edit Pass** | Build the first complete cut + overlays + audio mix, then inspect frames and audio cold. | Log every **P0** (blocking: privacy leak, dead intro `>0.25s`, quiet/clipped audio away from `-14 LUFS`, unreadable or clipped text, A/V drift), **P1** (major retention drag: washed-out contrast on bright backgrounds, missing hook/comment sticker, awkward pacing, B-roll covering spoken numbers), and **P2** (polish: caption line-wrapping, beat spacing, subtle motion rhythm, end-loop seam). |
| **Loop 2 — Eliminate ALL P0s & P1s** | Fix 100% of logged P0 and P1 issues, re-render locally, and re-inspect contact sheets + loudness. | Confirm **0 P0s** and **0 P1s** remain (safe box `x: 80..888, y: 288..1248` clear, IG cover `y: 420..1500` clear, `-14 ± 1 LUFS` / `<= -1.5 dBTP`, zero leaks). Capture any remaining **P2** polish notes. |
| **Loop 3 — Eliminate ALL P2s & STOP** | Fix all remaining P2 polish items (crisp caption wrap, smooth visual rhythm, clean frame-0 & loop-out), run one final visual check, and lock the master. | **HARD STOP AT LOOP 3:** Diminishing returns drop sharply after 3 loops. NEVER run Loop 4+ to chase P3+ nitpicks — ship the clean Loop 3 master! |

#### Hub-and-Spoke Launch Order & 1-Step Undo
1. **Flagship YouTube First:** When `--flagship-youtube` is active, upload the full 16:9 YouTube video **FIRST** (stage `unlisted` to inspect `.srt`/`.vtt` captions, chapters, and thumbnail, then flip to `public`).
2. **Inject Live URL Everywhere:** Capture the canonical `https://youtu.be/<VIDEO_ID>` URL and inject it into all 5 short-form sub-renders (YouTube Shorts Related Video checklist, TikTok visual end-card/caption, Instagram `firstComment`/Story checklist, X Reply 1, Bluesky Reply 1).
3. **Safe Publishing Modes & 1-Step Undo:**
   - Default to `--draft` on initial runs (`python3 pipeline/run_daily.py --draft --brand <brand>`).
   - Switch to `--schedule` only after the user approves the draft batch.
   - Always run Zernio `/v1/tools/validate/post` before creating drafts or scheduled posts.
   - Save every created `post_id` into `state/runs/<run-id>.json`. Roll back an entire batch in one step via:
     ```bash
     python3 pipeline/run_daily.py --undo <run-id>
     ```
