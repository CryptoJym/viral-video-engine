---
name: bluesky-video-post
description: Dual-path Bluesky native video publishing and custom-handle skill. Routes <=60s/50MB clips through Zernio fast path and 60s-10m/300MB clips (plus native <=20KB WebVTT captions) through direct AT Protocol (bluesky_atproto.py), enforces <=300-grapheme 2-post rich-card threads linking to flagship YouTube + repo + website, and includes the _atproto DNS TXT custom domain handle runbook.
---

# Bluesky Native Video Post & AT Protocol Publishing

Use this skill when publishing native video threads to Bluesky. Bluesky preserves native aspect ratios cleanly (`16:9`, `9:16`, `1:1`, `4:5`) and imposes **zero external-link distribution penalty**, making it ideal for driving direct clicks to your flagship YouTube video, GitHub repo, and website.

## 1. Dual-Path Publishing Architecture (Pick the Right Rail Automatically)

Bluesky's native AT Protocol supports much longer, larger videos and WebVTT sidecar subtitles than Zernio's current Bluesky connector. Choose the path based on duration, file size, and caption requirements:

| Dimension | **Path A: Zernio Fast Path (Default for 5x/Day Shorts)** | **Path B: Direct ATProto Extended Path (`pipeline/publish/bluesky_atproto.py`)** |
|---|---|---|
| **When to Use** | Short clips **`<= 60 seconds`** AND **`<= 50 MB`** (keeps all 5 platforms on one unified Zernio calendar) | Clips **`60s–10 min`**, **`50–300 MB`**, OR whenever attaching native **WebVTT (`.vtt`)** accessibility tracks |
| **Max Duration** | **`60 seconds`** | **`10 minutes`** (`VIDEO_MAX_DURATION_MS = 600,000 ms`) |
| **Max File Size** | **`50 MB`** (MP4 only) | **`300 MB`** (MP4 H.264 + AAC-LC strongly recommended; MOV/WebM/MPEG accepted) |
| **Captions** | Burned-in captions inside safe zone (Zernio does not pass `.vtt` blobs) | Burned-in captions **PLUS** up to 20 native **WebVTT (`.vtt`)** tracks (`<= 20,000 bytes` each, `mimeType: "text/vtt"`) |
| **Auth** | Connected in Zernio via App Password | `BLUESKY_HANDLE` + `BLUESKY_APP_PASSWORD` from `.env` (never main account password) |

### Account Caps & Prerequisites
- **Verified email address required** on the Bluesky account before the first video upload succeeds.
- **Daily upload cap:** **`25 videos` or `10 GB` per 24 hours** per Bluesky-hosted account.
- **Embed rule:** Each Bluesky post holds **one embed** (`video` OR `external` link card — mutually exclusive).
- **Text limit:** Strict **`<= 300 graphemes`** AND **`<= 3,000 UTF-8 bytes`** per post/reply (including URLs and hashtags!). Always target `<= 260` graphemes for safety.

## 2. Direct AT Protocol Upload Sequence (`pipeline/publish/bluesky_atproto.py`)

When running Path B (`>60s`, `>50 MB`, or attaching native `.vtt` captions):
1. Authenticate via `com.atproto.server.createSession` using `BLUESKY_HANDLE` and `BLUESKY_APP_PASSWORD`.
2. Request a service auth token via `com.atproto.server.getServiceAuth` (`aud: "did:web:video.bsky.app"`, `lxm: "com.atproto.repo.uploadBlob"`).
3. Stream binary MP4 to `POST https://video.bsky.app/xrpc/app.bsky.video.uploadVideo?did=<DID>&name=<filename.mp4>`.
4. Poll `GET https://video.bsky.app/xrpc/app.bsky.video.getJobStatus?jobId=<id>` until `STATE_COMPLETED` and capture the returned video `blob` reference.
5. *(Recommended for accessibility)* Upload English `.vtt` file (`<= 20,000 bytes`) via `POST /xrpc/com.atproto.repo.uploadBlob` with `Content-Type: text/vtt`.
6. Create Post 1 via `POST /xrpc/com.atproto.repo.createRecord` (`collection: "app.bsky.feed.post"`) setting:
   - `embed.$type = "app.bsky.embed.video"`
   - `embed.video` = video blob ref
   - `embed.aspectRatio = { width, height }` (e.g., `1080×1920` or `1920×1080`)
   - `embed.alt` = concise plain-English description of what happens in the clip
   - `embed.captions = [{ lang: "en", file: <vtt-blob-ref> }]`
   - Rich-text `facets` for clickable domain URLs and `#hashtags`.
