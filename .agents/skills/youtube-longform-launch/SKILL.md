---
name: youtube-longform-launch
description: Flagship 16:9 YouTube video launch skill. Handles 1080p/4K encoding, cleaned .srt and .vtt sidecar subtitles, 00:00 chapter timestamps, 1280x720 custom thumbnail, SEO description linking to repo and website, unlisted-to-public verification workflow, Zernio YouTube payload fields, and the mandatory post-upload Shorts Related Video chip funnel.
---

# YouTube Long-Form Launch & Shorts Hub Funnel

Use this skill to edit, verify, and launch the **flagship 16:9 YouTube video** (`pipeline/youtube_longform.py`) BEFORE scheduling any short-form clips. In our hub-and-spoke architecture, YouTube is the canonical destination that holds the full tutorial, sidecar subtitles, clickable GitHub repo link, and website CTA.

## 1. Hub-and-Spoke Launch Sequencing (Do This First!)

1. **Upload the flagship 16:9 video as `unlisted` first** (`--visibility unlisted`).
2. Locking the upload immediately generates the canonical **`https://youtu.be/<VIDEO_ID>`** URL.
3. Inspect the live unlisted watch page: confirm custom 16:9 thumbnail rendered, `.srt`/`.vtt` English subtitles toggle cleanly (spelling `Utlyze` / tool names accurately), `00:00` chapters appear on the scrub bar, and audio sounds clean at `-14 LUFS`.
4. Flip visibility from `unlisted` -> `public` once verified, then pass the canonical `youtu.be/<VIDEO_ID>` URL into all short-form sub-renders (YouTube Shorts, TikTok, Instagram Reels, X Reply 1, Bluesky Reply 1).

*(Channel Prerequisite Check: Custom thumbnails and videos longer than 15 minutes require a **phone-verified** YouTube channel at `youtube.com/verify`. If a channel is unverified, YouTube silently skips custom thumbnails and blocks >15m uploads.)*

## 2. Official Video, Audio & Thumbnail Specs

### Flagship 16:9 Video Master
- **Container:** MP4 with `-movflags +faststart` (moves `moov` atom to front for instant playback).
- **Resolution & Frame Rate:** `1920×1080` (8 Mbps @ 30fps, 12 Mbps @ 60fps) or `3840×2160` 4K (35–45 Mbps @ 30fps, 53–68 Mbps @ 60fps), matching source CFR.
- **Codec:** H.264 High Profile progressive, `yuv420p`.
- **Audio:** AAC-LC stereo, `48 kHz`, `384 kbps`, loudness **`-14.0 LUFS`** integrated, **`<= -1.0 dBTP`** true peak. Respect `voice_only: true` when enabled in `brand.json`.
- **Max Platform Envelope:** `12 hours` / `256 GB` (verified channel).

### Custom 16:9 Thumbnail (`thumbnail-1280x720.png`)
- **Size:** `1280×720` PNG or JPG, `< 2 MB` (Zernio accepts up to 50 MB and compresses automatically).
- **Composition:** Max 3–5 giant high-contrast words, real speaker face + visual proof artifact (chart/UI/outcome contrast).
- **Safe Corner Rule:** Keep the bottom-right corner (**`x: 1080..1280, y: 620..720`**) completely free of text or badges because YouTube's video-duration pill covers it.

## 3. Sidecar Subtitles (`.srt` & `.vtt`) vs. On-Screen Overlays

- **Always attach native sidecar English captions** (`< 1 MB` `.srt` or `.vtt`) generated from the word-aligned transcript and spell-checked for brand names (`Utlyze`, `utlyze.com`, CLI flags, model names). Sidecar captions improve accessibility AND give YouTube Search clean text indexing.
- **Keep burned-in text minimal on 16:9 long-form:** Use crisp chapter cards, `ReceiptCard` stat callouts, and `KeycapRow` highlights only at key moments. Do **not** plaster full-width constant karaoke text across code or UI walkthroughs.
- **Direct API Quota Note:** Prefer uploading via Zernio (`mediaItems[0].subtitles`) rather than managing standalone YouTube OAuth quotas (`videos.insert` = 1,600 units, `captions.insert` = 400 units, `thumbnails.set` = 50 units out of 10,000/day; duplicate `(language, name)` returns `409 captionExists`).

