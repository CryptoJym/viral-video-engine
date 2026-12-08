---
name: camille-momtok-pipeline
description: Organic pilot skill for Camille Munday (@camille_munday). Enforces the Anti-Aesthetic MomTok rule, zero scheduling APIs (native phone hand-post + TikTok Shop mobile-draft tagging + browser-direct upload), zero-paid-key top-video style training (pipeline/style_trainer.py) and local viewer-questions comment replies, -14 LUFS audio repair, hard ban on AI life B-roll and dark boxes, and child-privacy QA gate.
---

# Camille Munday (`@camille_munday`) — Anti-Aesthetic MomTok Organic Pilot

Use this skill whenever running `--brand camille-momtok` (`brands/camille-momtok/brand.json`).

## Non-Negotiable Brand Identity ("Less Is More" Anti-Aesthetic Rule)

- **HARD BAN #1 — Zero Synthetic AI Life B-Roll (`broll.mode: "none"`):** NEVER generate AI video or images of Camille, her husband, her kids, or rooms in her home. Only authentic recorded footage is allowed (`made_with_ai_disclosure: false` — edited by AI, not AI-generated content).
- **HARD BAN #2 — Zero AI-Bro / Kallaway / Hormozi Styling:** NEVER apply dark rectangular caption boxes, bouncing karaoke boxes, neon word coloring, hyper-cuts, or sped-up vocal squeezing.
- **HARD BAN #3 — Zero Third-Party Scheduling APIs for TikTok/Instagram (`publishing.provider: "organic_local_handpost"`):** TikTok and Instagram throttle third-party API-scheduled posts, and TikTok Shop strips yellow-basket affiliate product anchors on API-flagged posts. NEVER auto-schedule Camille's TikTok or Instagram clips through Zernio.
- **HARD BAN #4 — Zero Corporate Marketing Copy:** Captions read like Camille texting a friend (`<= 100` chars, 1 casual warm sentence, 1–2 natural emojis, 2–4 crisp hashtags: `#momsoftiktok`, `#momtok`, `#stepmomsoftiktok`, `#blendedfamily`).

## 1. Zero-Paid-Key Top-Video Style Training & Viewer-Questions Loop

- **Train on Camille's top-performing videos (zero paid keys):**
  1. Drop 5–10 of Camille's highest-performing MP4/MOV clips into `inbox/camille/reference-top-videos/`.
  2. Run `python3 pipeline/style_trainer.py profile --brand camille-momtok` to extract empirical duration/pacing targets into `state/camille-momtok/style-profile.json`.
- **Viewer-question Comment-Reply clips (zero paid Apify key required):**
  - Paste real viewer questions from Camille's top 10 videos into `inbox/camille/viewer-questions.txt` (seeded from `brands/camille-momtok/viewer-questions.example.txt`). `mine_apify_comments()` reads this local file automatically when `APIFY_TOKEN` is unset.
- **Analytics & plain-English feedback loop:**
  - Log views and creator critiques (`python3 pipeline/style_trainer.py feedback --brand camille-momtok --clip-id <id> --format <fmt> --views <n> --note "..."`) so format weights and next-batch suggestions adapt automatically.

## 2. Organic Hand-Post & 10-Second TikTok Shop Mobile-Draft Flow

Every edited clip from `python3 pipeline/run_daily.py --brand camille-momtok --draft` exports directly into:
- `~/Pictures/Ready-to-Post-Camille/` (clean vertical MP4 + `*-CAPTION.txt` with hashtags & TikTok Shop checklist)
- Apple Photos album **`Ready to Post - Camille`** (iCloud-syncs straight to iPhone)

Posting steps:
1. **TikTok Shop (mobile-first):** Open TikTok mobile -> `+` -> pick clip from `Ready to Post - Camille` -> paste caption -> tap **Add Link -> Product** -> post or **Save to Drafts**.
2. **Non-Shop organic desktop upload:** Upload directly at `https://www.tiktok.com/tiktokstudio/upload` (or `https://www.instagram.com/`).

## 3. Child-Privacy & Audio Repair Gates

- Mandatory loudness repair to `-14.0 LUFS` (`-1.5 dBTP`), zero forced music bed.
- Child-privacy QA gate on every clip: zero school logos/crests, zero street numbers/mailboxes, zero license plates, zero home GPS addresses, and skip sponsored filenames (`AD_`, `_AD`, `SPONSORED`, `PAID_PARTNER`).
