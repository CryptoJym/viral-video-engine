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
import re
from dataclasses import asdict, dataclass, field
from typing import Any

from pipeline.transcribe_and_cut import build_silence_edl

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

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _clean_headline(text: str, max_words: int = 7) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip(" ,;:-")
    # Strip weak conversational fillers from headline display
    cleaned = re.sub(r"^(?:so|okay guys|hey guys|honestly|well|um|uh|like)[,\s]+", "", cleaned, flags=re.I)
    words = cleaned.split()
    if not words:
        return "Look at the real numbers"
    selected = words[:max_words]
    out = " ".join(selected).rstrip(",;:")
    return out[0].upper() + out[1:] if out else out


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
) -> list[dict[str, Any]]:
    """Slice 1 raw recording into 5 daily short-form manifests with graceful short-source fallback."""
    words = list(transcript.get("words") or [])
    total_dur = float(transcript.get("duration_sec") or (words[-1]["end"] if words else 45.0))
    target_count = int(brand_cfg.get("daily_target_count") or 5)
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
        for span in (14.0, 30.0, 50.0):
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

        fallback_mode = "distinct_window"
        if best is None:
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
