"""Word-level transcription, silence trimming, mistake filtering, and -14 LUFS loudnorm.

Backends supported (configured via `TRANSCRIBE_BACKEND` or auto-detected):
- `mlx-whisper` (Apple Silicon accelerated via CLI or `uv run --with mlx-whisper`)
- `whisper` (OpenAI Whisper CLI with `--word_timestamps True`)
- `whisper-cli` (whisper.cpp CLI)
- `elevenlabs` (ElevenLabs Scribe v1 REST API with word-level timestamps)

Silence trimming respects per-brand `--gap`, head-pad <= 0.15s, AND format-level
`silence_trim_bypass` (e.g., Camille's Format C candid comedy preserves pauses!).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass
class WordToken:
    text: str
    start: float
    end: float


@dataclass
class KeepSegment:
    start: float
    end: float
    reason: str = "speech"


def _normalize_word(word: str) -> str:
    return re.sub(r"[^a-z0-9']+", "", word.lower())


def detect_available_transcribe_backends() -> dict[str, bool]:
    """Inspect local binaries and API keys for transcription readiness."""
    return {
        "mlx_whisper_cli": shutil.which("mlx_whisper") is not None,
        "uv": shutil.which("uv") is not None,
        "whisper_cli_python": shutil.which("whisper") is not None,
        "whisper_cpp": shutil.which("whisper-cli") is not None,
        "elevenlabs_api": bool(os.environ.get("ELEVENLABS_API_KEY", "").strip()),
    }


def _extract_wav_for_transcribe(media_path: Path, out_wav: Path) -> Path:
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(media_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(out_wav),
    ]
    subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=300)
    return out_wav


def _parse_whisper_json(raw: dict[str, Any], backend: str) -> dict[str, Any]:
    words: list[dict[str, Any]] = []
    if isinstance(raw.get("words"), list):
        for w in raw["words"]:
            if not isinstance(w, dict):
                continue
            txt = str(w.get("text") or w.get("word") or "").strip()
            if not txt:
                continue
            words.append(
                {
                    "text": txt,
                    "start": round(float(w.get("start", 0.0)), 3),
                    "end": round(float(w.get("end", w.get("start", 0.0))), 3),
                }
            )
    else:
        for seg in raw.get("segments") or []:
            if not isinstance(seg, dict):
                continue
            seg_words = seg.get("words")
            if isinstance(seg_words, list) and seg_words:
                for w in seg_words:
                    txt = str(w.get("word") or w.get("text") or "").strip()
                    if txt:
                        words.append(
                            {
                                "text": txt,
                                "start": round(float(w.get("start", seg.get("start", 0.0))), 3),
                                "end": round(float(w.get("end", seg.get("end", 0.0))), 3),
                            }
                        )
            else:
                seg_text = str(seg.get("text") or "").strip()
                tokens = seg_text.split()
                if tokens:
                    s_start = float(seg.get("start", 0.0))
                    s_end = float(seg.get("end", s_start + len(tokens) * 0.35))
                    step = max(0.05, (s_end - s_start) / len(tokens))
                    for idx, tok in enumerate(tokens):
                        words.append(
                            {
                                "text": tok,
                                "start": round(s_start + idx * step, 3),
                                "end": round(s_start + (idx + 1) * step, 3),
                            }
                        )

    full_text = str(raw.get("text") or " ".join(w["text"] for w in words)).strip()
    duration = words[-1]["end"] if words else 0.0
    return {
        "backend": backend,
        "full_text": full_text,
        "duration_sec": round(float(duration), 3),
        "words": words,
    }


def _transcribe_elevenlabs(audio_path: Path, api_key: str) -> dict[str, Any]:
    boundary = f"----ViralVideoEngine{uuid.uuid4().hex}"
    body = bytearray()

    def add_field(name: str, val: str) -> None:
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n{val}\r\n'.encode())

    add_field("model_id", "scribe_v1")
    add_field("timestamps_granularity", "word")
    body.extend(f"--{boundary}\r\n".encode())
    body.extend(
        f'Content-Disposition: form-data; name="file"; filename="{audio_path.name}"\r\n'
        f"Content-Type: audio/wav\r\n\r\n".encode()
    )
    body.extend(audio_path.read_bytes())
    body.extend(f"\r\n--{boundary}--\r\n".encode())

    req = urllib.request.Request(
        "https://api.elevenlabs.io/v1/speech-to-text",
        data=bytes(body),
        headers={
            "xi-api-key": api_key,
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    words = [
        {
            "text": str(w.get("text") or "").strip(),
            "start": round(float(w.get("start", 0.0)), 3),
            "end": round(float(w.get("end", 0.0)), 3),
        }
        for w in (data.get("words") or [])
        if str(w.get("type") or "word") == "word" and str(w.get("text") or "").strip()
    ]
    return {
        "backend": "elevenlabs-scribe",
        "full_text": str(data.get("text") or " ".join(w["text"] for w in words)).strip(),
        "duration_sec": words[-1]["end"] if words else 0.0,
        "words": words,
    }


def transcribe_media(
    media_path: Path,
    brand_cfg: dict[str, Any],
    *,
    backend: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Generate a word-level transcript JSON using the best available local/API backend."""
    if dry_run:
        return build_dry_run_transcript(brand_cfg)

    chosen = (backend or os.environ.get("TRANSCRIBE_BACKEND") or "auto").strip().lower()
    avail = detect_available_transcribe_backends()
    hints = ", ".join((brand_cfg.get("ingest") or {}).get("transcription_hints") or [])

    with tempfile.TemporaryDirectory(prefix="vve-tx-") as tmp_dir:
        tmp = Path(tmp_dir)
        wav_path = _extract_wav_for_transcribe(media_path, tmp / "audio.wav")

        if chosen in ("auto", "mlx-whisper") and (avail["mlx_whisper_cli"] or avail["uv"]):
            model = os.environ.get("MLX_WHISPER_MODEL", "mlx-community/whisper-large-v3-turbo")
            cmd_prefix = ["mlx_whisper"] if avail["mlx_whisper_cli"] else ["uv", "run", "--with", "mlx-whisper", "mlx_whisper"]
            cmd = [
                *cmd_prefix,
                str(wav_path),
                "--model",
                model,
                "--word-timestamps",
                "True",
                "--output-format",
                "json",
                "--output-dir",
                str(tmp),
            ]
            if hints:
                cmd.extend(["--initial-prompt", hints])
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600, check=False)
            json_file = tmp / "audio.json"
            if proc.returncode == 0 and json_file.is_file():
                return _parse_whisper_json(json.loads(json_file.read_text(encoding="utf-8")), "mlx-whisper")
            if chosen == "mlx-whisper":
                raise RuntimeError(f"mlx-whisper failed: {proc.stderr[:300]}")

        if chosen in ("auto", "whisper") and avail["whisper_cli_python"]:
            model = os.environ.get("WHISPER_MODEL", "base.en")
            cmd = [
                "whisper",
                str(wav_path),
                "--model",
                model,
                "--word_timestamps",
                "True",
                "--output_format",
                "json",
                "--output_dir",
                str(tmp),
            ]
            if hints:
                cmd.extend(["--initial_prompt", hints])
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600, check=False)
            json_file = tmp / "audio.json"
            if proc.returncode == 0 and json_file.is_file():
                return _parse_whisper_json(json.loads(json_file.read_text(encoding="utf-8")), "whisper")
            if chosen == "whisper":
                raise RuntimeError(f"whisper failed: {proc.stderr[:300]}")

        if chosen in ("auto", "elevenlabs") and avail["elevenlabs_api"]:
            return _transcribe_elevenlabs(wav_path, os.environ["ELEVENLABS_API_KEY"].strip())

    raise RuntimeError(
        "No working transcription backend available. Install `whisper` or `mlx-whisper` (via `uv`), "
        "or set `ELEVENLABS_API_KEY` in `.env`."
    )


