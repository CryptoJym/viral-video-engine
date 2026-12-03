---
name: instagram-reels-edit
description: Instagram Reels 9:16 editing, dual-crop profile-grid cover design, and funnel skill. Enforces the 1080x1920 cover center title box (x:90..990, y:420..1500) so 3:4 profile grids, 4:5 feeds, and 1:1 legacy views never clip text, configures Zernio shareToFeed + instagramThumbnail + firstComment, and runs a 3-layer Bio/DM-keyword/Story-Link-Sticker funnel back to YouTube and website.
---

# Instagram Reels Edit (Grid-Safe Covers & DM/Story Funnel)

Use this skill when rendering and publishing Instagram Reels via `pipeline/publish/zernio_client.py`. Instagram requires an **Instagram Business or Creator** account for API publishing, strips clickable links from Reel captions and comments, and aggressively crops `9:16` covers into **`3:4` on the Profile Grid** and **`4:5` in the Main Feed**.

## 1. Official Reels Video & Account Specs

- **Account Requirement:** Instagram **Business** or **Creator** account connected to Zernio.
- **Aspect Ratio & Resolution:** `9:16`, **`1080×1920`**.
- **Container & Codecs:** MP4 (`-movflags +faststart`), H.264 High Profile progressive (`yuv420p`), `30 fps` CFR, AAC-LC stereo `48 kHz`.
- **Audio Loudness:** **`-14.0 ± 1.0 LUFS`** integrated, **`<= -1.5 dBTP`** true peak.
- **Duration & File Size:** Max `4 GB`, native max `20 min`, **discovery sweet spot `30–75s`** (keep under `3 min` for non-follower Reels Explore reach).

## 2. Video Safe Zone vs. 4-Surface Cover Crop Geometry (`1080×1920`)

### Active Reels Video Safe Zone
- **Instagram Native Safe Box:** `x: 65..940`, `y: 269..1248` (top `269 px`, bottom `672 px`, right `140 px` clear of engagement buttons).
- **Universal Shared Master Safe Box:** Keep burned-in kinetic captions (`y: 940..1180`), hook titles (`y: 288..520`), and proof visuals strictly inside **`x: 80..888, y: 288..1248`** so one master cleanly serves Reels, TikTok, and YouTube Shorts.

### Mandatory Custom Cover Crop Box (`cover-1080x1920.png`)
Instagram renders the **exact same** `1080×1920` cover image across four different aspect ratios:

| Instagram Surface | Rendered Crop | Visible Y-Range (on `1080×1920`) | What Gets Cut Off |
|---|---|---|---|
| **Reels Tab** | `9:16` (`1080×1920`) | `y: 0..1920` | Nothing |
| **Profile Grid (Current Standard)** | **`3:4`** (`1080×1440`) | **`y: 240..1680`** | Top `240 px` and bottom `240 px` chopped off! |
| **Main Home Feed** | **`4:5`** (`1080×1350`) | **`y: 285..1635`** | Top `285 px` and bottom `285 px` chopped off! |
| **Legacy Square Views / Embeds** | **`1:1`** (`1080×1080`) | **`y: 420..1500`** | Top `420 px` and bottom `420 px` chopped off! |

**HARD COVER RULE:** Always export a dedicated `cover-1080x1920.png` and place **100% of your taxonomy badge, 3–5 word curiosity headline, and speaker eyes** inside **`x: 90..990, y: 420..1500`**. Zero letters may ever cross above `y = 420` or below `y = 1500`. That single rule guarantees crisp, unclipped covers across `9:16`, `3:4`, `4:5`, and `1:1` simultaneously.

## 3. Save-Driven Reels Visual Architecture

Instagram's ranking heavily weights **Saves** and **DM Shares ("Sends per reach")**:
- Place clean, screenshot-worthy frameworks, 3-step checklists, or real proof artifacts in the upper-middle visual stage (`y: 300..900`).
- Include a crisp `SaveCard` (second-to-last beat, held `1.5–2.0s`) summarizing the core steps or checklist so viewers tap Save to revisit it later.
- Keep visual design clean and editorial (match the active brand tokens — zero neon clutter or noisy stickers).

## 4. Zernio Reels Payload Contract (`pipeline/publish/zernio_client.py`)

Always set `shareToFeed: true`, pass the custom `1080×1920` cover URL (`instagramThumbnail`), and attach an automated `firstComment`:

```json
{
  "content": "<Caption following the template below>",
  "mediaItems": [
    {
      "type": "video",
      "url": "<presigned-reel-1080x1920.mp4-url>"
    }
  ],
  "platforms": [
    {
      "platform": "instagram",
      "accountId": "<instagram-business-account-id>",
      "platformSpecificData": {
        "shareToFeed": true,
        "instagramThumbnail": "<presigned-cover-1080x1920.png-url>",
        "firstComment": "Full unedited build is live on YouTube (@<channel>) + open-source repo at <domain> (link in bio). Comment PIPELINE and we will send you the direct links."
      }
    }
  ]
}
```
*(Fallback note: If no custom cover PNG is supplied, set `thumbOffset` in milliseconds to land cleanly on Frame 0 or the best hook frame — but custom `cover-1080x1920.png` is strongly preferred. Note `firstComment` requires comments OAuth scope and applies to Feed/Reels, not Stories.)*

## 5. 3-Layer Instagram Funnel Back to YouTube & Website

Because URLs in Reel captions and comments are **not clickable**, combine all three layers:

1. **Layer 1 — Value-Packed Caption + Automated `firstComment`:**
   ```text
   <Sharp 1-line curiosity headline>

   Here is the exact 3-step breakdown from our full YouTube walkthrough:
   1. <Concrete step or receipt 1>
   2. <Concrete step or receipt 2>
   3. <Concrete step or receipt 3>

   Watch the full build with subtitles on YouTube -> tap the link in bio (<domain>) or comment "PIPELINE" and we will send the direct YouTube + GitHub links.

   Save this post so you can reuse the workflow later.

   #<brand> #<niche1> #<niche2> #<topic>
   ```
2. **Layer 2 — Comment-Keyword DM Trigger:**
   - Invite viewers to comment one memorable uppercase keyword (`PIPELINE`, `CHECKLIST`, or `REPO`). This simultaneously boosts first-hour comment velocity AND lets you (or your inbox automation) deliver the clickable `https://youtu.be/<VIDEO_ID>` and website URL straight into their DMs.
3. **Layer 3 — Mandatory Companion Story Link Sticker Checklist (Post-Publish):**
   - Right after the Reel goes live, share the Reel to your **Instagram Story**.
   - Add a native clickable **Link Sticker** pointing directly to **`https://youtu.be/<VIDEO_ID>`** (or your website landing page) with concise button text (`"Watch Full Build"` or `"Get Free Repo"`).
   - *(Optional bonus)* Pin the second-to-last `SaveCard` frame as slide 2 if cross-posting as a carousel.

## 6. Pre-Publish QA Checklist

- [ ] Dedicated `cover-1080x1920.png` rendered and visually verified inside `3:4` (`y: 240..1680`) and `1:1` (`y: 420..1500`) crop lines with zero clipped characters.
- [ ] Video captions and key visuals sit inside `x: 80..888, y: 288..1248`.
- [ ] `shareToFeed: true`, `instagramThumbnail`, and `firstComment` validated via Zernio `/v1/tools/validate/post`.
- [ ] Companion Story with clickable YouTube Link Sticker logged in the post-publish checklist.
