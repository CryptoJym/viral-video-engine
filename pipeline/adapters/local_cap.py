"""Local inbox and Cap `.cap` bundle ingest adapter.

Scans configured local folders AND Cap automatic deposit directories:
- Strictly SKIPS `.cap` bundles whose `recording-meta.json` reports `"InProgress"`
  or contains zero completed segments.
- Strictly SKIPS `.recovery-*` folders, `.upload-locks/`, and incomplete temp files.
- Extracts raw 4K60 `display.mp4`, separate `camera.mp4` (when present), clean mic
  audio (`audio-input.ogg` / `.m4a`), and parses `cursor.json` click coordinates +
  `keyboard.bin` event metadata for automated 4K click-zoom cues.
"""

from __future__ import annotations

import bisect
import fnmatch
import hashlib
import json
import os
import struct
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from pipeline.config import resolve_path

DEFAULT_VIDEO_EXTENSIONS = (".mp4", ".mov", ".m4v", ".mkv")
DEFAULT_SKIP_PATTERNS = (".recovery-*", ".upload-locks", "*.tmp", "*.part", ".*")


@dataclass
class ClickZoomCue:
    """Normalized click position `[0..1]` in display coordinates with timestamp in seconds."""

    time_sec: float
    x: float
    y: float
    modifiers: list[str] = field(default_factory=list)
    segment_index: int = 0


@dataclass
class CapSegment:
    """One recorded segment inside a `.cap` bundle."""

    index: int
    display_path: str | None = None
    display_fps: float | None = None
    camera_path: str | None = None
    camera_fps: float | None = None
    mic_path: str | None = None
    cursor_path: str | None = None
    keyboard_path: str | None = None
    click_cues: list[ClickZoomCue] = field(default_factory=list)
    keyboard_event_bytes: int = 0


@dataclass
class IngestAsset:
    """Unified source asset discovered from a `.cap` bundle or standalone video file."""

    source_kind: str  # "cap_bundle" | "local_video"
    name: str
    root_path: str
    primary_video: str
    source_origin: str = "local_inbox"  # "apple_photos" | "cap_raw" | "downloads" | "cloud_sync" | "local_inbox"
    camera_video: str | None = None
    mic_audio: str | None = None
    sha256: str = ""
    mtime: float = 0.0
    size_bytes: int = 0
    duration_sec: float | None = None
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    segments: list[CapSegment] = field(default_factory=list)
    click_cues: list[ClickZoomCue] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _should_skip_name(name: str, extra_patterns: list[str] | None = None) -> bool:
    patterns = list(DEFAULT_SKIP_PATTERNS) + list(extra_patterns or [])
    if name in (".upload-locks",) or name.startswith(".recovery-"):
        return True
    for pat in patterns:
        if fnmatch.fnmatch(name, pat):
            return True
    return False


