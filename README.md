# Viral Video Engine

**Drop one raw video in a folder. Publish 1 full YouTube video and 5 short viral clips every single day.**

This open-source kit works for **humans** (plain 5th-grade English, zero jargon) and **AI coding agents** (plug-and-play skills and exact commands).

Every day, the engine pulls your newest raw videos from **Google Drive, Dropbox, Cap, or your Downloads folder**. It cleans out dead air, hides private parts of your screen, builds a sharp 3-second hook and a save-worthy cover, renders clean captions and motion graphics, launches your **full 16:9 YouTube video with subtitles**, and schedules **5 short vertical clips** across **TikTok, Instagram Reels, YouTube Shorts, X, and Bluesky** using **Zernio**. Every short clip points viewers right back to your full YouTube video and your website.

- **Public GitHub Repo:** [github.com/CryptoJym/viral-video-engine](https://github.com/CryptoJym/viral-video-engine)
- **Interactive Visual Tutorial (Web):** [cryptojym.github.io/viral-video-engine](https://cryptojym.github.io/viral-video-engine/) *(or open [`docs/index.html`](docs/index.html) locally)*
- **Camille & Sam Munday Live Proposal & Launchpad:** [camillemonday.utlyze.com](https://camillemonday.utlyze.com)
- **No Terminal? Using ChatGPT?** Jump straight to [`chatgpt-guide/STEP-BY-STEP-TUTORIAL.md`](chatgpt-guide/STEP-BY-STEP-TUTORIAL.md) and [`chatgpt-guide/CUSTOM-INSTRUCTIONS.md`](chatgpt-guide/CUSTOM-INSTRUCTIONS.md).

---

## One-Click Plug-and-Play Terminal Setup

Want everything installed automatically in one shot? Open your Mac or Linux Terminal and paste **one** command below. It installs Homebrew (on macOS if needed), Git, FFmpeg, Node, pnpm, `uv`, `rclone`, clones this repo, installs HyperFrames + Remotion + GSAP, installs all 8 custom skills into BOTH `~/.agents/skills/` (Google Neon / Antigravity) and `~/.claude/skills/` (Claude Code), creates your `.env`, and runs the free `--doctor` health check.

### Option A — Camille & Sam Munday / Lifestyle & MomTok Creator Setup (8:00 AM Dropbox -> Zernio)
```bash
curl -fsSL https://raw.githubusercontent.com/CryptoJym/viral-video-engine/main/scripts/setup-camille.sh | bash
```
See the full interactive proposal and walkthrough at **[camillemonday.utlyze.com](https://camillemonday.utlyze.com)**.

### Option B — Utlyze / Founder & Tech-Builder Setup (12:00 PM Cap + Google Drive -> Zernio)
```bash
curl -fsSL https://raw.githubusercontent.com/CryptoJym/viral-video-engine/main/scripts/setup-utlyze.sh | bash
```

---

## Pick Your AI Helper (Recommended Models & Settings)

You do not need to edit video by hand. Pick the setup that matches how you work:

| Track | Best AI Model & Exact Setting | Official Link | Who It Is For | How It Works |
|---|---|---|---|---|
| **Auto-Pilot Track A (Recommended)** | **Google Neon — Extra High Think** (Antigravity / Gemini) | [antigravity.google](https://antigravity.google) | Creators, founders, and builders who want full hands-free daily automation | Reads `.agents/skills/` automatically, checks your tools, cuts raw footage, renders clips locally, checks frames, and schedules posts in Zernio. |
| **Auto-Pilot Track B (Recommended)** | **Claude 5.5 — MaxThink** (Claude Code) | [claude.ai/code](https://claude.ai/code) | Builders who live in Claude Code | Reads `.claude/skills/` automatically (exact mirror of `.agents/skills/`) and runs the exact same daily pipeline end to end. |
| **No-Terminal Creator Track** | **ChatGPT** (Projects or Custom GPT) | [chatgpt.com](https://chatgpt.com) | Anyone who never wants to open a terminal | Paste [`chatgpt-guide/CUSTOM-INSTRUCTIONS.md`](chatgpt-guide/CUSTOM-INSTRUCTIONS.md), upload your raw transcript, and follow [`chatgpt-guide/STEP-BY-STEP-TUTORIAL.md`](chatgpt-guide/STEP-BY-STEP-TUTORIAL.md) to plan hooks, covers, cuts, and Zernio posts. |

---

## How the Daily Loop Works (Plain 5th-Grade Guide)

```text
  [1. Drop Raw Video]          Google Drive / Dropbox / Cap (.cap) / Downloads
          |
          v
  [2. Privacy & Audio Clean]   Mask private corners, skip unfinished recordings,
          |                    trim dead air, fix volume to -14 LUFS
          v
  [3. Hook & Cover Engine]     Find the 5 best moments, build 3-second hooks,
          |                    add save-worthy covers that fit every phone grid
          v
  [4. Motion & B-Roll]         Render captions with HyperFrames or Remotion;
          |                    add B-roll only where it helps (Sunra -> Omni -> Flow)
          v
  [5. Full YouTube First]      Launch 16:9 flagship YouTube video with subtitles,
          |                    chapters, and custom thumbnail to lock the live URL
          v
  [6. 5x/Day Funnel via Zernio] Schedule 5 short clips across TikTok, IG Reels,
                               YT Shorts, X, and Bluesky pointing back to YouTube + Site
```

1. **You film once like normal.** Record your screen with Cap, talk to your phone, or drop raw clips into Google Drive, Dropbox, or `Downloads`.
2. **The engine protects your privacy first.** It automatically skips any Cap recording that is still running (`InProgress`). It blurs desktop notifications, browser tabs, and sidebars, and scans every spoken and on-screen word against your blocklist before anything can render.
3. **It cleans your audio and timing.** It turns speech into word-by-word timestamps, cuts awkward pauses (except in candid comedy clips, where pauses make the joke funny), and raises quiet phone or mic audio to a crisp **`-14 LUFS`** broadcast volume.
4. **It cuts 1 long video into 1 full YouTube video + 5 daily shorts.** Instead of filming 5 separate times, one 5-to-20 minute raw video splits into 5 distinct angles with strong 3-second hooks and clean saveable covers.
5. **It launches YouTube first so every short has a home.** Publishing (or staging `unlisted`) the full YouTube video first gives you the real `https://youtu.be/<VIDEO_ID>` link so every short clip on TikTok, Instagram Reels, YouTube Shorts, X, and Bluesky can send traffic right back to it.
6. **It schedules everything safely with 1-step undo.** By default, the engine creates **Drafts** (`--draft`) so you can inspect them first. When you trust the output, flip to `--schedule`. Need to cancel a whole batch? One command (`--undo <run-id>`) pulls it back.

---

## Complete Software & Skills Stack (With Official Links)

Every single tool and skill used by this engine is listed below in plain English with direct links to install or sign up.

### Software & Services Stack

| Tool / System | Official Link | Role in the Pipeline | What It Does (1-Sentence Plain English) |
|---|---|---|---|
| **Google Antigravity (Neon)** | [antigravity.google](https://antigravity.google) | Primary AI Agent (Extra High Think) | Runs the entire daily video workflow automatically using `.agents/skills/` and checks frames before scheduling. |
| **Claude Code (Claude 5.5)** | [claude.ai/code](https://claude.ai/code) ([Docs](https://code.claude.com/docs/en/overview)) | Primary AI Agent (MaxThink) | Runs the exact same end-to-end video automation inside Claude Code using `.claude/skills/`. |
| **ChatGPT** | [chatgpt.com](https://chatgpt.com) | No-Terminal Creator AI | Turns raw transcripts and viewer comments into ready-to-edit hook plans, covers, and platform captions with zero code. |
| **Cap** | [cap.so](https://cap.so) | Screen + Face Capture | Records a sharp 4K60 screen video, a separate face camera, clean mic audio, and click coordinates inside `.cap` bundles so vertical punch-ins stay razor sharp. |
| **Dropbox** | [dropbox.com](https://www.dropbox.com) | Cloud Raw Phone Intake | Gives creators one simple phone-to-cloud folder where daily raw video dumps drop automatically. |
| **Google Drive** | [drive.google.com](https://drive.google.com) | Cloud Footage Intake | Stores shared raw recordings across multiple Drives so the daily pipeline can pull new clips automatically. |
| **rclone** | [rclone.org](https://rclone.org) | Cloud Sync Connector | Free open-source bridge that pulls new videos from Google Drive and Dropbox into local staging without duplicate downloads. |
| **FFmpeg & FFprobe** | [ffmpeg.org](https://ffmpeg.org) | Video & Audio Engine | Cuts clips, blurs private screen zones, normalizes quiet phone audio to `-14 LUFS`, and encodes fast-loading MP4 files for every platform. |
| **Whisper & `mlx-whisper`** | [openai/whisper](https://github.com/openai/whisper) · [mlx-whisper](https://github.com/ml-explore/mlx-examples/tree/main/whisper) | Word-Level Transcription | Turns spoken audio into exact word timestamps locally (fast on Apple Silicon) so silence cuts, captions, and `.srt`/`.vtt` subtitles lock to every word. |
| **HyperFrames** | [hyperframes.heygen.com](https://hyperframes.heygen.com) · [GitHub](https://github.com/heygen-com/hyperframes) | Primary Motion Renderer | Turns clean HTML + GSAP templates into frame-accurate 9:16 videos, captions, comment stickers, and saveable covers locally on your machine. |
| **Remotion** | [remotion.dev](https://www.remotion.dev) | React Video Studio | Optional TypeScript/React video renderer included in `render/remotion/` for teams that prefer React components for shorts and 16:9 covers. |
| **Blender 3D** | [blender.org](https://www.blender.org) | Optional 3D Visual Scenes | Free open-source 3D studio for clean physical metaphors and sculptural objects in tech and builder explainers (never used to fake real-life footage). |
| **Sunra.ai (`seedance-2.5`)** | [sunra.ai](https://sunra.ai) | Primary AI B-Roll | Generates short visual B-roll clips using low-cost Seedance 2.5 credits whenever a clip explains an abstract idea (banned on authentic life/family brands). |
| **Google Flow + Gemini Omni 1.2 Flash** | [flow.google](https://flow.google) · [ai.google.dev](https://ai.google.dev) | Fallback AI B-Roll | Backup video generators (`gemini-omni-1.2-flash` via Google GenAI SDK, then Google Flow) used automatically if Sunra is offline or skipped. |
| **CUA Driver** | [cua.ai/docs/cua-driver](https://cua.ai/docs/cua-driver) · [trycua/cua](https://github.com/trycua/cua) | Safe Browser Control | Free, open-source separate browser control tool that drives Google Flow in its own window so it never hijacks your mouse or keyboard. |
| **Zernio** | [zernio.com](https://zernio.com) | 5x/Day Multi-Platform Scheduler | One unified API and calendar that validates media, uploads videos, and schedules posts across YouTube, TikTok, Instagram Reels, X, and Bluesky with 1-step undo. |
| **Apify** | [apify.com](https://apify.com) | TikTok & Comment Miner | Scans public TikTok creator metrics and pulls top viewer questions from recent comments so daily videos answer what fans are actually asking. |
| **Direct AT Protocol (`bluesky_atproto.py`)** | [bsky.app](https://bsky.app) | Extended Bluesky Uploader | Uploads longer Bluesky videos (up to 10 minutes / 300 MB) and native `.vtt` subtitle tracks when clips go past Zernio's 60-second / 50 MB Bluesky fast path. |
| **5 Video Channels** | [YouTube](https://www.youtube.com) · [TikTok](https://www.tiktok.com) · [Instagram](https://www.instagram.com) · [X](https://x.com) · [Bluesky](https://bsky.app) | Hub-and-Spoke Funnel | The 5 channels where your flagship YouTube video and 5 daily short clips live, wired together so short-form discovery feeds long-form watch time and website visits. |

### Built-In Portable Skills (Auto-Discovered by Neon & Claude Code)

All 8 skills live in **both** [`.agents/skills/`](.agents/skills/) (for Google Neon / Antigravity / Codex) and [`.claude/skills/`](.claude/skills/) (for Claude Code). The one-click terminal setup copies them straight into `~/.agents/skills/` and `~/.claude/skills/` too.

| Skill | File | What It Teaches Your AI Agent |
|---|---|---|
| **`viral-video-orchestrator`** | [SKILL.md](.agents/skills/viral-video-orchestrator/SKILL.md) | Master 5-videos/day engine: raw intake, privacy shield, 3-second hook scoring, saveable covers, B-roll fallback ladder, flex rules to always hit 5 solid clips, and draft-first safety. |
| **`utlyze-receipts-video`** | [SKILL.md](.agents/skills/utlyze-receipts-video/SKILL.md) | Tech-builder "Receipts" brand system: raw 4K60 Cap `.cap` extraction, click-based zoom, mandatory privacy mask, obsidian/cobalt/ember palette, dot Morse motif, 5 daily pillars, and 12:00 PM schedule. |
| **`camille-momtok-pipeline`** | [SKILL.md](.agents/skills/camille-momtok-pipeline/SKILL.md) | Creator "Anti-Aesthetic MomTok" pack for `@camille_munday`: 4-Format Router (with no silence cutting on candid comedy), Apify comment-reply loop, `-14 LUFS` audio rescue, warm serif drop-shadow text, hard ban on AI life B-roll, and child-privacy QA gate. |
| **`youtube-longform-launch`** | [SKILL.md](.agents/skills/youtube-longform-launch/SKILL.md) | Full 16:9 YouTube launch with `.srt`/`.vtt` subtitles, `00:00` chapters, custom 16:9 thumbnail, SEO links, `unlisted -> public` preview check, and the post-upload Shorts Related Video chip checklist. |
| **`tiktok-funnel-edit`** | [SKILL.md](.agents/skills/tiktok-funnel-edit/SKILL.md) | 9:16 TikTok cuts inside `x:80..888, y:288..1248`, viral length buckets (20–35s loops / 45–90s tutorials), audited Zernio `tiktokSettings`, and a 3-layer funnel back to YouTube and your website. |
| **`instagram-reels-edit`** | [SKILL.md](.agents/skills/instagram-reels-edit/SKILL.md) | 9:16 Reels with center-safe covers (`y:420..1500`) that survive `3:4` profile grid, `4:5` feed, and `1:1` crops, plus `shareToFeed`, `firstComment`, keyword DM trigger, and Story Link Sticker. |
| **`x-video-thread`** | [SKILL.md](.agents/skills/x-video-thread/SKILL.md) | Native X video encoding (`<=135s`, `<=500MB`), zero external links in Post 1, never starting with `@`, and automated Reply 1 carrying YouTube + GitHub + website links via Zernio `threadItems`. |
| **`bluesky-video-post`** | [SKILL.md](.agents/skills/bluesky-video-post/SKILL.md) | Dual-path Bluesky publishing (Zernio `<=60s/50MB` fast path + direct ATProto `<=10m/300MB` + `.vtt <=20KB`), `<=300` grapheme 2-post rich-card thread, and `_atproto` custom domain handle setup. |

> **Supporting creative principles baked in:** These 8 skills combine proven editing workflows (word-level transcription, silence cutting, mistake cutting, persistent-world visual beats, hook psychology, direct-response copy, and frame-by-frame finished-video QA) into one zero-dependency portable pack.

---

## Why 3-Second Hooks & Save-Worthy Covers Matter

### The 3-Second Thumb-Stop Rule
On TikTok, Reels, and Shorts, most people decide to stay or scroll away in **less than 3 seconds**. Saying *"Hey guys, today I want to walk you through..."* kills your video before your best idea ever starts.

Every short video in this engine fires **4 things at once** in the first 3 seconds:
1. **0.00s — Visual Move:** Something moves on frame 0 (a screen punch-in, a physical prop lifted up, an ember strike-through, or a mid-gesture close-up). Never a blank logo intro.
2. **0.00–0.40s — Real First Word:** Start talking right on the real claim. Cut out dead air, throat-clearing, and filler intros.
3. **0.20–2.50s — Muted Headline:** Put 3 to 7 punchy words on screen inside the safe zone so someone scrolling with the sound off immediately feels curiosity.
4. **By 3.00s — Open Loop:** Promise a clear payoff that lands before the end (*"...and the $500 chart at the end surprised me"* or *"...wait until you hear what my husband's brother said"*).

### Save-Worthy Covers (Why People Bookmark Videos)
When someone saves 40 helpful videos, their Saved folder looks like a wall of tiny thumbnails. If your cover is just a blurry paused face, they will never click it again and will skip saving your next video.

A **save-worthy cover** lets a viewer spot your exact video inside a grid of 40 covers in **under 1 second**:
- **Clear 3–5 word title** sitting inside the center `1080×1080` safe box (`y: 420..1500` on `1080×1920`) so Instagram's `3:4` grid crop never slices off a letter.
- **Instant visual category** (for tech/builders: a crisp pillar badge like `MYTH`, `HOW`, `PROOF`, `FRAME`, or `LESSON` plus a series number like `#014`; for authentic creators: clean Frame-0 editorial white serif search text like `"Stepmom of 4 morning vlog"`).
- **Proof + Emotion:** Show the real artifact (chart, terminal, prop, or comment sticker) paired with a real human expression.

### The 3-Loop Quality Rule (Polish 3 Times, Then Stop!)
A first automated edit is almost never good enough to publish, and chasing tiny tweaks forever wastes your day. This engine uses the **3-Loop Rule** powered by our **Full-Gamut Stack** (HyperFrames, Remotion, Blender 3D, Sunra Seedance, MotionMaxxing timing, and Finished-Video-Review frame checks):

1. **Loop 1 — First Edit Pass:** Cut the video, add captions and visuals, and check screenshots + sound. Write down every bug: **P0** (big broken stuff like quiet audio, slow dead start, or a privacy leak), **P1** (major drag like washed-out white text or a missing comment sticker), and **P2** (small polish like cleaner line breaks or smoother pacing).
2. **Loop 2 — Kill Every P0 & P1:** Fix every big and medium problem so the hook hits right away, sound sits at a loud clear `-14 LUFS`, contrast pops on mobile, and privacy is 100% safe.
3. **Loop 3 — Kill Every P2 & STOP:** Clean up the final small polish details (word wrapping, rhythm, and smooth end-loop), check the screenshots one last time, and **stop at Loop 3**. Going past 3 loops gives tiny returns for way too much time — never chase Loop 4+ nitpicks!

---

## Dual-Division Examples (Same Engine, Two Totally Different Worlds)

This repo ships with two real, battle-tested brand blueprints so you can see how one engine adapts without ever making two creators look the same:

| Feature | Division 1: Utlyze / James Brady (`utlyze-receipts`) | Division 2: Camille Munday (`camille-momtok` / `@camille_munday`) |
|---|---|---|
| **Live Guide / Proposal** | [cryptojym.github.io/viral-video-engine](https://cryptojym.github.io/viral-video-engine/) | [camillemonday.utlyze.com](https://camillemonday.utlyze.com) |
| **Style Philosophy** | **"Receipts"** — Proof is the brand. Real screens, real numbers, plain builder talk. | **"Anti-Aesthetic MomTok"** — Real, warm, effortless everyday mom life (aligned with her Dec 2 comeback pledge). |
| **Daily Run Time** | **12:00 PM** local time (Denver / MST) | **8:00 AM** local time (Denver / MST) |
| **Raw Video Sources** | Cap raw 4K60 `.cap` bundles (`display.mp4` + `camera.mp4` + `cursor.json`), `~/Downloads`, Google Drive (`rclone`) | Dropbox raw phone drops (`rclone`) + **Apify Comment-Miner** pulling real TikTok viewer questions |
| **Daily 5-Slot Mix** | 5 Pillars: **MYTH** (20–35s), **HOW** (45–60s), **PROOF** (30–45s), **FRAME** (45–75s), **LESSON** (30–50s) | 4 Formats across 5 MST slots (`09:00`, `11:30`, `14:00`, `17:00`, `20:00`): **A** Micro-Hook (7–14s), **A/D** Comment-Reply (15–45s), **B** Hero Story (55–85s), **C** Candid Comedy (12–65s, **no silence cuts**), **D** GRWM/Debate (45–90s) |
| **Visual Identity** | Obsidian `#06070A`, Ink `#F4F6F9`, Cobalt `#3B7BFF`, Ember `#FF5A36`, Atkinson Hyperlegible + Newsreader Italic, **Utlyze dot** Morse pulse | Warm white editorial serif (`Georgia` / `Newsreader`) with subtle warm drop-shadow in `y=14%–24%`, native white **TikTok Comment-Reply sticker**, zero dark boxes |
| **Audio Rule** | Voice-only default, **`-14 LUFS`** (no background music unless approved) | Rescues quiet phone audio (`-28` to `-36 LUFS`) up to **`-14 LUFS`**; preserves natural laughs and comedic timing |
| **AI B-Roll Rule** | Allowed only for abstract ideas using **matte-lab Sunra Seedance 2.5** (max 1 clip per 20s) | **HARD BAN** on AI-generated life, home, spouse, or kids B-roll (instant trust killer) |
| **Privacy Gate** | Auto-blurs desktop notification column, sidebars, browser tabs + scans captions/OCR for blocked names | **Child-privacy QA gate** blocks school logos, street numbers, license plates, and private family details |
| **Primary Growth Lever** | Full 16:9 YouTube hub + 5-platform funnel (`@utlyzeit` / `@utlyzelabs` / `@of1ai` -> `utlyze.com`) | Re-activating **Comment-Reply videos** (which drove **60% of her Top 10 all-time hits**) + multi-clip GRWM atomization |

---

## 5-Minute Quick Start (Manual or One-Click)

### 1. Run the One-Click Installer (Easiest) OR Clone Manually
```bash
# Option A: Camille & Sam Munday / MomTok Creator One-Click Setup
curl -fsSL https://raw.githubusercontent.com/CryptoJym/viral-video-engine/main/scripts/setup-camille.sh | bash

# Option B: Utlyze / Tech-Builder One-Click Setup
curl -fsSL https://raw.githubusercontent.com/CryptoJym/viral-video-engine/main/scripts/setup-utlyze.sh | bash
```

Or clone manually:
```bash
git clone https://github.com/CryptoJym/viral-video-engine.git
cd viral-video-engine
cp .env.example .env
npm install
```
*(Requires Node `>= 22`, Python `>= 3.10`, and FFmpeg. You can also run `npm run hf:lint` and `npm run remotion:typecheck` to verify both local video renderers.)*

### 2. Add your API keys to `.env`
Open `.env` and fill in only the services you use:
- `ZERNIO_API_KEY` ([zernio.com](https://zernio.com)) — required to schedule posts to YouTube, TikTok, Instagram, X, and Bluesky.
- `SUNRA_API_KEY` ([sunra.ai](https://sunra.ai), or sign into the `sunra` CLI) — optional, for primary Seedance 2.5 AI B-roll.
- `GEMINI_API_KEY` ([ai.google.dev](https://ai.google.dev)) — optional, for Gemini Omni 1.2 Flash fallback B-roll.
- `APIFY_TOKEN` ([apify.com](https://apify.com)) — optional, for TikTok competitor analysis and viewer comment mining.
- `BLUESKY_HANDLE` & `BLUESKY_APP_PASSWORD` ([bsky.app](https://bsky.app)) — optional, for direct ATProto 10-minute / `.vtt` Bluesky uploads.

### 3. Run the free health check (`--doctor`)
```bash
python3 pipeline/run_daily.py --doctor
```
This checks FFmpeg, Node, HyperFrames, Remotion, Whisper, `rclone`, and your `.env` keys without spending a penny or posting anything.

### 4. Test without posting (`--dry-run`)
```bash
python3 pipeline/run_daily.py --dry-run --brand utlyze-receipts
python3 pipeline/run_daily.py --dry-run --brand camille-momtok
```

### 5. Run your first real batch in safe Draft mode (`--draft`)
```bash
python3 pipeline/run_daily.py --draft --brand utlyze-receipts --flagship-youtube
```
Inspect your rendered videos and Zernio drafts. When you love them, switch `--draft` to `--schedule`:
```bash
python3 pipeline/run_daily.py --schedule --brand utlyze-receipts --flagship-youtube
```

### 6. Turn on the daily automatic clock (with 1-step undo)
On macOS:
```bash
# Example: 12:00 PM daily for Utlyze, or 8:00 AM daily for Camille
./schedules/install-launchagent.sh --brand utlyze-receipts --hour 12 --minute 0
./schedules/install-launchagent.sh --brand camille-momtok --hour 8 --minute 0
```
Need to stop the schedule or cancel a scheduled batch?
```bash
# 1-step undo for a scheduled Zernio batch
python3 pipeline/run_daily.py --undo <run-id>

# 1-step undo for a macOS daily timer
./schedules/undo-launchagent.sh --brand utlyze-receipts
```
On Linux or WSL, see [`schedules/cron.example`](schedules/cron.example).

---

## Cross-Platform Safe Zones & Funnel Cheat Sheet

Every vertical `1080×1920` clip must keep critical text and faces inside the **Universal Safe Box: `x: 80..888, y: 288..1248`** so TikTok, Instagram Reels, and YouTube Shorts buttons never cover your words.

| Platform | Aspect & Max Size/Length | Safe Zone / Crop Rule | How It Sends Viewers to YouTube + Website |
|---|---|---|---|
| **YouTube Long-Form** | `16:9`, 1080p/4K, MP4 `+faststart`, up to 12h (verified) | Keep bottom-right corner (`x:1080..1280, y:620..720`) clear on 16:9 thumbs | Flagship hub: top 2 description lines link to website + repo, `00:00` chapters, sidecar `.srt`/`.vtt`, automated `firstComment`. |
| **YouTube Shorts** | `9:16`, `35–59s` ideal (`<=180s` max) | `x:80..888, y:288..1248` | Attach **Related Video** chip in YouTube Studio after upload (not available via API) + automated `firstComment`. |
| **TikTok** | `9:16`, `20–35s` loop or `45–90s` tutorial (`<=10m`, `<=4GB`) | `x:80..888, y:288..1248` | 3-layer funnel (no clickable caption links): 3.5s visual YouTube search end-card + caption SEO + bio link (`>=1k` followers or Verified Business). |
| **Instagram Reels** | `9:16`, `30–75s` ideal (`<=3m` discovery) | Video `x:65..940, y:269..1248`; **Cover title inside `x:90..990, y:420..1500`** (`1:1` safe for `3:4` grid + `4:5` feed) | `shareToFeed: true` + `firstComment` + comment-keyword DM trigger + Story re-share with clickable Link Sticker. |
| **X (Twitter)** | `16:9` screen demos or `9:16` talking head, **`<=135s`**, **`<=500MB`** | Lower-third captions (`y:860..1010` on 16:9) for silent autoplay | **Zero external links in Post 1**, never start with `@`; automated **Reply 1** (`threadItems[1]`) carries YouTube + repo + website links. |
| **Bluesky** | `16:9` or `9:16`; **`<=60s / <=50MB`** (Zernio) or **`<=10m / <=300MB`** + `.vtt <=20KB` (ATProto) | Native aspect ratio preserved; **`<=300` graphemes** per post | Zero link penalty: Post 1 has native video + domain link; **Reply 1** has full YouTube URL (renders rich preview card) + repo. |

---

## Hand This Entire README to Any AI Agent (Copy-Paste Bootstrap)

Want **Google Neon (Extra High Think)** or **Claude 5.5 (MaxThink)** to set up and run this entire engine for you? Open this repository in your agent workspace and paste the prompt below.

```text
You are setting up and operating the `viral-video-engine` repository (https://github.com/CryptoJym/viral-video-engine) for me.
Read this entire README.md first, then follow this exact contract:

1. LOAD SKILLS IN ORDER
   - If you are Google Neon / Antigravity / Codex, read `.agents/skills/<skill>/SKILL.md`.
   - If you are Claude Code, read `.claude/skills/<skill>/SKILL.md`.
   - Always load `viral-video-orchestrator` first.
   - Load the matching brand skill (`utlyze-receipts-video` or `camille-momtok-pipeline`, or adapt `brands/example-creator/brand.json` for my brand).
   - Load the channel skills for my active targets: `youtube-longform-launch`, `tiktok-funnel-edit`, `instagram-reels-edit`, `x-video-thread`, and `bluesky-video-post`.

2. PREFLIGHT BEFORE ANY EDIT OR API SPEND
   - Run: `python3 pipeline/run_daily.py --doctor`
   - Run: `python3 pipeline/run_daily.py --dry-run --brand <brand-name>`
   - Report any missing binaries, expired rclone OAuth remotes, or missing `.env` keys in plain 5th-grade English before touching paid APIs or publishing.

3. HARD SAFETY & QUALITY INVARIANTS (NEVER VIOLATE)
   - SKIP any Cap `.cap` bundle whose `recording-meta.json` has `status.status == "InProgress"`, plus `.recovery-*` and `.upload-locks/`.
   - PRIVACY GATE: Always apply screen redaction masks (desktop notifications, sidebars, browser tabs) and run the leak blocklist over captions/transcripts before rendering. For family/creator brands, run the child-privacy check (no school logos, house numbers, or license plates).
   - AUDIO GATE: Normalize all voice outputs to `-14 LUFS` integrated (`<= -1.5 dBTP`). Respect `voice_only: true` when set in `brand.json`, and NEVER cut silences on Format C candid comedy clips.
   - B-ROLL & FULL-GAMUT STACK: Orchestrate HyperFrames + Remotion + Blender 3D + Sunra (`seedance-2.5` / `seedance-2.5-flash`) + MotionMaxxing craft + Finished-Video-Review wherever it genuinely improves retention. B-roll fallback ladder: `sunra` -> `gemini-omni-1.2-flash` -> Google Flow via `cua-driver` -> `none` (and enforce `none` when `brand.json` bans AI B-roll).
   - 3-LOOP QUALITY RULE: Run structured frame/audio review in up to 3 loops: Loop 1 (first edit -> log P0/P1/P2) -> Loop 2 (eliminate all P0s & P1s -> log remaining P2s) -> Loop 3 (eliminate all P2s & STOP — never chase P3+ past Loop 3).
   - SAFE ZONES: Keep all 9:16 hooks, subtitles, and badges inside `x: 80..888, y: 288..1248`. Keep Instagram Reels cover text inside `x: 90..990, y: 420..1500` so `3:4` profile grid and `4:5` feed crops never clip words.
   - HUB-AND-SPOKE ORDER: Stage/publish the flagship 16:9 YouTube video FIRST (`unlisted` preview -> `public` flip) so every short clip on TikTok, IG Reels, YT Shorts, X, and Bluesky receives the real `https://youtu.be/<VIDEO_ID>` funnel link.
   - SAFE DEFAULT & 1-STEP UNDO: Default to `--draft` on the first run (`python3 pipeline/run_daily.py --draft --brand <brand-name>`). Only switch to `--schedule` once I approve the drafts. Always save the run receipt and give me the exact 1-step undo command (`python3 pipeline/run_daily.py --undo <run-id>`).

4. REPO LAYOUT MAP
   - `scripts/setup-camille.sh` & `scripts/setup-utlyze.sh` — one-click terminal installers
   - `pipeline/run_daily.py` — main CLI (`--doctor`, `--dry-run`, `--draft`, `--schedule`, `--flagship-youtube`, `--brand`, `--undo <run-id>`)
   - `pipeline/adapters/` — `local_cap.py` (Downloads + raw 4K `.cap`) and `cloud_sync.py` (Google Drive & Dropbox via rclone + SHA-256 ledger)
   - `pipeline/redact.py` — FFmpeg privacy shield + blocklist leak scanner
   - `pipeline/transcribe_and_cut.py` — Whisper/`mlx-whisper` + silence/mistake cutting + `-14 LUFS` normalization
   - `pipeline/atomize.py` — <3s hook scoring, 5-clip daily atomization, saveable cover metadata
   - `pipeline/broll/router.py` — Sunra -> Gemini Omni 1.2 Flash -> Google Flow/CUA -> None router
   - `pipeline/youtube_longform.py` — 16:9 flagship YouTube edit, `.srt`/`.vtt` subtitles, chapters, thumbnail, SEO description
   - `pipeline/publish/` — `zernio_client.py` (all 5 platforms + validation + rollback) and `bluesky_atproto.py` (direct ATProto up to 10m/300MB + `.vtt`)
   - `render/hyperframes/` & `render/remotion/` — local frame-accurate templates
   - `brands/<brand>/brand.json` — brand palette, fonts, pillars, privacy rules, and posting slots
   - `schedules/` — `install-launchagent.sh`, `undo-launchagent.sh`, and `cron.example`

Start now by running `--doctor` and asking me which brand profile and raw video folder I want to connect first.
```

---

## Repository Structure

```text
viral-video-engine/
├── README.md                           # Plain 5th-grade human guide + AI Agent Bootstrap Contract
├── .env.example                        # All optional and required API keys (never commit .env)
├── .agents/skills/                     # 8 portable skills for Google Neon / Antigravity / Codex
├── .claude/skills/                     # Exact mirror of the 8 skills for Claude Code
├── chatgpt-guide/                      # Zero-terminal ChatGPT custom instructions & tutorial
├── docs/                               # Interactive visual tutorial webpage (GitHub Pages / Vercel)
├── scripts/                            # One-click terminal installers (setup-camille.sh & setup-utlyze.sh)
├── brands/                             # Starter, Utlyze "Receipts", and Camille MomTok configs
├── pipeline/                           # Python CLI, Cap/Cloud ingest, redaction, cutting, B-roll, Zernio, ATProto
├── render/                             # HyperFrames HTML+GSAP templates & Remotion 4 TypeScript compositions
└── schedules/                          # macOS LaunchAgent installer, 1-step undo script, and Linux cron example
```

---

## Security & Privacy Rules

- **Never commit `.env`**, API keys, personal OAuth tokens, or client names to git.
- Keep your `brands/<brand>/brand.json` blocklist updated with any sensitive names, emails, or client terms before enabling `--schedule`.
- Always run `--doctor` and `--dry-run` first, review your first `--draft` batch visually, and keep your `run-id` receipt handy for 1-step undo.
