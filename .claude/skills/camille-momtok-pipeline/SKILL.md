---
name: camille-momtok-pipeline
description: Custom viral video automation skill for Camille Munday (@camille_munday). Enforces the Dec 2 Anti-Aesthetic MomTok rule, 4-Format Router (with zero silence cutting on candid comedy), Apify Comment-Miner to native Comment-Reply sticker loop, -14 LUFS audio repair, warm drop-shadow serif typography, hard ban on AI life B-roll and dark boxes, child-privacy QA gate, and 8:00 AM Dropbox-to-Zernio 5-slot scheduling.
---

# Camille Munday (`@camille_munday`) — Anti-Aesthetic MomTok Pipeline

Use this skill whenever running `--brand camille-momtok` (`brands/camille-momtok/brand.json`). Every rule below is grounded in a direct empirical audit of `@camille_munday`'s TikTok catalog (`1.7M` followers, `71.1M` total likes, Top 20 all-time viral vs. latest 30 posts, WebVTT speech transcripts, cover grids, and FFmpeg frame/loudness forensics).

## Non-Negotiable Brand Identity (The Dec 2 "Anti-Aesthetic" Rule)

On December 2, 2026, Camille explicitly pledged to her 1.7M audience to drop perfectionism (*"the need to be aesthetically pleasing and have my life all put together for social media"*) and post real everyday life with four kids every single day.

**Core Aesthetic Law — "Effortlessly Real, Zero-Friction MomTok Polish":**
- **HARD BAN #1 — Zero Synthetic AI Life B-Roll (`broll_policy: "none"`):** NEVER generate AI video or images of Camille, her husband, her kids, or fake rooms in her home. Synthetic B-roll destroys parasocial trust instantly. The **only** permitted generative/stock audio assist is a subtle royalty-free acoustic/warm-pop music bed (`-18` to `-22 dB` under speech) when raw audio lacks music and Zernio cannot attach TikTok's native commercial sound library.
- **HARD BAN #2 — Zero AI-Bro / Kallaway / Hormozi Styling:** NEVER apply dark rectangular caption boxes, bouncing karaoke word boxes, neon red/green/teal word highlighting, 1.1-second hyper-cuts, swooshes, glassmorphism HUDs, or 4.5 wps sped-up vocal squeezing.
- **HARD BAN #3 — Zero Corporate Marketing Copy:** Captions must read like Camille texting a close friend: 1 casual sentence (`<= 100` chars, median `72–98` chars), warm/self-deprecating tone, 1–2 natural emojis, tagging real friends/family featured in the clip, plus **2–4 crisp hashtags** (`#momsoftiktok`, `#momtok`, `#stepmomsoftiktok` / `#stepmom`, plus 1–2 topic tags like `#blendedfamily`, `#grwmroutine`, `#utahmoms`, `#toddlersoftiktok`). Zero 15-hashtag walls and zero em-dash marketing jargon.

## 1. Two Proven High-Leverage Fixes Baked Into Every Edit

### A. Re-Activate Her #1 Viral Engine: Apify Comment-Miner -> Native Comment-Reply Sticker
- **Empirical proof:** **6 of Camille's Top 10 all-time viral videos (60%, median 11.55M views)** and **8 of her Top 20 (40%, median 10.2M views)** are **Comment-Reply videos** (`Replying to @...`). Yet **0 of her last 30 recent videos (0%)** used a comment reply.
- **Automated Daily Loop:**
  1. Run a low-cost Apify TikTok comment scrape on recent `@camille_munday` videos (`APIFY_TOKEN` in `.env`) to collect the top 15 high-engagement viewer questions (stepmom/blended-family questions, baby/toddler parenting questions, hair/outfit/product questions, serialized family updates).
  2. Match 1–2 real viewer questions each day against Camille's raw Dropbox brain-dump transcript.
  3. Render the native white rounded **TikTok Comment-Reply sticker** (`render/hyperframes/camille-momtok/`, `TikTokCommentReply`: white card `border-radius: 14px`, tiny circular commenter avatar, subtle gray `"Replying to @handle"` micro-header, crisp dark bold comment text) anchored upper-left/upper-center (`y = 10%–22%`) for `0.0–3.5s` (or persistent on `<16s` clips).

