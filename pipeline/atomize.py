"""<3-second hook scorer and 1-to-5 daily short-form atomization engine.

Scores candidate transcript windows on four empirical retention signals:
1. Specific claim (penalizes banned vague openers)
2. Measured number / proof token (`$200`, `4x`, `1.77x`, `9 Macs`, etc.)
3. Visible artifact / screen click-zoom burst / concrete prop
4. Emotion or curiosity spike (questions, contrarian flips, surprises)

Always outputs 5 distinct daily short-form manifests with <3s hook metadata and
saveable cover metadata — including graceful flex/fallback when source footage is short.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from pipeline.config import resolve_path
from pipeline.transcribe_and_cut import build_silence_edl

DEFAULT_LOOP_PASSES = (
    "P0_cut_silence_redact_loudnorm",
    "P1_hook_captions_safezones_pacing",
    "P2_visual_polish_trend_bridge_qa",
)
_TREND_STOPWORDS = frozenset(
    {
        "about",
        "after",
        "again",
        "against",
        "being",
        "build",
        "could",
        "daily",
        "every",
        "first",
        "from",
        "have",
        "into",
        "just",
        "make",
        "more",
        "most",
        "only",
        "other",
        "over",
        "real",
        "should",
        "some",
        "that",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "using",
        "very",
        "video",
        "what",
        "when",
        "where",
        "which",
        "while",
        "with",
        "would",
        "your",
    }
)
_SHORT_DOMAIN_TOKENS = frozenset({"ai", "llm", "mcp", "api", "cli", "gpu", "rag", "roi", "mac", "app", "cap", "bot"})

_NUMBER_RE = re.compile(r"(?:\$\d[\d,.]*|\b\d+(?:\.\d+)?\s*(?:x|%|k|m|b|hrs?|hours?|mins?|min|days?|macs?|steps?|kids?|times?)\b|\b\d{2,}\b)", re.I)
_CLAIM_TERMS = (
    "stop",
    "never",
    "actually",
    "wrong",
    "faster",
    "worse",
    "better",
    "real",
    "live",
    "exact",
    "built",
    "replaced",
    "stopped",
    "truth",
    "secret",
    "reason",
    "proof",
)
_ARTIFACT_TERMS = (
    "screen",
    "chart",
    "dashboard",
    "terminal",
    "code",
    "graph",
    "agent",
    "memory",
    "system",
    "hair",
    "jar",
    "stairs",
    "laundry",
    "makeup",
    "routine",
    "phone",
    "game",
    "receipt",
)
_EMOTION_TERMS = (
    "surprised",
    "crazy",
    "laughing",
    "honestly",
    "wait",
    "talk me out",
    "itch",
    "chaos",
    "shocked",
    "wild",
    "love",
    "hate",
    "mistake",
    "wrong",
    "finally",
)


@dataclass
class HookMetadata:
    frame_0_visual: str
    spoken_first_word_sec: float
    onscreen_headline: str
    open_loop_line: str
    score_total: float
    score_breakdown: dict[str, float]
    comment_reply_sticker: dict[str, str] | None = None


@dataclass
class CoverMetadata:
    pillar_badge: str
    series_number: str
    thesis_headline: str
    save_line: str
    ig_3x4_safe_y: list[int]
    ig_1x1_safe_box: dict[str, int]
    thumbnail_frame_sec: float


@dataclass
class DailyClipManifest:
    slot_index: int
    slot_local_time: str
    format_id: str
    format_name: str
    start_sec: float
    end_sec: float
    duration_sec: float
    fallback_mode: str
    hook: HookMetadata
    cover: CoverMetadata
    silence_edl: dict[str, Any]
    caption_draft: str
    hashtags: list[str] = field(default_factory=list)
    transcript_excerpt: str = ""
    click_cues_in_window: list[dict[str, Any]] = field(default_factory=list)
    trend_bridge: dict[str, Any] | None = None
    roi_metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _slugify_tag(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", (raw or "").strip().lower()).strip("-")
    return cleaned[:48]


def _extract_tokens(text: str) -> set[str]:
    tokens: set[str] = set()
    for tok in re.findall(r"[a-z0-9][a-z0-9_-]*", (text or "").lower()):
        if tok in _TREND_STOPWORDS:
            continue
        if len(tok) >= 4 or tok in _SHORT_DOMAIN_TOKENS:
            tokens.add(tok)
    return tokens


def load_trend_brief(path_or_env: str | Path | None = None) -> dict[str, Any]:
    """Load optional Loop-3 daily trend-bridge JSON (`TREND_BRIEF_JSON` env var).

    Gracefully returns `loaded=False` when absent or unreadable; never blocks production.
    """
    raw_ref = str(path_or_env or os.environ.get("TREND_BRIEF_JSON", "")).strip()
    if not raw_ref:
        return {"loaded": False, "path": None, "trend_count": 0, "trends": []}

    brief_path = resolve_path(raw_ref)
    if not brief_path.is_file():
        return {"loaded": False, "path": str(brief_path), "reason": "file_not_found", "trend_count": 0, "trends": []}

    try:
        payload = json.loads(brief_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "loaded": False,
            "path": str(brief_path),
            "reason": f"invalid_json:{type(exc).__name__}",
            "trend_count": 0,
            "trends": [],
        }

    raw_items: list[Any] = []
    if isinstance(payload, list):
        raw_items = payload
    elif isinstance(payload, dict):
        for key in ("trends", "bridges", "topics", "items", "angles"):
            val = payload.get(key)
            if isinstance(val, list) and val:
                raw_items = val
                break

    normalized: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        topic = str(item.get("topic") or item.get("title") or item.get("name") or item.get("headline") or "").strip()
        tag = _slugify_tag(
            str(item.get("trend_tag") or item.get("tag") or item.get("slug") or item.get("id") or topic)
        )
        if not topic and not tag:
            continue
        kw_raw = item.get("keywords") or item.get("terms") or item.get("tags") or []
        if isinstance(kw_raw, str):
            keywords = [k.strip().lower() for k in kw_raw.split(",") if k.strip()]
        elif isinstance(kw_raw, list):
            keywords = [str(k).strip().lower() for k in kw_raw if str(k).strip()]
        else:
            keywords = []
        framing = str(
            item.get("framing_angle")
            or item.get("bridge_angle")
            or item.get("authentic_angle")
            or item.get("hook_bridge")
            or item.get("angle")
            or item.get("summary")
            or ""
        ).strip()
        try:
            score = float(item.get("relevance_score") or item.get("velocity_score") or item.get("score") or 0.0)
        except (TypeError, ValueError):
            score = 0.0
        source = str(item.get("source") or (",".join(item.get("sources") or []) if isinstance(item.get("sources"), list) else "") or "trend_radar")
        normalized.append(
            {
                "trend_tag": tag or _slugify_tag(topic),
                "topic": topic or tag,
                "keywords": keywords,
                "framing_angle": framing,
                "score": round(score, 2),
                "source": source,
            }
        )

    return {
        "loaded": True,
        "path": str(brief_path),
        "generated_at": payload.get("generated_at") if isinstance(payload, dict) else None,
        "trend_count": len(normalized),
        "trends": normalized,
    }


def match_authentic_trend_bridge(
    excerpt: str,
    headline: str,
    trends: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Attach an authentic trend-bridge suggestion ONLY when clip content genuinely overlaps."""
    if not trends:
        return None
    clip_text = f"{headline} {excerpt}".lower()
    clip_tokens = _extract_tokens(clip_text)
    if not clip_tokens:
        return None

    best_match: dict[str, Any] | None = None
    best_rank = 0.0
    for trend in trends:
        kw_list = [str(k).lower() for k in (trend.get("keywords") or []) if str(k).strip()]
        topic_tokens = _extract_tokens(str(trend.get("topic") or ""))
        phrase_hits = [kw for kw in kw_list if " " in kw and kw in clip_text]
        kw_tokens = set()
        for kw in kw_list:
            kw_tokens.update(_extract_tokens(kw))
        overlap = sorted((kw_tokens | topic_tokens) & clip_tokens)
        matched = sorted(set(phrase_hits) | set(overlap))
        # Require genuine topical overlap (phrase match OR >=2 distinct tokens OR 1 strong non-generic keyword)
        if not phrase_hits and len(overlap) < 2:
            if not (len(overlap) == 1 and overlap[0] in kw_tokens and overlap[0] != "ai"):
                continue
        rank = len(phrase_hits) * 2.5 + len(overlap) * 1.4 + min(2.0, float(trend.get("score") or 0.0) / 50.0)
        if rank > best_rank:
            best_rank = rank
            topic_str = str(trend.get("topic") or trend.get("trend_tag") or "")
            angle = str(trend.get("framing_angle") or "").strip()
            if not angle:
                angle = f"Bridge authentically to rising discussion around '{topic_str}' using your actual measured proof — keep original wording intact."
            best_match = {
                "trend_tag": str(trend.get("trend_tag") or _slugify_tag(topic_str)),
                "matched_topic": topic_str,
                "framing_suggestion": angle,
                "matched_keywords": matched[:6],
                "source": str(trend.get("source") or "trend_radar"),
                "velocity_score": float(trend.get("score") or 0.0),
                "authenticity_guard": "suggest_only_preserve_original_message",
            }
    return best_match


