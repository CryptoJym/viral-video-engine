---
name: x-video-thread
description: Native X (Twitter) video encoding and two-post thread funnel skill. Enforces H.264 High yuv420p + AAC-LC specs (<=135s, <=500MB), silent-autoplay lower-third captions, zero external links in Post 1, never leading with @username, and automated Reply 1 carrying the flagship YouTube, GitHub repo, and website URLs via Zernio threadItems.
---

# X (Twitter) Native Video Thread Funnel

Use this skill when cutting and scheduling native X video posts via `pipeline/publish/zernio_client.py`. Native video with zero external links in Post 1 maximizes out-of-network timeline reach, while an immediately chained **Reply 1** (`threadItems[1]`) captures high-intent clicks straight to your flagship YouTube video, open-source GitHub repo, and website.

## 1. Official Native X Video Specs & Safe Envelope

Always encode strictly inside the Standard X + Zernio reliability envelope so uploads never fail mid-schedule:

- **Container:** MP4 (`-movflags +faststart`).
- **Video Codec:** **H.264 High Profile progressive, `yuv420p`** (NEVER HEVC / H.265).
- **Audio Codec:** **AAC-LC mono or stereo**, `48 kHz` (NEVER HE-AAC or 5.1 surround). Loudness **`-14.0 ± 1.0 LUFS`**, **`<= -1.5 dBTP`**.
- **Frame Rate & Bitrate:** `30` or `60 fps` CFR; target **`6–10 Mbps`** for crisp 1080p under the file-size ceiling (X hard cap `<= 25 Mbps`).
- **Duration Hard Cap:** **`<= 135 seconds`** (safely under X Standard `140s` cap and Zernio validation).
- **File Size Hard Cap:** **`<= 500 MB`** (safely under X and Zernio `512 MB` hard cap).

### Aspect Ratio Selection by Content Type
X supports aspect ratios from `1:3` to `3:1`. Pick the format that maximizes legibility for what is on screen:
- **`16:9` (`1920×1080`) — Preferred for screen demos, Cap walkthroughs, code, charts, and dashboards:** Reads crisply on desktop and mobile without squishing dense UI.
- **`9:16` (`1080×1920`) or `4:5` (`1080×1350`) — Preferred for talking-head founder clips:** Occupies maximum mobile vertical timeline real estate.

## 2. Silent-Autoplay Captions & First-Frame Design

X videos autoplay muted inside the home timeline:
- **Burned-In Captions Required:**
  - On **`16:9` (`1920×1080`)** clips: clean lower-third subtitles inside the bottom 18% (**`y: 860..1010`**), `40–44 px`, max 2 short lines, high contrast, never blocking bottom code/terminal controls.
  - On **`9:16` (`1080×1920`)** clips: reuse the universal safe box (`x: 80..888, y: 288..1248`).
- **Frame-0 Proof:** Start directly on the concrete visual proof (chart, terminal output, screen action, or mid-sentence claim) with zero blank intros.

## 3. Hard X Distribution Rules (Never Violate)

1. **ZERO External Links in Post 1 (`threadItems[0]`):** Keep all `https://` URLs out of Post 1 to protect initial out-of-network impressions and engagement velocity.
2. **NEVER Start Post 1 With `@username`:** X treats any post starting with `@` as a reply and suppresses it from your followers' main timeline. If you mention a handle, put at least one word before it (never lead with `@`).
3. **Always Chain Reply 1 Automatically (`threadItems[1]`):** Put the canonical flagship YouTube link (`https://youtu.be/<VIDEO_ID>`), GitHub repo URL, and website link in Reply 1 so interested viewers get one-click access right beneath the video.
4. **Stay Tight Under `280` Characters:** Keep Post 1 under `260` characters (even on Premium accounts) so the entire hook + bullet proof + native video player renders cleanly above `"Show more"`.
5. **Follow-Up Replies Hygiene:** When posting a standalone update or replying to viewer questions, post direct replies (`replyToTweetId`) cleanly and never lead standalone timeline posts with `@`.

## 4. Zernio `threadItems` Funnel Payload Contract

Schedule both Post 1 and Reply 1 atomically via Zernio `POST /v1/posts`:

```json
{
  "content": "<Post 1 text — zero external URLs, never starts with @>",
  "platforms": [
    {
      "platform": "twitter",
      "accountId": "<x-account-id>",
      "platformSpecificData": {
        "threadItems": [
          {
            "content": "<1-line stark concrete claim or measured number from the video>\n\n- <Proof point 1 happening on screen>\n- <Proof point 2 / exact result>\n\nFull video walkthrough + free open-source repo in the reply below:",
            "mediaItems": [
              {
                "type": "video",
                "url": "<presigned-native-x-clip.mp4-url>"
              }
            ]
          },
          {
            "content": "Full edited walkthrough (with chapters + subtitles) on YouTube:\nhttps://youtu.be/<VIDEO_ID>\n\nOpen-source repo & portable skills:\nhttps://github.com/<owner>/<repo>\n\nWebsite -> https://www.utlyze.com"
          }
        ]
      }
    }
  ]
}
```

### Cost & Validation Hygiene
- Always run Zernio `/v1/tools/validate/post` (zero spend) before creating live X posts or scheduled threads.
- X API calls pass through Zernio at cost; monitor workspace balance when scaling multi-post daily threads and avoid unnecessary retry loops.

## 5. Pre-Publish QA Checklist

- [ ] Video verified as H.264 High (`yuv420p`) + AAC-LC stereo, **`<= 135s`**, **`<= 500 MB`**, `-14 LUFS`.
- [ ] Burned-in captions verified readable on muted playback without overlapping UI/code.
- [ ] Post 1 (`threadItems[0]`) contains **0 URLs**, does **not** start with `@`, and stays `<= 260` characters.
- [ ] Reply 1 (`threadItems[1]`) includes the live flagship `https://youtu.be/<VIDEO_ID>` URL, public GitHub repo URL, and website URL.
- [ ] Payload passed Zernio `/v1/tools/validate/post` cleanly.
