#!/usr/bin/env python3
"""Zero-paid-key top-video style profiler and analytics feedback loop.

Lets creators (e.g. Camille Munday @camille_munday) train pacing/duration targets on
their own top-performing videos using local ffprobe + optional view metadata, and
record post analytics + plain-English critiques ("too fast", "crushed it", "garbage")
so subsequent batches adapt automatically without paid API keys.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import statistics
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.adapters.local_cap import DEFAULT_VIDEO_EXTENSIONS, ffprobe_media  # noqa: E402
from pipeline.config import get_state_dir, load_brand_config, write_json_atomic  # noqa: E402


def _default_profile_path(brand_id: str, brand_cfg: dict[str, Any] | None = None) -> Path:
    st = (brand_cfg or {}).get("style_training") or {}
    rel = st.get("profile_output")
    if rel:
        p = Path(str(rel)).expanduser()
        return p if p.is_absolute() else (REPO_ROOT / p)
    return get_state_dir() / brand_id / "style-profile.json"


def _default_feedback_path(brand_id: str, brand_cfg: dict[str, Any] | None = None) -> Path:
    af = (brand_cfg or {}).get("analytics_feedback") or {}
    rel = af.get("ledger_path")
    if rel:
        p = Path(str(rel)).expanduser()
        return p if p.is_absolute() else (REPO_ROOT / p)
    return get_state_dir() / brand_id / "analytics-feedback.json"


def profile_reference_videos(
    input_dir: Path,
    *,
    brand_id: str,
    output_path: Path | None = None,
    brand_cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Scan local top-performing reference videos with ffprobe and build an empirical style profile."""
    cfg = brand_cfg or load_brand_config(brand_id)
    out = output_path or _default_profile_path(brand_id, cfg)
    src_dir = Path(input_dir).expanduser()

    videos: list[dict[str, Any]] = []
    if src_dir.is_dir():
        for path in sorted(src_dir.iterdir()):
            if not path.is_file() or path.name.startswith("."):
                continue
            if path.suffix.lower() not in DEFAULT_VIDEO_EXTENSIONS:
                continue
            info = ffprobe_media(path)
            dur = info.get("duration_sec")
            videos.append(
                {
                    "filename": path.name,
                    "duration_sec": round(float(dur), 2) if dur is not None else None,
                    "width": info.get("width"),
                    "height": info.get("height"),
                    "fps": info.get("fps"),
                    "bit_rate_mbps": info.get("bit_rate_mbps"),
                    "audio_codec": info.get("audio_codec"),
                    "has_audio": info.get("has_audio"),
                }
            )

    durations = [v["duration_sec"] for v in videos if isinstance(v.get("duration_sec"), (int, float)) and v["duration_sec"] > 0]
    portrait_count = sum(
        1 for v in videos
        if isinstance(v.get("width"), int) and isinstance(v.get("height"), int) and v["height"] >= v["width"]
    )

    if durations:
        med_dur = round(float(statistics.median(durations)), 2)
        min_dur = round(min(durations), 2)
        max_dur = round(max(durations), 2)
        short_band = [d for d in durations if d <= 20.0]
        mid_band = [d for d in durations if 20.0 < d <= 60.0]
        long_band = [d for d in durations if d > 60.0]
        recommended_min = max(7, int(round(min_dur)))
        recommended_max = max(recommended_min + 5, int(round(max_dur)))
    else:
        med_dur = None
        min_dur = None
        max_dur = None
        short_band, mid_band, long_band = [], [], []
        recommended_min = 12
        recommended_max = 60

    profile = {
        "schema": "viral-video-engine-style-profile/1",
        "brand_id": brand_id,
        "handle": cfg.get("handle"),
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "reference_dir": str(src_dir),
        "reference_count": len(videos),
        "portrait_ratio": round(portrait_count / len(videos), 2) if videos else None,
        "duration_stats_sec": {
            "median": med_dur,
            "min": min_dur,
            "max": max_dur,
            "buckets": {
                "micro_under_20s": len(short_band),
                "mid_20_to_60s": len(mid_band),
                "story_over_60s": len(long_band),
            },
        },
        "recommended_edit_rules": {
            "less_is_more": bool((cfg.get("style_training") or {}).get("less_is_more_bias", True)),
            "target_duration_min_sec": recommended_min,
            "target_duration_max_sec": recommended_max,
            "target_lufs": float((cfg.get("audio") or {}).get("target_lufs", -14.0)),
            "preserve_natural_fillers": list(((cfg.get("audio") or {}).get("silence_trim") or {}).get("whitelist_fillers") or []),
            "banned_visuals": list((cfg.get("theme") or {}).get("banned_visuals") or []),
        },
        "references": videos,
    }
    write_json_atomic(out, profile, mode=0o600)
    return {"profile_path": str(out), **profile}


def _load_feedback_ledger(path: Path, brand_id: str) -> dict[str, Any]:
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return {
        "schema": "viral-video-engine-analytics-feedback/1",
        "brand_id": brand_id,
        "entries": [],
        "format_weights": {},
        "recommendations": [],
    }