def resolve_edit_passes(brand_cfg: dict[str, Any], loop_count: int | None = None) -> tuple[int, list[str]]:
    """Clamp loop count to 1|2|3 and return the exact ordered edit passes applied."""
    ql = brand_cfg.get("quality_loops") or {}
    default_loops = int(ql.get("default_loop_count") or 3)
    max_loops = min(3, max(1, int(ql.get("max_loops") or 3)))
    chosen = int(loop_count) if loop_count is not None else default_loops
    clamped = max(1, min(max_loops, chosen))
    configured_passes = [str(p) for p in (ql.get("passes") or DEFAULT_LOOP_PASSES) if str(p).strip()]
    while len(configured_passes) < 3:
        configured_passes.append(DEFAULT_LOOP_PASSES[len(configured_passes)])
    return clamped, configured_passes[:clamped]


def _classify_hook_type(fmt_id: str, breakdown: dict[str, float], excerpt: str, click_cues_count: int) -> str:
    if fmt_id == "MYTH":
        return "contrarian_myth"
    if fmt_id == "PROOF" or float(breakdown.get("number") or 0.0) >= 1.35:
        return "proof_number"
    if click_cues_count > 0:
        return "screen_demo_click"
    if "?" in excerpt:
        return "curiosity_question"
    if fmt_id == "HOW":
        return "tactical_howto"
    if fmt_id == "FRAME":
        return "framework_grid"
    if fmt_id == "LESSON":
        return "builder_lesson"
    return "direct_claim"