def build_dry_run_transcript(brand_cfg: dict[str, Any]) -> dict[str, Any]:
    """Deterministic sample transcript for zero-cost `--dry-run` pipeline verification."""
    brand_id = str(brand_cfg.get("brand_id") or "example")
    if brand_id == "camille-momtok":
        sentences = [
            (0.0, "Okay guys, I stopped trying to look aesthetically put together every day."),
            (8.0, "Wait, somebody asked how we actually manage four kids in a blended family without losing it."),
            (18.0, "Here is the real morning routine: eight month old woke up four times and laundry is on the stairs."),
            (32.0, "Meanwhile my husband called his brother just to say goodnight and we could not stop laughing."),
            (46.0, "Honestly talk me out of going brunette again before December is over because I am getting the itch."),
            (62.0, "Every time we drop perfectionism the videos feel ten times more real and fun to film."),
        ]
    else:
        sentences = [
            (0.0, "So today I am going to walk through a few systems on my screen."),
            (32.0, "Stop yelling at your AI model. Positive feedback actually makes agent outputs faster and cleaner."),
            (58.0, "Look at this live chart: $200 versus $500 a month gives a 1.77x efficiency gain and 4x faster resets."),
            (92.0, "Step 1 capture raw 4K display and separate camera. Step 2 mask notifications. Step 3 ship 5 daily clips."),
            (132.0, "Our entire agent stack runs in 3 layers: local compute, specialized agent skills, and persistent memory."),
            (178.0, "I was wrong about using half my memory graph until I built a live neural map and saw the receipts."),
        ]
    words: list[dict[str, Any]] = []
    for start_t, text in sentences:
        toks = text.split()
        cur = start_t
        for tok in toks:
            words.append({"text": tok, "start": round(cur, 3), "end": round(cur + 0.34, 3)})
            cur += 0.38
    return {
        "backend": "dry-run-synthetic",
        "full_text": " ".join(w["text"] for w in words),
        "duration_sec": round(words[-1]["end"] + 2.0, 3) if words else 0.0,
        "words": words,
    }