### B. Fix Two Hidden Technical Leaks Measured Forensically
1. **Loudness Repair (`-27.7` to `-35.8 LUFS` -> `-14 LUFS`):** Her raw talking-head and candid phone clips averaged 13–21 dB quieter than TikTok/Reels standards (compared to `-6.4 LUFS` on trending-sound clips). Run FFmpeg `loudnorm` on every export to **`-14.0 ± 1.0 LUFS`** integrated loudness and **`<= -1.5 dBTP`** true peak so mobile phone-speaker retention jumps immediately.
2. **Typography Contrast Repair (Warm Editorial Serif Drop-Shadow):** Her signature bare white serif text frequently washed out against bright white kitchen cabinets, beige walls, and white bedding. Keep her exact editorial white serif (`Georgia` / `Source Serif 4` / `Newsreader` Medium-SemiBold, sentence case, centered, line-height `1.15`) inside **`y = 14%–24%` (`270–460 px` on `1080×1920`)**, and add a subtle **3-layer warm dark drop-shadow** (`0 2px 10px rgba(20,16,12,0.55), 0 0 2px rgba(0,0,0,0.65)`). Never add a heavy dark box behind regular hook text.

## 2. The 4-Format Router & Bimodal Length Law

Camille's audience strongly rewards **bimodal runtimes** — ultra-short punchy loops (`7–16s`) OR concrete story/quest/GRWM episodes (`55–90s`). Avoid unstructured `25–45s` clips unless tightened into Format A or anchored to a clear comment-reply payoff.

Route every raw clip or atomized story beat into one of 4 formats:

| Format | Target Length | Cut / Silence Rules | Visual & Overlay Treatment (`render/hyperframes/camille-momtok/`) |
|---|---|---|---|
| **Format A — Micro-Hook Punchline** | **7–14s** | **Zero internal cuts.** Trim dead lead-in to `<= 0.15s`. Loop-friendly end. | Persistent upper-third white editorial serif hook (`y = 14%–24%`) using stereotype subversion or blended-family hot-take. |
| **Format B — Hero Story / Quest / Vlog** | **55–85s** | Speech/prop starts at `<= 0.20s` (kill 3–4s silent intros!). Trim pauses with `--gap 0.60`, `--head-pad 0.12`, `--tail-pad 0.25`. Real-footage B-roll median cut pace `2.0–2.5s`. | Frame-0 searchable serif title (`0.0–3.0s`) + optional native Comment-Reply sticker + subtle lower-mid captions (`y = 66%–74%`, `38–42 px`, 3–5 words/line, soft shadow, zero boxes) + binary comment question at end. |
| **Format C — Candid Family / Friend Comedy** | **12–65s** | **HARD RULE: NO SILENCE CUTTING!** Bypass `cut-silences` completely so real comedic beats, awkward phone pauses, and genuine laughs survive untouched. | Single static upper-third serif premise line (`y = 14%–24%`), `-14 LUFS` voice lift, light subtle subtitles for muted scrollers. |
| **Format D — Anti-Aesthetic GRWM / Haul / Debate** | **45–90s** | Soft conversational jump-cuts (`--gap 0.65`, keep natural `2.7–3.5 wps` cadence, whitelist authentic verbal quirks like `"okay, guys"` and natural laughs). | Frame-0 searchable serif hook (`0.0–3.0s`) + subtle clean captions (`y = 66%–74%`) + optional real photo comparison pop (`polaroid-photo-pop`) + binary debate CTA (`"Talk me out of it"`, `"Drop recs below"`) or soft LTK/Amazon note when she genuinely mentions an item. |

## 3. Sustainable 5-Videos/Day Multi-Clip Atomization (8:00 AM MST Run)

Camille does **not** need 5 separate filming setups per day. One unfiltered 3–6 minute Dropbox brain-dump (e.g., morning GRWM or car chat) naturally contains 3–4 standalone story arcs, paired with 1–2 short 8–20s raw phone moments.

### Daily Intake & 5 Staggered Zernio Slots (MST / America/Denver)

- **Daily Pipeline Trigger:** `08:00 AM` MST — pulls new raw files via `rclone` from Camille's configured Dropbox intake remote (`pipeline/adapters/cloud_sync.py`), strictly isolated from any other brand or Zernio profile.
- **2.5–3 Hour Spacing Rule:** Stagger the 5 daily slots across her proven peak window (`10:00 AM–4:00 PM` MST) plus morning/evening anchors so posts never cannibalize TikTok's initial 60–90 minute test pool:

| Slot (MST) | Format Preset | Target Len | Content Pillar & Job |
|---|---|---:|---|
| **1. `09:00 AM`** | **Format A** — Micro-Hook Punchline | `7–14s` | Stereotype subversion / blended-family hot-take / MomTok moment (high reach velocity). |
| **2. `11:30 AM`** | **Format A/D** — Comment-Reply Spotlight | `15–45s` | Native Comment-Reply sticker answering a top Apify-mined viewer question (reactivating her 60%-of-Top-10 engine). |
| **3. `02:00 PM`** | **Format B** — Hero Story / Quest / Vlog | `55–85s` | Concrete daily quest, serialized family update, or saveable kid/party idea (high saves & watch time). |
| **4. `05:00 PM`** | **Format C** — Candid Family / Friend Comedy | `12–65s` | Unscripted husband/sibling/kids/squad humor (**NO silence cutting**, high DM share velocity). |
| **5. `08:00 PM`** | **Format D** — Anti-Aesthetic GRWM / Debate | `45–90s` | Relatable mom-of-4 honesty, haul, or binary viewer debate (10x comment velocity). |

**Trending Sounds Handling Note:** Third-party scheduling APIs like Zernio cannot attach TikTok's native commercial trending sounds. Keep auto-scheduled slots focused on original voice / talking-head / candid audio (+ subtle royalty-free bed only when needed), OR push Slot 1 lip-sync/dance clips to **draft mode** (`--draft`) so Camille can tap a trending sound natively in 10 seconds.

**Sponsored Clip Guardrail:** Skip or route to draft-only any raw file tagged `AD` or `SPONSORED` so mandatory FTC tags (`#ad` / `#BrandPartner`) and brand talking points are verified before publishing — while still trimming dead `3–4s` silent intros down to `<= 0.20s`!

## 4. Frame-0 Cover & Safe-Zone Placement (`1080×1920`)

- **Frame-0 Searchable Cover Rule:** Always render the 3–7 word serif hook title starting at **Frame `0.00s`** (held `0.0–3.0s` on long clips, persistent on `<16s` clips) using phrases her audience actually searches (`"Blended family..."`, `"Stepmom of 4..."`, `"Mom of 4 morning vlog"`, `"Solo parenting..."`).
- **Safe Box:** Keep hook text centered at `y = 14%–24%` (`270–460 px`, above her forehead/eyeline, below TikTok top UI at `y < 200 px`), never over her face/mouth, never inside right-rail icons (`x > 888 px`), and never below `y = 1480 px` (use `y <= 1248 px` when cross-posting to Instagram Reels / YouTube Shorts).
- **Instagram Cross-Post Cover Check:** If cross-posting to Instagram Reels (`@camille_munday`), verify the cover headline also fits cleanly inside the center `3:4` (`y: 240..1680`) and `1:1` (`y: 420..1500`) safe window.

## 5. Mandatory Child-Privacy & Authenticity QA Gate

Before creating any Zernio draft or scheduled post for `camille-momtok`, verify **all 6 checks** on rendered stills and audio:
1. **Zero Dead Intro:** Speech or physical action starts at `<= 0.25s`.
2. **Luminance Contrast:** Frame-0 serif text is razor-readable over white cabinets/walls/bedding thanks to the warm drop-shadow (and uses zero dark rectangular boxes).
3. **Safe-Zone Clear:** Zero overlap with face/mouth, top status bar, right engagement rail, or bottom caption stack.
4. **Loudness Compliant:** FFmpeg `ebur128`/`loudnorm` confirms `-14 ± 1 LUFS` and `<= -1.5 dBTP`.
5. **Authenticity Intact:** Zero synthetic AI imagery/video of family or home; Format C comedy clips have zero silence-cut jumps.
6. **Child-Privacy & Family Safety Check (BLOCKING):** Inspect frames and transcript for accidental exposure of **school names/logos/uniforms, street addresses/house numbers, license plates, car navigation screens, or private family/drama topics**. Reject and quarantine any clip that fails this gate.