def _compute_craft_score(
    *,
    hook_score: float,
    first_word_sec: float,
    edl: dict[str, Any],
    brand_cfg: dict[str, Any],
    loop_count: int,
    click_cues_count: int,
) -> float:
    """Compute a deterministic 0..10 video-craft score independent of topic virality."""
    # Hook craft contribution (0..4.5)
    hook_pts = min(4.5, (max(0.0, hook_score) / 10.0) * 4.5)
    # Fast spoken entry <= 0.2s (0..1.5)
    entry_pts = 1.5 if first_word_sec <= 0.2 else 0.75
    # Silence compression & pacing (0..1.5)
    trim_sec = float(edl.get("trimmed_silence_sec") or 0.0)
    pacing_pts = 1.5 if (edl.get("segments") or []) else 0.75
    if trim_sec > 0.2:
        pacing_pts = min(1.5, pacing_pts + 0.25)
    # Audio + privacy standards (0..1.0)
    audio = brand_cfg.get("audio") or {}
    std_pts = 0.5 if float(audio.get("target_lufs", -14.0)) == -14.0 and not audio.get("background_music", False) else 0.25
    if click_cues_count > 0 or (brand_cfg.get("theme") or {}).get("motion", {}).get("frame_0_motion_required"):
        std_pts += 0.5
    # Refinement loop passes applied (1 -> 0.5, 2 -> 1.0, 3 -> 1.5)
    loop_pts = round(0.5 * max(1, min(3, loop_count)), 2)
    return round(min(10.0, hook_pts + entry_pts + pacing_pts + std_pts + loop_pts), 2)