def _recompute_feedback_summary(ledger: dict[str, Any]) -> dict[str, Any]:
    entries = [e for e in (ledger.get("entries") or []) if isinstance(e, dict)]
    by_fmt: dict[str, list[dict[str, Any]]] = {}
    all_views: list[int] = []
    for e in entries:
        fmt = str(e.get("format_id") or "UNKNOWN")
        by_fmt.setdefault(fmt, []).append(e)
        if isinstance(e.get("views"), (int, float)):
            all_views.append(int(e["views"]))

    overall_median = float(statistics.median(all_views)) if all_views else 0.0
    weights: dict[str, float] = {}
    recs: list[str] = []
    for fmt, items in sorted(by_fmt.items()):
        fmt_views = [int(i["views"]) for i in items if isinstance(i.get("views"), (int, float))]
        neg = sum(1 for i in items if str(i.get("verdict") or "").lower() in ("reject", "garbage", "bad", "down"))
        pos = sum(1 for i in items if str(i.get("verdict") or "").lower() in ("hit", "win", "great", "up"))
        ratio = (float(statistics.median(fmt_views)) / overall_median) if (fmt_views and overall_median > 0) else 1.0
        w = round(max(0.25, min(3.0, ratio + 0.25 * pos - 0.35 * neg)), 2)
        weights[fmt] = w
        if w >= 1.4:
            recs.append(f"Double down on {fmt} (weight {w}; median {int(statistics.median(fmt_views)) if fmt_views else 0} views).")
        elif w <= 0.65:
            recs.append(f"Trim or re-hook {fmt} (weight {w}; underperforming or flagged by creator feedback).")

    ledger["overall_median_views"] = round(overall_median, 1)
    ledger["format_weights"] = weights
    ledger["recommendations"] = recs or ["Log at least 3 posted clips with views/notes to unlock adaptive format weights."]
    ledger["updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    return ledger


def record_analytics_feedback(
    *,
    brand_id: str,
    clip_id: str,
    format_id: str,
    views: int,
    likes: int = 0,
    comments: int = 0,
    shares: int = 0,
    note: str = "",
    verdict: str | None = None,
    live_url: str | None = None,
    ledger_path: Path | None = None,
    brand_cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Record a posted clip's real analytics + creator critique and update next-batch recommendations."""
    cfg = brand_cfg or load_brand_config(brand_id)
    path = ledger_path or _default_feedback_path(brand_id, cfg)
    ledger = _load_feedback_ledger(path, brand_id)

    inferred_verdict = (verdict or "").strip().lower()
    if not inferred_verdict and note:
        low = note.lower()
        if any(w in low for w in ("garbage", "bad", "skip", "hate", "too fast", "flop")):
            inferred_verdict = "reject"
        elif any(w in low for w in ("crush", "hit", "love", "viral", "great", "more like")):
            inferred_verdict = "hit"
        else:
            inferred_verdict = "neutral"

    ledger.setdefault("entries", []).append(
        {
            "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "clip_id": clip_id,
            "format_id": format_id,
            "views": max(0, int(views)),
            "likes": max(0, int(likes)),
            "comments": max(0, int(comments)),
            "shares": max(0, int(shares)),
            "verdict": inferred_verdict or "neutral",
            "note": note.strip(),
            "live_url": (live_url or "").strip() or None,
        }
    )
    _recompute_feedback_summary(ledger)
    write_json_atomic(path, ledger, mode=0o600)
    return {"ledger_path": str(path), **ledger}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Top-video style trainer & analytics feedback loop (zero paid keys).")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_prof = sub.add_parser("profile", help="Profile local top-performing reference videos via ffprobe.")
    p_prof.add_argument("--brand", default="camille-momtok")
    p_prof.add_argument("--input", default=None, help="Directory of reference MP4/MOV clips.")
    p_prof.add_argument("--output", default=None)

    p_fb = sub.add_parser("feedback", help="Log posted clip views + plain-English creator critique.")
    p_fb.add_argument("--brand", default="camille-momtok")
    p_fb.add_argument("--clip-id", required=True)
    p_fb.add_argument("--format", dest="format_id", required=True)
    p_fb.add_argument("--views", type=int, required=True)
    p_fb.add_argument("--likes", type=int, default=0)
    p_fb.add_argument("--comments", type=int, default=0)
    p_fb.add_argument("--shares", type=int, default=0)
    p_fb.add_argument("--note", default="")
    p_fb.add_argument("--verdict", default=None)
    p_fb.add_argument("--live-url", default=None)

    p_sum = sub.add_parser("summary", help="Print current style profile and analytics recommendations.")
    p_sum.add_argument("--brand", default="camille-momtok")

    args = parser.parse_args(argv)
    cfg = load_brand_config(args.brand)

    if args.cmd == "profile":
        default_in = (cfg.get("style_training") or {}).get("reference_videos_dir") or f"inbox/{args.brand}/reference-top-videos"
        in_dir = Path(args.input or default_in).expanduser()
        if not in_dir.is_absolute():
            in_dir = REPO_ROOT / in_dir
        out = Path(args.output).expanduser() if args.output else None
        res = profile_reference_videos(in_dir, brand_id=args.brand, output_path=out, brand_cfg=cfg)
        print(json.dumps(res, indent=2))
        return 0

    if args.cmd == "feedback":
        res = record_analytics_feedback(
            brand_id=args.brand,
            clip_id=args.clip_id,
            format_id=args.format_id,
            views=args.views,
            likes=args.likes,
            comments=args.comments,
            shares=args.shares,
            note=args.note,
            verdict=args.verdict,
            live_url=args.live_url,
            brand_cfg=cfg,
        )
        print(json.dumps(res, indent=2))
        return 0

    prof_path = _default_profile_path(args.brand, cfg)
    fb_path = _default_feedback_path(args.brand, cfg)
    summary = {
        "brand_id": args.brand,
        "style_profile": json.loads(prof_path.read_text(encoding="utf-8")) if prof_path.is_file() else None,
        "analytics_feedback": _load_feedback_ledger(fb_path, args.brand),
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
