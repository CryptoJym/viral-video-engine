"""Apply separate hook, crop, caption, and pacing decisions to one master."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from pipeline.adapters.local_cap import sha256_file
from pipeline.programmatic.base_builder import BaseVideo, ENCODE_VIDEO, FPS, ffmpeg, loudness, voice_filter
from pipeline.programmatic.storyboard import channel_utm, cta_url


@dataclass(frozen=True)
class Channel:
    size: tuple[int, int]
    safe: tuple[int, int, int, int]
    seconds: int
    hook_seconds: float
    hook: str
    words: int
    medium: str
    placement: str


CHANNELS = {
    "tiktok": Channel((1080, 1920), (80, 288, 888, 1248), 26, 2.4,
                      "Can your process catch this?", 3, "short_video", "caption"),
    "youtube": Channel((1080, 1920), (100, 310, 900, 1240), 28, 2.8,
                       "Run this check before launch", 5, "short_video", "caption"),
    "instagram": Channel((1080, 1920), (90, 420, 888, 1248), 27, 3.2,
                          "Save this for your next review", 4, "reel", "caption"),
    "twitter": Channel((1280, 720), (144, 82, 1136, 630), 24, 2.0,
                        "One small test. Clear proof.", 6, "social_thread", "reply"),
    "linkedin": Channel((1080, 1350), (112, 172, 968, 1130), 30, 4.4,
                         "Give your team a check they can repeat", 7, "feed_video", "first_comment"),
}
LABELS = {"youtube": "shorts", "twitter": "video-thread", "instagram": "reel"}


def _font(size: int):
    for name in ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def _draw_text(draw: ImageDraw.ImageDraw, text: str, bounds: tuple[int, int, int, int],
               *, size: int, accent: str) -> tuple[int, int, int, int]:
    left, top, right, bottom = bounds
    inset, gap = 22, 12
    max_width = right - left - 2 * inset
    for font_size in range(size, 19, -2):
        font = _font(font_size)
        lines = [""]
        for word in text.split():
            expanded = f"{lines[-1]} {word}".strip()
            if lines[-1] and draw.textlength(expanded, font=font) > max_width:
                lines.append(word)
            else:
                lines[-1] = expanded
        wrapped = "\n".join(lines)
        x0, y0, x1, y1 = draw.multiline_textbbox((0, 0), wrapped, font=font, spacing=gap)
        if x1 - x0 <= max_width and y1 - y0 <= bottom - top - 2 * inset:
            box = (left, top, left + x1 - x0 + inset * 2, top + y1 - y0 + inset * 2)
            draw.rounded_rectangle(box, radius=14, fill=(6, 7, 10, 240))
            draw.rectangle((left, top + 12, left + 4, box[3] - 12), fill=accent)
            draw.multiline_text((left + inset - x0, top + inset - y0), wrapped, font=font,
                                fill="#F4F6F9", spacing=gap)
            return box
    raise ValueError("Overlay text does not fit its safe zone")


def _captions(base: BaseVideo, profile: Channel, speed: float) -> list[dict]:
    raw = base.renderer == "redacted_recording"
    if raw:
        result = []
        for index in range(0, len(base.cues), profile.words):
            group = base.cues[index:index + profile.words]
            start = group[0]["start"]
            end = group[-1]["start"] + group[-1]["duration"]
            if end > start:
                result.append({"start": start / speed, "end": end / speed,
                               "text": " ".join(item["voice"] for item in group)})
        return result
    result = []
    for cue in base.cues:
        words = cue["voice"].split()
        if not words:
            continue
        spoken_seconds = cue.get("spoken_duration", cue["duration"])
        for idx in range(0, len(words), profile.words):
            end = min(idx + profile.words, len(words))
            result.append({
                "start": (cue["start"] + spoken_seconds * idx / len(words)) / speed,
                "end": (cue["start"] + spoken_seconds * end / len(words)) / speed,
                "text": " ".join(words[idx:end]),
            })
    return result


def _overlay_files(folder: Path, profile: Channel, captions: list[dict]) -> tuple[Path, list]:
    folder.mkdir(parents=True, exist_ok=True)
    hook_frames = round(FPS * profile.hook_seconds)
    total_frames = profile.seconds * FPS
    events = {0, hook_frames, total_frames}
    segments = []
    for caption in captions:
        start = max(0, min(total_frames, round(caption["start"] * FPS)))
        end = max(start, min(total_frames, round(caption["end"] * FPS)))
        if end > start:
            segments.append((start, end, caption["text"]))
            events.update((start, end))
    left, top, right, bottom = profile.safe
    lines = ["ffconcat version 1.0"]
    boxes = []
    points = sorted(events)
    for index, (start, end) in enumerate(zip(points, points[1:])):
        canvas = Image.new("RGBA", profile.size)
        draw = ImageDraw.Draw(canvas)
        if start < hook_frames:
            boxes.append(_draw_text(draw, profile.hook, (left, top, right, top + (bottom - top) // 2),
                                    size=76 if profile.size[1] > 1000 else 56, accent="#FF5A36"))
        caption = next((text for begin, finish, text in segments if begin <= start < finish), "")
        if caption:
            caption_top = top + round((bottom - top) * 0.70)
            boxes.append(_draw_text(draw, caption, (left, caption_top, right, bottom),
                                    size=58 if profile.size[1] > 1000 else 40, accent="#3B7BFF"))
        filename = f"card-{index:03}.png"
        canvas.save(folder / filename, compress_level=1)
        lines.extend((f"file '{filename}'", f"option framerate {FPS}", f"duration {(end - start) / FPS:.9f}"))
    lines.extend((f"file '{filename}'", f"option framerate {FPS}"))
    concat = folder / "cards.ffconcat"
    concat.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return concat, boxes


def retune_channels(
    base: BaseVideo, board: dict, out: Path, channels: list[str] | None = None,
) -> list[dict]:
    out.mkdir(parents=True, exist_ok=True)
    digest = sha256_file(base.path)
    variants = []
    for platform in channels or CHANNELS:
        spec = CHANNELS[platform]
        width, height = spec.size
        speed = board["duration"] / spec.seconds
        captions = _captions(base, spec, speed)
        overlay, boxes = _overlay_files(out / f"{platform}-cards", spec, captions)
        if base.renderer == "redacted_recording":
            crop = (f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                    f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=0x06070A")
            framing = "fit-and-pad"
        else:
            # Preserve the central art in wide versions without stretching the master.
            crop = (f"scale={width}:{height}:force_original_aspect_ratio=increase:force_divisible_by=2,"
                    f"crop={width}:{height}")
            framing = "center-crop"
        path = out / f"{platform}.mp4"
        ffmpeg(
            "-i", base.path, "-f", "concat", "-safe", "0", "-i", overlay,
            "-filter_complex", f"[0:v]setpts=PTS/{speed:.9f},{crop},setsar=1,fps={FPS}[picture];"
            "[picture][1:v]overlay=eof_action=repeat[v]",
            "-map", "[v]", "-map", "0:a:0", "-map_metadata", "-1",
            "-af", voice_filter(base.path, duration=spec.seconds, speed=speed),
            "-t", str(spec.seconds), *ENCODE_VIDEO, "-c:a", "aac", "-b:a", "192k", path,
        )
        measured = loudness(path)
        lufs, true_peak = float(measured["input_i"]), float(measured["input_tp"])
        if abs(lufs + 14) > 1 or true_peak > -1.5:
            raise ValueError(f"{platform} audio outside target: {lufs} LUFS, {true_peak} dBTP")
        cover = None
        if platform == "instagram":
            cover = out / "instagram-cover.png"
            ffmpeg("-ss", "0", "-i", path, "-frames:v", "1", cover)
        variant = LABELS.get(platform, "video")
        utm = channel_utm(board, platform, variant, spec.medium)
        variants.append({
            "platform": platform, "kind": "video", "media_path": str(path),
            "cover_path": str(cover) if cover else None, "base_sha256": digest,
            "duration_sec": spec.seconds, "size": list(spec.size), "safe_zone": list(spec.safe),
            "overlay_boxes": boxes, "framing": framing, "speed": round(speed, 6),
            "hook": spec.hook, "hook_duration_sec": spec.hook_seconds,
            "caption_words_per_card": spec.words, "target_lufs": -14, "integrated_lufs": lufs,
            "true_peak_dbtp": true_peak, "cta_url": cta_url(utm), "utm": utm,
            "cta_placement": spec.placement,
        })
    return variants