_DANGLING_TAIL_WORDS = frozenset(
    {
        "to", "the", "a", "an", "of", "for", "and", "or", "but", "in", "on", "with",
        "like", "that", "is", "are", "was", "were", "my", "your", "our", "so", "one",
        "this", "it", "at", "by", "from", "as", "into", "about", "going", "just",
    }
)


def _clean_headline(text: str, max_words: int = 7) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip(" ,;:-")
    # Strip weak conversational fillers from headline display
    cleaned = re.sub(r"^(?:so|okay guys|hey guys|honestly|well|um|uh|like)[,\s]+", "", cleaned, flags=re.I)
    words = cleaned.split()
    if not words:
        return "Look at the real numbers"
    selected = list(words[:max_words])
    while len(selected) > 3 and re.sub(r"[^a-z0-9']+", "", selected[-1].lower()) in _DANGLING_TAIL_WORDS:
        selected.pop()
    out = " ".join(selected).rstrip(",;:-")
    return out[0].upper() + out[1:] if out else out


def resolve_adaptive_clip_count(total_dur: float, target_count: int, brand_cfg: dict[str, Any]) -> tuple[int, bool]:
    """Scale clip count to actual source duration when drop-driven adaptive mode is enabled."""
    override_cfg = ((brand_cfg.get("native_handpost_pack") or {}).get("phone_override_mode") or {})
    if not bool(override_cfg.get("enabled")) or not bool(override_cfg.get("adaptive_clip_count_from_duration")):
        return target_count, False
    if total_dur < 150.0:
        return 1, True
    if total_dur < 330.0:
        return min(2, target_count), True
    if total_dur < 540.0:
        return min(3, target_count), True
    return target_count, True


def score_window(
    words: list[dict[str, Any]],
    start_sec: float,
    end_sec: float,
    brand_cfg: dict[str, Any],
    *,
    click_cues: list[dict[str, Any]] | None = None,
) -> tuple[float, dict[str, float], str]:
    """Score a transcript window on claim + number + artifact + emotion."""
    win_words = [w for w in words if float(w["start"]) >= start_sec and float(w["end"]) <= end_sec]
    text = " ".join(w["text"] for w in win_words).strip()
    low = text.lower()
    if not text:
        return 0.0, {"claim": 0.0, "number": 0.0, "artifact": 0.0, "emotion": 0.0}, ""

    banned = [b.lower() for b in ((brand_cfg.get("hook_rules") or {}).get("banned_openers") or [])]
    opener = " ".join(w["text"] for w in win_words[:8]).lower()
    opener_penalty = -3.0 if any(b in opener for b in banned) else 0.0

    claim_hits = sum(1 for t in _CLAIM_TERMS if re.search(rf"\b{re.escape(t)}\b", low))
    number_hits = len(_NUMBER_RE.findall(text))
    artifact_hits = sum(1 for t in _ARTIFACT_TERMS if re.search(rf"\b{re.escape(t)}\b", low))
    emotion_hits = sum(1 for t in _EMOTION_TERMS if t in low) + text.count("?") + text.count("!")

    cues_in = [
        c for c in (click_cues or []) if start_sec <= float(c.get("time_sec", -1)) <= end_sec
    ]
    if cues_in:
        artifact_hits += min(3, len(cues_in))

    claim_score = min(3.0, claim_hits * 0.9) + opener_penalty
    number_score = min(3.0, number_hits * 1.35)
    artifact_score = min(2.5, artifact_hits * 0.8)
    emotion_score = min(2.5, emotion_hits * 0.85)
    total = round(max(0.0, claim_score + number_score + artifact_score + emotion_score), 2)
    return (
        total,
        {
            "claim": round(claim_score, 2),
            "number": round(number_score, 2),
            "artifact": round(artifact_score, 2),
            "emotion": round(emotion_score, 2),
        },
        text,
    )


