---
name: tiktok-funnel-edit
description: TikTok 9:16 vertical short-form editing and traffic-funnel skill. Enforces the 1080x1920 safe zone (x:80..888, y:288..1248), viral length buckets (20-35s loop or 45-90s saveable tutorial), audited Zernio tiktokSettings Direct Post payload, rate-limit hygiene, and a 3-layer funnel back to the flagship YouTube video and website despite non-clickable captions.
---

# TikTok Funnel Edit (`9:16` Viral Cuts & YouTube/Website Funnel)

Use this skill when rendering and scheduling TikTok short-form videos via `pipeline/publish/zernio_client.py`. TikTok is the highest-velocity top-of-funnel discovery engine, but **captions and comments do not render clickable links** — so every clip must combine `<3s` hook retention with a friction-free 3-layer search & bio funnel back to your flagship YouTube video and website.

## 1. Official TikTok Encoding & Rate-Limit Envelope

- **Aspect Ratio & Resolution:** `9:16`, **`1080×1920`** (TikTok accepts `360–4096 px` per side; always output clean `1080×1920`).
- **Container & Codecs:** MP4 (`-movflags +faststart`), H.264 High Profile progressive (`yuv420p`), `30 fps` CFR, AAC-LC stereo `48 kHz` (or `44.1 kHz`).
- **Audio Requirement:** Sound-on audio track required (silent video tracks can trigger platform review flags). Master to **`-14.0 ± 1.0 LUFS`**, **`<= -1.5 dBTP`** true peak.
- **Hard Limits:** Max `10 minutes` and max `4 GB` via TikTok Content Posting API (Direct Post).
- **Caption Limit:** Max `2,200` UTF-16 code units (emojis count as 2 chars). Keep visible hook line **`<= 100` characters** so it reads cleanly above TikTok's `"more"` truncation fold.
- **API Rate Limits & Audited Client Rule:**
  - Direct Post caps at `~6 requests/minute` per user token and **`<= 15 posts/24h/creator`** across all clients (exceeding this triggers `spam_risk_too_many_posts`).
  - Stagger daily 5-video runs by **2.5–3 hours** so clips never compete in the same initial 60–90 minute TikTok test pool.
  - Unaudited API apps are locked to `SELF_ONLY` (private); publishing through **Zernio** uses an audited Direct Post integration for public distribution.

## 2. Strict Safe Zones (`1080×1920`)

Never place headlines, subtitles, faces, or end-card domains where TikTok's top tabs, right engagement icons, or bottom caption/search bar obscure them:

| Margin | TikTok Native Clearance | **Universal Shared Master Safe Box (Use This)** |
|---|---|---|
| Top | `240 px` (Following / For You / Search) | **`y >= 288 px`** |
| Bottom | `560–660 px` (multi-line captions + search pill) | **`y <= 1248 px`** (bottom `672 px` clear) |
| Left | `80 px` | **`x >= 80 px`** |
| Right | `140–200+ px` (Like / Comment / Save / Share rail) | **`x <= 888 px`** (right `192 px` clear) |

