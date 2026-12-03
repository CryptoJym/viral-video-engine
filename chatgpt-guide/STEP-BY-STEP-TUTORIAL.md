# Step-by-Step Tutorial (5th-Grade Plain English)

This guide shows you how to turn **1 raw video** into **1 full edited YouTube video + 5 daily viral short clips** scheduled automatically across **TikTok, Instagram Reels, YouTube Shorts, X, and Bluesky**.

- **Public GitHub Repo:** [github.com/CryptoJym/viral-video-engine](https://github.com/CryptoJym/viral-video-engine)
- **Interactive Visual Guide (Web):** [cryptojym.github.io/viral-video-engine](https://cryptojym.github.io/viral-video-engine/)
- **Camille & Sam Munday Live Proposal & Setup Launchpad:** [camillemonday.utlyze.com](https://camillemonday.utlyze.com)

Pick **one** of the 3 paths below:
- **Path 1 (Recommended — Full Autopilot):** [Google Neon (Extra High Think)](https://antigravity.google)
- **Path 2 (Recommended — Full Autopilot):** [Claude 5.5 (MaxThink)](https://claude.ai/code)
- **Path 3 (Zero Code / No Terminal):** [ChatGPT Creator Workflow](https://chatgpt.com)

---

## Before You Start: Official Tools & Links (2-Minute Checklist)

1. **A place to drop raw videos:**
   - Recording your computer screen? Use **[Cap](https://cap.so)** — it saves sharp 4K video and a separate face camera.
   - Filming life on your phone? Drop raw phone videos into **[Dropbox](https://www.dropbox.com)** or **[Google Drive](https://drive.google.com)** (synced cleanly with free open-source **[rclone](https://rclone.org)**).
2. **One scheduling calendar:** **[Zernio](https://zernio.com)** (schedules all 5 daily posts to YouTube, TikTok, Instagram, X, and Bluesky with 1-step undo).
3. **Free local video tools (auto-installed by our one-click script):** **[FFmpeg](https://ffmpeg.org)**, **[Whisper](https://github.com/openai/whisper)** / **[`mlx-whisper`](https://github.com/ml-explore/mlx-examples/tree/main/whisper)**, **[HyperFrames](https://hyperframes.heygen.com)**, and **[Remotion](https://www.remotion.dev)**.
4. **Optional helpers (only if you want them):**
   - **[Sunra.ai](https://sunra.ai)** for low-cost Seedance 2.5 AI B-roll clips *(skip completely for authentic lifestyle/family videos!)*.
   - **[Google Gemini API](https://ai.google.dev)** or **[Google Flow](https://flow.google)** + free open-source **[CUA Driver](https://cua.ai/docs/cua-driver)** ([GitHub](https://github.com/trycua/cua)) for backup B-roll without hijacking your desktop.
   - **[Apify](https://apify.com)** to mine top viewer questions from TikTok comments automatically.

---

## Path 1: Google Neon (Extra High Think) — Full Autopilot

**Best for:** Founders, builders, and creators who want their AI agent to do the cutting, captioning, privacy blurring, cover design, and Zernio scheduling automatically.

### Step 1: Run the One-Click Terminal Installer (Installs Everything Automatically)
Open Terminal and paste the command for your brand:

- **For Camille & Sam Munday / Lifestyle & MomTok Creators (8:00 AM Dropbox -> Zernio):**
  ```bash
  curl -fsSL https://raw.githubusercontent.com/CryptoJym/viral-video-engine/main/scripts/setup-camille.sh | bash
  ```
- **For Utlyze / Founders & Tech-Builders (12:00 PM Cap + Google Drive -> Zernio):**
  ```bash
  curl -fsSL https://raw.githubusercontent.com/CryptoJym/viral-video-engine/main/scripts/setup-utlyze.sh | bash
  ```
This installs FFmpeg, Node, `rclone`, HyperFrames, Remotion, and all 8 custom skills straight into `~/.agents/skills/` and `~/.claude/skills/`.

### Step 2: Open `~/viral-video-engine` in [Google Antigravity](https://antigravity.google)
Select **Google Neon** and turn thinking level up to **Extra High Think**.
- Neon automatically discovers all 8 skills inside `.agents/skills/` and `~/.agents/skills/`.

### Step 3: Add your `.env` keys
Open `.env` and paste your `ZERNIO_API_KEY` (plus any optional keys like `SUNRA_API_KEY`, `GEMINI_API_KEY`, `APIFY_TOKEN`, or `BLUESKY_APP_PASSWORD`). Never share or commit `.env`.

### Step 4: Paste the Bootstrap Prompt from `README.md`
Copy the **"Hand This Entire README to Any AI Agent"** box from [`README.md`](../README.md) and send it to Neon.

### Step 5: Let Neon run the free safety checks first
Neon will run:
```bash
python3 pipeline/run_daily.py --doctor
python3 pipeline/run_daily.py --dry-run --brand utlyze-receipts
```
*(Or `--brand camille-momtok` / `--brand example-creator`.)*
This checks FFmpeg, Whisper, HyperFrames, Remotion, and your folders without posting anything or spending money.

### Step 6: Run your first real batch in Draft mode
Tell Neon:
> *"Run today's batch in safe draft mode (`--draft`) with `--flagship-youtube`, inspect the cover and frame-0 stills, and show me the drafts before scheduling."*

### Step 7: Approve, schedule, and turn on the daily clock
Once you like your drafts, tell Neon to switch to `--schedule` and install your daily timer:
- Example: `./schedules/install-launchagent.sh --brand utlyze-receipts --hour 12 --minute 0`
- Example: `./schedules/install-launchagent.sh --brand camille-momtok --hour 8 --minute 0`

**Need to undo a whole batch?** Run one command:
```bash
python3 pipeline/run_daily.py --undo <run-id>
```

---

## Path 2: Claude 5.5 (MaxThink) — Full Autopilot

**Best for:** Anyone who already uses **[Claude Code](https://claude.ai/code)**.

### Step 1: Run the One-Click Terminal Installer (Same Command as Above)
Run `setup-camille.sh` or `setup-utlyze.sh` above. It automatically copies all 8 skills into `~/.claude/skills/` too!

### Step 2: Open `~/viral-video-engine` in Claude Code & Enable MaxThink
Choose **Claude 5.5** with **MaxThink** enabled.
- Claude Code automatically reads all 8 mirrored skills inside `.claude/skills/` and `~/.claude/skills/`.

### Step 3: Add your `.env` keys
Paste your `ZERNIO_API_KEY` and any optional keys you plan to use into `.env`.

### Step 4: Paste the Agent Bootstrap Prompt from `README.md`
Paste the prompt block from [`README.md`](../README.md) straight into Claude Code.

### Step 5: Follow the exact safe ramp
1. `--doctor` (checks tools, costs $0)
2. `--dry-run --brand <your-brand>` (previews plan, posts nothing)
3. `--draft --brand <your-brand> --flagship-youtube` (builds real videos + Zernio drafts so you can inspect them)
4. `--schedule --brand <your-brand> --flagship-youtube` (schedules live with 1-step `--undo <run-id>` safety)

---

## Path 3: ChatGPT (No Terminal, Zero Code Required)

**Best for:** Creators and busy business owners who never want to open a terminal or install developer tools. You can still get **90% of the exact same viral results** in about 20 minutes a day.

### Step 1: Set up your ChatGPT Project (Do This Once — 2 Minutes)
1. Open **[ChatGPT](https://chatgpt.com)** in your browser or phone app.
2. Create a new **Project** called `Daily Viral Video Engine` (or create a Custom GPT).
3. Open [`CUSTOM-INSTRUCTIONS.md`](CUSTOM-INSTRUCTIONS.md), copy everything inside the instruction box, and paste it into **Project Instructions**.
4. Hit **Save**. ChatGPT now knows every hook rule, safe zone, privacy check, and platform funnel rule!

### Step 2: Film Once and Drop It in One Folder (5–15 Minutes)
- **Builder / Tutorial creators:** Record a 10-to-20 minute screen walkthrough with **[Cap](https://cap.so)** or Loom. Keep desktop notifications silenced (`Do Not Disturb`) and close client tabs first!
- **Lifestyle / MomTok creators:** Film **1 unfiltered 3-to-6 minute talking video** (like a morning GRWM or car chat) plus **1 or 2 quick 10-second real moments** on your phone, and upload them into a daily folder in **[Dropbox](https://www.dropbox.com)** or **[Google Drive](https://drive.google.com)**.

### Step 3: Grab Your Transcript (1 Minute)
ChatGPT cannot hear long raw videos well without text. Grab the word transcript using whichever free tool is easiest:
- **[Cap](https://cap.so)** gives you a transcript automatically.
- **iPhone / Mac** Voice Memos or Notes transcribes audio automatically.
- **YouTube Studio** generates an automatic transcript if you upload your raw video as `Unlisted` first.
- Or use Descript, Riverside, or CapCut Web auto-captions and copy the text.

### Step 4: Ask ChatGPT for Today's Complete Plan (1 Minute)
Open your ChatGPT Project and paste your transcript (plus 10–15 recent viewer comments from TikTok/Instagram if you want Comment-Reply hits!). Use **Starter Prompt 1** from [`CUSTOM-INSTRUCTIONS.md`](CUSTOM-INSTRUCTIONS.md).

ChatGPT gives you back:
1. **Privacy Red Flags** (anything you accidentally said or showed that you should cut or blur).
2. **Your Flagship 16:9 YouTube Launch Pack** (Title, 16:9 Thumbnail words, `00:00` Chapters, Description with links, and Pinned First Comment).
3. **5 Daily Short Edit Sheets** with exact cut timestamps, 3-second hooks, cover headlines, and ready-to-paste captions for TikTok, Instagram Reels, YouTube Shorts, X, and Bluesky!

### Step 5: Cut & Polish Your Clips Visually (10–15 Minutes)
Open your favorite simple editor (Cap, CapCut, Descript, iMovie, or Canva for covers) and follow ChatGPT's 5 edit sheets:
1. **Kill dead intros:** Trim the start of every short clip so your first real word or movement starts right at `0.0s` (no 3-second pauses, no *"Hey guys..."*).
2. **Fix quiet audio:** Turn on **Loudness Normalization** (target **`-14 LUFS`**) so phone videos sound loud and clear.
3. **Protect comedy timing:** If a clip is unscripted family or friend comedy, **do NOT run auto-remove-silences** — those real pauses make it funny!
4. **Stay inside the phone Safe Box:**
   - Keep headlines and subtitles away from the very top (`top 15%`), right edge (`right 18%`), and bottom (`bottom 35%`) so TikTok/Reels/Shorts buttons never cover your words.
   - For **Instagram Reels covers**, put your 3–5 word cover title right in the **middle square** so Instagram's `3:4` Profile Grid never chops off the first or last word!
5. **Optional B-Roll (Builders only):** Need a 3-second visual shot for an abstract idea? Generate one short clip on **[Sunra.ai](https://sunra.ai)** (`seedance-2.5`) or **[Google Flow](https://flow.google)** and drop it over the abstract sentence. *(Skip AI B-roll completely on real-life/family brands!)*

### Step 6: Publish YouTube First, Then Schedule All 5 Shorts in Zernio (5 Minutes)
Always follow the **YouTube-First Hub Order** so every short clip sends traffic back to your full video:
1. **Upload the Full 16:9 Video to YouTube first** as **`Unlisted`** (using **[Zernio](https://zernio.com)** or YouTube Studio).
   - Paste ChatGPT's Title, `00:00` Chapters, Description, custom 16:9 Thumbnail, and verify the English subtitles look accurate.
   - Copy the real **`https://youtu.be/...`** link.
   - Flip the video to **`Public`** and pin your First Comment.
2. **Drop all 5 short clips into [Zernio](https://zernio.com)'s calendar** spaced **2.5 to 3 hours apart** (for example: `9:00 AM`, `11:30 AM`, `2:00 PM`, `5:00 PM`, `8:00 PM`):
   - **TikTok:** Paste TikTok caption (2–4 hashtags) and check that your last 3 seconds show the YouTube title + your website on screen.
   - **Instagram Reels:** Upload your center-safe cover image, turn on **Share to Feed**, paste the caption + First Comment.
   - **YouTube Shorts:** Upload to the **same** YouTube channel as your full video.
   - **X (Twitter):** Paste Post 1 (video + **zero links**, never start with `@`) and add Reply 1 with your YouTube + website links.
   - **Bluesky:** Keep Zernio clips **`<= 60s` and `<= 50 MB`** (or upload directly on [Bluesky](https://bsky.app) for up to 10 min / 300 MB), and keep both Post 1 and Reply 1 under **300 characters**.
3. **Two 15-Second Post-Publish Finishes (API Platforms Don't Allow These Yet):**
   - **YouTube Studio:** Open each Short -> click **Related Video** -> link your full flagship YouTube video!
   - **Instagram App:** Tap Share on your live Reel -> **Add to Story** -> drop a clickable **Link Sticker** straight to your YouTube video!

---

## Quick 30-Second Final Check Before Anything Goes Live

- [ ] **Hook test:** Play the first 3 seconds on mute. Do you instantly understand what the clip is about and want to keep watching?
- [ ] **Cover test:** Shrink the cover down to postage-stamp size. Can you read all 3–5 words in under 1 second?
- [ ] **Privacy test:** Pause on every screen or room shot. Zero desktop notifications, zero private emails, zero client names, zero school logos or house numbers?
- [ ] **Sound test:** Does the voice sound clear and loud (`-14 LUFS`) on a phone speaker?
- [ ] **Link test:** Does every short clip point viewers back to your real YouTube video and website (with zero links in X Post 1)?