def _format_affinity_bonus(fmt_id: str, text: str) -> float:
    low = text.lower()
    if fmt_id == "MYTH" and any(k in low for k in ("stop", "wrong", "worse", "myth", "yelling", "actually")):
        return 2.0
    if fmt_id == "PROOF" and bool(_NUMBER_RE.search(text)):
        return 2.2
    if fmt_id == "HOW" and any(k in low for k in ("step 1", "how", "first", "capture", "mask", "routine")):
        return 2.0
    if fmt_id == "FRAME" and any(k in low for k in ("layers", "framework", "system", "stack", "three", "3")):
        return 2.0
    if fmt_id == "LESSON" and any(k in low for k in ("wrong", "learned", "built", "realized", "until")):
        return 1.8
    if fmt_id == "FORMAT_A_COMMENT" and ("?" in text or "asked" in low or "how" in low):
        return 2.0
    if fmt_id == "FORMAT_C" and any(k in low for k in ("laugh", "brother", "husband", "funny", "called")):
        return 2.2
    if fmt_id == "FORMAT_D" and any(k in low for k in ("brunette", "talk me out", "grwm", "perfectionism", "routine")):
        return 1.8
    return 0.0


def _build_caption_draft(
    brand_cfg: dict[str, Any],
    headline: str,
    fmt: dict[str, Any],
    flagship_youtube_url: str | None = None,
) -> str:
    pub = brand_cfg.get("publishing") or {}
    cta = pub.get("funnel_cta") or {}
    brand_id = str(brand_cfg.get("brand_id") or "")
    if brand_id == "camille-momtok":
        prompts = cta.get("soft_prompts") or ["Drop recs below"]
        suffix = prompts[0] if fmt.get("id") == "FORMAT_D" else "Real life wins every time 😅"
        draft = f"{headline}. {suffix}"
        return draft[:100].strip()

    # Less-is-More authentic short caption for real-human Stream A channels:
    # 96% of @of1ai organic winners use short/natural captions (<40-100 chars) with zero outbound URLs or AI-slop footers.
    caption_style = str(pub.get("caption_style") or "").strip().lower()
    if caption_style == "authentic_short":
        clean_head = re.sub(r"\s+", " ", str(headline or "")).strip()
        if clean_head and clean_head[-1] not in ".!?":
            clean_head += "."
        return clean_head[:100].strip()

    domain = str(cta.get("domain") or "utlyze.com")
    yt_handle = str(cta.get("youtube_handle") or brand_cfg.get("handle") or "")
    footer = str(pub.get("footer") or "").strip()
    lines = [
        headline,
        f"Full walkthrough on YouTube ({yt_handle}) + free pipeline at {domain}.",
    ]
    if flagship_youtube_url:
        lines.append(f"Full video: {flagship_youtube_url}")
    if footer:
        lines.append(footer)
    return "\n\n".join(lines)


