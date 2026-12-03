/* ==========================================================================
   Utlyze Viral Video Engine - Interactive Tutorial & Architecture App
   Zero dependencies, zero build step, full keyboard accessibility.
   ========================================================================== */

(function () {
  "use strict";

  /* ------------------------------------------------------------------------
     1. Core Content & Verified Architecture Data
     ------------------------------------------------------------------------ */

  const REPO_URL = "https://github.com/CryptoJym/viral-video-engine";
  const CAMILLE_SHOWCASE_URL = "https://camillemonday.utlyze.com";
  const EXT_ARROW_SVG =
    '<svg width="13" height="13" viewBox="0 0 14 14" fill="none" aria-hidden="true"><path d="M4.5 9.5L9.5 4.5M5.25 4.5H9.5V8.75" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/></svg>';

  const ONE_CLICK_INSTALLERS = {
    utlyze: {
      id: "utlyze",
      tabLabel: "Utlyze / Creator (setup-utlyze.sh)",
      command: "curl -fsSL https://raw.githubusercontent.com/CryptoJym/viral-video-engine/main/scripts/setup-utlyze.sh | bash",
      humanSub: "Paste this single line into Terminal on Mac or Linux. It installs FFmpeg, Node, HyperFrames, Remotion, rclone, clones this repo, copies all 8 skills to Neon and Claude Code, and checks your setup.",
      agentSub: "Idempotent bootstrapper: installs brew/git/ffmpeg/node/pnpm/uv/rclone, clones CryptoJym/viral-video-engine, links all 8 skills into ~/.agents/skills/ and ~/.claude/skills/, creates .env, and runs --doctor --brand utlyze-receipts.",
      scriptUrl: "https://github.com/CryptoJym/viral-video-engine/blob/main/scripts/setup-utlyze.sh",
      scriptLabel: "Inspect setup-utlyze.sh on GitHub",
      extraUrl: REPO_URL,
      extraLabel: "Open GitHub Repository"
    },
    camille: {
      id: "camille",
      tabLabel: "Camille Munday (setup-camille.sh)",
      command: "curl -fsSL https://raw.githubusercontent.com/CryptoJym/viral-video-engine/main/scripts/setup-camille.sh | bash",
      humanSub: "One-line turnkey setup for Camille Munday's 8:00 AM daily Dropbox-to-Zernio pipeline. Installs every tool and all 8 skills, creates inbox/camille/, and prints 3 plain steps to finish.",
      agentSub: "Idempotent Camille bootstrapper: installs local dependencies, clones CryptoJym/viral-video-engine, links all 8 skills into ~/.agents/skills/ and ~/.claude/skills/, scaffolds inbox/camille/, and runs --doctor --brand camille-momtok.",
      scriptUrl: "https://github.com/CryptoJym/viral-video-engine/blob/main/scripts/setup-camille.sh",
      scriptLabel: "Inspect setup-camille.sh on GitHub",
      extraUrl: CAMILLE_SHOWCASE_URL,
      extraLabel: "Open camillemonday.utlyze.com"
    }
  };

  const AGENT_BOOTSTRAP_PROMPT = `You are setting up and running the open-source Viral Video Engine from https://github.com/CryptoJym/viral-video-engine.

Recommended model settings:
- Google Neon: Extra High Think (or Claude 5.5: MaxThink)

Optional one-click installer (macOS / Linux):
- Utlyze / Creator: curl -fsSL https://raw.githubusercontent.com/CryptoJym/viral-video-engine/main/scripts/setup-utlyze.sh | bash
- Camille Munday:   curl -fsSL https://raw.githubusercontent.com/CryptoJym/viral-video-engine/main/scripts/setup-camille.sh | bash

Step 1: Read the repository contract and discover all 8 portable skills under .agents/skills/ (mirrored in .claude/skills/):
1. viral-video-orchestrator
2. utlyze-receipts-video
3. camille-momtok-pipeline
4. youtube-longform-launch
5. tiktok-funnel-edit
6. instagram-reels-edit
7. x-video-thread
8. bluesky-video-post

Step 2: Check environment readiness safely before rendering or publishing:
  python3 pipeline/run_daily.py --doctor

Step 3: Copy .env.example to .env and configure only the keys you use (ZERNIO_API_KEY, GEMINI_API_KEY, SUNRA_API_KEY, APIFY_TOKEN, BLUESKY_HANDLE, BLUESKY_APP_PASSWORD). Never hardcode or print secrets.

Step 4: Run a safe dry run on a brand profile (brands/utlyze-receipts/brand.json or brands/camille-momtok/brand.json):
  python3 pipeline/run_daily.py --dry-run --brand utlyze-receipts
  python3 pipeline/run_daily.py --dry-run --brand camille-momtok

Hard safety rules:
- Always skip active Cap .cap bundles marked "InProgress", .recovery-* folders, and .upload-locks/.
- Always apply privacy redaction masks and leak scanning over on-screen text and captions.
- Keep all vertical text inside universal safe bounds (x: 80..888, y: 288..1248 on 1080x1920) and center Reels cover titles inside 1080x1080 (y: 420..1500).
- Publish the flagship 16:9 YouTube video first (unlisted preview before public flip) so short clips can link to its real URL.
- Default first runs to --draft in Zernio and record every post ID for 1-step undo.`;

  const PIPELINE_STAGES = [
    {
      id: "ingest",
      num: "1",
      shortTitle: "Pull Raw Footage",
      shortSub: "Drive, Dropbox, Cap, Downloads",
      title: "Pull Raw Footage Automatically",
      humanSummary:
        "Drop a raw phone clip or screen recording into your normal folder. Every morning, the engine checks your folders, skips anything you are still recording, and grabs only new files.",
      agentSummary:
        "Ingest adapters poll local Downloads, Cap .cap bundles, Google Drive (multi-remote rclone), and Dropbox (rclone or scoped OAuth). A SHA-256 ledger in state/processed.json guarantees idempotency.",
      inputs: "Raw MP4/MOV clips, Cap .cap bundles (4K60 display + 720p camera + mic + cursor.json)",
      outputs: "Normalized working clip manifest + extracted multi-track media in a dated run folder",
      humanSteps: [
        "Checks Google Drive, Dropbox, Cap recordings, and Downloads on your daily clock.",
        "Reads Cap raw files directly so zoom-ins stay sharp at 4K instead of blurry 720p exports.",
        "Skips any Cap recording marked InProgress so it never cuts a video while you are still talking.",
        "Saves a fingerprint of every file so the same clip is never edited or posted twice."
      ],
      agentSteps: [
        "pipeline/adapters/local_cap.py parses recording-meta.json, skips status == 'InProgress', .recovery-*, and .upload-locks/.",
        "Extracts separate 3840x2160 display.mp4, camera.mp4, clean mic track, cursor.json click cues, and keyboard.bin key events.",
        "pipeline/adapters/cloud_sync.py pulls new files from configured Google Drive or Dropbox rclone remotes.",
        "Records SHA-256 content hashes in state/processed.json before downstream transcription."
      ],
      skills: ["viral-video-orchestrator", "utlyze-receipts-video", "camille-momtok-pipeline"],
      fallbackChain: [
        { role: "Primary", tool: "Cap .cap raw bundle", note: "Sharp 4K60 screen track + separate face camera + click coordinates.", tone: "primary" },
        { role: "Cloud A", tool: "Google Drive via rclone", note: "Pulls multi-account creator folders on schedule.", tone: "fallback" },
        { role: "Cloud B", tool: "Dropbox via rclone", note: "Watched intake folder for creators dropping raw phone videos.", tone: "fallback" },
        { role: "Local", tool: "Downloads / inbox folder", note: "Zero-setup fallback when working purely on local files.", tone: "fallback" }
      ],
      command: "python3 pipeline/run_daily.py --doctor"
    },
    {
      id: "clean",
      num: "2",
      shortTitle: "Privacy & Clean Cut",
      shortSub: "Redact screens, cut dead air",
      title: "Privacy Shield, Clean Cut, and Loudness Repair",
      humanSummary:
        "Before anyone sees your screen, the engine blurs private pop-ups and checks every word for secrets. Then it trims awkward pauses and boosts quiet voices so they sound clear on phone speakers.",
      agentSummary:
        "pipeline/redact.py applies FFmpeg blur/wash masks over notification columns, sidebars, tabs, and bookmarks plus OCR/transcript blocklist checks. pipeline/transcribe_and_cut.py runs word-level Whisper timestamps, silence/mistake trimming, and -14 LUFS loudness normalization.",
      inputs: "Raw multi-track video + brand blocklist + silence gap settings",
      outputs: "Redacted master tracks + word-level transcript JSON + -14 LUFS audio mix",
      humanSteps: [
        "Automatically blurs top-right desktop alerts, app sidebars, browser tabs, and bookmarks.",
        "Scans on-screen text and captions against a private blocklist and stops any clip that leaks private info.",
        "Cuts long pauses and repeated takes while keeping natural breathing (and skips cutting pauses on family comedy clips).",
        "Lifts quiet raw phone audio up to -14 LUFS so viewers never have to turn up their volume."
      ],
      agentSteps: [
        "Applies configurable FFmpeg redaction zones (top-right 20% notification column, left sidebar, top browser bar).",
        "Transcribes raw mic track locally via Whisper or mlx-whisper (word_timestamps=True) for cut accuracy.",
        "Applies per-brand silence trimming (--head-pad <= 0.15s, --gap 0.55s to 0.65s; Format C comedy bypasses silence cuts).",
        "Normalizes integrated loudness to -14 LUFS / <= -1.5 dBTP using FFmpeg loudnorm."
      ],
      skills: ["viral-video-orchestrator", "utlyze-receipts-video", "camille-momtok-pipeline", "finished-video-review"],
      fallbackChain: [
        { role: "Primary", tool: "mlx-whisper (Apple Silicon)", note: "Fast local word-level transcription using cached large-v3-turbo weights.", tone: "primary" },
        { role: "Fallback 1", tool: "Local OpenAI Whisper", note: "Offline Python Whisper fallback on any macOS/Linux box.", tone: "fallback" },
        { role: "Fallback 2", tool: "ElevenLabs Scribe", note: "Optional cloud word-level timing adapter when local GPU is absent.", tone: "fallback" },
        { role: "Hard Gate", tool: "Privacy Redaction & Leak Scan", note: "Blocks export if any private name, email, or sensitive window appears.", tone: "guard" }
      ],
      command: "python3 pipeline/run_daily.py --dry-run --brand utlyze-receipts"
    },
    {
      id: "hook",
      num: "3",
      shortTitle: "3-Second Hook & Cover",
      shortSub: "Stop the scroll + saveable grid",
      title: "3-Second Hook Engineering and Saveable Covers",
      humanSummary:
        "You have three seconds before someone swipes away. The engine finds your five strongest moments, removes slow hello intros, opens with movement and curiosity, and builds a clean cover so savers can find it later.",
      agentSummary:
        "pipeline/atomize.py scores 15s to 90s transcript windows on four signals (specific claim, real number, visible artifact, emotion spike), constructs 4-layer 0-to-3s hooks, and emits cover metadata locked to the 1080x1080 Instagram/TikTok grid crop.",
      inputs: "Cleaned transcript JSON + brand content pillars + optional Apify viewer comments",
      outputs: "5 daily clip manifests + 4-layer hook timelines + dual-crop cover PNG specs",
      humanSteps: [
        "Skips the first 30 seconds of warm-up chatter like 'Hey guys, today I want to talk about...'",
        "Starts every clip on frame zero with real motion, your first punchy word, and a short curiosity headline.",
        "Opens a clear question by second 3 and pays it off before the final saveable summary card.",
        "Places cover headlines dead center inside a square safe box so Instagram never chops off the letters."
      ],
      agentSteps: [
        "Scores candidate windows by claim specificity + measurable proof + artifact presence + vocal/emotion spike.",
        "Enforces 4 simultaneous hook layers: 0.00s visual disruptor, 0.00-0.40s spoken word, 0.20-2.50s <=7-word headline, <=3.0s open loop.",
        "Generates dedicated 1080x1920 covers with badge + 3-5 word serif thesis constrained to x:90..990, y:420..1500.",
        "Flexes gracefully when a daily raw recording is short so 5 high-value clips still assemble reliably."
      ],
      hookTimeline: [
        { time: "0.00s", text: "Visual disruptor (4K punch-in, prop lift, or myth strike)", ember: true },
        { time: "0.00-0.4s", text: "First spoken word starts cleanly (zero throat-clearing)", ember: false },
        { time: "0.2-2.5s", text: "Curiosity gap headline in 7 words or fewer", ember: false },
        { time: "By 3.0s", text: "Open loop states the payoff coming before the end card", ember: false }
      ],
      skills: ["viral-video-orchestrator", "utlyze-receipts-video", "camille-momtok-pipeline"],
      fallbackChain: [
        { role: "Primary", tool: "Transcript Window Scorer", note: "Atomizes 1 long recording into 5 standalone daily clips.", tone: "primary" },
        { role: "Signal +", tool: "Apify Comment-Miner", note: "Pulls top unanswered TikTok viewer questions for Comment-Reply hooks.", tone: "primary" },
        { role: "Guardrail", tool: "No Vague Opener Filter", note: "Rejects slow intros and unverified numbers not spoken on camera.", tone: "guard" }
      ],
      command: "python3 pipeline/run_daily.py --dry-run --brand camille-momtok"
    },
    {
      id: "motion",
      num: "4",
      shortTitle: "Motion & B-Roll Ladder",
      shortSub: "HyperFrames, Remotion, Sunra, CUA",
      title: "Local Motion Rendering and AI B-Roll Fallback Ladder",
      humanSummary:
        "Everything renders locally on your computer for free using HyperFrames or Remotion. When a tech video needs visual B-roll for an abstract idea, the engine starts with cheap Sunra credits and falls back step by step if needed.",
      agentSummary:
        "Local deterministic rendering runs via HyperFrames (HTML + GSAP timelines) or optional Remotion JSX templates. pipeline/broll/router.py executes a 4-tier B-roll ladder: Sunra (Seedance 2.5) -> Direct Gemini Omni 1.2 Flash -> Google Flow via CUA Driver -> None (pure real footage).",
      inputs: "5 daily clip manifests + brand motion tokens + cursor click coordinates",
      outputs: "Finished 1080x1920 vertical MP4s + 16:9 flagship master + frame-strip QA review pack",
      humanSteps: [
        "Renders kinetic captions, receipt cards, cursor zoom-ins, and native serif headers locally with zero cloud render bills.",
        "Uses Sunra Seedance 2.5 first for affordable 4K studio B-roll clips when explaining abstract tech concepts.",
        "If Sunra is out of credits, automatically falls back to Gemini Omni 1.2 Flash or Google Flow inside a separate CUA Driver browser window that will not hijack your mouse.",
        "Turns AI B-roll completely OFF for personal lifestyle creators like Camille so every frame stays 100% real life."
      ],
      agentSteps: [
        "render/hyperframes/ compiles frame-accurate HTML + paused GSAP compositions (npx hyperframes lint + render --batch).",
        "render/remotion/ provides a TypeScript-verified React starter (npx tsc --noEmit) for teams preferring Remotion.",
        "pipeline/broll/router.py cascades: sunra (seedance-2.5 / gemini-omni-1.2-flash) -> google-genai gemini-omni-1.2-flash -> Google Flow via open-source cua-driver -> none.",
        "finished-video-review inspects contact sheets at 0s, 3s, mid, cover, and end frame before publishing."
      ],
      skills: ["viral-video-orchestrator", "utlyze-receipts-video", "camille-momtok-pipeline", "finished-video-review"],
      fallbackChain: [
        { role: "Primary", tool: "Sunra (Seedance 2.5 / Omni 1.2 Flash)", note: "Lowest-cost production credits for 4-30s studio B-roll up to 4K.", tone: "primary" },
        { role: "Fallback 1", tool: "Direct Gemini Omni 1.2 Flash API", note: "Python google-genai Interactions API for 3-15s T2V, I2V, and video edits.", tone: "fallback" },
        { role: "Fallback 2", tool: "Google Flow via CUA Driver", note: "Free open-source GUI automation in an isolated browser window.", tone: "fallback" },
        { role: "Safe Mode", tool: "Pure Footage + Motion (None)", note: "Zero AI video. Mandatory for authentic lifestyle creators like Camille.", tone: "guard" }
      ],
      command: "npx hyperframes lint render/hyperframes/utlyze-receipts"
    },
    {
      id: "youtube",
      num: "5",
      shortTitle: "Flagship YouTube",
      shortSub: "16:9 master, subtitles, chapters",
      title: "Flagship YouTube Launch with Subtitles and Chapters",
      humanSummary:
        "The full horizontal video always launches on YouTube first. It gets clean toggleable subtitles, clickable chapter timestamps, a bold thumbnail, and your website and GitHub links right at the top of the description.",
      agentSummary:
        "pipeline/youtube_longform.py renders a 16:9 H.264 +faststart master (1080p/4K, -14 LUFS), emits spelling-checked .srt and .vtt sidecar caption tracks, builds 00:00 chapters, uploads as unlisted first to lock the canonical youtu.be/<VIDEO_ID>, then flips public.",
      inputs: "Full redacted 16:9 edit + edited transcript + 1280x720 thumbnail",
      outputs: "Canonical flagship https://youtu.be/<VIDEO_ID> + sidecar SRT/VTT + pinned first comment",
      humanSteps: [
        "Exports a crisp widescreen 16:9 video with your face in a clean corner frame and private screen edges masked.",
        "Attaches clean .srt and .vtt closed-caption files (with brand names spelled properly) instead of cluttering screen demos with giant bouncing text.",
        "Writes timestamps starting at 00:00 and places your website and free repo link in the top two lines.",
        "Publishes Unlisted first so you get the real YouTube link before all five short clips go out."
      ],
      agentSteps: [
        "Encodes MP4 (-movflags +faststart, H.264 High yuv420p, AAC-LC 48kHz, -14 LUFS) with 1280x720 thumbnail (<2 MB).",
        "Uploads sidecar subtitles via Zernio mediaItems[0].subtitles (<1 MB SRT/VTT) and sets categoryId, tags, visibility, and firstComment.",
        "Reserves canonical youtu.be/<VIDEO_ID> so all 5 spoke platforms point directly to the live flagship URL.",
        "Flags post-upload Shorts Related Video chip linking inside YouTube Studio (not exposed in YouTube Data API v3)."
      ],
      skills: ["youtube-longform-launch", "viral-video-orchestrator"],
      fallbackChain: [
        { role: "Primary", tool: "Zernio YouTube Publisher", note: "Single API call handles video, custom thumbnail, subtitles, chapters, and firstComment.", tone: "primary" },
        { role: "Post-Step", tool: "YouTube Studio Related Video", note: "Links each YouTube Short back to the flagship long-form video ID.", tone: "fallback" },
        { role: "Safety", tool: "Unlisted Preview Gate", note: "Verify captions and thumbnail live before flipping visibility to public.", tone: "guard" }
      ],
      command: "python3 pipeline/run_daily.py --brand utlyze-receipts --draft"
    },
    {
      id: "distribute",
      num: "6",
      shortTitle: "5x/Day Channel Funnel",
      shortSub: "TikTok, IG, Shorts, X, Bluesky",
      title: "5x/Day Cross-Channel Funnel via Zernio and ATProto",
      humanSummary:
        "Finally, Zernio spaces your five short clips across the day so they do not fight each other for views. Each platform gets its own caption style and link trick to send viewers straight back to your YouTube video and website.",
      agentSummary:
        "pipeline/publish/zernio_client.py validates payloads zero-spend, uploads via presigned SHA-256 cached URLs, and schedules 5 staggered daily slots across TikTok, IG Reels, YT Shorts, X (2-post zero-link-first thread), and Bluesky (Zernio <=60s or direct ATProto <=10m + .vtt). Every post ID is saved for 1-step undo.",
      inputs: "5 vertical MP4 clips + custom covers + canonical YouTube URL + daily time slots",
      outputs: "Validated Zernio drafts or scheduled calendar posts + 1-step undo receipt JSON",
      humanSteps: [
        "Spaces posts 2.5 to 3 hours apart so each video gets a clean test run with fresh viewers.",
        "Follows each app's link rules: zero links in X Post 1 (links go in Reply 1), searchable YouTube title on TikTok, Story link sticker and keyword DM on Instagram.",
        "Posts native video threads on Bluesky with real clickable YouTube preview cards and zero link penalties.",
        "Starts in Draft mode on day one and saves every post ID so one command cancels any scheduled post."
      ],
      agentSteps: [
        "Pre-flights every payload via POST /v1/tools/validate/post before spending upload/publish quota.",
        "Passes tiktokSettings (audited Direct Post), IG shareToFeed + instagramThumbnail + firstComment, and X/Bluesky threadItems.",
        "Routes Bluesky clips >60s or >50 MB (or needing native WebVTT tracks <=20 KB) through pipeline/publish/bluesky_atproto.py (up to 10m / 300 MB).",
        "Writes daily run receipts with Zernio post_ids for 1-step rollback (delete scheduled/draft post)."
      ],
      skills: ["tiktok-funnel-edit", "instagram-reels-edit", "x-video-thread", "bluesky-video-post"],
      fallbackChain: [
        { role: "Primary", tool: "Zernio Unified Calendar API", note: "Schedules YouTube, TikTok, Instagram Reels, X threads, and Bluesky <=60s.", tone: "primary" },
        { role: "Extended", tool: "Direct Bluesky ATProto Uploader", note: "Handles 60s to 10m Bluesky videos (up to 300 MB) plus native .vtt subtitles.", tone: "fallback" },
        { role: "Rollback", tool: "1-Step Undo Receipt", note: "Run --draft first; cancel any scheduled post or unload scheduler in one command.", tone: "guard" }
      ],
      command: "python3 pipeline/run_daily.py --brand utlyze-receipts --schedule"
    }
  ];

  const PLAYBOOKS = {
    neon: {
      id: "neon",
      name: "Google Neon (Extra High Think)",
      recommendation: "Recommended for hands-free daily automation",
      toolUrl: "https://antigravity.google",
      toolLinkLabel: "Open Google Antigravity",
      isEmber: false,
      humanIntro:
        "Google Neon on Extra High Think can clone the project, check your computer, inspect your footage, and run all eight skills automatically every day.",
      agentIntro:
        "Auto-discovers all 8 skills from .agents/skills/. Uses Extra High Think for transcript window scoring, 3-second hook selection, B-roll direction, and visual QA review.",
      steps: [
        {
          id: "neon-1",
          title: "Turn on Extra High Think in Antigravity",
          detail: "Select Google Neon and set reasoning to Extra High Think so hook writing and visual QA stay sharp."
        },
        {
          id: "neon-2",
          title: "Open the viral-video-engine repo folder",
          detail: "Antigravity automatically discovers all 8 skills inside .agents/skills/ without extra config."
        },
        {
          id: "neon-3",
          title: "Run the built-in doctor check and configure .env",
          detail: "Copy .env.example to .env, add your Zernio key (plus Sunra or Gemini keys if using AI B-roll), and run --doctor."
        },
        {
          id: "neon-4",
          title: "Run your first batch in safe Draft mode",
          detail: "Review the 5 drafted posts in Zernio and inspect the frame-strip QA sheet before enabling the daily schedule."
        }
      ],
      prompts: [
        {
          label: "Step 1: One-Time Setup Prompt for Google Neon",
          code: `Read README.md and load the viral-video-orchestrator skill from .agents/skills/.
1. Run: python3 pipeline/run_daily.py --doctor
2. Check if FFmpeg, Node, HyperFrames, Whisper, and rclone are ready.
3. Help me customize brands/example-creator/brand.json for my brand voice, colors, and 5 daily posting times.
4. Run a safe dry run: python3 pipeline/run_daily.py --dry-run --brand example-creator`
        },
        {
          label: "Step 2: Daily 5-Video Run Prompt",
          code: `Run my daily viral video pipeline using .agents/skills/viral-video-orchestrator/SKILL.md:
- Pull new raw footage from my configured folders (skip any active InProgress Cap recording).
- Apply privacy redaction, -14 LUFS loudness normalization, 3-second hooks, and saveable center-cropped covers.
- Stage the 16:9 YouTube master (unlisted) and 5 staggered short clips in Zernio as --draft so I can review before publishing.`
        }
      ]
    },
    claude: {
      id: "claude",
      name: "Claude 5.5 (MaxThink)",
      recommendation: "Recommended for hands-free daily automation",
      toolUrl: "https://docs.anthropic.com/en/docs/claude-code",
      toolLinkLabel: "Open Claude Code docs",
      isEmber: false,
      humanIntro:
        "Claude 5.5 on MaxThink works right out of the box in Claude Code because every skill is mirrored into .claude/skills/ for automatic discovery.",
      agentIntro:
        "Claude Code natively loads .claude/skills/<name>/SKILL.md. Enable MaxThink for multi-clip atomization, hook psychology auditing, and finished-video-review QA gates.",
      steps: [
        {
          id: "claude-1",
          title: "Enable MaxThink on Claude 5.5",
          detail: "Launch Claude Code inside the repository root with MaxThink enabled for deeper creative and QA reasoning."
        },
        {
          id: "claude-2",
          title: "Verify .claude/skills/ auto-discovery",
          detail: "All 8 portable skills are mirrored cleanly in .claude/skills/ alongside .agents/skills/."
        },
        {
          id: "claude-3",
          title: "Run doctor and dry-run verification",
          detail: "Execute python3 pipeline/run_daily.py --doctor and inspect both brand dry runs before touching live accounts."
        },
        {
          id: "claude-4",
          title: "Stage drafts and install the 1-step undoable schedule",
          detail: "Use schedules/macos-launchagent.plist.tmpl (or cron.example) with the bundled undo script for instant rollback."
        }
      ],
      prompts: [
        {
          label: "Step 1: One-Time Setup Prompt for Claude 5.5",
          code: `Read README.md and inspect all 8 skills in .claude/skills/.
Run python3 pipeline/run_daily.py --doctor and report any missing local tools.
Then create my brand config under brands/my-brand/brand.json using brands/example-creator/brand.json as a template, and verify it with --dry-run.`
        },
        {
          label: "Step 2: Daily 5-Video Run Prompt",
          code: `Execute today's 5-video workflow on brands/my-brand/brand.json:
1. Ingest new raw videos and run privacy redaction + leak scan.
2. Score transcript windows for <3s hooks and slice 5 distinct daily clips.
3. Render locally with HyperFrames (or Remotion) and run visual frame inspection.
4. Upload to Zernio with --draft and print all post IDs for 1-step undo.`
        }
      ]
    },
    chatgpt: {
      id: "chatgpt",
      name: "ChatGPT (No-Terminal Creator Flow)",
      recommendation: "Zero code or terminal required",
      toolUrl: "https://chatgpt.com",
      toolLinkLabel: "Open ChatGPT",
      isEmber: true,
      humanIntro:
        "Never want to open a terminal? Paste our Custom Instructions into a ChatGPT Project, drop in your raw video transcript or voice note, and ChatGPT hands you five ready-to-edit clips, hooks, cover lines, and captions.",
      agentIntro:
        "Maps the exact same 3-second hook rubric, safe-zone cover math, and 5-channel funnel rules into a no-code Custom GPT / ChatGPT Project workflow paired with CapCut or web editors and Zernio.",
      steps: [
        {
          id: "chatgpt-1",
          title: "Create a new ChatGPT Project or Custom GPT",
          detail: "Open ChatGPT, start a new Project named 'Daily 5 Viral Clips', and paste the Custom Instructions on the right."
        },
        {
          id: "chatgpt-2",
          title: "Drop in one raw video transcript or bullet dump",
          detail: "Record a 3 to 10 minute talking-head video on your phone or Cap, copy its transcript, and paste it into the chat."
        },
        {
          id: "chatgpt-3",
          title: "Cut the 5 time ranges in CapCut or your phone editor",
          detail: "Follow ChatGPT's exact start/end timestamps, drop in the 3-second hook text inside the top-middle safe zone, and turn volume up."
        },
        {
          id: "chatgpt-4",
          title: "Upload all 5 clips into Zernio for the day",
          detail: "Paste ChatGPT's platform-specific captions and first comments into Zernio spaced 2.5 to 3 hours apart."
        }
      ],
      prompts: [
        {
          label: "Paste Into ChatGPT Project Custom Instructions",
          code: `You are my Daily Viral Video Editor. Write everything at a clear 5th-grade reading level. Never use corporate hype, em-dashes, or slow intros like "Hey guys, today I want to talk about..."

When I paste a raw video transcript, turn it into:
1. One 16:9 YouTube title, 00:00 chapter list, top-2-line description with my website link, and pinned first comment.
2. Five distinct short-form clips (exact start/end quotes) with:
   - Frame-0 visual disruptor (what should be on screen at 0.00s)
   - Spoken first line (starts instantly with zero warm-up)
   - On-screen hook text (7 words max, placed inside upper safe zone)
   - Saveable cover title (3 to 5 words centered for 1:1 / 3:4 Instagram grid)
   - Platform captions for TikTok, Instagram Reels, YouTube Shorts, X (zero links in Post 1, links in Reply 1), and Bluesky (under 300 characters).`
        },
        {
          label: "Daily Chat Prompt (After Dropping Your Transcript)",
          code: `Here is today's raw video transcript and my flagship YouTube link. Give me my 5 staggered clips for today (spaced 2.5 to 3 hours apart), exact 3-second hooks, saveable cover titles, and copy-paste captions for Zernio.`
        }
      ]
    }
  };

  const DIVISIONS = {
    utlyze: {
      id: "utlyze",
      title: "James Brady / Utlyze: Receipts (12:00 PM Daily)",
      links: [
        { label: "GitHub Repository (CryptoJym/viral-video-engine)", url: REPO_URL },
        { label: "Visit utlyze.com", url: "https://www.utlyze.com" }
      ],
      humanSummary:
        "Every video is a real receipt: a live screen, a measured number, or a real build shown plainly by the builder. We pull raw 4K Cap tracks, blur private screen edges automatically, and publish five distinct formats every day at noon.",
      agentSummary:
        "Brand profile brands/utlyze-receipts/brand.json. Pulls 4K60 display.mp4 + 720p camera.mp4 + cursor.json from Cap .cap bundles (skipping InProgress), enforces FFmpeg privacy mask + OCR leak scan, voice-only -14 LUFS, obsidian/cobalt/ember tokens, and Utlyze dot Morse lockup.",
      evidence: [
        { figure: "400 vs 213", caption: "Hand-made median views vs old automated posts (data drove this redesign)", ember: true },
        { figure: "0.65 vs 0.08", caption: "First-seconds retention on sharp specific questions vs vague openers", ember: false },
        { figure: "4K60 Raw .cap", caption: "2.2x screen punch-ins stay crisp 1080p with auto-redacted edges", ember: false }
      ],
      guardrailsHuman: [
        "Always masks top-right macOS notifications, sidebars, browser tabs, and bookmarks before cutting.",
        "Voice-only audio at -14 LUFS with zero background music unless explicitly approved.",
        "Every number on screen must be spoken on camera or verified from a real log."
      ],
      guardrailsAgent: [
        "Screen zone y:220..1150 (redacted 4K punch-in via cursor.json); face zone y:1150..1700 (14px rounded rect); Atkinson 800 captions across seam y:1180..1320.",
        "Matte-lab Sunra B-roll limited to <=1 clip per 20s on abstract concepts only; never covers spoken numbers.",
        "Flags any clip containing private client names, emails, or internal ticket titles as blocked before Zernio upload."
      ],
      slots: [
        {
          id: "myth",
          code: "MYTH",
          badgeText: "MYTH x",
          badgeClass: "badge-ember",
          series: "#014",
          title: "Myth-Buster",
          desc: "False belief, ember strike-through, then cobalt receipt.",
          duration: "20-35s",
          emberSlot: true,
          receiptLabel: "MEASURED RECEIPT",
          thesisBefore: "Yelling at your AI makes it ",
          thesisAccent: "worse",
          thesisAccentClass: "accent-ember",
          receiptValue: "Positive feedback wins",
          receiptValueEmber: true,
          receiptSource: "Observed live on complex agent runs",
          captionLead: "Being nice isn't",
          captionActive: "soft",
          saveLine: "1-line rule inside"
        },
        {
          id: "how",
          code: "HOW",
          badgeText: "HOW >",
          badgeClass: "badge-cobalt",
          series: "#015",
          title: "60-Second Tactical",
          desc: "Outcome promise, 3 steps on screen, then SaveCard.",
          duration: "45-60s",
          emberSlot: false,
          receiptLabel: "3-STEP WORKFLOW",
          thesisBefore: "Give AI agents ",
          thesisAccent: "clear UI",
          thesisAccentClass: "accent-cobalt",
          receiptValue: "3 steps to clean diffs",
          receiptValueEmber: false,
          receiptSource: "Collapse sidebar, pin search, verify live",
          captionLead: "Show the exact",
          captionActive: "layout",
          saveLine: "3 steps to save"
        },
        {
          id: "proof",
          code: "PROOF",
          badgeText: "PROOF *",
          badgeClass: "badge-cobalt",
          series: "#016",
          title: "Live Proof & Screen Demo",
          desc: "Number first, live chart punch-in, plain takeaway.",
          duration: "30-45s",
          emberSlot: false,
          receiptLabel: "MEASURED BENCHMARK",
          thesisBefore: "$200 vs $500 plan: ",
          thesisAccent: "real math",
          thesisAccentClass: "accent-cobalt",
          receiptValue: "1.77x gain | 4x faster",
          receiptValueEmber: false,
          receiptSource: "Live coding reset comparison chart",
          captionLead: "Four times faster,",
          captionActive: "2.5x burn",
          saveLine: "The exact numbers"
        },
        {
          id: "frame",
          code: "FRAME",
          badgeText: "FRAME #",
          badgeClass: "badge-frame",
          series: "#017",
          title: "Framework Breakdown",
          desc: "Name the system, build a 3-cell grid, end with SaveCard.",
          duration: "45-75s",
          emberSlot: false,
          receiptLabel: "SYSTEM ARCHITECTURE",
          thesisBefore: "My agent fleet in ",
          thesisAccent: "3 layers",
          thesisAccentClass: "accent-cobalt",
          receiptValue: "Compute -> Agents -> Memory",
          receiptValueEmber: false,
          receiptSource: "Shared local memory, zero wait queues",
          captionLead: "Three layers run",
          captionActive: "together",
          saveLine: "Checklist inside"
        },
        {
          id: "lesson",
          code: "LESSON",
          badgeText: "LESSON",
          badgeClass: "badge-split",
          series: "#018",
          title: "Contrarian Builder Lesson",
          desc: "Honest mistake, what changed, clear takeaway.",
          duration: "30-50s",
          emberSlot: true,
          receiptLabel: "BUILDER LOG",
          thesisBefore: "I used half my ",
          thesisAccent: "memory",
          thesisAccentClass: "accent-cobalt",
          receiptValue: "33-bank recall graph",
          receiptValueEmber: false,
          receiptSource: "Visualizing live agent memory nodes",
          captionLead: "I was ignoring",
          captionActive: "half",
          saveLine: "Save this lesson"
        }
      ]
    },
    camille: {
      id: "camille",
      title: "Camille Munday (@camille_munday): Anti-Aesthetic MomTok (8:00 AM Daily)",
      links: [
        { label: "Open Camille Munday Showcase (camillemonday.utlyze.com)", url: CAMILLE_SHOWCASE_URL },
        { label: "View setup-camille.sh on GitHub", url: "https://github.com/CryptoJym/viral-video-engine/blob/main/scripts/setup-camille.sh" }
      ],
      humanSummary:
        "Audited live across 50 TikTok videos with Apify. Her audience loves raw, warm, everyday blended-family honesty. So the engine turns off fake AI video and flashy captions, fixes her quiet audio, and re-activates her #1 viral weapon: Comment-Reply videos.",
      agentSummary:
        "Brand profile brands/camille-momtok/brand.json. Live Apify scrape (n=50) proved 60% of Top 10 hits (11.55M median) are Comment Replies vs 0% in latest 30, raw audio sits at -27.7 to -35.8 LUFS, and bare white serif washes out on white cabinets. Runs 8:00 AM Dropbox -> 5 staggered Zernio slots.",
      evidence: [
        { figure: "1.7M / 11.55M", caption: "Followers and Top 10 median views (71.1M total likes verified via Apify)", ember: false },
        { figure: "60% -> 0%", caption: "Top 10 viral videos are Comment Replies vs 0% of her last 30 posts", ember: true },
        { figure: "-30 to -14 LUFS", caption: "Forensic FFmpeg loudness fix plus warm drop-shadow serif contrast upgrade", ember: false }
      ],
      guardrailsHuman: [
        "Zero fake AI B-roll of her home, husband, or kids. Everything stays 100% real Dropbox footage.",
        "No dark caption boxes or bouncing hype text, honoring her Dec 2 anti-aesthetic comeback pledge.",
        "Never cuts comedic pauses in Format C family comedy clips, and checks every frame for child safety."
      ],
      guardrailsAgent: [
        "Hard ban on generative AI B-roll and dark Kallaway caption boxes; tier-2 transparent overlays only (serif-hook-header, tiktok-comment-reply, clean-momtok-captions).",
        "Warm 3-layer drop-shadow on editorial white serif in y:14%-24% (270-460px); audio mastered to -14 +/- 1 LUFS / <= -1.5 dBTP.",
        "Child-privacy QA gate rejects frames exposing school logos, street addresses, or car license plates; 5 slots spaced 2.5-3h apart in MST."
      ],
      slots: [
        {
          id: "slot1",
          code: "09:00 AM",
          title: "Format A: Micro-Hook Punchline",
          desc: "7-14s zero-cut loop with stereotype-flip serif hook.",
          duration: "7-14s",
          emberSlot: false,
          hasCommentSticker: false,
          commentUser: "",
          commentText: "",
          serifHook: "Utah women are always so put together",
          subLine: "Oversized sweats, four kids, and still laughing.",
          audioBadge: "Normalized -14 LUFS | Zero cuts"
        },
        {
          id: "slot2",
          code: "11:30 AM",
          title: "Format A/D: Comment-Reply Spotlight",
          desc: "Apify-mined real question + native white reply sticker (60% of Top 10 hits).",
          duration: "15-45s",
          emberSlot: true,
          hasCommentSticker: true,
          commentUser: "@viewer_mom",
          commentText: "Do your stepkids call you mom?",
          serifHook: "Blended family honesty in 30 seconds",
          subLine: "They have a wonderful mom, and I love being their bonus mom.",
          audioBadge: "Apify Comment-Miner | -14 LUFS"
        },
        {
          id: "slot3",
          code: "02:00 PM",
          title: "Format B: Hero Story or Family Quest",
          desc: "Instant 0.15s spoken hook + real prop at frame 0 + 2.1s real B-roll cuts.",
          duration: "55-85s",
          emberSlot: false,
          hasCommentSticker: false,
          commentUser: "",
          commentText: "",
          serifHook: "Trying to swap out my daughter's emotional support wad of hair",
          subLine: "We walked into Build-A-Bear hoping this would finally work.",
          audioBadge: "Speech at 0.15s | Real footage only"
        },
        {
          id: "slot4",
          code: "05:00 PM",
          title: "Format C: Candid Family Comedy",
          desc: "Unscripted Sam, kids, or MomTok squad clip. Zero silence cutting!",
          duration: "12-65s",
          emberSlot: false,
          hasCommentSticker: false,
          commentUser: "",
          commentText: "",
          serifHook: "Calling his brother just to say goodnight",
          subLine: "Wait for the pause right before he hangs up.",
          audioBadge: "Silence cutter BYPASSED | -14 LUFS"
        },
        {
          id: "slot5",
          code: "08:00 PM",
          title: "Format D: Anti-Aesthetic GRWM Debate",
          desc: "Unfiltered chat + binary viewer question that spikes comments 10x.",
          duration: "45-90s",
          emberSlot: true,
          hasCommentSticker: false,
          commentUser: "",
          commentText: "",
          serifHook: "Talk me out of going brunette before December",
          subLine: "Drop blonde or brunette below because I have the itch again.",
          audioBadge: "Frame-0 searchable cover | -14 LUFS"
        }
      ]
    }
  };

  const STACK_ITEMS = [
    /* 8 Custom Portable Repo Skills */
    {
      id: "viral-video-orchestrator",
      name: "viral-video-orchestrator",
      category: "hook-psychology",
      kind: "Repo Skill",
      kindTone: "skill",
      humanDesc: "The master daily playbook that runs all six steps, picks the five best clips, enforces privacy checks, and guarantees five posts every day.",
      agentSpec: ".agents/skills/viral-video-orchestrator/SKILL.md (mirrored in .claude/skills/) | Master loop, <3s hook rubric, fallback ladder",
      links: [{ label: "View SKILL.md on GitHub", url: `${REPO_URL}/blob/main/.agents/skills/viral-video-orchestrator/SKILL.md` }]
    },
    {
      id: "utlyze-receipts-video",
      name: "utlyze-receipts-video",
      category: "video-motion",
      kind: "Repo Skill",
      kindTone: "skill",
      humanDesc: "Turns raw 4K Cap screen recordings into sharp obsidian-and-cobalt builder clips with automatic edge redaction and five daily proof formats.",
      agentSpec: ".agents/skills/utlyze-receipts-video/SKILL.md | 4K60 .cap ingest, cursor.json zoom, MYTH/HOW/PROOF/FRAME/LESSON",
      links: [{ label: "View SKILL.md on GitHub", url: `${REPO_URL}/blob/main/.agents/skills/utlyze-receipts-video/SKILL.md` }]
    },
    {
      id: "camille-momtok-pipeline",
      name: "camille-momtok-pipeline",
      category: "hook-psychology",
      kind: "Repo Skill",
      kindTone: "skill",
      humanDesc: "Custom MomTok skill pack built from real TikTok data: warm drop-shadow serif headers, Comment-Reply stickers, -14 LUFS audio repair, and zero fake AI video.",
      agentSpec: ".agents/skills/camille-momtok-pipeline/SKILL.md | Formats A-D, Format C silence bypass, child-privacy QA gate",
      links: [
        { label: "View SKILL.md on GitHub", url: `${REPO_URL}/blob/main/.agents/skills/camille-momtok-pipeline/SKILL.md` },
        { label: "camillemonday.utlyze.com", url: CAMILLE_SHOWCASE_URL }
      ]
    },
    {
      id: "youtube-longform-launch",
      name: "youtube-longform-launch",
      category: "distribution-storage",
      kind: "Repo Skill",
      kindTone: "skill",
      humanDesc: "Builds and uploads your full widescreen YouTube video first with clean closed captions, 00:00 chapters, custom thumbnail, and top-of-description links.",
      agentSpec: ".agents/skills/youtube-longform-launch/SKILL.md | 16:9 +faststart, SRT/VTT sidecar, unlisted->public, Shorts Related Video step",
      links: [{ label: "View SKILL.md on GitHub", url: `${REPO_URL}/blob/main/.agents/skills/youtube-longform-launch/SKILL.md` }]
    },
    {
      id: "tiktok-funnel-edit",
      name: "tiktok-funnel-edit",
      category: "distribution-storage",
      kind: "Repo Skill",
      kindTone: "skill",
      humanDesc: "Keeps captions out from behind TikTok buttons and drives viewers to your YouTube video using searchable titles, end cards, and pinned comments.",
      agentSpec: ".agents/skills/tiktok-funnel-edit/SKILL.md | Safe box x:80..888 y:288..1248, audited Zernio tiktokSettings, 3-layer funnel",
      links: [{ label: "View SKILL.md on GitHub", url: `${REPO_URL}/blob/main/.agents/skills/tiktok-funnel-edit/SKILL.md` }]
    },
    {
      id: "instagram-reels-edit",
      name: "instagram-reels-edit",
      category: "distribution-storage",
      kind: "Repo Skill",
      kindTone: "skill",
      humanDesc: "Centers your cover headline so Instagram's profile grid never cuts off words, posts an automatic first comment, and pairs with Story Link Stickers.",
      agentSpec: ".agents/skills/instagram-reels-edit/SKILL.md | Center 1080x1080 safe box (y:420..1500), shareToFeed, instagramThumbnail, DM trigger",
      links: [{ label: "View SKILL.md on GitHub", url: `${REPO_URL}/blob/main/.agents/skills/instagram-reels-edit/SKILL.md` }]
    },
    {
      id: "x-video-thread",
      name: "x-video-thread",
      category: "distribution-storage",
      kind: "Repo Skill",
      kindTone: "skill",
      humanDesc: "Posts clean native video on X with zero links in Post 1 so reach stays high, then drops your YouTube and website links automatically in Reply 1.",
      agentSpec: ".agents/skills/x-video-thread/SKILL.md | <=135s <=500MB H.264, zero links in threadItems[0], links in threadItems[1]",
      links: [{ label: "View SKILL.md on GitHub", url: `${REPO_URL}/blob/main/.agents/skills/x-video-thread/SKILL.md` }]
    },
    {
      id: "bluesky-video-post",
      name: "bluesky-video-post",
      category: "distribution-storage",
      kind: "Repo Skill",
      kindTone: "skill",
      humanDesc: "Publishes native video threads on Bluesky with zero link penalty, rich clickable YouTube preview cards, and optional custom domain handle setup.",
      agentSpec: ".agents/skills/bluesky-video-post/SKILL.md | Zernio <=60s/50MB + ATProto <=10m/300MB + .vtt <=20KB, <=300 graphemes",
      links: [{ label: "View SKILL.md on GitHub", url: `${REPO_URL}/blob/main/.agents/skills/bluesky-video-post/SKILL.md` }]
    },

    /* Core Software & Platform Systems */
    {
      id: "hyperframes",
      name: "HyperFrames",
      category: "video-motion",
      kind: "Primary Renderer",
      kindTone: "software",
      humanDesc: "Free local HTML and GSAP video renderer that draws crisp captions, animated callouts, and batch-renders five daily videos on your own machine.",
      agentSpec: "render/hyperframes/ | Frame-accurate paused GSAP timelines, npx hyperframes lint + render --batch, zero cloud billing",
      links: [{ label: "github.com/heygen-com/hyperframes", url: "https://github.com/heygen-com/hyperframes" }]
    },
    {
      id: "remotion",
      name: "Remotion",
      category: "video-motion",
      kind: "Optional Renderer",
      kindTone: "software",
      humanDesc: "React-based programmatic video engine included alongside HyperFrames for teams that prefer writing video templates in TypeScript and JSX.",
      agentSpec: "render/remotion/ | TypeScript React compositions verified via npx tsc --noEmit, dual-declared in package.json",
      links: [{ label: "remotion.dev", url: "https://www.remotion.dev" }]
    },
    {
      id: "ffmpeg",
      name: "FFmpeg & FFprobe",
      category: "video-motion",
      kind: "Core Engine",
      kindTone: "software",
      humanDesc: "Fast free command-line tool that cuts dead air, punches into 4K screen areas, blurs private notifications, and repairs audio volume to -14 LUFS.",
      agentSpec: "pipeline/redact.py & pipeline/transcribe_and_cut.py | H.264 High yuv420p, +faststart, AAC-LC 48kHz, loudnorm -14 LUFS",
      links: [{ label: "ffmpeg.org", url: "https://ffmpeg.org" }]
    },
    {
      id: "whisper",
      name: "Whisper & mlx-whisper",
      category: "video-motion",
      kind: "Local Audio AI",
      kindTone: "software",
      humanDesc: "Turns your spoken words into exact millisecond timestamps right on your computer so silence cuts and word-by-word captions stay perfectly in sync.",
      agentSpec: "pipeline/transcribe_and_cut.py | Local Apple Silicon mlx-whisper (whisper-large-v3-turbo) or OpenAI Whisper word timestamps",
      links: [
        { label: "openai/whisper", url: "https://github.com/openai/whisper" },
        { label: "mlx-examples/whisper", url: "https://github.com/ml-explore/mlx-examples/tree/main/whisper" }
      ]
    },
    {
      id: "cap",
      name: "Cap Screen Recorder",
      category: "distribution-storage",
      kind: "Raw Capture",
      kindTone: "software",
      humanDesc: "Records your 4K screen, face camera, clean microphone, and mouse clicks as separate files inside a .cap folder so zooms stay razor-sharp.",
      agentSpec: "pipeline/adapters/local_cap.py | Reads 4K60 display.mp4, camera.mp4, cursor.json, keyboard.bin; skips InProgress bundles",
      links: [{ label: "cap.so", url: "https://cap.so" }]
    },
    {
      id: "sunra",
      name: "Sunra & Seedance 2.5",
      category: "ai-broll",
      kind: "Primary B-Roll",
      kindTone: "software",
      humanDesc: "Primary AI video studio offering affordable credits for Seedance 2.5 (up to 4K) and Omni clips when an explainer needs visual B-roll.",
      agentSpec: "pipeline/broll/router.py (Tier 1) | Models: seedance-2.5, seedance-2.5-flash, gemini-omni-1.2-flash via Sunra CLI/API",
      links: [{ label: "sunra.ai", url: "https://sunra.ai" }]
    },
    {
      id: "flow-omni",
      name: "Google Flow & Gemini Omni 1.2 Flash",
      category: "ai-broll",
      kind: "Fallback B-Roll",
      kindTone: "fallback",
      humanDesc: "Backup AI video generation through the Gemini Omni 1.2 Flash API or Google Flow whenever primary Sunra credits are unavailable.",
      agentSpec: "pipeline/broll/router.py (Tier 2 & 3) | google-genai Interactions API (gemini-omni-1.2-flash, 3-15s) or Google Flow Veo",
      links: [
        { label: "labs.google/fx/tools/flow", url: "https://labs.google/fx/tools/flow" },
        { label: "ai.google.dev", url: "https://ai.google.dev" }
      ]
    },
    {
      id: "cua-driver",
      name: "CUA Driver",
      category: "ai-broll",
      kind: "Open-Source GUI",
      kindTone: "fallback",
      humanDesc: "Free open-source macOS browser and window controller that operates Google Flow in a separate background browser without hijacking your mouse.",
      agentSpec: "Accessibility-tree GUI & isolated browser automation backing Google Flow fallback runs cleanly alongside daily work",
      links: [
        { label: "cua.ai/docs/cua-driver", url: "https://cua.ai/docs/cua-driver" },
        { label: "github.com/trycua/cua", url: "https://github.com/trycua/cua" }
      ]
    },
    {
      id: "zernio",
      name: "Zernio",
      category: "distribution-storage",
      kind: "Multi-Platform Scheduler",
      kindTone: "software",
      humanDesc: "One unified scheduling calendar that checks posts before publishing and sends all five daily videos to YouTube, TikTok, Instagram, X, and Bluesky.",
      agentSpec: "pipeline/publish/zernio_client.py | /v1/media/presign, /v1/tools/validate/post, --draft/--schedule, 1-step undo via post_id",
      links: [{ label: "zernio.com", url: "https://zernio.com" }]
    },
    {
      id: "apify",
      name: "Apify",
      category: "hook-psychology",
      kind: "Creator Research",
      kindTone: "software",
      humanDesc: "Studies any public TikTok creator's top viral videos and mines unanswered viewer questions so your pipeline knows what people already want to watch.",
      agentSpec: "TikTok profile & comment scraper feeding daily Comment-Reply prompts and empirical viral length/hook benchmarks",
      links: [{ label: "apify.com", url: "https://apify.com" }]
    },
    {
      id: "dropbox",
      name: "Dropbox (via rclone)",
      category: "distribution-storage",
      kind: "Cloud Intake",
      kindTone: "software",
      humanDesc: "Lets creators drop raw phone videos from anywhere into one shared folder that the engine checks automatically every morning.",
      agentSpec: "pipeline/adapters/cloud_sync.py | Headless rclone Dropbox remote or scoped OAuth token with SHA-256 deduplication",
      links: [
        { label: "dropbox.com", url: "https://www.dropbox.com" },
        { label: "rclone.org", url: "https://rclone.org" }
      ]
    },
    {
      id: "gdrive",
      name: "Google Drive (via rclone)",
      category: "distribution-storage",
      kind: "Cloud Intake",
      kindTone: "software",
      humanDesc: "Pulls raw footage across one or multiple Google Drive folders automatically without needing heavy desktop sync apps.",
      agentSpec: "pipeline/adapters/cloud_sync.py | Multi-remote rclone Google Drive sync into dated local working directories",
      links: [
        { label: "drive.google.com", url: "https://drive.google.com" },
        { label: "rclone.org", url: "https://rclone.org" }
      ]
    },
    {
      id: "bluesky-atproto",
      name: "Bluesky ATProto Uploader",
      category: "distribution-storage",
      kind: "Extended Publisher",
      kindTone: "fallback",
      humanDesc: "Direct Bluesky video uploader used when a clip is longer than 60 seconds (up to 10 minutes) or includes native closed-caption subtitle files.",
      agentSpec: "pipeline/publish/bluesky_atproto.py | app.bsky.video.uploadVideo (<=10m / 300MB) + WebVTT caption blob (<=20KB)",
      links: [{ label: "docs.bsky.app", url: "https://docs.bsky.app" }]
    },

    /* Supporting Craft Skills */
    {
      id: "short-form-edit",
      name: "short-form-edit, cut-silences & cut-mistakes",
      category: "video-motion",
      kind: "Craft Method",
      kindTone: "skill",
      humanDesc: "Removes dead air, stutters, and botched retakes while checking that the first three seconds convince a stranger to keep watching.",
      agentSpec: "Transcript-driven silence EDL, Jaccard retake detection, OPEN-LOOPS.json verification, and phone safe-zone layout",
      links: [{ label: "pipeline/transcribe_and_cut.py", url: `${REPO_URL}/blob/main/pipeline/transcribe_and_cut.py` }]
    },
    {
      id: "marketing-psychology",
      name: "marketing-psychology & copywriting",
      category: "hook-psychology",
      kind: "Craft Method",
      kindTone: "skill",
      humanDesc: "Applies proven human triggers like curiosity gaps, open loops, stereotype flips, and plain everyday captions that people actually save and share.",
      agentSpec: "Zeigarnik open loops, contrast/stereotype subversion, binary debate prompts, social currency, zero AI clichés",
      links: [{ label: "Browse skills on GitHub", url: `${REPO_URL}/tree/main/.agents/skills` }]
    },
    {
      id: "finished-video-review",
      name: "finished-video-review",
      category: "hook-psychology",
      kind: "QA Gate",
      kindTone: "skill",
      humanDesc: "Acts as a second pair of eyes that checks key frames, text readability, audio loudness, and privacy masks before anything schedules live.",
      agentSpec: "Automated contact-sheet inspection at 0s, 3s, mid, cover, and end frame plus loudness and privacy leak verification",
      links: [{ label: "View README QA checklist", url: `${REPO_URL}#readme` }]
    }
  ];

  const FUNNEL_CHANNELS = [
    {
      channel: "YouTube Long-Form",
      role: "Flagship Hub (Publish First)",
      humanSpec: "Widescreen 16:9, up to 12 hours (verified channel)",
      agentSpec: "1920x1080 or 3840x2160, MP4 +faststart, H.264 High, AAC-LC 48kHz, -14 LUFS",
      humanCaptions: "Toggleable closed captions (.srt / .vtt) so screen text stays clean",
      agentCaptions: "Sidecar SRT/VTT (<1 MB) via Zernio mediaItems[0].subtitles; 1280x720 thumbnail (<2 MB)",
      humanFunnel: "Main destination! Put your website and free GitHub repo in the top 2 description lines plus pinned first comment.",
      agentFunnel: "Publishes unlisted first to lock canonical youtu.be/<VIDEO_ID>, 00:00 chapters (3+ >=10s), automated firstComment."
    },
    {
      channel: "YouTube Shorts",
      role: "Vertical Spoke",
      humanSpec: "Vertical 9:16, sweet spot 35 to 59 seconds (max 3 min)",
      agentSpec: "1080x1920, <=180s (sweet spot 35-59s), H.264 30fps, -14 LUFS",
      humanCaptions: "Burned-in captions above the bottom buttons",
      agentCaptions: "Safe box x:80..888, y:288..1248 (bottom 672px and right 192px clear)",
      humanFunnel: "Tap YouTube Studio after upload to attach the clickable Related Video link straight to the full YouTube episode.",
      agentFunnel: "Mandatory post-upload Studio step for Related Video chip (not in Data API v3) + automated Zernio firstComment."
    },
    {
      channel: "TikTok",
      role: "Discovery Engine",
      humanSpec: "Vertical 9:16, 20 to 35s loops or 45 to 90s guides",
      agentSpec: "1080x1920, <=10m API Direct Post, <=4 GB, ~15 posts/24h creator cap",
      humanCaptions: "Burned-in captions clear of top tabs, right icons, and bottom caption stack",
      agentCaptions: "Safe box x:80..880, y:240..1260; audited Zernio tiktokSettings payload",
      humanFunnel: "Captions are not clickable: use a final 3-second YouTube search card, exact video title in the caption, and your bio link hub.",
      agentFunnel: "3-layer non-clickable funnel: (1) end-card search title + domain, (2) caption + pinned comment SEO, (3) bio link (>=1k followers)."
    },
    {
      channel: "Instagram Reels",
      role: "Save & DM Engine",
      humanSpec: "Vertical 9:16, sweet spot 30 to 75 seconds",
      agentSpec: "1080x1920, <=3m discovery sweet spot, <=4 GB, Business/Creator account",
      humanCaptions: "Burned-in captions + cover title centered in a square so profile grid never crops words",
      agentCaptions: "Reels safe x:65..940 y:269..1248; cover text locked inside 1080x1080 (y:420..1500) for 3:4 grid & 4:5 feed",
      humanFunnel: "Use an automatic first comment, ask viewers to comment a keyword for the link, and re-share to Stories with a clickable Link Sticker.",
      agentFunnel: "Zernio shareToFeed=true, instagramThumbnail custom cover, firstComment keyword DM trigger + Story Link Sticker."
    },
    {
      channel: "X (Twitter)",
      role: "Builder Thread Engine",
      humanSpec: "Widescreen 16:9 for screen demos or 9:16 for talking clips (under 2m15s)",
      agentSpec: "16:9 / 4:5 / 9:16, <=135s, <=500 MB (Zernio/Standard safe ceiling), H.264 yuv420p",
      humanCaptions: "Burned-in lower-third captions so silent timeline autoplay reads cleanly",
      agentCaptions: "16:9 bottom safe band y:860..1010, never covering code/UI controls",
      humanFunnel: "Keep Post 1 link-free so X shows it to more people, then attach your YouTube and website links automatically in Reply 1.",
      agentFunnel: "Zernio threadItems[0]: native video + 0 external URLs (never leading @); threadItems[1]: YouTube URL + repo + site."
    },
    {
      channel: "Bluesky",
      role: "Open-Link Social Thread",
      humanSpec: "Any shape (16:9 or 9:16), up to 60s via Zernio or 10 min direct",
      agentSpec: "Zernio fast path <=60s / 50MB; direct ATProto <=10m / 300MB + 25 videos/day cap",
      humanCaptions: "Burned-in captions plus optional real WebVTT subtitles on longer clips",
      agentCaptions: "Native WebVTT .vtt caption blob (<=20 KB) + alt text on direct ATProto path; <=300 graphemes/post",
      humanFunnel: "Zero link penalty: Post 1 carries the video and website link; Reply 1 drops the YouTube URL to build a rich clickable preview card.",
      agentFunnel: "2-post thread: video embed + URL facet in Post 1; flagship YouTube link card + repo in Reply 1; custom @_atproto DNS TXT handle."
    }
  ];

  /* ------------------------------------------------------------------------
     2. Application State
     ------------------------------------------------------------------------ */

  const state = {
    mode: "human", // "human" | "agent"
    activeStageIndex: 0,
    activeInstaller: "utlyze", // "utlyze" | "camille"
    activePlaybook: "neon", // "neon" | "claude" | "chatgpt"
    activeDivision: "utlyze", // "utlyze" | "camille"
    activeSlotIndex: { utlyze: 0, camille: 1 }, // Start Camille on Comment-Reply spotlight!
    phoneLayer: "hook", // "hook" | "cover" | "safezone"
    stackFilter: "all",
    stackQuery: "",
    highlightedStackId: null,
    checkedSteps: loadCheckedSteps()
  };

  function loadCheckedSteps() {
    try {
      const raw = window.localStorage.getItem("vve_playbook_checks");
      return raw ? JSON.parse(raw) : {};
    } catch (_err) {
      return {};
    }
  }

  function saveCheckedSteps() {
    try {
      window.localStorage.setItem("vve_playbook_checks", JSON.stringify(state.checkedSteps));
    } catch (_err) {
      // Ignore storage failures in private browsing
    }
  }

  /* ------------------------------------------------------------------------
     3. Helpers: HTML Escaping, Clipboard, Toast
     ------------------------------------------------------------------------ */

  function esc(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  let toastTimer = null;
  function showToast(message) {
    const region = document.getElementById("toast-region");
    if (!region) return;
    region.innerHTML = `<div class="toast-pill">${esc(message)}</div>`;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      region.innerHTML = "";
    }, 2600);
  }

  async function copyText(text, triggerButton, confirmMessage) {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
      } else {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
      }
      if (triggerButton) {
        const original = triggerButton.dataset.originalLabel || triggerButton.textContent;
        triggerButton.dataset.originalLabel = original;
        triggerButton.classList.add("is-copied");
        if (triggerButton.id === "copy-bootstrap-btn") {
          const lbl = document.getElementById("copy-bootstrap-label");
          if (lbl) lbl.textContent = "Prompt Copied";
          setTimeout(() => {
            triggerButton.classList.remove("is-copied");
            if (lbl) lbl.textContent = "Copy AI Agent Prompt";
          }, 1900);
        } else {
          triggerButton.textContent = "Copied";
          setTimeout(() => {
            triggerButton.classList.remove("is-copied");
            triggerButton.textContent = original;
          }, 1700);
        }
      }
      showToast(confirmMessage || "Copied to clipboard");
    } catch (_err) {
      showToast("Copy unavailable in this browser context");
    }
  }

  /* ------------------------------------------------------------------------
     4. Renderers
     ------------------------------------------------------------------------ */

  function renderModeCopy() {
    document.body.setAttribute("data-mode", state.mode);

    const isAgent = state.mode === "agent";
    const heroSubtitle = document.getElementById("hero-subtitle");
    const pipelineLead = document.getElementById("pipeline-lead");
    const playbookLead = document.getElementById("playbook-lead");
    const caseLead = document.getElementById("case-studies-lead");
    const stackLead = document.getElementById("stack-lead");
    const funnelLead = document.getElementById("funnel-lead");

    if (heroSubtitle) {
      heroSubtitle.textContent = isAgent
        ? "Clone the repo, run doctor checks, and orchestrate 8 portable skills from raw footage to subtitled YouTube launches and 5x/day Zernio funnels."
        : "Record once on your phone or computer. This free open-source engine cleans, hooks, captions, and schedules a full YouTube video plus five daily clips.";
    }
    if (pipelineLead) {
      pipelineLead.textContent = isAgent
        ? "Inspect each stage's adapter module, exact skill contract, fallback router ladder, and CLI verification command."
        : "Click any stage below to see what happens in plain English, which tools run, and what takes over if one tool is busy.";
    }
    if (playbookLead) {
      playbookLead.textContent = isAgent
        ? "Native skill discovery works via .agents/skills/ (Google Neon) and .claude/skills/ (Claude 5.5), plus a zero-terminal Custom GPT prompt pack."
        : "For hands-free daily automation, use Google Neon on Extra High Think or Claude 5.5 on MaxThink. If you never want to touch a terminal, pick the ChatGPT tab.";
    }
    if (caseLead) {
      caseLead.textContent = isAgent
        ? "Same deterministic pipeline swapped cleanly via brands/<brand>/brand.json. Inspect real Cap 4K and Apify forensic configs below."
        : "One engine adapts to completely opposite creators by swapping one brand folder. Compare a technical builder brand with a 1.7M-follower MomTok creator below.";
    }
    if (stackLead) {
      stackLead.textContent = isAgent
        ? "Complete manifest of all 8 portable SKILL.md modules, local renderers, generative B-roll fallbacks, storage sync adapters, and publishing APIs."
        : "Everything this pipeline uses is listed here in plain words, including all 8 custom portable skills and every free or paid software tool.";
    }
    if (funnelLead) {
      funnelLead.textContent = isAgent
        ? "Hub-and-spoke publishing specs: aspect ratios, codec envelopes, caption contracts, safe pixel boxes, and API funnel constraints."
        : "Publish the full YouTube video first so its link exists. Every short clip then routes traffic back to that video and your website using each platform's real rules.";
    }

    document.querySelectorAll("[data-mode-btn]").forEach((btn) => {
      const active = btn.getAttribute("data-mode-btn") === state.mode;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", String(active));
    });
  }

  function renderStageRail() {
    const rail = document.getElementById("stage-rail");
    if (!rail) return;

    rail.innerHTML = PIPELINE_STAGES.map((stage, idx) => {
      const active = idx === state.activeStageIndex;
      return `
        <button
          type="button"
          role="tab"
          class="stage-tab ${active ? "is-active" : ""}"
          aria-selected="${active}"
          data-stage-index="${idx}"
        >
          <span class="stage-step-row">
            <span class="stage-step-num">Step ${esc(stage.num)}</span>
            <span class="stage-playhead-dot" aria-hidden="true"></span>
          </span>
          <span class="stage-tab-title">${esc(stage.shortTitle)}</span>
          <span class="stage-tab-sub">${esc(stage.shortSub)}</span>
        </button>
      `;
    }).join("");
  }

  function renderPipelineInspector() {
    const panel = document.getElementById("pipeline-inspector");
    if (!panel) return;

    const stage = PIPELINE_STAGES[state.activeStageIndex];
    const isAgent = state.mode === "agent";
    const summary = isAgent ? stage.agentSummary : stage.humanSummary;
    const steps = isAgent ? stage.agentSteps : stage.humanSteps;

    const hookTimelineHtml = stage.hookTimeline
      ? `
        <div class="hook-timeline-bar">
          <h3 class="sub-heading">Four parts of the 3-second scroll stop</h3>
          <div class="hook-beats">
            ${stage.hookTimeline
              .map(
                (beat) => `
              <div class="hook-beat">
                <span class="hook-beat-time ${beat.ember ? "is-ember" : ""}">${esc(beat.time)}</span>
                <span class="hook-beat-text">${esc(beat.text)}</span>
              </div>
            `
              )
              .join("")}
          </div>
        </div>
      `
      : "";

    const ladderHtml = stage.fallbackChain
      .map((item) => {
        const cls = item.tone === "guard" ? "is-guard" : item.tone === "fallback" ? "is-fallback" : "";
        return `
          <li class="ladder-item ${cls}">
            <div>
              <span class="ladder-role">${esc(item.role)}</span>
              <span class="ladder-tool">${esc(item.tool)}</span>
            </div>
            <p class="ladder-note">${esc(item.note)}</p>
          </li>
        `;
      })
      .join("");

    const skillButtonsHtml = stage.skills
      .map(
        (skillId) => `
        <button type="button" class="skill-jump-btn" data-jump-skill="${esc(skillId)}">
          ${esc(skillId)}
        </button>
      `
      )
      .join("");

    panel.innerHTML = `
      <div class="inspector-pane">
        <div>
          <h3 class="stage-detail-title">${esc(stage.num)}. ${esc(stage.title)}</h3>
          <p class="stage-detail-summary">${esc(summary)}</p>
        </div>

        <div>
          <h3 class="sub-heading">${isAgent ? "Execution contract" : "What happens here"}</h3>
          <ul class="plain-list">
            ${steps.map((s) => `<li>${esc(s)}</li>`).join("")}
          </ul>
        </div>

        ${hookTimelineHtml}

        <div class="io-strip">
          <div>
            <span class="io-cell-label">Goes in</span>
            <span class="io-cell-value">${esc(stage.inputs)}</span>
          </div>
          <div>
            <span class="io-cell-label">Comes out</span>
            <span class="io-cell-value">${esc(stage.outputs)}</span>
          </div>
        </div>

        <div class="inspector-nav-row">
          <button type="button" class="step-nav-btn" data-stage-step="-1" ${state.activeStageIndex === 0 ? "disabled" : ""}>
            Previous step
          </button>
          <span class="mono-meta">Stage ${state.activeStageIndex + 1} of ${PIPELINE_STAGES.length}</span>
          <button type="button" class="step-nav-btn" data-stage-step="1" ${state.activeStageIndex === PIPELINE_STAGES.length - 1 ? "disabled" : ""}>
            Next step
          </button>
        </div>
      </div>

      <div class="inspector-pane inspector-pane-right">
        <div>
          <h3 class="sub-heading">Fallback chain and safeguards</h3>
          <ol class="fallback-ladder">${ladderHtml}</ol>
        </div>

        <div>
          <h3 class="sub-heading">Skills used in this stage</h3>
          <div class="skill-link-list">${skillButtonsHtml}</div>
        </div>

        <div>
          <h3 class="sub-heading">Verify or run command</h3>
          <div class="command-bar">
            <code id="stage-cmd-code">${esc(stage.command)}</code>
            <button type="button" class="mini-copy-btn" data-copy-raw="${esc(stage.command)}">Copy</button>
          </div>
        </div>
      </div>
    `;
  }

  function renderInstaller() {
    const box = document.getElementById("one-click-installer");
    if (!box) return;

    const cfg = ONE_CLICK_INSTALLERS[state.activeInstaller] || ONE_CLICK_INSTALLERS.utlyze;
    const isAgent = state.mode === "agent";

    box.innerHTML = `
      <div class="installer-head">
        <div class="installer-title-wrap">
          <h3 class="installer-title">One-Click Terminal Setup</h3>
          <p class="installer-sub">${esc(isAgent ? cfg.agentSub : cfg.humanSub)}</p>
        </div>

        <div class="segmented-switch compact-switch installer-switch" role="tablist" aria-label="One-click installer target">
          <button
            type="button"
            role="tab"
            class="segment-option ${state.activeInstaller === "utlyze" ? "is-active" : ""}"
            aria-selected="${state.activeInstaller === "utlyze"}"
            data-installer-tab="utlyze"
          >
            Utlyze / Creator
          </button>
          <button
            type="button"
            role="tab"
            class="segment-option ${state.activeInstaller === "camille" ? "is-active" : ""}"
            aria-selected="${state.activeInstaller === "camille"}"
            data-installer-tab="camille"
          >
            Camille Munday
          </button>
        </div>
      </div>

      <div class="installer-cmd-bar">
        <code>${esc(cfg.command)}</code>
        <button type="button" class="mini-copy-btn" data-copy-raw="${esc(cfg.command)}">Copy command</button>
      </div>

      <div class="installer-meta-row">
        <a href="${esc(cfg.scriptUrl)}" target="_blank" rel="noopener noreferrer" class="inline-ext-link">
          <span>${esc(cfg.scriptLabel)}</span>${EXT_ARROW_SVG}
        </a>
        <a href="${esc(cfg.extraUrl)}" target="_blank" rel="noopener noreferrer" class="inline-ext-link">
          <span>${esc(cfg.extraLabel)}</span>${EXT_ARROW_SVG}
        </a>
      </div>
    `;
  }

  function renderPlaybook() {
    const panel = document.getElementById("playbook-panel");
    if (!panel) return;

    const pb = PLAYBOOKS[state.activePlaybook];
    const isAgent = state.mode === "agent";

    document.querySelectorAll("[data-playbook-tab]").forEach((btn) => {
      const active = btn.getAttribute("data-playbook-tab") === state.activePlaybook;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", String(active));
    });

    const completedCount = pb.steps.filter((s) => Boolean(state.checkedSteps[s.id])).length;

    const stepsHtml = pb.steps
      .map((step) => {
        const checked = Boolean(state.checkedSteps[step.id]);
        return `
          <li class="checklist-item">
            <label class="checklist-label">
              <input
                type="checkbox"
                class="checklist-checkbox"
                data-check-step="${esc(step.id)}"
                ${checked ? "checked" : ""}
              >
              <span class="checklist-copy">
                <span class="checklist-title">${esc(step.title)}</span>
                <span class="checklist-detail">${esc(step.detail)}</span>
              </span>
            </label>
          </li>
        `;
      })
      .join("");

    const promptsHtml = pb.prompts
      .map(
        (prompt, idx) => `
        <div class="prompt-block">
          <div class="prompt-block-head">
            <span class="mono-meta">${esc(prompt.label)}</span>
            <button type="button" class="mini-copy-btn" data-copy-playbook="${esc(pb.id)}:${idx}">Copy</button>
          </div>
          <pre class="prompt-block-pre">${esc(prompt.code)}</pre>
        </div>
      `
      )
      .join("");

    panel.innerHTML = `
      <div class="playbook-col">
        <div>
          <h3 class="stage-detail-title">${esc(pb.name)}</h3>
          <p class="playbook-rec-line ${pb.isEmber ? "is-ember" : ""}" style="margin-top:0.45rem;">${esc(pb.recommendation)}</p>
          <p class="stage-detail-summary" style="margin-top:0.65rem;">${esc(isAgent ? pb.agentIntro : pb.humanIntro)}</p>
          <div class="division-link-row">
            <a href="${esc(pb.toolUrl)}" target="_blank" rel="noopener noreferrer" class="inline-ext-link">
              <span>${esc(pb.toolLinkLabel)}</span>${EXT_ARROW_SVG}
            </a>
            <a href="${esc(REPO_URL)}" target="_blank" rel="noopener noreferrer" class="inline-ext-link">
              <span>Open GitHub Repository</span>${EXT_ARROW_SVG}
            </a>
          </div>
        </div>

        <div>
          <div class="checklist-header">
            <h3 class="sub-heading" style="margin:0;">Setup checklist</h3>
            <span class="mono-meta">${completedCount} of ${pb.steps.length} done</span>
          </div>
          <ul class="setup-checklist">${stepsHtml}</ul>
        </div>
      </div>

      <div class="playbook-col playbook-col-prompts">
        <h3 class="sub-heading" style="margin:0;">Copy-paste prompts</h3>
        ${promptsHtml}
      </div>
    `;
  }

  function renderCaseStudy() {
    const detailsEl = document.getElementById("case-study-details");
    const screenEl = document.getElementById("phone-screen");
    const noteEl = document.getElementById("phone-caption-note");
    if (!detailsEl || !screenEl) return;

    const div = DIVISIONS[state.activeDivision];
    const activeSlotIdx = state.activeSlotIndex[state.activeDivision] || 0;
    const slot = div.slots[activeSlotIdx] || div.slots[0];
    const isAgent = state.mode === "agent";

    document.querySelectorAll("[data-division]").forEach((btn) => {
      const active = btn.getAttribute("data-division") === state.activeDivision;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", String(active));
    });

    document.querySelectorAll("[data-phone-layer]").forEach((btn) => {
      const active = btn.getAttribute("data-phone-layer") === state.phoneLayer;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", String(active));
    });

    const evidenceHtml = div.evidence
      .map(
        (ev) => `
        <div class="evidence-cell">
          <span class="evidence-figure ${ev.ember ? "is-ember" : ""}">${esc(ev.figure)}</span>
          <span class="evidence-caption">${esc(ev.caption)}</span>
        </div>
      `
      )
      .join("");

    const slotsHtml = div.slots
      .map((s, idx) => {
        const active = idx === activeSlotIdx;
        return `
          <button
            type="button"
            class="slot-option-btn ${active ? "is-active" : ""} ${s.emberSlot ? "is-ember-slot" : ""}"
            data-slot-index="${idx}"
            aria-pressed="${active}"
          >
            <span class="slot-code ${s.emberSlot ? "is-ember" : ""}">${esc(s.code)}</span>
            <span>
              <span class="slot-main-title">${esc(s.title)}</span>
              <span class="slot-main-desc">${esc(s.desc)}</span>
            </span>
            <span class="slot-duration">${esc(s.duration)}</span>
          </button>
        `;
      })
      .join("");

    const guardrails = isAgent ? div.guardrailsAgent : div.guardrailsHuman;

    const divisionLinksHtml = (div.links || [])
      .map(
        (lnk) => `
        <a href="${esc(lnk.url)}" target="_blank" rel="noopener noreferrer" class="inline-ext-link">
          <span>${esc(lnk.label)}</span>${EXT_ARROW_SVG}
        </a>
      `
      )
      .join("");

    detailsEl.innerHTML = `
      <div>
        <h3 class="division-title">${esc(div.title)}</h3>
        <p class="division-summary">${esc(isAgent ? div.agentSummary : div.humanSummary)}</p>
        <div class="division-link-row">${divisionLinksHtml}</div>
      </div>

      <div class="evidence-ledger">${evidenceHtml}</div>

      <div>
        <h3 class="sub-heading">${div.id === "utlyze" ? "Five daily formats (click one to preview on phone)" : "Five staggered MST slots (click one to preview on phone)"}</h3>
        <div class="slot-selector-list">${slotsHtml}</div>
      </div>

      <div class="guardrail-strip">
        <h3 class="sub-heading">${isAgent ? "Technical guardrails enforced in QA" : "Built-in rules that protect this brand"}</h3>
        <ul class="plain-list">
          ${guardrails.map((g) => `<li>${esc(g)}</li>`).join("")}
        </ul>
      </div>
    `;

      const safeZoneOverlayHtml =
      state.phoneLayer === "safezone"
        ? `
          <div class="safezone-overlay" aria-label="Universal 9:16 safe zones overlay">
            <div class="sz-top"><span class="sz-label">Top UI clear: y &lt; 288px</span></div>
            <div class="sz-right"><span class="sz-label">Right 192px</span></div>
            <div class="sz-safe-box"><span class="sz-label">Safe Box: 808x960</span></div>
            <div class="sz-ig-square"></div>
            <div class="sz-bottom">
              <span class="sz-label">Bottom UI clear: 672px</span>
              <span class="sz-label">Dotted box: IG 1:1 cover center</span>
            </div>
          </div>
        `
        : "";

    if (div.id === "utlyze") {
      const isCover = state.phoneLayer === "cover";
      screenEl.innerHTML = `
        <div class="mock-utlyze">
          <div class="mock-top-meta">
            <span class="mock-pillar-badge ${esc(slot.badgeClass)}">${esc(slot.badgeText)}</span>
            <span class="mock-series-num">${esc(slot.series)}</span>
          </div>

          <div class="mock-screen-zone">
            <div class="mock-redact-bar">Tabs &amp; bookmarks auto-masked</div>
            <div class="mock-redact-notif">Alerts blurred</div>

            <div class="mock-receipt-content">
              <span class="mock-receipt-label">${esc(slot.receiptLabel)}</span>
              <p class="mock-thesis-serif">
                ${esc(slot.thesisBefore)}<span class="${esc(slot.thesisAccentClass)}">${esc(slot.thesisAccent)}</span>
              </p>

              <div class="mock-receipt-card">
                <span class="mock-receipt-value ${slot.receiptValueEmber ? "is-ember" : ""}">${esc(slot.receiptValue)}</span>
                <span class="mock-receipt-source">${esc(slot.receiptSource)}</span>
              </div>

              ${isCover ? `<div class="mock-cover-save-line">${esc(slot.saveLine)} -></div>` : ""}
            </div>
          </div>

          ${
            !isCover
              ? `
            <div class="mock-caption-seam">
              ${esc(slot.captionLead)} <span class="mock-caption-active">${esc(slot.captionActive)}</span>
            </div>
          `
              : ""
          }

          <div class="mock-face-zone">
            <div class="mock-face-silhouette" aria-hidden="true"></div>
            <span class="mock-face-meta">
              ${isCover ? "Saved Grid Cover (1080x1080 center safe)" : "Separate 4K .cap camera track | -14 LUFS voice"}
            </span>
          </div>

          ${safeZoneOverlayHtml}
        </div>
      `;
      if (noteEl) {
        noteEl.textContent =
          state.phoneLayer === "safezone"
            ? "Blue box marks universal 808x960 safe area across TikTok, Reels, and Shorts. Dotted center shows Instagram 1:1 cover crop."
            : state.phoneLayer === "cover"
            ? "Saveable cover mode: pillar badge + series number + Newsreader Italic thesis stay readable in a 40-video Saved grid."
            : "Utlyze Receipts 9:16 frame: redacted 4K screen zone on top, Atkinson 800 kinetic caption on the seam, separate face track below.";
      }
    } else {
      const isCover = state.phoneLayer === "cover";
      const showSticker = slot.hasCommentSticker;
      screenEl.innerHTML = `
        <div class="mock-camille">
          <div class="mock-camille-window-light" aria-hidden="true"></div>

          <div class="mock-camille-safe-stage">
            <div class="mock-camille-upper">
              ${
                showSticker
                  ? `
                <div class="mock-comment-sticker">
                  <div class="mock-comment-head">
                    <span class="mock-comment-avatar" aria-hidden="true"></span>
                    <span>Replying to ${esc(slot.commentUser)}</span>
                  </div>
                  <p class="mock-comment-body">${esc(slot.commentText)}</p>
                </div>
              `
                  : ""
              }
              <p class="mock-camille-serif">${esc(slot.serifHook)}</p>
            </div>

            <div class="mock-camille-lower">
              ${!isCover ? `<p class="mock-camille-sub">${esc(slot.subLine)}</p>` : ""}
              <span class="mock-camille-audio-note">
                ${isCover ? "Frame-0 cover | Warm drop-shadow" : esc(slot.audioBadge)}
              </span>
            </div>
          </div>

          ${safeZoneOverlayHtml}
        </div>
      `;
      if (noteEl) {
        noteEl.textContent =
          state.phoneLayer === "safezone"
            ? "Hook serif sits cleanly at y=14%-24% above her forehead and clear of TikTok top bars, right buttons, and bottom captions."
            : state.phoneLayer === "cover"
            ? "Frame-0 searchable serif title baked on frame 0 so profile grid viewers immediately spot the story."
            : "Camille Anti-Aesthetic MomTok frame: warm sunlit room, 3-layer soft drop-shadow serif contrast, zero dark boxes or fake AI B-roll.";
      }
    }
  }

  function renderStack() {
    const grid = document.getElementById("stack-grid");
    const countLabel = document.getElementById("stack-count-label");
    if (!grid) return;

    const query = state.stackQuery.trim().toLowerCase();
    const isAgent = state.mode === "agent";

    document.querySelectorAll("[data-stack-filter]").forEach((btn) => {
      const active = btn.getAttribute("data-stack-filter") === state.stackFilter;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", String(active));
    });

    const filtered = STACK_ITEMS.filter((item) => {
      const matchesCat = state.stackFilter === "all" || item.category === state.stackFilter;
      if (!matchesCat) return false;
      if (!query) return true;
      const haystack = `${item.name} ${item.kind} ${item.humanDesc} ${item.agentSpec}`.toLowerCase();
      return haystack.includes(query);
    });

    if (countLabel) {
      countLabel.textContent = `Showing ${filtered.length} of ${STACK_ITEMS.length} skills and software tools`;
    }

    if (filtered.length === 0) {
      grid.innerHTML = `
        <div class="stack-empty-state">
          No matching skills or tools for "${esc(state.stackQuery)}". Clear the search box to see all ${STACK_ITEMS.length} items.
        </div>
      `;
      return;
    }

    grid.innerHTML = filtered
      .map((item) => {
        const kindCls =
          item.kindTone === "fallback"
            ? "is-fallback"
            : item.kindTone === "software"
            ? "is-software"
            : "";
        const highlighted = state.highlightedStackId === item.id;
        const linksHtml = (item.links || [])
          .map(
            (lnk) => `
            <a href="${esc(lnk.url)}" target="_blank" rel="noopener noreferrer" class="inline-ext-link">
              <span>${esc(lnk.label)}</span>${EXT_ARROW_SVG}
            </a>
          `
          )
          .join("");
        return `
          <article class="stack-item ${highlighted ? "is-highlighted" : ""}" id="stack-item-${esc(item.id)}">
            <div class="stack-item-head">
              <h3 class="stack-item-name">${esc(item.name)}</h3>
              <span class="stack-item-kind ${kindCls}">${esc(item.kind)}</span>
            </div>
            <p class="stack-item-desc">${esc(item.humanDesc)}</p>
            ${isAgent ? `<p class="stack-item-tech">${esc(item.agentSpec)}</p>` : ""}
            <div class="stack-item-links">${linksHtml}</div>
          </article>
        `;
      })
      .join("");
  }

  function renderFunnelTable() {
    const tbody = document.getElementById("funnel-table-body");
    if (!tbody) return;
    const isAgent = state.mode === "agent";

    tbody.innerHTML = FUNNEL_CHANNELS.map(
      (row) => `
      <tr>
        <td>
          <span class="funnel-channel-name">${esc(row.channel)}</span>
          <span class="mono-meta">${esc(row.role)}</span>
        </td>
        <td class="${isAgent ? "funnel-spec-mono" : ""}">${esc(isAgent ? row.agentSpec : row.humanSpec)}</td>
        <td class="${isAgent ? "funnel-spec-mono" : ""}">${esc(isAgent ? row.agentCaptions : row.humanCaptions)}</td>
        <td>${esc(isAgent ? row.agentFunnel : row.humanFunnel)}</td>
      </tr>
    `
    ).join("");
  }

  function renderAll() {
    renderModeCopy();
    renderStageRail();
    renderPipelineInspector();
    renderInstaller();
    renderPlaybook();
    renderCaseStudy();
    renderStack();
    renderFunnelTable();
  }

  /* ------------------------------------------------------------------------
     5. Event Wiring & Observers (No Scroll Listeners)
     ------------------------------------------------------------------------ */

  function initObservers() {
    const header = document.getElementById("site-header");
    const sentinel = document.getElementById("top-sentinel");
    if (header && sentinel && "IntersectionObserver" in window) {
      const headerObs = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            header.classList.toggle("is-scrolled", !entry.isIntersecting);
          });
        },
        { threshold: 0 }
      );
      headerObs.observe(sentinel);
    }

    const revealSections = document.querySelectorAll(".reveal-section");
    const prefersReduced =
      window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    if (prefersReduced || !("IntersectionObserver" in window)) {
      revealSections.forEach((el) => el.classList.add("is-visible"));
      return;
    }

    document.documentElement.classList.add("js-ready");
    const revealObs = new IntersectionObserver(
      (entries, observer) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            observer.unobserve(entry.target);
          }
        });
      },
      { rootMargin: "0px 0px -60px 0px", threshold: 0.05 }
    );

    revealSections.forEach((el) => revealObs.observe(el));
  }

  function initEvents() {
    /* Populate bootstrap prompt code well */
    const promptPre = document.getElementById("bootstrap-prompt-code");
    if (promptPre) promptPre.textContent = AGENT_BOOTSTRAP_PROMPT;

    /* Copy Agent Bootstrap Prompt CTA */
    const copyBootstrapBtn = document.getElementById("copy-bootstrap-btn");
    if (copyBootstrapBtn) {
      copyBootstrapBtn.addEventListener("click", () => {
        copyText(AGENT_BOOTSTRAP_PROMPT, copyBootstrapBtn, "Agent Bootstrap Prompt copied");
      });
    }

    /* Toggle Bootstrap Prompt Preview Drawer */
    const togglePreviewBtn = document.getElementById("toggle-bootstrap-preview");
    const previewPanel = document.getElementById("bootstrap-preview-panel");
    const togglePreviewText = document.getElementById("bootstrap-toggle-text");
    if (togglePreviewBtn && previewPanel) {
      togglePreviewBtn.addEventListener("click", () => {
        const expanded = togglePreviewBtn.getAttribute("aria-expanded") === "true";
        togglePreviewBtn.setAttribute("aria-expanded", String(!expanded));
        previewPanel.hidden = expanded;
        if (togglePreviewText) {
          togglePreviewText.textContent = expanded
            ? "Read the full Agent Bootstrap Prompt"
            : "Hide the Agent Bootstrap Prompt";
        }
      });
    }

    /* Mobile navigation drawer toggle */
    const mobileToggle = document.getElementById("mobile-menu-toggle");
    const mobileDrawer = document.getElementById("mobile-nav-drawer");
    if (mobileToggle && mobileDrawer) {
      mobileToggle.addEventListener("click", () => {
        const expanded = mobileToggle.getAttribute("aria-expanded") === "true";
        mobileToggle.setAttribute("aria-expanded", String(!expanded));
        mobileDrawer.hidden = expanded;
      });

      mobileDrawer.querySelectorAll("a").forEach((link) => {
        link.addEventListener("click", () => {
          mobileToggle.setAttribute("aria-expanded", "false");
          mobileDrawer.hidden = true;
        });
      });
    }

    /* Global delegated click handler for dynamic interactive controls */
    document.addEventListener("click", (event) => {
      const target = event.target;
      if (!(target instanceof Element)) return;

      /* Mode toggle */
      const modeBtn = target.closest("[data-mode-btn]");
      if (modeBtn) {
        const nextMode = modeBtn.getAttribute("data-mode-btn");
        if (nextMode && nextMode !== state.mode) {
          state.mode = nextMode;
          renderAll();
        }
        return;
      }

      /* Stage tab click */
      const stageBtn = target.closest("[data-stage-index]");
      if (stageBtn) {
        const idx = Number(stageBtn.getAttribute("data-stage-index"));
        if (!Number.isNaN(idx) && idx !== state.activeStageIndex) {
          state.activeStageIndex = idx;
          renderStageRail();
          renderPipelineInspector();
        }
        return;
      }

      /* Stage Prev / Next step buttons */
      const stepBtn = target.closest("[data-stage-step]");
      if (stepBtn) {
        const delta = Number(stepBtn.getAttribute("data-stage-step"));
        const next = Math.max(0, Math.min(PIPELINE_STAGES.length - 1, state.activeStageIndex + delta));
        if (next !== state.activeStageIndex) {
          state.activeStageIndex = next;
          renderStageRail();
          renderPipelineInspector();
        }
        return;
      }

      /* Jump from stage skill pill to Stack Explorer */
      const jumpSkill = target.closest("[data-jump-skill]");
      if (jumpSkill) {
        const skillId = jumpSkill.getAttribute("data-jump-skill");
        state.stackFilter = "all";
        state.stackQuery = "";
        state.highlightedStackId = skillId;
        const searchInput = document.getElementById("stack-search-input");
        if (searchInput) searchInput.value = "";
        renderStack();
        const itemEl = document.getElementById(`stack-item-${skillId}`);
        if (itemEl) {
          itemEl.scrollIntoView({ behavior: "smooth", block: "center" });
          setTimeout(() => {
            state.highlightedStackId = null;
            renderStack();
          }, 2400);
        }
        return;
      }

      /* One-click installer tab click */
      const instBtn = target.closest("[data-installer-tab]");
      if (instBtn) {
        const nextInst = instBtn.getAttribute("data-installer-tab");
        if (nextInst && nextInst !== state.activeInstaller) {
          state.activeInstaller = nextInst;
          renderInstaller();
        }
        return;
      }

      /* Playbook tab click */
      const pbBtn = target.closest("[data-playbook-tab]");
      if (pbBtn) {
        const nextPb = pbBtn.getAttribute("data-playbook-tab");
        if (nextPb && nextPb !== state.activePlaybook) {
          state.activePlaybook = nextPb;
          renderPlaybook();
        }
        return;
      }

      /* Division toggle click */
      const divBtn = target.closest("[data-division]");
      if (divBtn) {
        const nextDiv = divBtn.getAttribute("data-division");
        if (nextDiv && nextDiv !== state.activeDivision) {
          state.activeDivision = nextDiv;
          renderCaseStudy();
        }
        return;
      }

      /* Division slot selector click */
      const slotBtn = target.closest("[data-slot-index]");
      if (slotBtn) {
        const idx = Number(slotBtn.getAttribute("data-slot-index"));
        if (!Number.isNaN(idx)) {
          state.activeSlotIndex[state.activeDivision] = idx;
          renderCaseStudy();
        }
        return;
      }

      /* Phone layer toggle (Hook / Cover / Safe Zones) */
      const layerBtn = target.closest("[data-phone-layer]");
      if (layerBtn) {
        const nextLayer = layerBtn.getAttribute("data-phone-layer");
        if (nextLayer && nextLayer !== state.phoneLayer) {
          state.phoneLayer = nextLayer;
          renderCaseStudy();
        }
        return;
      }

      /* Stack filter button */
      const filterBtn = target.closest("[data-stack-filter]");
      if (filterBtn) {
        const nextFilter = filterBtn.getAttribute("data-stack-filter");
        if (nextFilter && nextFilter !== state.stackFilter) {
          state.stackFilter = nextFilter;
          renderStack();
        }
        return;
      }

      /* Copy buttons */
      const copyTargetBtn = target.closest("[data-copy-target]");
      if (copyTargetBtn) {
        const el = document.getElementById(copyTargetBtn.getAttribute("data-copy-target"));
        if (el) copyText(el.textContent || "", copyTargetBtn, "Prompt copied to clipboard");
        return;
      }

      const copyRawBtn = target.closest("[data-copy-raw]");
      if (copyRawBtn) {
        copyText(copyRawBtn.getAttribute("data-copy-raw") || "", copyRawBtn, "Command copied");
        return;
      }

      const copyPbBtn = target.closest("[data-copy-playbook]");
      if (copyPbBtn) {
        const [pbId, pIdx] = (copyPbBtn.getAttribute("data-copy-playbook") || "").split(":");
        const pb = PLAYBOOKS[pbId];
        const promptObj = pb && pb.prompts[Number(pIdx)];
        if (promptObj) {
          copyText(promptObj.code, copyPbBtn, `${pb.name} prompt copied`);
        }
      }
    });

    /* Playbook checkbox persistence */
    document.addEventListener("change", (event) => {
      const target = event.target;
      if (!(target instanceof HTMLInputElement)) return;
      const stepId = target.getAttribute("data-check-step");
      if (stepId) {
        state.checkedSteps[stepId] = target.checked;
        saveCheckedSteps();
        renderPlaybook();
      }
    });

    /* Stack Explorer live search */
    const stackSearch = document.getElementById("stack-search-input");
    if (stackSearch) {
      stackSearch.addEventListener("input", () => {
        state.stackQuery = stackSearch.value;
        state.highlightedStackId = null;
        renderStack();
      });
    }
  }

  /* ------------------------------------------------------------------------
     6. Boot
     ------------------------------------------------------------------------ */

  document.addEventListener("DOMContentLoaded", () => {
    renderAll();
    initEvents();
    initObservers();
  });
})();
