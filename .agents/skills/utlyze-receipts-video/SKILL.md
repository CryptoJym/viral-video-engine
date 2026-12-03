---
name: utlyze-receipts-video
description: Utlyze / James Brady "Receipts" video brand skill. Extracts raw 4K60 Cap .cap tracks (display, camera, mic, cursor/keyboard cues), enforces mandatory privacy redaction masks, applies the obsidian/ink/cobalt/ember palette, Atkinson Hyperlegible + Newsreader Italic typography, Utlyze dot Morse motion motif, 5 daily pillars, 4-layer 3-second hooks, badge covers, matte-lab Sunra B-roll, voice-only -14 LUFS audio, and 12:00 PM daily scheduling.
---

# Utlyze / James Brady — "Receipts" Video Brand System

Use this skill whenever running `--brand utlyze-receipts` (`brands/utlyze-receipts/brand.json`).

**Core Idea — "Receipts":** Every video is a receipt. A real screen, a real number, or a real working build, explained plainly by the builder who made it. Stop decorating around the proof and make the proof itself the visual brand.

*(Design boundary: "Receipts" is a video-feed system built for thumb speed on phones. It preserves Utlyze's obsidian ground, cobalt dot, and licensed typography while adding feed-grade weight, frame-0 motion, uppercase mono pillar badges, and ember as the one "myth/problem" color.)*

## 1. Raw Cap `.cap` Extraction & Click-Zoom Pipeline (`pipeline/adapters/local_cap.py`)

Cap saves raw multi-track bundles in `~/Library/Application Support/so.cap.desktop/recordings/*.cap` and compressed `720p` composite exports in `~/Downloads/Cap YYYY-MM-DD at HH.MM.SS.mp4`.

- **Always cut from the raw `.cap` bundle first** (use `~/Downloads` 720p exports only as a fallback when no `.cap` bundle exists):
  - `display.mp4`: `3840×2160` (4K60) crisp screen capture — allows ~2.2x punch-ins while remaining full `1080px` wide and razor sharp.
  - `camera.mp4`: separate face-camera track (`1280×720` or higher) so face and screen can be framed independently in 9:16.
  - Clean mic audio track (Opus / M4A mono 48 kHz) — cleaner for transcription and `-14 LUFS` mastering than mixed exports.
  - `cursor.json` & `keyboard.bin`: real click coordinates, timestamps, and keypress events used to drive automatic 4K zoom targets (`ScreenPunch`) and subtle mono keycap overlays (`⌘K` via `KeycapRow`).
- **Active-Recording Skip Gate (BLOCKING):** Before touching any `.cap` folder, inspect `recording-meta.json`. **SKIP** immediately if `status.status == "InProgress"` or `segments` is empty. Also skip `.recovery-*` and `.upload-locks/`.
- **Multi-Source Intake:** Combine finished `.cap` bundles + `~/Downloads` video files + configured `rclone` Google Drive source remotes, deduplicated by SHA-256 in `state/processed.json`.

## 2. Mandatory Privacy Redaction Shield (`pipeline/redact.py`)

Raw developer screen recordings routinely capture desktop notifications, browser tabs, bookmarks, and workspace sidebars. **Redaction is built into the template, never left to manual memory:**

1. **Always-On FFmpeg Mask Layer:** Apply a soft `24 px` blur plus an `ash` (`#11141B`) wash over:
   - Top-right macOS notification column (~20% width)
   - Left IDE/chat conversation sidebar
   - Top browser tab strip and bookmarks bar
   - Any browser automation banner
2. **Tight 4K Subject Framing:** Show the 4K display strictly as a cropped punch-in on the specific chart, code block, or UI artifact being discussed.
3. **Transcript + OCR Leak Scan (BLOCKING):** Run the brand blocklist (`brands/utlyze-receipts/brand.json`) across every spoken word, caption, and sampled OCR frame. If any private notification, personal email address, client name, client dashboard, or private hostname appears, **block the clip immediately**.
4. **Utlyze Spelling & Pronunciation Check:** Spoken `"utilize"` must always render in captions, `.srt`/`.vtt` subtitles, and titles as **`Utlyze`** / **`utlyze.com`**.

## 3. Visual Tokens, Typography & The Utlyze Dot Motif (`render/hyperframes/utlyze-receipts/`)

### Palette (6 Tokens — Strict)
| Token | Hex | Exact Job |
|---|---|---|
| `obsidian` | `#06070A` | Ground canvas |
| `ink` | `#F4F6F9` | High-glare mobile headlines and captions |
| `cobalt-signal` | `#3B7BFF` | Proof color: active caption word, measured numbers, the Utlyze dot |
| `ember` | `#FF5A36` | Myth or problem color: strike-throughs, "wrong way" frames, `MYTH` badges |
| `ash` | `#11141B` | Panels behind screen punch-ins, code crops, and receipt cards |
| `fog-line` | `rgba(244,246,249,0.16)` | 1 px hairlines and frame marks |

**Banned Colors:** Zero purple, teal, gold, cyan/amber legacy gradients, or lime/neon-green AI-bro accents.

### Typography (3 Roles)
- **Kinetic Captions:** `Atkinson Hyperlegible Next` **800**, `64–78 px` on `1080×1920`, 2–3 words per line, sentence case, active spoken word highlighted in `cobalt-signal` (`#3B7BFF`).
- **Thesis Lines (Hooks & Covers):** `Newsreader Italic` **600**, `110–150 px`, 3–5 words, with one key noun accented in `cobalt-signal` or `ember`.
- **Receipts, Numbers, Badges & Code:** `Atkinson Hyperlegible Mono` **600** (uppercase **only** on 4–6 letter pillar badges and receipt labels like `MEASURED`).

### Motion Grammar: "The Dot"
The `Utlyze.` period (which pulses "AI" in Morse code) is the single recurring motion motif:
- **Frame 0:** The cobalt dot acts as the playhead — it lands directly on the proof artifact or face and kicks off the punch-in. Never start with a logo intro card.
- **Active Captions:** A cobalt dot underline steps cleanly word by word (`steps(1)` timing).
- **Transitions:** Dot-wipe for major format shifts only; crisp jump-cuts with `104–112%` punch-in everywhere else.
- **Myth Strike (`MythStrike`):** An `ember` strike line draws across the false claim in 6 frames, followed by a `cobalt-signal` receipt card sliding up in 16 frames (`cubic-bezier(0.2, 0.8, 0.2, 1)`).
- **Numbers (`ReceiptCard`):** Always land at their true verified value with a 2-frame scale overshoot (`1.06` over `120 ms`). Never fake-animate counting up from zero, and never show any number not spoken on camera or traced to a real source file.
- **Code / Terminal Crops:** Crop strictly to 6–10 lines at `34 px` mono, highlight the single key line with a cobalt bar, and dim surrounding lines to `40%`.
- **End Lockup (`EndLockup`):** `Utlyze.` lockup where the dot blinks "AI" once in Morse, then holds `0.8s` clean for seamless looping.

### 9:16 Layout Grid (`1080×1920`)
- **Top `0–220 px` (strict shared safe `0–288 px`):** Platform UI safe zone. Only the pillar badge sits at top-left inside safe margins.
- **Screen Zone (`288–1150 px`):** 4K redacted punch-in on the artifact (`ScreenPunch`). Talking-only beats switch to full-frame face crop.
- **Captions Seam (`1150–1248 px`):** Centered along the seam between proof screen and speaker face, strictly inside the universal `x: 80..888, y: 288..1248` safe box.
- **Face Zone (`1250–1680 px`, keeping critical elements above bottom controls):** Separate `camera.mp4` framed inside a `14 px` rounded rectangle with a `1 px` `fog-line` border (never a circular mask that crops away facial expression).
- **Bottom `1700–1920 px`:** Strictly clear for TikTok/Reels/Shorts controls.

## 4. Five Daily Pillars (One Cap Session -> Five Daily Videos)

Target viewer: the **operator-builder** (founders, operators, and ops leads at 10–200 person companies paying $20–$200/mo for AI tools who want real leverage without hype) plus AI power users building with agents.

| # | Pillar Badge | Color | Target Length | Narrative Shape |
|---|---|---|---|---|
| 1 | **`MYTH ✕`** | `ember` (`#FF5A36`) | `20–35s` | False belief -> ember strike -> real receipt -> one-line builder rule |
| 2 | **`HOW ▸`** | `cobalt-signal` (`#3B7BFF`) | `45–60s` | Concrete outcome promise -> 3 live steps on screen -> `SaveCard` |
| 3 | **`PROOF ●`** | `ink` on `cobalt-signal` | `30–45s` | Measured number first -> redacted 4K screen proof -> what it means for you |
| 4 | **`FRAME ▦`** | `ink` on `ash` + cobalt border | `45–75s` | Name the system -> build 3–5 cell `FrameworkGrid` persistently -> `SaveCard` |
| 5 | **`LESSON ↺`** | `ember -> cobalt` split | `30–50s` | "I was wrong about X" -> what broke & changed -> sharp takeaway |

## 5. The 4-Layer 3-Second Hook & Saveable Badge Covers

### 4-Layer Hook (Silence or Setup in First 0.2s Is a Defect)
1. **0.00s Visual Disruptor:** Dot-playhead punch-in on chart/screen, ember strike, or mid-gesture face crop.
2. **0.00–0.40s Spoken First Word:** Land directly on the real claim (strip *"So, today I'm going to walk through..."*).
3. **0.20–2.50s On-Screen Curiosity Gap:** `<= 7` words, `Newsreader Italic`, one `ember` or `cobalt-signal` noun.
4. **By 3.00s Open Loop:** State the payoff coming before the `SaveCard`.

**Proven Hook Archetypes:** Specific-stakes question (*"Does a $200 AI plan actually make you faster?"*), Myth flip (*"Being nice to your AI isn't soft. It's faster."*), Number first (*"4x faster. 2.5x the burn."*), Receipt reveal (*"This is every agent I run. Live."*), Confession (*"I was using half my own memory system."*), Mistake warning, Odd specific artifact, Before/after split (`ember` left vs. `cobalt` right).

**Banned Openers:** *"Hey guys"*, *"In this video"*, *"Let's talk about"*, vague abstract slogans, and AI-avatar talking heads (live real face + real screen consistently outperforms avatar hosts).

### Saveable Cover System (`CoverFrame`)
Built so a viewer can refind the clip inside 40 saved videos in under 1 second:
- **Pillar Badge** (top-left inside safe box, mono 600 uppercase, `44 px`, solid fill) + **Series Number** (`#014`, top-right mono).
- **Thesis Line:** 3–5 words in `Newsreader Italic 600` (`ink` + one `cobalt` or `ember` noun), placed strictly inside the center **`1080×1080` (`x: 90..990, y: 420..1500`)** crop so Instagram `3:4` and `4:5` grids never clip it.
- **Proof Still + Expressive Face Still:** Redacted chart/terminal in an `ash` panel + emotion-peak frame from `camera.mp4`.
- **Honest Save Line:** Mono muted cue (`3 steps · save this`, `Checklist inside`, `The numbers ->`) ONLY when the clip truly contains that artifact. Pair with the second-to-last `SaveCard` frame.

## 6. Matte-Lab B-Roll, Audio & 12:00 PM Daily Schedule

- **Matte-Lab B-Roll (`pipeline/broll/router.py`):** Use **only** when James speaks about abstract ideas (memory graphs, token burn, rate limits, multi-machine fleets) — never over spoken numbers and at most **1 clip per 20 seconds**.
  - **Art Direction:** Physical objects in a matte black studio lit by **one cobalt rim light**, macro lens, slow smooth push, `2–3s`, zero people, zero glowing holographic brains, zero stock blue circuit boards (e.g., thermal receipt printer printing tokens, physical hourglass for rate limits, rows of sleek workstations lighting up one by one).
  - **Engine Ladder:** Sunra (`seedance-2.5` / `seedance-2.5-flash`) -> Direct `gemini-omni-1.2-flash` -> Google Flow via `cua-driver` -> `none`.
- **Voice-Only Audio Default:** Zero background music unless explicitly overridden in `brand.json`. Clean room tone + crisp voice mastered to **`-14 LUFS` / `<= -1.5 dBTP`**.
- **Transparency Disclosure:** Keep `"Made with AI at Utlyze"` disclosure footer / platform AI flags where AI editing or B-roll is used.
- **Daily Schedule (12:00 PM Denver / MST):** Triggered via `schedules/install-launchagent.sh --brand utlyze-receipts --hour 12 --minute 0`. Default to `--draft` until the first 2 days of output are approved, then flip to `--schedule`. Always launch the flagship 16:9 YouTube video first (`youtube-longform-launch`) so every short clip on TikTok, IG Reels, YouTube Shorts, X, and Bluesky funnels back to the canonical YouTube video and `utlyze.com`.
