"""16:9 Flagship YouTube Long-Form Builder (Hub of the Hub-and-Spoke Funnel).

Builds:
- Full 16:9 flagship master (4K/1080p screen + optional face camera PiP + mandatory privacy redaction + -14 LUFS audio)
- Clean `.srt` and `.vtt` sidecar subtitles (with brand spelling hygiene)
- YouTube chapter timestamps (`00:00 ...`, minimum 3 chapters >= 10s each)
- 16:9 custom thumbnail (`1280x720` PNG, keeping bottom-right duration pill clear)
- Flagship SEO description + automated `firstComment` linking to repo & website
- Canonical flagship metadata JSON so all 5 daily short-form sub-renders funnel straight back to it
"""

from __future__ import annotations

import datetime as dt
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from pipeline.config import write_json_atomic
from pipeline.adapters.local_cap import ffprobe_media
from pipeline.redact import build_redaction_filter
from pipeline.transcribe_and_cut import build_loudnorm_filter


def _fmt_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hrs, rem = divmod(ms_total, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def _fmt_vtt_time(seconds: float) -> str:
    return _fmt_srt_time(seconds).replace(",", ".")


def _fmt_chapter_time(seconds: float) -> str:
    total = max(0, int(seconds))
    hrs, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hrs > 0:
        return f"{hrs:d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def _normalize_brand_spelling(text: str, brand_cfg: dict[str, Any]) -> str:
    if str(brand_cfg.get("brand_id") or "").startswith("utlyze"):
        text = re.sub(r"\butilize\b", "Utlyze", text, flags=re.I)
        text = re.sub(r"\butilise\b", "Utlyze", text, flags=re.I)
    return text


def generate_sidecar_subtitles(
    transcript: dict[str, Any],
    brand_cfg: dict[str, Any],
    out_dir: Path,
    *,
    stem: str = "flagship",
    words_per_cue: int = 8,
) -> dict[str, Any]:
    """Export synced `.srt` and `.vtt` subtitle files from word-level transcript JSON."""
    out_dir.mkdir(parents=True, exist_ok=True)
    words = list(transcript.get("words") or [])
    cues: list[tuple[float, float, str]] = []

    for i in range(0, len(words), words_per_cue):
        chunk = words[i : i + words_per_cue]
        if not chunk:
            continue
        start = float(chunk[0]["start"])
        end = max(start + 0.4, float(chunk[-1]["end"]))
        text = _normalize_brand_spelling(" ".join(str(w["text"]) for w in chunk).strip(), brand_cfg)
        cues.append((start, end, text))

    srt_lines: list[str] = []
    vtt_lines: list[str] = ["WEBVTT", ""]
    for idx, (start, end, text) in enumerate(cues, start=1):
        srt_lines.extend([str(idx), f"{_fmt_srt_time(start)} --> {_fmt_srt_time(end)}", text, ""])
        vtt_lines.extend([f"{_fmt_vtt_time(start)} --> {_fmt_vtt_time(end)}", text, ""])

    srt_path = out_dir / f"{stem}.srt"
    vtt_path = out_dir / f"{stem}.vtt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")
    vtt_path.write_text("\n".join(vtt_lines), encoding="utf-8")
    return {
        "srt_path": str(srt_path),
        "vtt_path": str(vtt_path),
        "cue_count": len(cues),
        "vtt_bytes": vtt_path.stat().st_size,
    }