7. Create Reply 1 linked via `reply: { root, parent }` with an `app.bsky.embed.external` card (or URL facet) for the flagship YouTube video so Bluesky renders a rich clickable YouTube preview card!

## 3. Two-Post Rich-Card Funnel Template (`<= 300` Graphemes Each)

Because Post 1 carries the native video embed, put the flagship YouTube URL in Reply 1 so Bluesky renders a **rich clickable YouTube preview card** right below the video:

### Post 1 (Native Video Embed + Inline Clickable Domain, `<= 260` Graphemes)
```text
<Concrete 1-sentence hook + real proof from the clip>

Full walkthrough & open-source skills below + at utlyze.com #AI #BuildInPublic
```

### Reply 1 (Rich Clickable YouTube Preview Card + Repo, `<= 260` Graphemes)
```text
Full YouTube walkthrough (chapters + subtitles):
https://youtu.be/<VIDEO_ID>

Open-source repo: https://github.com/<owner>/<repo>
Website: https://www.utlyze.com
```

### Zernio Fast-Path Payload (`<= 60s` & `<= 50 MB`)
```json
{
  "content": "<Post 1 text <= 260 graphemes>",
  "platforms": [
    {
      "platform": "bluesky",
      "accountId": "<bluesky-account-id>",
      "platformSpecificData": {
        "threadItems": [
          {
            "content": "<Post 1 text <= 260 graphemes>",
            "mediaItems": [{ "type": "video", "url": "<presigned-clip-under-60s-50mb.mp4>" }]
          },
          {
            "content": "Full YouTube walkthrough (chapters + subtitles):\nhttps://youtu.be/<VIDEO_ID>\n\nOpen-source repo: https://github.com/<owner>/<repo>\nWebsite: https://www.utlyze.com"
          }
        ]
      }
    }
  ]
}
```

## 4. Custom Domain Handle Setup Runbook (`_atproto` DNS TXT)

Verifying your own domain as your Bluesky handle (e.g., `@yourdomain.com` instead of `@name.bsky.social`) adds instant credibility and prevents impersonation.

1. **Create or Verify Your Bluesky Account:** Sign in and confirm your email address is verified (required before uploading video).
2. **Fetch Your Account DID:**
   - Open Bluesky **Settings -> Account -> Handle -> "I have my own domain" -> DNS Panel**.
   - Copy the exact DID string (`did=did:plc:<your-account-did>`).
3. **Add the DNS TXT Record (Preferred Over `.well-known` HTTP):**
   - Using DNS TXT avoids HTTP apex-to-`www.` redirect failures (`307`/`301`).
   - In your DNS provider (e.g., Cloudflare DNS), add a **TXT** record:
     - **Name:** `_atproto` (resolves to `_atproto.yourdomain.com`, or `_atproto.labs` for `labs.yourdomain.com`)
     - **Value:** `did=did:plc:<your-account-did>`
     - **TTL:** Auto
   - Verify propagation: `dig TXT _atproto.yourdomain.com +short`
   - Click **"Verify DNS Record"** inside Bluesky.
4. **Generate a Scoped App Password (Never Use Main Login Password):**
   - Bluesky **Settings -> Privacy & Security -> App Passwords -> Add App Password** (name it e.g. `viral-video-engine`).
   - Save the generated `xxxx-xxxx-xxxx-xxxx` token into `.env` as `BLUESKY_APP_PASSWORD` (and `BLUESKY_HANDLE=yourdomain.com`).
5. **Connect to Zernio (Optional Fast Path):**
   - Connect your Bluesky handle + App Password in the Zernio dashboard (or `POST https://zernio.com/api/v1/connect/bluesky/credentials`) so `<= 60s / <= 50 MB` clips schedule alongside YouTube, TikTok, Instagram, and X.

## 5. Pre-Publish QA Checklist

- [ ] Path selected accurately: `<= 60s` & `<= 50 MB` -> Zernio fast path; `>60s` or `>50 MB` or `.vtt` required -> direct ATProto (`<= 10m / <= 300 MB`).
- [ ] Video is H.264 + AAC-LC (`-14 LUFS`), with clean burned-in captions and explicit `aspectRatio` + `alt` text.
- [ ] `.vtt` subtitle blob (when using ATProto) verified `<= 20,000 bytes` and spell-checked.
- [ ] Both Post 1 and Reply 1 strictly verified **`<= 300` graphemes** and **`<= 3,000` UTF-8 bytes**.
- [ ] Reply 1 carries the canonical `https://youtu.be/<VIDEO_ID>` link so Bluesky renders the clickable preview card.
