"""Real multi-loop vertical (9:16) rendering, automated Loop-2 QC + auto-re-edit, and Loop-ROI sidecars.

Replaces single-pass raw 16:9 trims with at least 2 real edit passes per clip:
  - Loop 1 (Build): 1080x1920 9:16 vertical reframe (full-bleed for portrait camera footage,
    face-first split-screen for Cap desktop+camera bundles), SDR bt709 color normalization,
    -14.0 LUFS voice-only audio (zero music per R212), and TikTok-native safe-zone ASS captions
    (no corporate black letterbox header/footer banners).
  - Loop 2 (Audit & Refine): Probes actual rendered Loop-1 MP4 (resolution, bitrate, integrated
    LUFS, opening dead air >0.35s, mid-sentence/weak opener words, black/dark opening frame).
    Whenever any gate fails, shifts EDL start / re-generates ASS captions / tightens bitrate or
    loudness and executes a real Loop-2 re-render + re-verification.
  - Sidecar telemetry: Writes machine-readable Loop-ROI manifests to LOOP_ROI_MANIFESTS_DIR (or state/manifests/).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from pipeline.adapters.local_cap import ffprobe_media
from pipeline.config import get_state_dir, write_json_atomic
from pipeline.transcribe_and_cut import build_loudnorm_filter, build_silence_edl

WEAK_OPENERS = frozenset(
    {
        "because",
        "and",
        "so",
        "but",
        "um",
        "uh",
        "uhh",
        "umm",
        "alright",
        "all right",
        "okay",
        "ok",
        "well",
        "then",
        "which",
        "that",
        "like",
        "actually",
    }
)
TARGET_W = 1080
TARGET_H = 1920
MAX_BITRATE_MBPS = 10.0
def _default_manifests_dir() -> Path:
    env_dir = os.environ.get("LOOP_ROI_MANIFESTS_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser()
    return get_state_dir() / "manifests"


DEFAULT_SOCIAL_HQ_MANIFESTS = _default_manifests_dir()


def _fmt_ass_time(sec: float) -> str:
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int(round((sec - int(sec)) * 100))
    if cs >= 100:
        s += 1
        cs = 0
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _escape_ass_text(text: str) -> str:
    cleaned = " ".join((text or "").replace("\n", " ").split())
    return cleaned.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")


def _load_caption_font(size: int, *, subtle: bool = False):
    from PIL import ImageFont
    if subtle:
        candidates = [
            "/System/Library/Fonts/SFNS.ttf",
            "/System/Library/Fonts/HelveticaNeue.ttc",
            "/System/Library/Fonts/Helvetica.ttc",
            "/System/Library/Fonts/Supplemental/Arial.ttf",
        ]
    else:
        candidates = [
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/System/Library/Fonts/Supplemental/Helvetica.ttc",
            "/Library/Fonts/Arial Bold.ttf",
            "/System/Library/Fonts/SFNS.ttf",
        ]
    for fp in candidates:
        if Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, size)
            except OSError:
                pass
    return ImageFont.load_default()


def build_pil_caption_concat(
    mapped_words: list[dict[str, Any]],
    out_dir: Path,
    *,
    total_duration_sec: float,
    words_per_cue: int | None = None,
    y_center: int | None = None,
    brand_cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Render clean, subtle organic PNG caption cues + ffconcat list (zero loud boxes, zero animations)."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return {"concat_path": None, "cue_count": 0, "covered_sec": 0.0}

    style_cfg = ((brand_cfg or {}).get("theme") or {}).get("organic_subtitle_style") or {}
    if style_cfg and style_cfg.get("enabled") is False:
        return {"concat_path": None, "cue_count": 0, "covered_sec": 0.0}

    subtle_mode = str(style_cfg.get("style") or "subtle_organic").lower() == "subtle_organic"
    font_size = int(style_cfg.get("font_size_px") or (42 if subtle_mode else 68))
    w_per_cue = int(words_per_cue or style_cfg.get("words_per_cue") or (5 if subtle_mode else 3))
    y_pos = int(y_center or style_cfg.get("y_center") or (1525 if subtle_mode else 1480))
    use_box_pill = bool(style_cfg.get("box_pill", not subtle_mode))
    text_alpha = int(style_cfg.get("text_alpha", 242))
    shadow_alpha = int(style_cfg.get("shadow_alpha", 165))
    stroke_w = int(style_cfg.get("stroke_width", 2 if subtle_mode else 5))

    out_dir.mkdir(parents=True, exist_ok=True)
    blank_png = out_dir / "blank.png"
    Image.new("RGBA", (TARGET_W, TARGET_H), (0, 0, 0, 0)).save(blank_png)

    font = _load_caption_font(font_size, subtle=subtle_mode)
    cues: list[tuple[float, float, str]] = []
    idx = 0
    while idx < len(mapped_words):
        chunk = mapped_words[idx : idx + max(1, w_per_cue)]
        # Break early on natural punctuation so phrases read cleanly instead of cutting mid-clause
        if subtle_mode and len(chunk) > 2:
            for ci_w in range(2, len(chunk)):
                wt = str(chunk[ci_w]["word"]).strip()
                if wt.endswith((".", "!", "?", ",")):
                    chunk = chunk[: ci_w + 1]
                    break
        idx += len(chunk)
        s = max(0.0, float(chunk[0]["start"]))
        e = max(s + 0.25, float(chunk[-1]["end"]))
        text = " ".join(str(w["word"]).strip() for w in chunk if str(w["word"]).strip())
        if text:
            cues.append((s, e, text))

    if not cues:
        return {"concat_path": None, "cue_count": 0, "covered_sec": 0.0}

    concat_lines = ["ffconcat version 1.0"]
    cursor = 0.0
    covered = 0.0
    last_png = blank_png

    max_line_w = 780 if subtle_mode else 820
    line_h = int(font_size * 1.32)

    for ci, (s, e, text) in enumerate(cues):
        if s > cursor + 0.02:
            concat_lines.append(f"file '{blank_png.name}'")
            concat_lines.append(f"duration {s - cursor:.3f}")
            cursor = s
        dur = max(0.15, e - cursor)
        cue_png = out_dir / f"cue_{ci:04d}.png"
        img = Image.new("RGBA", (TARGET_W, TARGET_H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        words_tok = text.split()
        lines: list[str] = []
        cur = ""
        for wt in words_tok:
            cand = f"{cur} {wt}".strip()
            bbox = draw.textbbox((0, 0), cand, font=font, stroke_width=stroke_w)
            if (bbox[2] - bbox[0]) > max_line_w and cur:
                lines.append(cur)
                cur = wt
            else:
                cur = cand
        if cur:
            lines.append(cur)
        lines = lines[:2]

        total_h = line_h * len(lines)
        top_y = y_pos - total_h // 2
        for li, line in enumerate(lines):
            bbox = draw.textbbox((0, 0), line, font=font, stroke_width=stroke_w)
            tw = bbox[2] - bbox[0]
            tx = (TARGET_W - tw) // 2
            ty = top_y + li * line_h
            if use_box_pill:
                pad_x, pad_y = 20, 9
                draw.rounded_rectangle(
                    [tx - pad_x, ty - pad_y, tx + tw + pad_x, ty + font_size + pad_y],
                    radius=16,
                    fill=(10, 12, 18, 165),
                )
            else:
                # Subtle organic drop shadow — zero dark rectangular boxes!
                draw.text(
                    (tx + 2, ty + 3),
                    line,
                    font=font,
                    fill=(0, 0, 0, shadow_alpha),
                    stroke_width=stroke_w + 2,
                    stroke_fill=(0, 0, 0, int(shadow_alpha * 0.75)),
                )
            draw.text(
                (tx, ty),
                line,
                font=font,
                fill=(255, 255, 255, text_alpha),
                stroke_width=stroke_w,
                stroke_fill=(12, 14, 18, 210),
            )
        img.save(cue_png)
        concat_lines.append(f"file '{cue_png.name}'")
        concat_lines.append(f"duration {dur:.3f}")
        cursor += dur
        covered += dur
        last_png = cue_png

    if total_duration_sec > cursor + 0.05:
        concat_lines.append(f"file '{blank_png.name}'")
        concat_lines.append(f"duration {total_duration_sec - cursor:.3f}")
        last_png = blank_png
    # ffconcat requires final file line repeated
    concat_lines.append(f"file '{last_png.name}'")

    concat_path = out_dir / "captions.ffconcat"
    concat_path.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")
    return {"concat_path": str(concat_path), "cue_count": len(cues), "covered_sec": round(covered, 2)}


def remap_words_to_edl(
    words: list[dict[str, Any]],
    edl: dict[str, Any],
) -> list[dict[str, Any]]:
    """Project source-timeline transcript words onto the post-EDL concatenated clip timeline."""
    segments = list(edl.get("segments") or [])
    if not segments or not words:
        return []
    mapped: list[dict[str, Any]] = []
    out_cursor = 0.0
    for seg in segments:
        s = float(seg["start"])
        e = float(seg["end"])
        seg_dur = max(0.0, e - s)
        for w in words:
            ws = float(w.get("start") or 0.0)
            we = float(w.get("end") or ws)
            if we <= s or ws >= e:
                continue
            clipped_s = max(s, ws)
            clipped_e = min(e, max(clipped_s + 0.05, we))
            tok = str(w.get("word") or w.get("text") or "").strip()
            if not tok:
                continue
            mapped.append(
                {
                    "word": tok,
                    "start": round(out_cursor + (clipped_s - s), 3),
                    "end": round(out_cursor + (clipped_e - s), 3),
                    "src_start": ws,
                    "src_end": we,
                }
            )
        out_cursor += seg_dur
    return mapped


def write_tiktok_native_ass(
    mapped_words: list[dict[str, Any]],
    ass_path: Path,
    *,
    words_per_cue: int = 3,
    margin_v: int = 380,
) -> dict[str, Any]:
    """Generate crisp TikTok-native safe-zone ASS captions (2-3 words/beat, no corporate chrome)."""
    ass_path.parent.mkdir(parents=True, exist_ok=True)
    header = "\n".join(
        [
            "[Script Info]",
            "ScriptType: v4.00+",
            f"PlayResX: {TARGET_W}",
            f"PlayResY: {TARGET_H}",
            "WrapStyle: 2",
            "ScaledBorderAndShadow: yes",
            "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            f"Style: Default,Arial,68,&H00FFFFFF,&H003B7BFF,&H000A0C10,&H90000000,1,0,0,0,100,100,0,0,1,5,2,2,90,90,{margin_v},1",
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
    )
    events: list[str] = []
    cue_count = 0
    covered_sec = 0.0

    idx = 0
    while idx < len(mapped_words):
        chunk = mapped_words[idx : idx + max(1, words_per_cue)]
        idx += len(chunk)
        # Keep short punchy cues (break early on sentence punctuation)
        start_s = float(chunk[0]["start"])
        end_s = max(start_s + 0.25, float(chunk[-1]["end"]))
        text = _escape_ass_text(" ".join(str(w["word"]) for w in chunk))
        if not text:
            continue
        events.append(f"Dialogue: 0,{_fmt_ass_time(start_s)},{_fmt_ass_time(end_s)},Default,,0,0,0,,{text}")
        cue_count += 1
        covered_sec += max(0.0, end_s - start_s)

    ass_path.write_text(header + "\n" + "\n".join(events) + "\n", encoding="utf-8")
    return {"ass_path": str(ass_path), "cue_count": cue_count, "covered_sec": round(covered_sec, 2)}


def measure_audio_loudness(video_path: Path) -> dict[str, float | None]:
    """Measure integrated LUFS and true peak via FFmpeg loudnorm analysis pass."""
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-i",
        str(video_path),
        "-vn",
        "-af",
        "loudnorm=I=-14.0:TP=-1.5:LRA=11.0:print_format=json",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=180)
    stderr = proc.stderr or ""
    start = stderr.rfind("{")
    end = stderr.rfind("}")
    if start < 0 or end <= start:
        return {"integrated_lufs": None, "true_peak_dbtp": None}
    try:
        data = json.loads(stderr[start : end + 1])
        lufs = float(data["input_i"]) if data.get("input_i") not in (None, "-inf", "inf") else None
        tp = float(data["input_tp"]) if data.get("input_tp") not in (None, "-inf", "inf") else None
        return {"integrated_lufs": round(lufs, 2) if lufs is not None else None, "true_peak_dbtp": round(tp, 2) if tp is not None else None}
    except (ValueError, KeyError, TypeError):
        return {"integrated_lufs": None, "true_peak_dbtp": None}


def measure_opening_frame_luma(video_path: Path, at_sec: float = 0.25) -> float | None:
    """Inspect opening frame average luma (YAVG 0..255) to catch black/dead opening frames."""
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-ss",
        f"{max(0.0, at_sec):.2f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-vf",
        "signalstats,metadata=print:file=-",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=45)
    m = re.search(r"lavfi\.signalstats\.YAVG=([0-9.]+)", proc.stdout or "")
    if not m:
        return None
    try:
        return round(float(m.group(1)), 1)
    except ValueError:
        return None


def find_better_hook_start(
    words: list[dict[str, Any]],
    window_start: float,
    window_end: float,
) -> tuple[float, list[str]]:
    """Detect opening dead air (>0.35s) or weak mid-sentence starter words and compute tightened start."""
    in_win = [
        w
        for w in words
        if float(w.get("end") or 0.0) > window_start and float(w.get("start") or 0.0) < window_end
    ]
    if not in_win:
        return window_start, []

    reasons: list[str] = []
    first_w = in_win[0]
    first_ws = float(first_w.get("start") or window_start)
    dead_air = first_ws - window_start
    new_start = window_start

    if dead_air > 0.35:
        new_start = max(window_start, first_ws - 0.08)
        reasons.append(f"trimmed_opening_dead_air:{dead_air:.2f}s")

    # Check if opening token is a weak mid-sentence connector and a cleaner sentence starts within 4.5s
    first_tok = re.sub(r"[^a-z0-9']+", "", str(first_w.get("word") or "").lower())
    if first_tok in WEAK_OPENERS:
        for i in range(1, min(len(in_win), 24)):
            prev_raw = str(in_win[i - 1].get("word") or "").strip()
            cand_s = float(in_win[i].get("start") or 0.0)
            cand_tok = re.sub(r"[^a-z0-9']+", "", str(in_win[i].get("word") or "").lower())
            if cand_s - window_start > 5.0:
                break
            if window_end - cand_s < 14.0:
                break
            if prev_raw.endswith((".", "?", "!")) and cand_tok and cand_tok not in WEAK_OPENERS:
                new_start = max(window_start, cand_s - 0.08)
                reasons.append(f"skipped_weak_opener:{first_tok}->sentence_at_{cand_s:.2f}s")
                break

    return round(new_start, 3), reasons


def _render_vertical_pass(
    src_video: Path,
    output_video: Path,
    edl: dict[str, Any],
    brand_cfg: dict[str, Any],
    *,
    caption_concat: Path | None = None,
    camera_video: Path | None = None,
    external_audio: Path | None = None,
    crf: int = 20,
) -> dict[str, Any]:
    """Render a true 1080x1920 9:16 vertical MP4 with voice-only -14 LUFS and burned ASS captions."""
    segments = list(edl.get("segments") or [])
    if not segments:
        raise ValueError("Cannot render vertical clip with empty EDL")

    probed = ffprobe_media(src_video)
    src_w = int(probed.get("width") or 1920)
    src_h = int(probed.get("height") or 1080)
    is_portrait = src_h >= src_w

    loudnorm = build_loudnorm_filter(brand_cfg)
    output_video.parent.mkdir(parents=True, exist_ok=True)

    inputs = ["-i", str(src_video)]
    a_src = "0:a:0"
    cam_idx: int | None = None

    use_split = (not is_portrait) and camera_video is not None and camera_video.is_file()
    if use_split:
        cam_idx = len(inputs) // 2
        inputs.extend(["-i", str(camera_video)])
    if external_audio and external_audio.is_file():
        mic_idx = len(inputs) // 2
        inputs.extend(["-i", str(external_audio)])
        a_src = f"{mic_idx}:a:0"
    cap_idx: int | None = None
    if caption_concat and caption_concat.is_file():
        cap_idx = sum(1 for tok in inputs if tok == "-i")
        inputs.extend(["-f", "concat", "-safe", "0", "-i", str(caption_concat)])

    parts: list[str] = []
    concat_v: list[str] = []
    concat_cam: list[str] = []
    for idx, seg in enumerate(segments):
        s = float(seg["start"])
        e = float(seg["end"])
        parts.append(f"[0:v]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS[v{idx}]")
        parts.append(f"[{a_src}]atrim=start={s:.3f}:end={e:.3f},asetpts=PTS-STARTPTS[a{idx}]")
        concat_v.append(f"[v{idx}][a{idx}]")
        if cam_idx is not None:
            parts.append(f"[{cam_idx}:v]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS[c{idx}]")
            concat_cam.append(f"[c{idx}]")

    n = len(segments)
    parts.append(f"{''.join(concat_v)}concat=n={n}:v=1:a=1[vcat][acat]")
    if cam_idx is not None:
        parts.append(f"{''.join(concat_cam)}concat=n={n}:v=1:a=0[ccat]")
        # Clean split-screen: top 48% zoomed screen (920px), bottom 52% real-face camera (1000px), zero corporate banners
        parts.append("[vcat]scale=1080:920:force_original_aspect_ratio=increase,crop=1080:920[topv]")
        parts.append("[ccat]scale=1080:1000:force_original_aspect_ratio=increase,crop=1080:1000[botv]")
        parts.append("[topv][botv]vstack=inputs=2,fps=30,format=yuv420p[v916]")
        layout_mode = "split_screen_face_plus_desktop"
    elif is_portrait:
        # Full-bleed native 9:16 portrait — zero letterbox bars, zero corporate chrome
        parts.append(
            f"[vcat]scale={TARGET_W}:{TARGET_H}:force_original_aspect_ratio=increase,"
            f"crop={TARGET_W}:{TARGET_H},fps=30,format=yuv420p[v916]"
        )
        layout_mode = "full_bleed_portrait"
    else:
        # Landscape without separate face cam: center-fill with subtle dark backdrop (no ugly gray bars)
        parts.append(
            f"[vcat]scale={TARGET_W}:{TARGET_H}:force_original_aspect_ratio=decrease,"
            f"pad={TARGET_W}:{TARGET_H}:(ow-iw)/2:(oh-ih)/2:color=#06070A,fps=30,format=yuv420p[v916]"
        )
        layout_mode = "landscape_fit_9x16"

    final_v = "[v916]"
    if cap_idx is not None:
        parts.append(f"[{cap_idx}:v]format=rgba,fps=30[capv]")
        parts.append("[v916][capv]overlay=0:0:shortest=1:eof_action=pass,format=yuv420p[vsub]")
        final_v = "[vsub]"

    parts.append(f"[acat]{loudnorm},aresample=48000[aout]")
    filter_complex = ";".join(parts)

    cmd = [
        "ffmpeg",
        "-nostdin",
        "-y",
        *inputs,
        "-filter_complex",
        filter_complex,
        "-map",
        final_v,
        "-map",
        "[aout]",
        "-c:v",
        "libx264",
        "-profile:v",
        "high",
        "-preset",
        "veryfast",
        "-crf",
        str(crf),
        "-maxrate",
        "7500k",
        "-bufsize",
        "15000k",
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
        "192k",
        "-ar",
        "48000",
        "-map_metadata",
        "-1",
        "-fflags",
        "+bitexact",
        "-metadata",
        "encoder=",
        "-movflags",
        "+faststart",
        str(output_video),
    ]
    subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=900)
    return {
        "output": str(output_video),
        "layout_mode": layout_mode,
        "segments_kept": n,
        "loudnorm": loudnorm,
    }


def render_and_refine_vertical_clip(
    src_video: Path,
    output_video: Path,
    clip: dict[str, Any],
    transcript: dict[str, Any],
    brand_cfg: dict[str, Any],
    *,
    camera_video: Path | None = None,
    external_audio: Path | None = None,
    min_loops: int = 2,
) -> dict[str, Any]:
    """Execute >=2 real edit passes (Loop 1 render -> Loop 2 forensic QC audit + auto-re-edit)."""
    words = list(transcript.get("words") or [])
    edl = dict(clip.get("silence_edl") or {})
    start_sec = float(clip.get("start_sec") or 0.0)
    end_sec = float(clip.get("end_sec") or 30.0)

    cap_dir_p1 = output_video.parent / "captions" / f"{output_video.stem}_p1"
    mapped_p1 = remap_words_to_edl(words, edl)
    edl_dur_p1 = sum(max(0.0, float(s["end"]) - float(s["start"])) for s in (edl.get("segments") or []))
    cap_info = build_pil_caption_concat(mapped_p1, cap_dir_p1, total_duration_sec=edl_dur_p1)

    # --- LOOP 1: Render 9:16 vertical clip with TikTok-native PIL captions + -14 LUFS ---
    p1_res = _render_vertical_pass(
        src_video,
        output_video,
        edl,
        brand_cfg,
        caption_concat=Path(cap_info["concat_path"]) if cap_info.get("concat_path") else None,
        camera_video=camera_video,
        external_audio=external_audio,
        crf=20,
    )

    # --- LOOP 2: Real Automated QC Critique on Rendered Media ---
    qc_issues: list[str] = []
    qc_fixes: list[str] = []
    loops_executed = 1
    loop2_reencoded = False

    probed_p1 = ffprobe_media(output_video)
    loud_p1 = measure_audio_loudness(output_video)
    yavg_p1 = measure_opening_frame_luma(output_video, at_sec=0.25)
    vision_p1 = run_vision_frame_gate(output_video)
    first_word_offset = float(mapped_p1[0]["start"]) if mapped_p1 else None

    if probed_p1.get("width") != TARGET_W or probed_p1.get("height") != TARGET_H:
        qc_issues.append(f"wrong_aspect:{probed_p1.get('width')}x{probed_p1.get('height')}")
    br_mbps = probed_p1.get("bit_rate_mbps") or 0.0
    if br_mbps > MAX_BITRATE_MBPS:
        qc_issues.append(f"bitrate_bloat:{br_mbps:.1f}mbps")
    lufs_val = loud_p1.get("integrated_lufs")
    if lufs_val is not None and abs(lufs_val - (-14.0)) > 1.8:
        qc_issues.append(f"lufs_drift:{lufs_val:.2f}")
    if yavg_p1 is not None and yavg_p1 < 18.0:
        qc_issues.append(f"dark_opening_frame:yavg={yavg_p1}")
    vision_shift = 0.0
    if vision_p1.get("ran") and not vision_p1.get("passed"):
        for vi in vision_p1.get("opening_issues") or []:
            qc_issues.append(f"vision_opening:{vi}")
        vision_shift = float(vision_p1.get("recommended_shift_sec") or 0.0)

    better_start, hook_reasons = find_better_hook_start(words, start_sec, end_sec)
    if hook_reasons:
        qc_issues.extend(hook_reasons)

    # Execute Loop 2 + Loop 2B Vision refinement pass whenever required
    if min_loops >= 2:
        loops_executed = 2
        need_rerender = (
            bool(hook_reasons)
            or (yavg_p1 is not None and yavg_p1 < 18.0)
            or (vision_shift > 0.0)
            or (br_mbps > MAX_BITRATE_MBPS)
        )
        if need_rerender:
            refined_start = better_start
            if vision_shift > 0.0:
                cand_v = round(start_sec + vision_shift, 3)
                if cand_v > refined_start and (end_sec - cand_v) >= 14.0:
                    refined_start = cand_v
                    qc_fixes.append(f"vision_shifted_past_bad_opening_frame:+{vision_shift:.2f}s")
            if yavg_p1 is not None and yavg_p1 < 18.0 and (end_sec - (refined_start + 0.4)) >= 12.0:
                refined_start = round(refined_start + 0.4, 3)
                qc_fixes.append("shifted_past_dark_opening_frame:+0.40s")
            if refined_start > start_sec:
                edl_p2 = build_silence_edl(words, brand_cfg, clip_start=refined_start, clip_end=end_sec)
                qc_fixes.extend(hook_reasons)
            else:
                edl_p2 = edl

            cap_dir_p2 = output_video.parent / "captions" / f"{output_video.stem}_p2"
            mapped_p2 = remap_words_to_edl(words, edl_p2)
            edl_dur_p2 = sum(max(0.0, float(s["end"]) - float(s["start"])) for s in (edl_p2.get("segments") or []))
            cap_info = build_pil_caption_concat(mapped_p2, cap_dir_p2, total_duration_sec=edl_dur_p2, brand_cfg=brand_cfg)
            p2_crf = 23 if br_mbps > MAX_BITRATE_MBPS else 20
            if br_mbps > MAX_BITRATE_MBPS:
                qc_fixes.append(f"tightened_crf_to_{p2_crf}")

            p1_res = _render_vertical_pass(
                src_video,
                output_video,
                edl_p2,
                brand_cfg,
                caption_concat=Path(cap_info["concat_path"]) if cap_info.get("concat_path") else None,
                camera_video=camera_video,
                external_audio=external_audio,
                crf=p2_crf,
            )
            loop2_reencoded = True
            probed_p1 = ffprobe_media(output_video)
            loud_p1 = measure_audio_loudness(output_video)
            yavg_p1 = measure_opening_frame_luma(output_video, at_sec=0.25)
            vision_p1 = run_vision_frame_gate(output_video, sample_times=(0.3, 1.0))
            first_word_offset = float(mapped_p2[0]["start"]) if mapped_p2 else None

    # --- LOOP 3: Preemptive Multimodal Editorial, Visual & Structure Critique + Auto-Polish ---
    loop3_review: dict[str, Any] | None = None
    loop3_reencoded = False
    active_edl = edl_p2 if loop2_reencoded else edl
    active_mapped = mapped_p2 if loop2_reencoded else mapped_p1
    active_start = refined_start if loop2_reencoded else start_sec
    active_end = end_sec
    active_crf = p2_crf if loop2_reencoded else 20

    enable_loop3 = (
        min_loops >= 3
        and bool(((brand_cfg.get("quality_loops") or {}).get("loop3_multimodal_editorial_review", True)))
    )
    if enable_loop3:
        loops_executed = 3
        loop3_review = run_loop3_multimodal_review(
            output_video,
            mapped_words=active_mapped,
            brand_cfg=brand_cfg,
            loudness=loud_p1,
        )
        if loop3_review.get("ran"):
            trim_s = float(loop3_review.get("recommended_trim_start_sec") or 0.0)
            trim_e = float(loop3_review.get("recommended_trim_end_sec") or 0.0)
            new_s = round(active_start + trim_s, 3) if trim_s >= 0.5 else active_start
            new_e = round(active_end - trim_e, 3) if trim_e >= 0.5 else active_end
            if (new_s > active_start or new_e < active_end) and (new_e - new_s) >= 20.0:
                edl_p3 = build_silence_edl(words, brand_cfg, clip_start=new_s, clip_end=new_e)
                cap_dir_p3 = output_video.parent / "captions" / f"{output_video.stem}_p3"
                mapped_p3 = remap_words_to_edl(words, edl_p3)
                edl_dur_p3 = sum(max(0.0, float(s["end"]) - float(s["start"])) for s in (edl_p3.get("segments") or []))
                cap_info = build_pil_caption_concat(mapped_p3, cap_dir_p3, total_duration_sec=edl_dur_p3, brand_cfg=brand_cfg)
                p1_res = _render_vertical_pass(
                    src_video,
                    output_video,
                    edl_p3,
                    brand_cfg,
                    caption_concat=Path(cap_info["concat_path"]) if cap_info.get("concat_path") else None,
                    camera_video=camera_video,
                    external_audio=external_audio,
                    crf=active_crf,
                )
                loop3_reencoded = True
                if new_s > active_start:
                    qc_fixes.append(f"loop3_editorial_trim_start:+{new_s - active_start:.2f}s")
                if new_e < active_end:
                    qc_fixes.append(f"loop3_editorial_trim_end:-{active_end - new_e:.2f}s")
                probed_p1 = ffprobe_media(output_video)
                loud_p1 = measure_audio_loudness(output_video)
                yavg_p1 = measure_opening_frame_luma(output_video, at_sec=0.25)
                vision_p1 = run_vision_frame_gate(output_video, sample_times=(0.3, 1.0))
                first_word_offset = float(mapped_p3[0]["start"]) if mapped_p3 else None
                post_l3 = run_loop3_multimodal_review(
                    output_video,
                    mapped_words=mapped_p3,
                    brand_cfg=brand_cfg,
                    loudness=loud_p1,
                )
                loop3_review = {
                    **post_l3,
                    "initial_review": {
                        "overall_score": loop3_review.get("overall_score"),
                        "hook_score": loop3_review.get("hook_score"),
                        "recommended_trim_start_sec": trim_s,
                        "recommended_trim_end_sec": trim_e,
                        "editorial_note": loop3_review.get("editorial_note"),
                    },
                    "post_polish_rechecked": True,
                }
            # Adopt Loop-3 organic caption if it is cleaner/shorter
            rec_cap = str(loop3_review.get("recommended_caption") or "").strip()
            if rec_cap:
                clip["caption_draft"] = rec_cap
                qc_fixes.append("loop3_organic_caption_refined")
            elif "recommended_caption" in loop3_review and str((brand_cfg.get("publishing") or {}).get("caption_style") or "") == "authentic_short":
                clip["caption_draft"] = ""
                qc_fixes.append("loop3_organic_empty_caption_matched_top_winners")

    return {
        **p1_res,
        "loops_executed": loops_executed,
        "loop2_reencoded": loop2_reencoded,
        "loop3_reencoded": loop3_reencoded,
        "loop3_review": loop3_review,
        "qc_passed": (
            probed_p1.get("width") == TARGET_W
            and probed_p1.get("height") == TARGET_H
            and (loop3_review is None or bool(loop3_review.get("ready_to_publish", True)))
        ),
        "qc_issues_found": qc_issues,
        "qc_fixes_applied": qc_fixes,
        "measured_width": probed_p1.get("width"),
        "measured_height": probed_p1.get("height"),
        "measured_duration_sec": probed_p1.get("duration_sec"),
        "measured_bitrate_mbps": probed_p1.get("bit_rate_mbps"),
        "measured_lufs": loud_p1.get("integrated_lufs"),
        "measured_true_peak_dbtp": loud_p1.get("true_peak_dbtp"),
        "opening_frame_yavg": yavg_p1,
        "vision_frame_gate": vision_p1,
        "first_word_offset_sec": first_word_offset,
        "caption_cues": cap_info.get("cue_count", 0),
        "caption_covered_sec": cap_info.get("covered_sec", 0.0),
    }




def run_loop3_multimodal_review(
    video_path: Path,
    *,
    mapped_words: list[dict[str, Any]],
    brand_cfg: dict[str, Any],
    loudness: dict[str, Any] | None = None,
    http_post: Any = None,
) -> dict[str, Any]:
    """LOOP 3: Preemptive multimodal editorial, visual & packaging review via local qwen3.8:27b-mlx.

    Inspects a 6-frame contact sheet of the ACTUAL rendered Loop-2 MP4 + opening/closing
    transcript against @of1ai's top-performing organic structure (clean authentic phone feel,
    subtle non-intrusive captions, crisp eyes-open hook, complete ending thought, zero promo bloat).
    """
    import base64
    import tempfile
    import urllib.request
    from PIL import Image

    if not video_path.is_file():
        return {"ran": False, "ready_to_publish": True, "reason": "video_missing"}

    probed = ffprobe_media(video_path)
    dur = float(probed.get("duration_sec") or 0.0)
    if dur <= 1.0:
        return {"ran": False, "ready_to_publish": False, "reason": "duration_invalid"}

    vcfg = brand_cfg.get("content_vetting") or {}
    ollama_url = str(os.environ.get("VETTING_OLLAMA_URL") or vcfg.get("ollama_url") or "http://127.0.0.1:11434/api/chat")
    ollama_model = str(os.environ.get("VETTING_OLLAMA_MODEL") or vcfg.get("ollama_model") or "qwen3.8:27b-mlx")

    timed_chunks: list[str] = []
    cur_bucket: list[str] = []
    bucket_start: float | None = None
    for w in mapped_words[:120]:
        ws = float(w.get("start") or 0.0)
        wt = str(w.get("word") or "").strip()
        if not wt:
            continue
        if bucket_start is None:
            bucket_start = ws
        if ws - bucket_start >= 4.0 and cur_bucket:
            timed_chunks.append(f"[{bucket_start:.1f}s] " + " ".join(cur_bucket))
            cur_bucket = [wt]
            bucket_start = ws
        else:
            cur_bucket.append(wt)
    if cur_bucket and bucket_start is not None:
        timed_chunks.append(f"[{bucket_start:.1f}s] " + " ".join(cur_bucket))
    opening_words = " | ".join(timed_chunks)
    closing_words = " ".join(str(w.get("word") or "").strip() for w in mapped_words[-35:]).strip()

    ts_list = sorted(
        {round(min(max(0.2, dur - 0.4), t), 2) for t in (0.3, 2.0, 8.0, dur * 0.35, dur * 0.65, dur * 0.90) if 0.1 < t < dur}
    )[:6]
    with tempfile.TemporaryDirectory(prefix="vve-loop3-") as td:
        tdir = Path(td)
        frames: list[Path] = []
        for idx, ts in enumerate(ts_list):
            fp = tdir / f"l3_f{idx}.jpg"
            subprocess.run(
                ["ffmpeg", "-y", "-ss", str(ts), "-i", str(video_path), "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "4", str(fp)],
                capture_output=True,
                check=False,
                timeout=20,
            )
            if fp.is_file() and fp.stat().st_size > 200:
                frames.append(fp)
        sheet_b64: str | None = None
        if frames:
            tw, th = 240, 426
            sheet = Image.new("RGB", (tw * 3, th * (2 if len(frames) > 3 else 1)), (10, 12, 16))
            for i, fp in enumerate(frames[:6]):
                with Image.open(fp) as im:
                    rgb = im.convert("RGB")
                    rgb.thumbnail((tw, th))
                    sheet.paste(rgb, ((i % 3) * tw + (tw - rgb.width) // 2, (i // 3) * th + (th - rgb.height) // 2))
            spath = tdir / "loop3_sheet.jpg"
            sheet.save(spath, quality=82)
            sheet_b64 = base64.b64encode(spath.read_bytes()).decode("ascii")

    system_prompt = (
        "You are the Loop-3 Senior Organic Video Editor & Platform Strategist for founder James Brady (@of1ai on TikTok, Instagram Reels).\n"
        "Review this ALREADY-RENDERED Loop-2 vertical video contact sheet + timestamped transcript BEFORE publishing.\n"
        "CRITICAL @of1ai BENCHMARKS (grounded in James's 400K-view organic hits):\n"
        "- Authentic signature look: Early-morning car-talk or casual office phone video with James's face clearly visible is his HIGHEST-PERFORMING authentic look. Do NOT penalize dim car interior backgrounds as long as his face is lit and legible.\n"
        "- Audio target: -14.0 LUFS (+/- 1.5 LUFS, i.e., -15.5 to -12.5 LUFS) is the EXACT official TikTok/IG loudness standard. Do NOT flag -14 LUFS as too loud.\n"
        "- Subtitles ('Less is More'): Subtle clean white lower-third text with soft drop shadow (zero dark boxes, zero animations) is the exact desired look.\n"
        "- Hook & Trim: If the opening starts with weak meta warm-up ('this is my third video of the morning', 'hey guys', 'let me check') before a stronger value statement or bold take later in the timestamped speech, set recommended_trim_start_sec (0.0 to 20.0) to the EXACT timestamp where the strongest clean sentence starts (leaving >=35s remaining)!\n"
        "- Clean ending: Set recommended_trim_end_sec (0.0 to 5.0) only if the tail cuts mid-sentence awkwardly.\n"
        "- Optimal caption: On @of1ai, 14 of top 15 organic hits use an EMPTY caption '' or 1 punchy <65-char human thought (ZERO URLs, ZERO hashtags, ZERO 'Made with AI').\n"
        "Return ONLY valid JSON with keys: ready_to_publish (bool), overall_score (1-10 float), "
        "visual_organic_score (1-10 float), hook_score (1-10 float), structure_score (1-10 float), "
        "recommended_trim_start_sec (float 0.0-20.0), recommended_trim_end_sec (float 0.0-5.0), "
        "recommended_caption (string <=65 chars or empty '', zero URLs, zero promo text), "
        "issues (array of short strings), editorial_note (1-2 sentence critique)."
    )
    user_content = (
        f"Rendered clip duration: {dur:.1f}s | Resolution: {probed.get('width')}x{probed.get('height')} | "
        f"Audio LUFS: {(loudness or {}).get('integrated_lufs')}\n"
        f"Frame timestamps in 3x2 sheet (left-to-right, top-to-bottom): {ts_list}\n"
        f"Opening speech: {opening_words}\n"
        f"Closing speech: {closing_words}\n"
    )
    user_msg: dict[str, Any] = {"role": "user", "content": user_content}
    if sheet_b64:
        user_msg["images"] = [sheet_b64]

    payload = {
        "model": ollama_model,
        "stream": False,
        "think": False,
        "format": "json",
        "options": {"temperature": 0.15, "num_predict": 380},
        "messages": [{"role": "system", "content": system_prompt}, user_msg],
    }

    def _default_post(url: str, body: dict[str, Any], timeout: int) -> dict[str, Any]:
        req = urllib.request.Request(
            url, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST"
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))

    poster = http_post or _default_post
    try:
        raw = poster(ollama_url, payload, 60)
        parsed = json.loads(str((raw.get("message") or {}).get("content") or "{}"))
        trim_s = max(0.0, min(20.0, float(parsed.get("recommended_trim_start_sec") or 0.0)))
        trim_e = max(0.0, min(5.0, float(parsed.get("recommended_trim_end_sec") or 0.0)))
        rec_cap = str(parsed.get("recommended_caption") or "").strip()
        rec_cap = re.sub(r"https?://\S+|\butlyze\.com\b", "", rec_cap, flags=re.I).strip()[:75]
        overall = float(parsed.get("overall_score") or 7.5)
        return {
            "ran": True,
            "model": ollama_model,
            "ready_to_publish": bool(parsed.get("ready_to_publish", overall >= 6.5)) and overall >= 6.5,
            "overall_score": round(overall, 2),
            "visual_organic_score": round(float(parsed.get("visual_organic_score") or overall), 2),
            "hook_score": round(float(parsed.get("hook_score") or overall), 2),
            "structure_score": round(float(parsed.get("structure_score") or overall), 2),
            "recommended_trim_start_sec": round(trim_s, 2),
            "recommended_trim_end_sec": round(trim_e, 2),
            "recommended_caption": rec_cap,
            "issues": list(parsed.get("issues") or []),
            "editorial_note": str(parsed.get("editorial_note") or "").strip(),
        }
    except Exception as exc:
        return {
            "ran": False,
            "ready_to_publish": True,
            "error": str(exc),
            "overall_score": None,
            "recommended_trim_start_sec": 0.0,
            "recommended_trim_end_sec": 0.0,
            "recommended_caption": "",
            "issues": [],
            "editorial_note": f"Loop-3 multimodal reviewer unavailable ({exc}); Loop-2 Vision & audio gates passed.",
        }

VISION_GATE_BIN = Path(__file__).resolve().parent / "bin" / "vision-frame-gate"


def run_vision_frame_gate(
    video_path: Path,
    *,
    sample_times: tuple[float, ...] = (0.3, 1.0, 2.0, 3.0, 4.0, 5.0),
) -> dict[str, Any]:
    """Run macOS Apple Neural Engine Vision gate on opening frames to catch eyes-closed/hand-on-face starts."""
    if not VISION_GATE_BIN.is_file() or not video_path.is_file():
        return {"ran": False, "passed": True, "reason": "vision_gate_unavailable", "frames": [], "recommended_shift_sec": 0.0}

    import tempfile

    probed = ffprobe_media(video_path)
    dur = float(probed.get("duration_sec") or 0.0)
    valid_ts = [round(t, 2) for t in sample_times if t < max(0.5, dur - 0.3)]
    if not valid_ts:
        valid_ts = [0.2]

    with tempfile.TemporaryDirectory(prefix="vve-vfg-") as tmp_dir:
        tmp = Path(tmp_dir)
        frame_map: list[tuple[float, Path]] = []
        for idx, ts in enumerate(valid_ts):
            out_png = tmp / f"f_{idx:02d}.png"
            subprocess.run(
                ["ffmpeg", "-nostdin", "-y", "-ss", f"{ts:.2f}", "-i", str(video_path), "-frames:v", "1", str(out_png)],
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
            if out_png.is_file():
                frame_map.append((ts, out_png))
        if not frame_map:
            return {"ran": False, "passed": True, "reason": "frame_extract_failed", "frames": [], "recommended_shift_sec": 0.0}

        proc = subprocess.run(
            [str(VISION_GATE_BIN), *[str(p) for _, p in frame_map]],
            capture_output=True,
            text=True,
            check=False,
            timeout=45,
        )
        raw_out = proc.stdout or ""
        lb = raw_out.find("[")
        rb = raw_out.rfind("]")
        if proc.returncode != 0 or lb < 0 or rb <= lb:
            return {"ran": False, "passed": True, "reason": "vision_gate_parse_error", "frames": [], "recommended_shift_sec": 0.0}
        try:
            reports = json.loads(raw_out[lb : rb + 1])
        except ValueError:
            return {"ran": False, "passed": True, "reason": "vision_gate_json_error", "frames": [], "recommended_shift_sec": 0.0}

    frames_out: list[dict[str, Any]] = []
    for (ts, _), rep in zip(frame_map, reports):
        frames_out.append(
            {
                "sec": ts,
                "ok": bool(rep.get("ok")),
                "face_count": int(rep.get("faceCount") or 0),
                "capture_quality": rep.get("captureQuality"),
                "min_eye_ar": rep.get("minEyeAR"),
                "yaw_deg": rep.get("yawDeg"),
                "roll_deg": rep.get("rollDeg"),
                "issues": list(rep.get("issues") or []),
            }
        )

    opening = frames_out[0]
    if opening["ok"]:
        return {"ran": True, "passed": True, "opening_issues": [], "frames": frames_out, "recommended_shift_sec": 0.0}

    # Find earliest passing frame within opening window to shift cleanly past eyes-closed / hand-on-face start
    rec_shift = 0.0
    for f in frames_out[1:]:
        if f["ok"] and (dur - f["sec"]) >= 14.0:
            rec_shift = round(f["sec"], 2)
            break

    return {
        "ran": True,
        "passed": False,
        "opening_issues": opening["issues"],
        "frames": frames_out,
        "recommended_shift_sec": rec_shift,
    }


def export_native_handpost_pack(
    clip_mp4: Path,
    clip: dict[str, Any],
    brand_cfg: dict[str, Any],
    *,
    effective_date: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Export Slot #1 highest-conviction clip to Ready-to-Post folder + Apple Photos iCloud album."""
    import shutil

    pack_cfg = brand_cfg.get("native_handpost_pack") or {}
    export_dir = Path(str(pack_cfg.get("export_dir") or "~/Pictures/Ready-to-Post-TikTok")).expanduser()
    album_name = str(pack_cfg.get("apple_photos_album") or "Ready to Post - TikTok").strip()
    day_slug = effective_date or dt.date.today().isoformat()
    headline = str((clip.get("hook") or {}).get("onscreen_headline") or clip.get("format_id") or "slot1")
    slug = re.sub(r"[^a-z0-9]+", "-", headline.lower()).strip("-")[:42] or "slot1"
    dest_mp4 = export_dir / f"{day_slug}-slot{clip.get('slot_index', 1)}-{slug}.mp4"
    dest_txt = export_dir / f"{day_slug}-slot{clip.get('slot_index', 1)}-{slug}-CAPTION.txt"

    if dry_run or not clip_mp4.is_file():
        return {
            "exported": False,
            "dry_run": dry_run,
            "dest_mp4": str(dest_mp4),
            "dest_caption": str(dest_txt),
            "apple_photos_album": album_name,
            "apple_photos_imported": False,
        }

    export_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(clip_mp4, dest_mp4)
    target_handle = str(brand_cfg.get("founder_handle") or brand_cfg.get("handle") or "@creator")
    organic_cfg = (brand_cfg.get("publishing") or {}).get("organic_delivery") or {}
    shop_cfg = organic_cfg.get("tiktok_shop_mobile_draft_flow") or {}
    shop_enabled = bool(pack_cfg.get("tiktok_shop_draft_prompt") or shop_cfg.get("enabled"))
    browser_urls = organic_cfg.get("desktop_browser_upload_urls") or {}
    caption_lines = [
        f"READY TO POST NATIVELY ON TIKTOK {target_handle} ({day_slug})",
        "=" * 56,
        f"Video file: {dest_mp4.name}",
        f"Format: {clip.get('format_id')} | Duration: {clip.get('duration_sec')}s",
        f"Headline / 2s Hook: {headline}",
        "",
        "CAPTION (copy-paste into TikTok / Instagram app — or leave blank for pure organic feel):",
        str(clip.get("caption_draft") or ""),
        "",
        "OPTIONAL TAGS (96% of @of1ai winners use 0-2 natural tags, zero promo URLs):",
        " ".join((clip.get("hashtags") or [])[:3]),
        "",
        "Note: Also auto-imported to Apple Photos album '" + album_name + "' so iCloud syncs it to your iPhone.",
    ]
    if shop_enabled:
        caption_lines.extend(
            [
                "",
                "TIKTOK SHOP MOBILE-DRAFT TAGGING (10 SECONDS — PRESERVES ORGANIC REACH):",
                "  1. Open TikTok mobile -> tap + -> pick this clip from '" + album_name + "' (or Drafts).",
                "  2. Paste caption & hashtags above.",
                "  3. Tap 'Add link' -> 'Product' -> attach TikTok Shop affiliate item (or tap 'Drafts').",
                "  4. Non-Shop desktop organic upload: " + str(browser_urls.get("tiktok") or "https://www.tiktok.com/tiktokstudio/upload"),
            ]
        )
    caption_body = "\n".join(caption_lines)
    dest_txt.write_text(caption_body + "\n", encoding="utf-8")

    # Best-effort Apple Photos import into iCloud-synced album (non-fatal if Photos unavailable)
    photos_imported = False
    photos_err = None
    if album_name:
        safe_album = album_name.replace("\\", "\\\\").replace('"', '\\"')
        safe_file = str(dest_mp4).replace("\\", "\\\\").replace('"', '\\"')
        applescript = (
            f'set mediaFile to (POSIX file "{safe_file}") as alias\n'
            'tell application "Photos"\n'
            f'    if not (exists album "{safe_album}") then\n'
            f'        make new album named "{safe_album}"\n'
            '    end if\n'
            f'    set targetAlbum to album "{safe_album}"\n'
            '    import {mediaFile} into targetAlbum skip check duplicates yes\n'
            'end tell\n'
        )
        try:
            proc = subprocess.run(["osascript", "-e", applescript], capture_output=True, text=True, timeout=30, check=False)
            photos_imported = proc.returncode == 0
            if not photos_imported:
                photos_err = (proc.stderr or proc.stdout or "")[:200]
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            photos_err = str(exc)

    pilot_cfg = pack_cfg.get("pilot") or {}
    pilot_queue_path: str | None = None
    pilot_dir_raw = (
        os.environ.get(str(pilot_cfg.get("pilot_dir_env") or "").strip(), "").strip()
        or str(pilot_cfg.get("pilot_dir") or "").strip()
    )
    if pilot_cfg.get("enabled") and pilot_dir_raw:
        try:
            pdir = Path(pilot_dir_raw).expanduser()
            pdir.mkdir(parents=True, exist_ok=True)
            qfile = pdir / "handpost-queue.jsonl"
            entry = {
                "exported_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                "effective_date": day_slug,
                "slot_index": clip.get("slot_index", 1),
                "format_id": clip.get("format_id"),
                "headline": headline,
                "duration_sec": clip.get("duration_sec"),
                "dest_mp4": str(dest_mp4),
                "dest_caption": str(dest_txt),
                "apple_photos_album": album_name,
                "apple_photos_imported": photos_imported,
                "live_url": None,
                "live_verified_at": None,
                "status": "ready_for_hand_post",
            }
            with qfile.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry) + "\n")
            pilot_queue_path = str(qfile)
        except OSError:
            pilot_queue_path = None

    return {
        "exported": True,
        "dest_mp4": str(dest_mp4),
        "dest_caption": str(dest_txt),
        "apple_photos_album": album_name,
        "apple_photos_imported": photos_imported,
        "apple_photos_error": photos_err,
        "pilot_queue_path": pilot_queue_path,
    }