## 4. Title, Chapters, SEO Description & Automated `firstComment`

### Title Rules
- `<= 100` characters (ideal `50–68` characters so mobile never truncates the core stake).
- Lead with concrete proof, outcome, or a sharp specific-stakes question — never vague abstract slogans.

### Description Template (Top 2 Lines Above the Fold Matter Most)
```text
<1-2 sentence concrete curiosity + proof hook naming what viewers see working live>

Get the open-source repo, skills & full guide:
-> GitHub Repo & Playbook: https://github.com/<owner>/<repo>
-> Website: https://www.utlyze.com
-> Interactive Walkthrough: <docs-url-or-website-resource>

Chapters:
00:00 <Hook & What We Built>
00:45 <The Bottleneck Before Automation>
02:30 <Live Architecture & Privacy Shield>
06:15 <Real Numbers, Safe Zones & Multi-Platform Funnel>
10:00 <How to Run It Yourself in 5 Minutes>

#AIAutomation #Utlyze #<TopicTag>
```

**Chapter Rules:** Must start with `00:00`, contain **at least 3 timestamps** in strict chronological order, and each chapter must be **`>= 10` seconds** long.

### Automated `firstComment` Template
```text
Everything shown in this video is open-source — grab the repo and skills here: https://github.com/<owner>/<repo>
Want help wiring this into your workflow? https://www.utlyze.com
Drop your hardest video or workflow bottleneck below and we will tear it down next.
```
*(Note: YouTube's API does not expose a pin-comment endpoint — pin the automated `firstComment` manually inside YouTube Studio right after flipping to `public`.)*

## 5. Zernio Payload Contract (`pipeline/publish/zernio_client.py`)

Pass validated YouTube metadata through Zernio `POST /v1/posts`:

```json
{
  "content": "<SEO description with links and 00:00 chapters>",
  "mediaItems": [
    {
      "type": "video",
      "url": "<presigned-flagship-16x9.mp4-url>",
      "thumbnail": "<presigned-thumbnail-1280x720.png-url>",
      "subtitles": [
        { "url": "<presigned-captions.vtt-url>", "language": "en" }
      ]
    }
  ],
  "tags": ["ai automation", "viral video", "utlyze", "hyperframes", "remotion"],
  "platforms": [
    {
      "platform": "youtube",
      "accountId": "<youtube-account-id>",
      "platformSpecificData": {
        "title": "<50-68 char concrete title>",
        "visibility": "unlisted",
        "categoryId": "28",
        "madeForKids": false,
        "firstComment": "<firstComment text with repo + website links>"
      }
    }
  ]
}
```
*(Use `categoryId: "28"` for Science & Technology or `"27"` for Education.)*

## 6. Paired YouTube Shorts & Mandatory "Related Video" Chip Gate

- **Shorts Classification:** Any `9:16` (`1080×1920`) or `1:1` video `<= 3 minutes (180s)` automatically classifies as a YouTube Short (`35–59s` sweet spot). Keep burned-in kinetic captions inside the strict shared safe box **`x: 80..888, y: 288..1248`** (YouTube Shorts strict box is `x: 48..888, y: 288..1248`).
- **CRITICAL API LIMITATION:** Links placed in YouTube Shorts descriptions and comments are **not clickable** inside the Shorts feed, AND neither YouTube Data API v3 nor Zernio exposes a field to attach the clickable **"Related Video"** chip!
- **Mandatory Post-Upload Shorts Funnel Checklist:**
  1. Publish each Short to the **same YouTube channel** as the flagship long-form video (required by YouTube for Related Video linking).
  2. Auto-post a Zernio `firstComment`: *"Watch the full edited walkthrough + grab the free repo right above via the Related Video link -> https://www.utlyze.com"*.
  3. Open **YouTube Studio -> Content -> Shorts -> Edit -> Related Video** (manually in 15 seconds or via approved browser automation) and attach the **flagship long-form YouTube Video ID**.
  4. Pin the `firstComment` on the flagship video and verify the clickable Related Video chip renders on mobile.
