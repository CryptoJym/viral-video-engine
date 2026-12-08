# Sam's MacBook — Camille Munday (`@camille_munday`) Pilot Checklist

**Goal:** Install `viral-video-engine` cleanly on Sam Munday's MacBook for organic, zero-API-throttling TikTok/Instagram delivery (with 10-second TikTok Shop mobile-draft product tagging), top-video style training, and reversible remote access for James.

---

## 1. Install the Scrubbed Pilot Kit (5 minutes)

Copy `viral-video-engine-camille-pilot-20261208.tar.gz` onto Sam's MacBook (AirDrop / USB / private link), then run:

```bash
mkdir -p ~/viral-video-engine
tar -xzf ~/Downloads/viral-video-engine-camille-pilot-20261208.tar.gz -C ~/viral-video-engine --strip-components=1
cd ~/viral-video-engine
./scripts/setup-camille.sh --dir ~/viral-video-engine
```

Verify readiness (must print `"ok": true`):
```bash
python3 ~/viral-video-engine/pipeline/run_daily.py --doctor --brand camille-momtok
```

*(Zero paid API keys needed: no Zernio, no Apify, no Sunra B-roll — `"broll": {"mode": "none"}` enforces authentic MomTok footage only.)*

---

## 2. Remote Access for James (Pick One — Both Have 1-Step Undo)

### Option A (Recommended): Tailscale SSH + Screen Sharing
1. Install Tailscale from the Mac App Store (or `brew install --cask tailscale`) on Sam's MacBook and share ONLY Sam's MacBook node with James's Tailscale account (never share James's full tailnet back).
2. On Sam's MacBook: **System Settings -> General -> Sharing** -> enable **Screen Sharing** (and optionally **Remote Login** for SSH).
3. James connects over Tailscale (`open vnc://<sam-mac-tailscale-ip>` or `ssh <sam-user>@<sam-mac-tailscale-ip>`).
- **1-step undo:** In Tailscale menu bar -> **Disconnect / Stop sharing node** (or uninstall Tailscale) and toggle **Screen Sharing / Remote Login OFF**.

### Option B (Zero Extra Software): Apple Screen Sharing via Messages
1. Open **Messages** on Sam's MacBook -> start chat with James -> **Details -> Share Screen -> Invite to Share My Screen**.
2. James can view/control live only while Sam approves the session; closes instantly when the session ends.
- **1-step undo:** Click **Stop Sharing** in the menu bar (zero persistent access left behind).

---

## 3. Day-1 Pilot Run (Organic + TikTok Shop Draft Flow)

1. **Train on Camille's top videos (zero paid keys):**
   - Drop 5-10 of Camille's top-performing videos into `~/viral-video-engine/inbox/camille/reference-top-videos/`.
   - Run: `python3 ~/viral-video-engine/pipeline/style_trainer.py profile --brand camille-momtok`
   - Paste real viewer questions from her top 10 videos into `~/viral-video-engine/inbox/camille/viewer-questions.txt`.
2. **Test dry-run, then first local render (`--draft` safe default):**
   - Drop 1 raw Camille clip into `~/viral-video-engine/inbox/camille/`.
   - Run: `python3 ~/viral-video-engine/pipeline/run_daily.py --brand camille-momtok --dry-run`
   - Run: `python3 ~/viral-video-engine/pipeline/run_daily.py --brand camille-momtok --draft`
3. **Organic posting & TikTok Shop mobile-draft tagging (10 seconds):**
   - Edited clips + `*-CAPTION.txt` land in `~/Pictures/Ready-to-Post-Camille/` and sync to iPhone via Apple Photos album **`Ready to Post - Camille`**.
   - **TikTok Shop:** Open TikTok mobile -> `+` -> pick clip from `Ready to Post - Camille` -> paste caption -> tap **Add Link -> Product** -> post or **Save to Drafts**.
   - **Non-Shop organic desktop upload:** Upload directly at `https://www.tiktok.com/tiktokstudio/upload` (never via scheduling APIs).
4. **Feedback loop (learns from analytics + Camille's notes):**
   ```bash
   python3 ~/viral-video-engine/pipeline/style_trainer.py feedback --brand camille-momtok \
     --clip-id slot-01 --format FORMAT_A --views 45000 --note "opener hit hard"
   python3 ~/viral-video-engine/pipeline/style_trainer.py summary --brand camille-momtok
   ```

---

## 4. One-Step Undo (Complete Rollback on Sam's MacBook)

```bash
~/viral-video-engine/schedules/undo-launchagent.sh --brand camille-momtok 2>/dev/null || true
rm -rf ~/viral-video-engine ~/Pictures/Ready-to-Post-Camille
```
And toggle **Screen Sharing / Remote Login OFF** (or stop Tailscale sharing). Zero residual background services remain.