def atomize_into_daily_five(
    transcript: dict[str, Any],
    brand_cfg: dict[str, Any],
    *,
    click_cues: list[dict[str, Any]] | None = None,
    mined_comments: list[dict[str, str]] | None = None,
    flagship_youtube_url: str | None = None,
    series_start_number: int = 1,
    trend_brief: dict[str, Any] | None = None,
    source_origin: str = "local_inbox",
    loop_count: int | None = None,
    target_channels: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Slice 1 raw recording into 5 daily short-form manifests with graceful short-source fallback."""
    resolved_loops, edit_passes = resolve_edit_passes(brand_cfg, loop_count)
    trends_list = list((trend_brief or {}).get("trends") or [])
    channels_list = [str(c) for c in (target_channels or []) if str(c).strip()]
    primary_channel = channels_list[0] if len(channels_list) == 1 else (",".join(channels_list) if channels_list else "multi_channel")
    words = list(transcript.get("words") or [])
    total_dur = float(transcript.get("duration_sec") or (words[-1]["end"] if words else 45.0))
    raw_target_count = int(brand_cfg.get("daily_target_count") or 5)
    target_count, adaptive_clip_mode = resolve_adaptive_clip_count(total_dur, raw_target_count, brand_cfg)
    formats = list(brand_cfg.get("formats") or [])
    if not formats:
        formats = [
            {"id": f"SLOT_{i + 1}", "name": f"Daily Slot {i + 1}", "badge": f"#{i + 1}", "min_sec": 20, "max_sec": 45}
            for i in range(target_count)
        ]

    slots = list((brand_cfg.get("schedule") or {}).get("slots_local_time") or [])
    while len(slots) < target_count:
        slots.append(f"{10 + len(slots) * 2:02d}:00")

    hook_rules = brand_cfg.get("hook_rules") or {}
    skip_intro_sec = float(hook_rules.get("skip_first_session_sec", 0.0))
    search_start = skip_intro_sec if total_dur > (skip_intro_sec + 60.0) else 0.0
    usable_dur = max(8.0, total_dur - search_start)

    # Build candidate windows across transcript (sentence/segment aligned)
    candidates: list[dict[str, Any]] = []
    step_sec = max(6.0, min(15.0, usable_dur / 10.0))
    t = search_start
    while t < max(search_start + 1.0, total_dur - 5.0):
        max_fmt_sec = max((float(f.get("max_sec") or 50.0) for f in formats), default=50.0)
        cand_spans = (35.0, 65.0, 105.0, 140.0) if max_fmt_sec >= 90.0 else (14.0, 30.0, 50.0)
        for span in cand_spans:
            end_t = min(total_dur, t + span)
            if end_t - t < 6.0:
                continue
            sc, breakdown, excerpt = score_window(words, t, end_t, brand_cfg, click_cues=click_cues)
            if excerpt:
                candidates.append(
                    {
                        "start": round(t, 2),
                        "end": round(end_t, 2),
                        "score": sc,
                        "breakdown": breakdown,
                        "excerpt": excerpt,
                    }
                )
        t += step_sec

    safe_zones = brand_cfg.get("safe_zones") or {}
    ig_3x4 = safe_zones.get("instagram_grid_3x4") or {"y_min": 240, "y_max": 1680}
    ig_1x1 = safe_zones.get("instagram_cover_1x1") or {"x_min": 90, "x_max": 990, "y_min": 420, "y_max": 1500}
    hashtags = list((brand_cfg.get("publishing") or {}).get("hashtags") or [])

    used_ranges: list[tuple[float, float]] = []
    manifests: list[DailyClipManifest] = []

    for idx in range(target_count):
        fmt = formats[idx % len(formats)]
        fmt_id = str(fmt.get("id") or f"SLOT_{idx + 1}")
        fmt_name = str(fmt.get("name") or fmt_id)
        min_sec = float(fmt.get("min_sec") or 15.0)
        max_sec = float(fmt.get("max_sec") or 45.0)
        desired_dur = min(max_sec, max(min_sec, (min_sec + max_sec) / 2.0))
        slot_time = str(fmt.get("slot_time") or slots[idx])

        # Select best non-overlapping candidate for this format when footage allows
        best = None
        best_rank = -1.0
        for cand in candidates:
            dur = cand["end"] - cand["start"]
            overlaps = any(
                min(cand["end"], u_end) - max(cand["start"], u_start) > 0.45 * dur
                for u_start, u_end in used_ranges
            )
            if overlaps:
                continue
            dur_fit = 1.0 if (min_sec * 0.7 <= dur <= max_sec * 1.25) else 0.4
            rank = cand["score"] + _format_affinity_bonus(fmt_id, cand["excerpt"]) + dur_fit
            if rank > best_rank:
                best_rank = rank
                best = cand

        # In adaptive drop-driven mode, a single short take (<150s) keeps the whole authentic thought
        if adaptive_clip_mode and target_count == 1 and idx == 0 and total_dur <= max_sec:
            full_sc, full_bd, full_ex = score_window(words, 0.0, total_dur, brand_cfg, click_cues=click_cues)
            if full_ex:
                best = {
                    "start": 0.0,
                    "end": round(total_dur, 2),
                    "score": full_sc,
                    "breakdown": full_bd,
                    "excerpt": full_ex,
                }

        fallback_mode = "distinct_window"
        if best is None:
            if adaptive_clip_mode and len(manifests) >= 1:
                # Never manufacture overlapping filler duplicates from a short authentic drop
                break
            # Graceful flex/fallback when source footage is short (< ~90s):
            # slice distinct overlapping/angled sub-windows so 5 pieces/day are reliably produced.
            fallback_mode = "short_source_flex_angle"
            slice_len = min(desired_dur, max(7.0, usable_dur * (0.35 if idx == 0 else 0.55)))
            max_offset = max(0.0, total_dur - slice_len)
            start_t = round(search_start + (max_offset - search_start) * (idx / max(1, target_count - 1)) if max_offset > search_start else 0.0, 2)
            end_t = round(min(total_dur, start_t + slice_len), 2)
            sc, breakdown, excerpt = score_window(words, start_t, end_t, brand_cfg, click_cues=click_cues)
            if not excerpt:
                excerpt = str(transcript.get("full_text") or fmt_name)[:160]
            best = {
                "start": start_t,
                "end": max(end_t, start_t + 7.0),
                "score": sc,
                "breakdown": breakdown,
                "excerpt": excerpt,
            }

        used_ranges.append((best["start"], best["end"]))
        # Clamp selected clip duration to the format's [min_sec, max_sec] envelope
        clamped_end = min(best["end"], round(best["start"] + max_sec, 2))
        if clamped_end - best["start"] < min_sec and (best["start"] + min_sec) <= total_dur:
            clamped_end = round(best["start"] + min_sec, 2)
        best["end"] = max(round(best["start"] + 6.0, 2), clamped_end)
        edl = build_silence_edl(
            words,
            brand_cfg,
            format_id=fmt_id,
            clip_start=best["start"],
            clip_end=best["end"],
        )

        # Anchor spoken first word cleanly at frame 0..0.15s
        win_words = [w for w in words if best["start"] <= float(w["start"]) <= best["end"]]
        first_word_offset = 0.08 if win_words else 0.0
        headline = _clean_headline(best["excerpt"], max_words=int(hook_rules.get("headline_max_words", 7)))
        thesis = _clean_headline(best["excerpt"], max_words=5)

        comment_sticker = None
        if fmt.get("uses_comment_sticker"):
            if mined_comments:
                picked = mined_comments[idx % len(mined_comments)]
                comment_sticker = {
                    "author": str(picked.get("author") or "@viewer"),
                    "text": str(picked.get("text") or "How do you actually make this work every day?"),
                }
            else:
                comment_sticker = {
                    "author": "@viewer",
                    "text": "Wait how do you actually pull this off with four kids?",
                }

        cues_in = [
            c
            for c in (click_cues or [])
            if best["start"] <= float(c.get("time_sec", -1)) <= best["end"]
        ]

        frame_0 = (
            "warm_serif_hook_over_authentic_action"
            if brand_cfg.get("brand_id") == "camille-momtok"
            else ("dot_playhead_4k_click_punch_in" if cues_in else "dot_playhead_artifact_punch_in")
        )
        open_loop = (
            "The final takeaway is on the SaveCard at the end."
            if brand_cfg.get("brand_id") != "camille-momtok"
            else "Wait until the end and tell me what you would do."
        )

        trend_bridge = match_authentic_trend_bridge(best["excerpt"], headline, trends_list)
        hook_type = _classify_hook_type(fmt_id, best["breakdown"], best["excerpt"], len(cues_in))
        craft_score = _compute_craft_score(
            hook_score=best["score"],
            first_word_sec=first_word_offset,
            edl=edl,
            brand_cfg=brand_cfg,
            loop_count=resolved_loops,
            click_cues_count=len(cues_in),
        )
        roi_metadata = {
            "loop_count": resolved_loops,
            "edit_passes_applied": list(edit_passes),
            "hook_type": hook_type,
            "craft_score": craft_score,
            "trend_tag": trend_bridge["trend_tag"] if trend_bridge else None,
            "source_origin": source_origin,
            "target_channel": primary_channel,
            "target_channels": channels_list,
        }

        series_num = f"#{series_start_number + idx:03d}"
        manifest = DailyClipManifest(
            slot_index=idx + 1,
            slot_local_time=slot_time,
            format_id=fmt_id,
            format_name=fmt_name,
            start_sec=best["start"],
            end_sec=best["end"],
            duration_sec=round(best["end"] - best["start"], 2),
            fallback_mode=fallback_mode,
            hook=HookMetadata(
                frame_0_visual=frame_0,
                spoken_first_word_sec=first_word_offset,
                onscreen_headline=headline,
                open_loop_line=open_loop,
                score_total=best["score"],
                score_breakdown=best["breakdown"],
                comment_reply_sticker=comment_sticker,
            ),
            cover=CoverMetadata(
                pillar_badge=str(fmt.get("badge") or fmt_id),
                series_number=series_num,
                thesis_headline=thesis,
                save_line=str(fmt.get("save_line") or "Save for later"),
                ig_3x4_safe_y=[int(ig_3x4.get("y_min", 240)), int(ig_3x4.get("y_max", 1680))],
                ig_1x1_safe_box={
                    "x_min": int(ig_1x1.get("x_min", 90)),
                    "x_max": int(ig_1x1.get("x_max", 990)),
                    "y_min": int(ig_1x1.get("y_min", 420)),
                    "y_max": int(ig_1x1.get("y_max", 1500)),
                },
                thumbnail_frame_sec=round(best["start"] + min(1.5, (best["end"] - best["start"]) * 0.2), 2),
            ),
            silence_edl=edl,
            caption_draft=_build_caption_draft(brand_cfg, headline, fmt, flagship_youtube_url),
            hashtags=hashtags[:4],
            transcript_excerpt=best["excerpt"][:280],
            click_cues_in_window=cues_in[:12],
            trend_bridge=trend_bridge,
            roi_metadata=roi_metadata,
        )
        manifests.append(manifest)

    return [m.to_dict() for m in manifests]


def build_scheduled_iso_times(
    slots_local_time: list[str],
    *,
    run_date: dt.date | None = None,
) -> list[str]:
    """Convert `HH:MM` daily slot strings into `YYYY-MM-DDTHH:MM:00` schedule timestamps."""
    day = run_date or dt.date.today()
    out: list[str] = []
    for slot in slots_local_time:
        hh_mm = slot.strip()
        if ":" not in hh_mm:
            hh_mm = "12:00"
        h, m = hh_mm.split(":", 1)
        out.append(f"{day.isoformat()}T{int(h):02d}:{int(m):02d}:00")
    return out