def sha256_file(path: Path, *, quick_bytes: int = 0) -> str:
    """Compute SHA-256 of a file (full hash by default; optionally bounded prefix+size)."""
    digest = hashlib.sha256()
    size = path.stat().st_size
    if quick_bytes > 0 and size > quick_bytes * 2:
        digest.update(str(size).encode("utf-8"))
        with path.open("rb") as fh:
            digest.update(fh.read(quick_bytes))
            fh.seek(max(0, size - quick_bytes))
            digest.update(fh.read(quick_bytes))
        return digest.hexdigest()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ffprobe_media(path: Path) -> dict[str, Any]:
    """Probe duration, resolution, fps, and streams via ffprobe if available."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return {}
    if proc.returncode != 0 or not proc.stdout.strip():
        return {}
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {}

    fmt = data.get("format") or {}
    streams = data.get("streams") or []
    vstream = next((s for s in streams if s.get("codec_type") == "video"), None)
    astream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    fps = None
    if vstream:
        rate = vstream.get("avg_frame_rate") or vstream.get("r_frame_rate") or ""
        if "/" in rate:
            num, den = rate.split("/", 1)
            try:
                den_f = float(den)
                if den_f > 0:
                    fps = round(float(num) / den_f, 3)
            except ValueError:
                fps = None

    duration = None
    try:
        if fmt.get("duration"):
            duration = float(fmt["duration"])
    except (TypeError, ValueError):
        duration = None

    rotation = 0
    if vstream:
        for sd in vstream.get("side_data_list") or []:
            if isinstance(sd, dict) and sd.get("rotation") is not None:
                try:
                    rotation = int(round(float(sd["rotation"])))
                    break
                except (TypeError, ValueError):
                    pass
        if rotation == 0:
            rot_tag = (vstream.get("tags") or {}).get("rotate")
            if rot_tag is not None:
                try:
                    rotation = int(round(float(rot_tag)))
                except (TypeError, ValueError):
                    rotation = 0

    coded_w = int(vstream["width"]) if vstream and vstream.get("width") else None
    coded_h = int(vstream["height"]) if vstream and vstream.get("height") else None
    disp_w, disp_h = coded_w, coded_h
    if coded_w and coded_h and (abs(rotation) % 180 == 90):
        disp_w, disp_h = coded_h, coded_w

    bit_rate_mbps = None
    try:
        br = float(fmt.get("bit_rate") or (vstream or {}).get("bit_rate") or 0)
        if br > 0:
            bit_rate_mbps = round(br / 1_000_000.0, 2)
    except (TypeError, ValueError):
        bit_rate_mbps = None

    return {
        "duration_sec": duration,
        "width": disp_w,
        "height": disp_h,
        "coded_width": coded_w,
        "coded_height": coded_h,
        "rotation": rotation,
        "fps": fps,
        "video_codec": vstream.get("codec_name") if vstream else None,
        "color_transfer": vstream.get("color_transfer") if vstream else None,
        "audio_codec": astream.get("codec_name") if astream else None,
        "has_audio": astream is not None,
        "bit_rate_mbps": bit_rate_mbps,
    }


def _extract_cap_status(meta: dict[str, Any]) -> str:
    status_val = meta.get("status")
    if isinstance(status_val, dict):
        return str(status_val.get("status") or "").strip()
    if isinstance(status_val, str):
        return status_val.strip()
    return ""


def parse_cap_cursor_cues(cursor_path: Path, *, segment_index: int = 0) -> list[ClickZoomCue]:
    """Parse Cap `cursor.json` clicks and align each mouse-down to nearest `(x, y)` move."""
    if not cursor_path.is_file():
        return []
    try:
        raw = json.loads(cursor_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(raw, dict):
        return []

    moves = raw.get("moves") or []
    clicks = raw.get("clicks") or []
    move_times: list[float] = []
    move_coords: list[tuple[float, float]] = []
    for mv in moves:
        if not isinstance(mv, dict):
            continue
        t_ms = mv.get("time_ms")
        x = mv.get("x")
        y = mv.get("y")
        if t_ms is None or x is None or y is None:
            continue
        move_times.append(float(t_ms))
        move_coords.append((float(x), float(y)))

    cues: list[ClickZoomCue] = []
    for click in clicks:
        if not isinstance(click, dict) or not click.get("down"):
            continue
        t_ms = click.get("time_ms")
        if t_ms is None:
            continue
        t_ms_f = float(t_ms)
        x, y = 0.5, 0.5
        if move_times:
            idx = bisect.bisect_left(move_times, t_ms_f)
            if idx <= 0:
                x, y = move_coords[0]
            elif idx >= len(move_times):
                x, y = move_coords[-1]
            else:
                before_dt = abs(t_ms_f - move_times[idx - 1])
                after_dt = abs(move_times[idx] - t_ms_f)
                x, y = move_coords[idx - 1] if before_dt <= after_dt else move_coords[idx]
        cues.append(
            ClickZoomCue(
                time_sec=round(t_ms_f / 1000.0, 3),
                x=round(max(0.0, min(1.0, x)), 4),
                y=round(max(0.0, min(1.0, y)), 4),
                modifiers=[str(m) for m in (click.get("active_modifiers") or [])],
                segment_index=segment_index,
            )
        )
    return cues


def inspect_keyboard_bin(keyboard_path: Path) -> int:
    """Return non-zero byte length of a Cap `keyboard.bin` stream (safe read-only check)."""
    if not keyboard_path.is_file():
        return 0
    try:
        data = keyboard_path.read_bytes()
        # Validate header readability without assuming a fragile internal Rust bincode version
        if len(data) >= 8:
            _ = struct.unpack_from("<Q", data, 0)
        return len(data)
    except OSError:
        return 0


def parse_cap_bundle(bundle_dir: Path, *, probe: bool = True) -> tuple[IngestAsset | None, str | None]:
    """Inspect a single `.cap` directory bundle.

    Returns `(asset, skip_reason)`. Any `"InProgress"` bundle or bundle without
    completed segments returns `(None, reason)` and is never ingested.
    """
    if _should_skip_name(bundle_dir.name):
        return None, f"skipped_pattern:{bundle_dir.name}"

    meta_path = bundle_dir / "recording-meta.json"
    if not meta_path.is_file():
        return None, "missing_recording_meta"

    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"invalid_recording_meta:{exc}"

    status = _extract_cap_status(meta)
    if status.lower() == "inprogress":
        return None, "status_in_progress"

    raw_segments = meta.get("segments")
    if not isinstance(raw_segments, list) or not raw_segments:
        return None, "no_completed_segments"

    segments: list[CapSegment] = []
    all_cues: list[ClickZoomCue] = []
    total_size = 0

    for idx, seg in enumerate(raw_segments):
        if not isinstance(seg, dict):
            continue
        disp = seg.get("display") or {}
        cam = seg.get("camera") or {}
        mic = seg.get("mic") or {}
        cursor_rel = seg.get("cursor")
        kb_rel = seg.get("keyboard")

        disp_path = (bundle_dir / disp["path"]) if isinstance(disp, dict) and disp.get("path") else None
        cam_path = (bundle_dir / cam["path"]) if isinstance(cam, dict) and cam.get("path") else None
        mic_path = (bundle_dir / mic["path"]) if isinstance(mic, dict) and mic.get("path") else None
        cur_path = (bundle_dir / cursor_rel) if isinstance(cursor_rel, str) and cursor_rel else None
        kb_path = (bundle_dir / kb_rel) if isinstance(kb_rel, str) and kb_rel else None

        if disp_path and not disp_path.is_file():
            disp_path = None
        if cam_path and not cam_path.is_file():
            cam_path = None
        if mic_path and not mic_path.is_file():
            mic_path = None

        for p in (disp_path, cam_path, mic_path):
            if p and p.is_file():
                total_size += p.stat().st_size

        cues = parse_cap_cursor_cues(cur_path, segment_index=idx) if cur_path else []
        all_cues.extend(cues)
        kb_bytes = inspect_keyboard_bin(kb_path) if kb_path else 0

        segments.append(
            CapSegment(
                index=idx,
                display_path=str(disp_path) if disp_path else None,
                display_fps=float(disp["fps"]) if isinstance(disp, dict) and disp.get("fps") else None,
                camera_path=str(cam_path) if cam_path else None,
                camera_fps=float(cam["fps"]) if isinstance(cam, dict) and cam.get("fps") else None,
                mic_path=str(mic_path) if mic_path else None,
                cursor_path=str(cur_path) if cur_path and cur_path.is_file() else None,
                keyboard_path=str(kb_path) if kb_path and kb_path.is_file() else None,
                click_cues=cues,
                keyboard_event_bytes=kb_bytes,
            )
        )

    primary_seg = next((s for s in segments if s.display_path), None)
    if not primary_seg or not primary_seg.display_path:
        return None, "missing_display_track"

    primary_path = Path(primary_seg.display_path)
    meta_hash = sha256_file(meta_path)
    probe_info = ffprobe_media(primary_path) if probe else {}

    # Sum durations across all segments when probing multi-segment Cap recordings
    total_duration = probe_info.get("duration_sec")
    if probe and len(segments) > 1:
        dur_sum = 0.0
        for s in segments:
            if s.display_path:
                seg_probe = ffprobe_media(Path(s.display_path))
                if seg_probe.get("duration_sec"):
                    dur_sum += float(seg_probe["duration_sec"])
        if dur_sum > 0:
            total_duration = round(dur_sum, 3)

    notes = []
    if len(segments) > 1:
        notes.append(f"multi_segment_cap:{len(segments)}")
    if not primary_seg.camera_path:
        notes.append("screen_and_voice_only_no_camera")

    asset = IngestAsset(
        source_kind="cap_bundle",
        source_origin="cap_raw",
        name=str(meta.get("pretty_name") or bundle_dir.stem),
        root_path=str(bundle_dir),
        primary_video=str(primary_path),
        camera_video=primary_seg.camera_path,
        mic_audio=primary_seg.mic_path,
        sha256=meta_hash,
        mtime=meta_path.stat().st_mtime,
        size_bytes=total_size,
        duration_sec=total_duration,
        width=probe_info.get("width"),
        height=probe_info.get("height"),
        fps=probe_info.get("fps") or primary_seg.display_fps,
        segments=segments,
        click_cues=all_cues,
        notes=notes,
    )
    return asset, None


def concat_cap_segments(asset: IngestAsset, work_dir: Path) -> dict[str, str | None]:
    """Concatenate multi-segment Cap tracks into unified display/camera/mic files via FFmpeg."""
    work_dir.mkdir(parents=True, exist_ok=True)
    if asset.source_kind != "cap_bundle" or len(asset.segments) <= 1:
        return {
            "display": asset.primary_video,
            "camera": asset.camera_video,
            "mic": asset.mic_audio,
        }

    outputs: dict[str, str | None] = {"display": None, "camera": None, "mic": None}
    track_specs = (
        ("display", "display_path", "display_concat.mp4", ["-c", "copy"]),
        ("camera", "camera_path", "camera_concat.mp4", ["-c", "copy"]),
        ("mic", "mic_path", "mic_concat.wav", ["-c:a", "pcm_s16le", "-ar", "48000", "-ac", "1"]),
    )
    for key, attr, out_name, codec_args in track_specs:
        files = [getattr(seg, attr) for seg in asset.segments if getattr(seg, attr)]
        if not files:
            continue
        if len(files) == 1:
            outputs[key] = files[0]
            continue
        list_file = work_dir / f"{key}_concat.txt"
        lines = [f"file '{Path(f).as_posix().replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'" for f in files]
        list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        out_path = work_dir / out_name
        cmd = [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_file),
            *codec_args,
            str(out_path),
        ]
        subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=600)
        outputs[key] = str(out_path)
    return outputs


def _iter_video_files(folder: Path, skip_patterns: list[str], *, max_depth: int = 4) -> list[Path]:
    """Walk `folder` up to `max_depth` for video files, skipping `.cap` internals and ignored dirs."""
    found: list[Path] = []
    base_depth = len(folder.parts)
    for root, dirnames, filenames in os.walk(folder):
        root_path = Path(root)
        depth = len(root_path.parts) - base_depth
        if depth >= max_depth:
            dirnames[:] = []
        else:
            dirnames[:] = [
                d
                for d in dirnames
                if not d.endswith(".cap")
                and not d.endswith(".app")
                and d not in ("node_modules", "__pycache__")
                and not _should_skip_name(d, skip_patterns)
            ]
        for fname in filenames:
            if _should_skip_name(fname, skip_patterns):
                continue
            found.append(root_path / fname)
    found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return found


def scan_local_and_cap(
    brand_cfg: dict[str, Any],
    *,
    extra_dirs: list[Path | str] | None = None,
    probe: bool = True,
    max_items: int = 20,
) -> dict[str, Any]:
    """Scan Cap automatic deposit dir + local/staging folders (including nested subdirs) for ready videos."""
    ingest = brand_cfg.get("ingest") or {}
    extensions = tuple(ext.lower() for ext in (ingest.get("extensions") or DEFAULT_VIDEO_EXTENSIONS))
    skip_patterns = list(ingest.get("skip_patterns") or [])
    skip_sponsored = [s.upper() for s in (ingest.get("skip_sponsored_filenames") or [])]

    assets: list[IngestAsset] = []
    skipped: list[dict[str, str]] = []

    # 1. Cap automatic deposit folder (highest priority when prefer_raw_cap_tracks is true)
    cap_dir_raw = os.environ.get("CAP_RECORDINGS_DIR") or ingest.get("cap_recordings_dir") or ""
    if cap_dir_raw:
        cap_dir = resolve_path(cap_dir_raw)
        if cap_dir.is_dir():
            for entry in sorted(cap_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
                if _should_skip_name(entry.name, skip_patterns):
                    skipped.append({"path": entry.name, "reason": "skip_pattern"})
                    continue
                if entry.is_dir() and entry.suffix == ".cap":
                    asset, reason = parse_cap_bundle(entry, probe=probe)
                    if asset:
                        assets.append(asset)
                    elif reason:
                        skipped.append({"path": entry.name, "reason": reason})

    # 2. Cloud staging directories + local inbox / Downloads directories (supports nested subfolders)
    dir_entries: list[tuple[str | Path, bool]] = [(d, True) for d in (extra_dirs or []) if d]
    env_downloads = os.environ.get("LOCAL_DOWNLOADS_DIR")
    if env_downloads:
        dir_entries.append((env_downloads, False))
    for raw_d in ingest.get("local_dirs") or []:
        if raw_d:
            dir_entries.append((raw_d, False))
    env_inbox = os.environ.get("LOCAL_INBOX_DIR")
    if env_inbox:
        dir_entries.append((env_inbox, False))

    downloads_home = (Path.home() / "Downloads").resolve()
    env_downloads_resolved = resolve_path(env_downloads) if env_downloads else None

    seen_dirs: set[Path] = set()
    seen_files: set[Path] = set()
    for raw_dir, is_cloud_staged in dir_entries:
        folder = resolve_path(raw_dir)
        if folder in seen_dirs or not folder.is_dir():
            continue
        seen_dirs.add(folder)
        is_downloads_dir = (
            folder == downloads_home
            or (env_downloads_resolved is not None and folder == env_downloads_resolved)
            or folder.name.lower() == "downloads"
        )
        origin_tag = "cloud_sync" if is_cloud_staged else ("downloads" if is_downloads_dir else "local_inbox")
        candidates = _iter_video_files(folder, skip_patterns)
        for file_path in candidates:
            resolved_file = file_path.resolve()
            if resolved_file in seen_files:
                continue
            seen_files.add(resolved_file)
            if file_path.suffix.lower() not in extensions:
                continue
            upper_name = file_path.name.upper()
            if any(marker in upper_name for marker in skip_sponsored):
                skipped.append({"path": file_path.name, "reason": "sponsored_filename_guard"})
                continue
            probe_info = ffprobe_media(file_path) if probe else {}
            assets.append(
                IngestAsset(
                    source_kind="local_video",
                    source_origin=origin_tag,
                    name=file_path.stem,
                    root_path=str(folder),
                    primary_video=str(file_path),
                    sha256=sha256_file(file_path, quick_bytes=1 << 20),
                    mtime=file_path.stat().st_mtime,
                    size_bytes=file_path.stat().st_size,
                    duration_sec=probe_info.get("duration_sec"),
                    width=probe_info.get("width"),
                    height=probe_info.get("height"),
                    fps=probe_info.get("fps"),
                    notes=["cloud_staged"] if is_cloud_staged else ([origin_tag] if is_downloads_dir else []),
                )
            )
            if len(assets) >= max_items:
                break

    # Prefer raw Cap bundles over 720p flat exports when configured
    prefer_cap = bool(ingest.get("prefer_raw_cap_tracks", False))
    assets.sort(
        key=lambda a: (
            0 if (prefer_cap and a.source_kind == "cap_bundle") else 1,
            -a.mtime,
        )
    )
    return {
        "assets": [a.to_dict() for a in assets[:max_items]],
        "skipped": skipped,
        "count": min(len(assets), max_items),
    }