def detect_and_filter_mistakes(
    words: list[dict[str, Any]],
    brand_cfg: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Remove immediate stutters and Jaccard-similar retakes while preserving whitelisted voice quirks."""
    trim_cfg = (brand_cfg.get("audio") or {}).get("silence_trim") or {}
    whitelist = {w.lower() for w in (trim_cfg.get("whitelist_fillers") or [])}

    drop_indices: set[int] = set()
    removed_events: list[dict[str, Any]] = []

    # 1. Immediate consecutive stutter detection ("the the", "we we")
    for idx in range(len(words) - 1):
        w1 = _normalize_word(words[idx]["text"])
        w2 = _normalize_word(words[idx + 1]["text"])
        if not w1 or w1 in whitelist:
            continue
        gap = float(words[idx + 1]["start"]) - float(words[idx]["end"])
        if w1 == w2 and gap <= 0.75:
            drop_indices.add(idx)
            removed_events.append(
                {
                    "kind": "stutter",
                    "word": words[idx]["text"],
                    "start": words[idx]["start"],
                    "end": words[idx]["end"],
                }
            )

    # 2. Short clause retake detection via Jaccard similarity over 3-6 word phrases
    clause_size = 4
    i = 0
    while i + clause_size * 2 <= len(words):
        if i in drop_indices:
            i += 1
            continue
        span_a = words[i : i + clause_size]
        span_b = words[i + clause_size : i + clause_size * 2]
        gap = float(span_b[0]["start"]) - float(span_a[-1]["end"])
        if 0.0 <= gap <= 4.0:
            set_a = {_normalize_word(w["text"]) for w in span_a if _normalize_word(w["text"])}
            set_b = {_normalize_word(w["text"]) for w in span_b if _normalize_word(w["text"])}
            if set_a and set_b:
                jaccard = len(set_a & set_b) / len(set_a | set_b)
                if jaccard >= 0.75:
                    for k in range(i, i + clause_size):
                        drop_indices.add(k)
                    removed_events.append(
                        {
                            "kind": "retake",
                            "jaccard": round(jaccard, 2),
                            "text": " ".join(w["text"] for w in span_a),
                            "start": span_a[0]["start"],
                            "end": span_a[-1]["end"],
                        }
                    )
                    i += clause_size
                    continue
        i += 1

    cleaned = [w for idx, w in enumerate(words) if idx not in drop_indices]
    return cleaned, removed_events


def build_silence_edl(
    words: list[dict[str, Any]],
    brand_cfg: dict[str, Any],
    *,
    format_id: str | None = None,
    clip_start: float | None = None,
    clip_end: float | None = None,
    gap_override: float | None = None,
) -> dict[str, Any]:
    """Compute a deterministic silence-trimming EDL from word timestamps.

    Strictly honors `silence_trim_bypass` for formats like Camille's Format C candid comedy
    so natural comedic pauses are never destroyed.
    """
    audio_cfg = brand_cfg.get("audio") or {}
    trim_cfg = audio_cfg.get("silence_trim") or {}
    formats = {str(f.get("id")): f for f in (brand_cfg.get("formats") or []) if isinstance(f, dict)}
    fmt = formats.get(format_id or "") or {}

    bypass_list = set(trim_cfg.get("bypass_formats") or [])
    bypass = (
        not bool(trim_cfg.get("enabled", True))
        or bool(fmt.get("silence_trim_bypass", False))
        or (format_id in bypass_list)
    )

    window_words = [
        w
        for w in words
        if (clip_start is None or float(w["end"]) >= clip_start)
        and (clip_end is None or float(w["start"]) <= clip_end)
    ]

    if not window_words:
        start_val = round(clip_start or 0.0, 3)
        end_val = round(clip_end or start_val, 3)
        return {
            "bypassed": True,
            "reason": "no_words_in_window",
            "gap_sec": float(gap_override or trim_cfg.get("gap_sec", 0.55)),
            "head_pad_sec": min(0.15, float(trim_cfg.get("head_pad_sec", 0.12))),
            "segments": [asdict(KeepSegment(start=start_val, end=end_val, reason="full_window"))],
            "trimmed_seconds": 0.0,
        }

    head_pad = min(0.15, max(0.0, float(trim_cfg.get("head_pad_sec", 0.12))))
    tail_pad = max(0.05, float(trim_cfg.get("tail_pad_sec", 0.2)))
    gap_sec = float(gap_override if gap_override is not None else fmt.get("gap_sec", trim_cfg.get("gap_sec", 0.55)))

    raw_start = clip_start if clip_start is not None else max(0.0, float(window_words[0]["start"]) - head_pad)
    raw_end = clip_end if clip_end is not None else (float(window_words[-1]["end"]) + tail_pad)

    if bypass:
        # Still trim dead lead-in > 0.25s ONLY if clip wasn't explicitly locked; keep all internal pauses!
        first_speech = max(raw_start, float(window_words[0]["start"]) - head_pad)
        return {
            "bypassed": True,
            "reason": f"format_bypass:{format_id}" if format_id else "silence_trim_disabled",
            "gap_sec": gap_sec,
            "head_pad_sec": head_pad,
            "segments": [asdict(KeepSegment(start=round(first_speech, 3), end=round(raw_end, 3), reason="candid_untrimmed"))],
            "trimmed_seconds": round(max(0.0, first_speech - raw_start), 3),
        }

    keep: list[KeepSegment] = []
    cur_start = max(raw_start, float(window_words[0]["start"]) - head_pad)
    cur_end = min(raw_end, float(window_words[0]["end"]) + tail_pad)

    for w in window_words[1:]:
        w_start = float(w["start"])
        w_end = float(w["end"])
        if w_start - cur_end > gap_sec:
            keep.append(KeepSegment(start=round(cur_start, 3), end=round(cur_end, 3)))
            cur_start = max(raw_start, w_start - head_pad)
            cur_end = min(raw_end, w_end + tail_pad)
        else:
            cur_end = max(cur_end, min(raw_end, w_end + tail_pad))
    keep.append(KeepSegment(start=round(cur_start, 3), end=round(cur_end, 3)))

    kept_dur = sum(max(0.0, seg.end - seg.start) for seg in keep)
    orig_dur = max(0.0, raw_end - raw_start)
    return {
        "bypassed": False,
        "reason": "transcript_driven_silence_trim",
        "gap_sec": gap_sec,
        "head_pad_sec": head_pad,
        "segments": [asdict(s) for s in keep],
        "kept_duration_sec": round(kept_dur, 3),
        "trimmed_seconds": round(max(0.0, orig_dur - kept_dur), 3),
    }


def build_loudnorm_filter(brand_cfg: dict[str, Any]) -> str:
    """Build FFmpeg EBU R128 loudnorm filter targeting -14 LUFS / -1.5 dBTP by default."""
    audio_cfg = brand_cfg.get("audio") or {}
    target_i = float(audio_cfg.get("target_lufs", -14.0))
    target_tp = float(audio_cfg.get("true_peak_db", -1.5))
    target_lra = float(audio_cfg.get("lra", 11.0))
    return f"loudnorm=I={target_i:.1f}:TP={target_tp:.1f}:LRA={target_lra:.1f}"


def apply_edl_and_loudnorm(
    input_video: Path,
    output_video: Path,
    edl: dict[str, Any],
    brand_cfg: dict[str, Any],
    *,
    external_audio: Path | None = None,
) -> dict[str, Any]:
    """Execute FFmpeg trim/concat EDL and -14 LUFS loudness normalization."""
    segments = edl.get("segments") or []
    if not segments:
        raise ValueError("Cannot apply empty EDL")

    loudnorm = build_loudnorm_filter(brand_cfg)
    output_video.parent.mkdir(parents=True, exist_ok=True)

    inputs = ["-i", str(input_video)]
    a_src = "0:a"
    if external_audio and external_audio.is_file():
        inputs.extend(["-i", str(external_audio)])
        a_src = "1:a"

    parts: list[str] = []
    concat_inputs: list[str] = []
    for idx, seg in enumerate(segments):
        s = float(seg["start"])
        e = float(seg["end"])
        parts.append(f"[0:v]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS[v{idx}]")
        parts.append(f"[{a_src}]atrim=start={s:.3f}:end={e:.3f},asetpts=PTS-STARTPTS[a{idx}]")
        concat_inputs.append(f"[v{idx}][a{idx}]")

    n = len(segments)
    parts.append(f"{''.join(concat_inputs)}concat=n={n}:v=1:a=1[vcat][acat]")
    parts.append(f"[acat]{loudnorm}[aout]")
    filter_complex = ";".join(parts)

    cmd = [
        "ffmpeg",
        "-y",
        *inputs,
        "-filter_complex",
        filter_complex,
        "-map",
        "[vcat]",
        "-map",
        "[aout]",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "48000",
        "-movflags",
        "+faststart",
        str(output_video),
    ]
    subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=900)
    return {
        "output": str(output_video),
        "segments_kept": n,
        "loudnorm": loudnorm,
        "bypassed_silence_trim": bool(edl.get("bypassed")),
    }