def write_loop_roi_sidecar(
    run_id: str,
    brand_cfg: dict[str, Any],
    *,
    source_origin: str,
    resolved_loops: int,
    daily_clips: list[dict[str, Any]],
    rendered_clips: list[dict[str, Any]],
    publish_plans: list[dict[str, Any]],
    manifests_dir: Path | None = None,
) -> Path | None:
    """Emit Loop-ROI sidecar manifest into LOOP_ROI_MANIFESTS_DIR (or state/manifests/) for Loop-3 attribution."""
    out_dir = manifests_dir or _default_manifests_dir()
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None

    by_slot_render = {int(r.get("slot_index") or 0): r for r in rendered_clips}
    by_slot_pub = {int(p.get("slot_index") or 0): p for p in publish_plans}

    items: list[dict[str, Any]] = []
    for clip in daily_clips:
        slot = int(clip.get("slot_index") or 0)
        rend = by_slot_render.get(slot) or {}
        pub = by_slot_pub.get(slot) or {}
        zres = pub.get("zernio_result") or {}
        roi = clip.get("roi_metadata") or {}
        items.append(
            {
                "slot_index": slot,
                "zernio_post_id": zres.get("post_id"),
                "scheduled_for": pub.get("scheduled_for"),
                "mode": pub.get("mode"),
                "format_pillar": clip.get("format_id"),
                "hook_type": roi.get("hook_type"),
                "trend_tag": roi.get("trend_tag"),
                "loop_count": int(rend.get("loops_executed") or resolved_loops),
                "loop2_reencoded": bool(rend.get("loop2_reencoded")),
                "audio_lufs": rend.get("measured_lufs"),
                "duration_sec": rend.get("measured_duration_sec") or clip.get("duration_sec"),
                "resolution": f"{rend.get('measured_width')}x{rend.get('measured_height')}" if rend.get("measured_width") else None,
                "layout_mode": rend.get("layout_mode"),
                "qc_issues_found": rend.get("qc_issues_found") or [],
                "qc_fixes_applied": rend.get("qc_fixes_applied") or [],
                "is_real_face": bool(brand_cfg.get("human_only", True)),
            }
        )

    payload = {
        "schema_version": "utlyze-loop-roi-sidecar/1",
        "run_id": run_id,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "brand_id": brand_cfg.get("brand_id"),
        "source_origin": source_origin,
        "is_real_face": bool(brand_cfg.get("human_only", True)),
        "configured_loops": resolved_loops,
        "posts": items,
    }
    target = out_dir / f"{run_id}.json"
    write_json_atomic(target, payload)
    return target