**Placement Blueprint:**
- **Hook Headline (0.0–3.0s):** `y: 288..520` (`x: 80..888`), high contrast, readable with audio muted.
- **Primary Visual Proof / Face:** `y: 288..1248`, zero faces buried behind the bottom caption stack.
- **Burned-In Kinetic Captions:** `y: 940..1180` (`x: 80..888`), 2–5 words per line (TikTok Direct Post does not accept sidecar `.srt` uploads, so clean burned-in captions following the active brand's typography are mandatory). *(Note: For `camille-momtok`, follow her specific `y = 14%–24%` warm editorial serif rule with zero dark boxes.)*

## 3. Viral Length Buckets & Retention Engineering

Match every clip to one of two proven viral buckets (avoid aimless `36–44s` pacing):

1. **Bucket 1 — High-Loop Contrarian / Proof Clip (`20–35s`; `7–14s` for MomTok micro-hooks):**
   - Built for `>100%` completion and instant re-watches.
   - Open on frame `0.00s` with visual movement + spoken claim (`<= 0.15s` lead-in) + muted headline.
   - End on a crisp payoff that visually loops right back into Frame 0.
2. **Bucket 2 — Save-Worthy Mini-Tutorial / Breakdown (`45–90s`):**
   - TikTok explicitly rewards 60s+ watch-time depth, saves, and TikTok Search indexing when retention holds.
   - Pair an open loop by `3.0s` with 3 concrete visible steps, a screenshot-ready `SaveCard` (or tangible final payoff), and a clear spoken + visual bridge to the full YouTube tutorial.

## 4. Audited Zernio `tiktokSettings` Payload Contract

When scheduling via Zernio (`POST /v1/posts`), always include explicit `tiktokSettings` (validate first via `POST /v1/tools/validate/post`):

```json
{
  "platform": "tiktok",
  "accountId": "<tiktok-account-id>",
  "platformSpecificData": {
    "tiktokSettings": {
      "privacy_level": "PUBLIC_TO_EVERYONE",
      "allow_comment": true,
      "allow_duet": true,
      "allow_stitch": true,
      "content_preview_confirmed": true,
      "express_consent_given": true
    }
  }
}
```
*(Use `--draft` for first runs or when a creator plans to attach a native TikTok commercial trending sound inside the app before posting.)*

## 5. Mandatory 3-Layer Funnel Back to YouTube & Website

Because TikTok strips clickability from captions and comments — and **bio website links unlock only at `>= 1,000` followers (Personal) or on a Verified Business Account** (switching a `<1k` account to unverified Business does NOT unlock bio links) — every funnel video uses all three layers:

1. **Layer 1 — Visual + Spoken End-Card (Final `3.0–3.5s`, inside `x: 80..888, y: 288..1248`):**
   - Display a clean YouTube search bar graphic showing the **exact searchable flagship YouTube title** + channel handle (e.g., `Search YouTube: "<Exact Flagship Title>"` on `@yourchannel`) paired with a crisp memorable domain pill (e.g., **`utlyze.com`** or **`utlyze.com/video-pipeline`**).
   - Say the domain and search phrase plainly out loud in the final 3 seconds.
2. **Layer 2 — SEO Caption + Follow-Up Comment:**
   - Repeat the exact searchable YouTube title, channel handle, and clean domain (`utlyze.com`, without noisy `https://` prefixes that look spammy), plus a 1-line binary question to spike first-hour comment velocity:
   ```text
   <Punchy 1-line hook or curiosity gap — <= 100 chars above "more">

   Full unedited walkthrough + free open-source repo is live on YouTube -> search "<Exact Flagship Video Title>" on @<channel> (or visit <domain>).

   <Simple 1-line question that invites an easy opinion comment?>

   #<niche1> #<niche2> #<brandtag> #<topic>
   ```
   - Keep hashtags crisp (**3–5 niche-relevant tags**, never 15-tag spam blocks).
3. **Layer 3 — Bio Hub Link (Once Unlocked):**
   - Point the TikTok bio URL to a single fast-loading landing page (`<domain>`) featuring the newest flagship YouTube embed, the open-source GitHub repo, and the primary website CTA.

## 6. Pre-Publish QA Checklist

- [ ] Speech or visual action begins at `<= 0.20s` (zero dead intro).
- [ ] All hook headlines, captions, badges, and end-card pills stay inside `x: 80..888, y: 288..1248`.
- [ ] Audio is present, clean, and mastered to `-14 ± 1 LUFS` / `<= -1.5 dBTP`.
- [ ] `tiktokSettings` validated cleanly via Zernio `/v1/tools/validate/post` and daily account volume stays well under `15 posts/24h`.
- [ ] Visual end-card + caption spell the exact flagship YouTube title and brand domain cleanly.