def generate_chapters(transcript: dict[str, Any], *, min_chapters: int = 3) -> list[dict[str, Any]]:
    """Build chronological YouTube chapter markers starting at `00:00` (>=10s spacing)."""
    duration = float(transcript.get("duration_sec") or 180.0)
    words = list(transcript.get("words") or [])
    chapter_count = max(min_chapters, min(7, int(duration // 45) + 1))
    spacing = max(12.0, duration / chapter_count)

    titles = [
        "Hook & What We Are Building",
        "The Real Bottleneck & Live Proof",
        "Architecture & Step-by-Step Walkthrough",
        "Automation, Redaction & Daily Pipeline",
        "Results, Metrics & Open-Source Repo",
        "Next Steps & Checklist",
        "Final Receipts & Recap",
    ]

    chapters: list[dict[str, Any]] = []
    for idx in range(chapter_count):
        t = 0.0 if idx == 0 else round(min(duration - 5.0, idx * spacing), 1)
        if chapters and t - chapters[-1]["time_sec"] < 10.0:
            continue
        # Optionally pull concrete flavor from nearby transcript words
        nearby = [w["text"] for w in words if t <= float(w["start"]) <= t + 6.0][:6]
        label = titles[idx % len(titles)]
        chapters.append(
            {
                "timestamp": _fmt_chapter_time(t),
                "time_sec": t,
                "title": label,
                "excerpt": " ".join(nearby),
            }
        )
    return chapters


def build_flagship_seo_copy(
    brand_cfg: dict[str, Any],
    *,
    title: str,
    hook_summary: str,
    chapters: list[dict[str, Any]],
) -> dict[str, Any]:
    """Generate YouTube flagship SEO title, description, tags, and automated firstComment."""
    pub = brand_cfg.get("publishing") or {}
    cta = pub.get("funnel_cta") or {}
    website = str(brand_cfg.get("website") or "https://www.utlyze.com")
    repo_url = str(cta.get("repo_url") or brand_cfg.get("repo_url") or "")
    footer = str(pub.get("footer") or "").strip()
    hashtags = list(pub.get("hashtags") or ["#AIAutomation", "#BuildInPublic"])

    chapter_block = "\n".join(f"{c['timestamp']} {c['title']}" for c in chapters)
    desc_lines = [
        hook_summary.strip(),
        "",
        "Grab the open-source pipeline, skills, and templates:",
        f"-> Public Repo & Playbook: {repo_url}" if repo_url else "",
        f"-> Website & Resources: {website}",
        "",
        "Chapters:",
        chapter_block,
        "",
        " ".join(hashtags[:5]),
    ]
    if footer:
        desc_lines.extend(["", footer])
    description = "\n".join(line for line in desc_lines if line is not None).strip()

    first_comment_lines = [
        f"Everything shown in this build is open-source -> {repo_url}" if repo_url else "Drop your workflow questions below!",
        f"More playbooks & tools -> {website}",
        "Which part of this workflow would save your team the most hours? Drop it below.",
    ]
    tags = [h.lstrip("#") for h in hashtags] + ["video automation", "hyperframes", "remotion", "youtube workflow"]

    return {
        "title": title[:100],
        "description": description,
        "first_comment": "\n".join(first_comment_lines),
        "tags": list(dict.fromkeys(tags))[:12],
        "category_id": str(pub.get("youtube_category_id") or "28"),
        "visibility": str(pub.get("youtube_default_visibility") or "unlisted"),
        "made_for_kids": False,
    }


def render_flagship_16x9(
    display_video: Path,
    output_video: Path,
    brand_cfg: dict[str, Any],
    *,
    camera_video: Path | None = None,
    mic_audio: Path | None = None,
    width: int = 1920,
    height: int = 1080,
    source_width: int = 3840,
    source_height: int = 2160,
    is_camera_only: bool = False,
) -> dict[str, Any]:
    """Compose 16:9 flagship YouTube MP4 with mandatory privacy mask, optional face PiP, and -14 LUFS."""
    output_video.parent.mkdir(parents=True, exist_ok=True)
    probed = ffprobe_media(display_video) if display_video.is_file() else {}
    actual_w = int(probed.get("width") or source_width)
    actual_h = int(probed.get("height") or source_height)
    camera_mode = bool(is_camera_only or (actual_h > actual_w and camera_video is None))
    if camera_mode:
        redaction_graph, regions = "", []
    else:
        redaction_graph, regions = build_redaction_filter(brand_cfg, width=actual_w, height=actual_h)
    loudnorm = build_loudnorm_filter(brand_cfg)

    inputs = ["-i", str(display_video)]
    cam_idx = None
    audio_map = "0:a:0"

    if camera_video and camera_video.is_file():
        cam_idx = len(inputs) // 2
        inputs.extend(["-i", str(camera_video)])
    if mic_audio and mic_audio.is_file():
        mic_idx = len(inputs) // 2
        inputs.extend(["-i", str(mic_audio)])
        audio_map = f"{mic_idx}:a:0"

    filters: list[str] = []
    if redaction_graph:
        filters.append(redaction_graph)
        v_stage = "[vout]"
    else:
        v_stage = "[0:v]"

    filters.append(f"{v_stage}scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=#06070A[vscaled]")
    final_v = "[vscaled]"

    if cam_idx is not None:
        pip_w = int(round(width * 0.22))
        pip_w -= pip_w % 2
        margin = 32
        filters.append(f"[{cam_idx}:v]scale={pip_w}:-2[pip]")
        filters.append(f"[vscaled][pip]overlay=W-w-{margin}:H-h-{margin}:shortest=1[vpip]")
        final_v = "[vpip]"

    filters.append(f"[{audio_map}]{loudnorm}[aout]")

    cmd = [
        "ffmpeg",
        "-y",
        *inputs,
        "-filter_complex",
        ";".join(filters),
        "-map",
        final_v,
        "-map",
        "[aout]",
        "-c:v",
        "libx264",
        "-profile:v",
        "high",
        "-preset",
        "medium",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-c:a",
        "aac",
        "-b:a",
        "256k",
        "-ar",
        "48000",
        "-movflags",
        "+faststart",
        str(output_video),
    ]
    subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=1800)
    return {
        "output_video": str(output_video),
        "resolution": f"{width}x{height}",
        "pip_enabled": cam_idx is not None,
        "redaction_regions": len(regions),
        "loudnorm": loudnorm,
    }


def extract_thumbnail_16x9(video_path: Path, out_png: Path, *, at_sec: float = 5.0) -> str | None:
    """Extract a crisp 1280x720 16:9 YouTube thumbnail still from the flagship video."""
    if not shutil.which("ffmpeg") or not video_path.is_file():
        return None
    out_png.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{max(0.0, at_sec):.2f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-vf",
        "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720",
        str(out_png),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
    return str(out_png) if proc.returncode == 0 and out_png.is_file() else None


def build_flagship_package(
    brand_cfg: dict[str, Any],
    transcript: dict[str, Any],
    out_dir: Path,
    *,
    source_asset: dict[str, Any] | None = None,
    title: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Produce the complete 16:9 flagship YouTube package and canonical hub metadata."""
    out_dir.mkdir(parents=True, exist_ok=True)
    brand_name = str(brand_cfg.get("display_name") or brand_cfg.get("brand_id") or "Creator")
    asset_name = str((source_asset or {}).get("name") or f"{brand_name} Walkthrough")
    resolved_title = title or f"{asset_name}: Full Live Build & Receipts"
    hook_summary = (
        str(transcript.get("full_text") or "")[:220].strip()
        or f"Full unedited walkthrough from {brand_name} with chapters, subtitles, and open-source templates."
    )

    subs = generate_sidecar_subtitles(transcript, brand_cfg, out_dir, stem="flagship")
    chapters = generate_chapters(transcript)
    seo = build_flagship_seo_copy(brand_cfg, title=resolved_title, hook_summary=hook_summary, chapters=chapters)

    render_info: dict[str, Any] = {"status": "planned_dry_run"}
    thumb_path: str | None = None
    master_video = out_dir / "flagship-16x9.mp4"

    if not dry_run and source_asset and source_asset.get("primary_video"):
        src_disp = Path(str(source_asset["primary_video"]))
        src_cam = Path(str(source_asset["camera_video"])) if source_asset.get("camera_video") else None
        src_mic = Path(str(source_asset["mic_audio"])) if source_asset.get("mic_audio") else None
        is_cam_only = (
            str(source_asset.get("source_origin") or "") == "apple_photos"
            or (
                int(source_asset.get("height") or 0) > int(source_asset.get("width") or 0)
                and src_cam is None
            )
        )
        render_info = render_flagship_16x9(
            src_disp,
            master_video,
            brand_cfg,
            camera_video=src_cam,
            mic_audio=src_mic,
            source_width=int(source_asset.get("width") or 3840),
            source_height=int(source_asset.get("height") or 2160),
            is_camera_only=is_cam_only,
        )
        thumb_path = extract_thumbnail_16x9(master_video, out_dir / "thumbnail-1280x720.png")

    manifest = {
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "brand_id": brand_cfg.get("brand_id"),
        "dry_run": dry_run,
        "master_video": str(master_video) if master_video.is_file() else None,
        "thumbnail_16x9": thumb_path,
        "subtitles": subs,
        "chapters": chapters,
        "seo": seo,
        "render": render_info,
        "canonical_youtube_url": None if not dry_run else "https://youtu.be/DRY_RUN_FLAGSHIP_ID",
        "shorts_related_video_checklist": (
            "YouTube Data API v3 and Zernio cannot set the Shorts Related Video chip automatically. "
            "After the flagship YouTube video publishes, link each Short to this flagship Video ID in YouTube Studio."
        ),
    }
    write_json_atomic(out_dir / "flagship_manifest.json", manifest)
    return manifest
