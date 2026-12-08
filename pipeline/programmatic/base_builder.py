"""Create a single picture and voice master for each topic."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from html import escape
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from urllib.parse import quote
from urllib.request import Request, urlopen

from pipeline.adapters.apple_photos import export_photos_asset, scan_apple_photos
from pipeline.adapters.cloud_sync import ProcessedLedger
from pipeline.adapters.local_cap import CapSegment, IngestAsset, concat_cap_segments, scan_local_and_cap
from pipeline.broll.router import route_broll
from pipeline.config import REPO_ROOT, get_secret, write_json_atomic
from pipeline.programmatic import avatar_local, avatar_sunra
from pipeline.programmatic.avatar_local import probe_video
from pipeline.redact import apply_video_redaction
from pipeline.transcribe_and_cut import transcribe_media
from pipeline.programmatic.storyboard import TOPIC_TERMS

FPS = 30
AVATAR_ENGINES = ("auto", "musetalk", "sunra", "ffmpeg")
ENCODE_VIDEO = ("-c:v", "libx264", "-profile:v", "high", "-preset", "veryfast",
                "-crf", "19", "-threads", "4", "-pix_fmt", "yuv420p", "-movflags", "+faststart")


@dataclass
class BaseVideo:
    path: Path
    renderer: str
    cues: list[dict]
    source: dict | None = None
    avatar: dict | None = None


def ffmpeg(*args: str | Path, loglevel: str = "error", cwd: Path | None = None) -> str:
    result = subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", loglevel, "-y",
         "-filter_threads", "2", "-filter_complex_threads", "2", *map(str, args)],
        cwd=cwd, capture_output=True, text=True, timeout=600,
    )
    if result.returncode:
        raise RuntimeError(f"FFmpeg failed ({result.returncode}): {result.stderr[-1500:]}")
    return result.stderr


def loudness(path: Path, audio_filter: str = "") -> dict:
    stats = ffmpeg(
        "-i", path, "-vn", "-af",
        f"{audio_filter}loudnorm=I=-14:TP=-1.8:LRA=11:print_format=json",
        "-f", "null", "-", loglevel="info",
    )
    return json.loads(stats[stats.rfind("{"):stats.rfind("}") + 1])


def voice_filter(path: Path, *, duration: float, speed: float = 1) -> str:
    # Duplicate mono to stereo before measuring. Otherwise downmix/duplication
    # changes the measured LUFS of the encoded output by several dB.
    prefix = (f"atempo={speed:.9f},aformat=channel_layouts=stereo,"
              f"apad,atrim=duration={duration:.5f},")
    measured = loudness(path, prefix)
    if measured["input_i"] == "-inf":
        raise ValueError("Voice track is silent")
    return (
        f"{prefix}loudnorm=I=-14:TP=-1.8:LRA=11:"
        f"measured_I={measured['input_i']}:measured_TP={measured['input_tp']}:"
        f"measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}:"
        f"offset={measured['target_offset']}:linear=true,aresample=48000"
    )


def _local_voice(text: str, output: Path) -> None:
    if say := shutil.which("say"):
        command = [say, "-v", "Samantha", "-r", "190", "-o", str(output), "--", text]
    elif espeak := shutil.which("espeak-ng") or shutil.which("espeak"):
        wave = output.with_suffix(".wav")
        subprocess.run([espeak, "-s", "185", "-w", str(wave), "--", text],
                       capture_output=True, check=True, timeout=45)
        ffmpeg("-i", wave, output)
        return
    else:
        raise RuntimeError("Install espeak-ng or use macOS say for offline speech")
    subprocess.run(command, capture_output=True, check=True, timeout=45)


def _synthesize(board: dict, out: Path, key: str, voice_id: str) -> list[dict]:
    tracks = []
    cues = []
    for index, beat in enumerate(board["beats"]):
        voice_file = out / f"voice-{index}.aiff"
        if key and voice_id:
            try:
                request = Request(
                    f"https://api.elevenlabs.io/v1/text-to-speech/{quote(voice_id, safe='')}",
                    data=json.dumps({"text": beat["voice"], "model_id": "eleven_flash_v2_5"}).encode(),
                    headers={"xi-api-key": key, "Content-Type": "application/json"},
                )
                with urlopen(request, timeout=30) as response:
                    voice_file = out / f"voice-{index}.mp3"
                    voice_file.write_bytes(response.read())
            except OSError:
                # Stop paid retries for this run when the endpoint fails.
                key = ""
                voice_file = out / f"voice-{index}.aiff"
                _local_voice(beat["voice"], voice_file)
        else:
            _local_voice(beat["voice"], voice_file)
        length = float(probe_video(voice_file)["format"]["duration"])
        target = beat["duration"]
        tempo = max(1, length / (target - 0.22))
        cues.append({**beat, "spoken_duration": length / tempo})
        track = out / f"beat-{index}.wav"
        ffmpeg("-i", voice_file, "-af", f"atempo={tempo:.6f},apad", "-t", str(target),
               "-ar", "48000", "-ac", "2", track)
        tracks.append(track)
    inputs = [arg for path in tracks for arg in ("-i", str(path))]
    ffmpeg(*inputs, "-filter_complex", f"concat=n={len(tracks)}:v=0:a=1", out / "narration.wav")
    return cues


def _check_frames(path: Path, out: Path, cfg: dict, check_copy) -> None:
    tesseract = shutil.which("tesseract")
    if not tesseract:
        raise RuntimeError("Tesseract is required to audit footage")
    with tempfile.TemporaryDirectory(prefix=".ocr-", dir=out) as folder:
        ffmpeg("-i", path, "-vf", "fps=1/2:start_time=0", Path(folder) / "%03d.png")
        frames = sorted(Path(folder).glob("*.png"))
        if not frames:
            raise RuntimeError("OCR produced no sampled frames")
        for frame in frames:
            result = subprocess.run(
                [tesseract, str(frame), "stdout", "--psm", "11"],
                check=True, capture_output=True, text=True, timeout=45,
            )
            if result.stdout.strip():
                check_copy(result.stdout, cfg)


def _matte_broll(cfg: dict, out: Path, project: str, check_copy) -> Path | None:
    if not shutil.which(os.environ.get("SUNRA_CLI_BIN", "sunra")):
        return None
    key = get_secret("SUNRA_API_KEY", "SUNRA_API_KEY", project)
    if not key:
        return None
    old = os.environ.get("SUNRA_API_KEY")
    os.environ["SUNRA_API_KEY"] = key
    style = cfg.get("broll") or {}
    try:
        for model in dict.fromkeys((style.get("fast_model") or "seedance-2.5-flash",
                                    style.get("primary_model") or "seedance-2.5")):
            result = route_broll(
                {**cfg, "broll": {**style, "primary_model": model, "fallback_order": ["sunra"]}},
                concept_prompt="Blank paper moving through a small unbranded receipt printer",
                duration_sec=4, aspect_ratio="9:16", output_dir=out / "matte-lab",
            )
            if result.ok and result.output_path and Path(result.output_path).is_file():
                path = Path(result.output_path)
                _check_frames(path, out, cfg, check_copy)
                return path
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError):
        return None
    finally:
        if old is None:
            os.environ.pop("SUNRA_API_KEY", None)
        else:
            os.environ["SUNRA_API_KEY"] = old
    return None


def _picture(board: dict, out: Path, size: tuple[int, int], broll: Path | None, *, offline: bool) -> str:
    width, height = size
    duration = board["duration"]
    # The HTML composition is generated from the same shot timings as the offline render.
    scene = out / "scene"
    scene.mkdir()
    shots = []
    for index, beat in enumerate(board["beats"]):
        color = "#FF5A36" if beat["role"] in {"tension", "test"} else "#3B7BFF"
        shots.append(
            f'<div class="clip shot" data-start="{beat["start"]}" data-duration="{beat["duration"]}" '
            f'data-track-index="1" style="--accent:{color};--shift:{index * 12}px">'
            '<div class="sheet"><i></i><b></b><b></b><b></b></div></div>'
        )
    (scene / "index.html").write_text(
        f'<!doctype html><html lang="en"><meta charset="utf-8"><title>{escape(board["topic"])}</title>'
        '<style>body{margin:0;background:#06070A}.shot{position:absolute;inset:0;display:grid;'
        'place-items:center}.sheet{width:32%;height:31%;background:#11141B;position:relative;'
        'transform:translateY(var(--shift)) rotate(-8deg);border:2px solid var(--accent);'
        'padding:5%;box-shadow:0 0 48px #000}.sheet i{display:block;width:10%;aspect-ratio:1;'
        'border-radius:50%;background:var(--accent);margin-bottom:30%}.sheet b{display:block;'
        'height:2%;background:#303744;margin:12% 0}.sheet b:last-child{width:60%}</style>'
        f'<div id="master" data-composition-id="master" data-start="0" data-duration="{duration}" '
        f'data-width="{width}" data-height="{height}" style="position:relative;width:{width}px;height:{height}px">'
        + "".join(shots) + "</div></html>", encoding="utf-8",
    )
    picture = out / "picture.mp4"
    cli = shutil.which("hyperframes") or REPO_ROOT / "node_modules/.bin/hyperframes"
    renderer = "ffmpeg"
    if not offline and Path(cli).is_file() and os.environ.get("CHANNEL_RENDERER", "hyperframes") != "ffmpeg":
        try:
            result = subprocess.run(
                [str(cli), "render", str(scene), "--quality", "standard", "-o", str(picture)],
                capture_output=True, timeout=180, check=False,
            )
            if result.returncode == 0 and picture.is_file() and float(
                probe_video(picture)["format"]["duration"]
            ) >= duration - 0.05:
                renderer = "hyperframes"
        except (OSError, subprocess.SubprocessError, ValueError):
            pass

    if renderer == "ffmpeg":
        filters = []
        for index, beat in enumerate(board["beats"]):
            start, end = beat["start"], beat["start"] + beat["duration"]
            y = height * (39 + (index % 3) * 3) // 100
            active = f"enable='gte(t,{start})*lt(t,{end})'"
            accent = "0xFF5A36" if beat["role"] in {"tension", "test"} else "0x3B7BFF"
            filters.extend((
                f"drawbox=x=iw*.28:y={y}:w=iw*.44:h=ih*.18:color=0x11141B:t=fill:{active}",
                f"drawbox=x=iw*.28:y={y}:w=iw*.44:h=ih*.18:color={accent}:t=2:{active}",
                f"drawbox=x=iw*.34:y={y}+ih*.052:w=iw*.28:h=ih*.008:color={accent}:t=fill:{active}",
                f"drawbox=x=iw*.34:y={y}+ih*.085:w=iw*.31:h=ih*.006:color=0x303744:t=fill:{active}",
                f"drawbox=x=iw*.34:y={y}+ih*.108:w=iw*.20:h=ih*.006:color=0x303744:t=fill:{active}",
            ))
        ffmpeg("-f", "lavfi", "-i", f"color=0x06070A:s={width}x{height}:r={FPS}:d={duration}",
               "-vf", ",".join(filters), *ENCODE_VIDEO, picture)
    if broll:
        start = board["beats"][1]["start"]
        insert = out / "with-broll.mp4"
        ffmpeg("-i", picture, "-i", broll, "-filter_complex",
               f"[1:v]fps={FPS},scale={width}:{height}:force_original_aspect_ratio=increase,"
               f"crop={width}:{height},setsar=1,trim=duration=3,setpts=PTS-STARTPTS+{start}/TB[b];"
               f"[0:v][b]overlay=eof_action=pass:enable='gte(t,{start})*lt(t,{start + 3})'",
               "-an", *ENCODE_VIDEO, insert)
        insert.replace(picture)
        renderer += "+sunra"
    return renderer


def _raw_base(board: dict, cfg: dict, out: Path, ledger: ProcessedLedger, check_copy) -> BaseVideo | None:
    # Discovery in Photos is read-only here. Export only a candidate from the intake album.
    ingest = cfg.get("ingest") or {}
    cap_cfg = {**cfg, "ingest": {**ingest, "local_dirs": []}}
    assets = scan_local_and_cap(cap_cfg, probe=False)["assets"]
    photos = scan_apple_photos(cfg, ledger=ledger, dry_run=True)
    assets += [asset for asset in photos["assets"] if asset.get("in_intake_album")]
    for asset in sorted(assets, key=lambda row: -float(row.get("mtime") or 0)):
        if asset["source_kind"] not in {"apple_photos", "cap_bundle"}:
            continue
        uuid = asset.get("apple_photos_uuid") or ""
        if ledger.has_asset(sha256_hex=asset.get("sha256") or "", apple_photos_uuid=uuid,
                            brand_id=cfg["brand_id"]):
            continue
        try:
            with tempfile.TemporaryDirectory(prefix=".raw-", dir=out) as staging:
                work = Path(staging)
                if uuid:
                    exported = export_photos_asset(asset, work, cfg)
                    if not exported.get("ok"):
                        continue
                    asset = exported["asset"]
                    if ledger.has_sha(asset.get("sha256") or "", brand_id=cfg["brand_id"]):
                        continue
                if asset["source_kind"] == "cap_bundle":
                    ingest_asset = IngestAsset(**{
                        **asset, "segments": [CapSegment(**row) for row in asset["segments"]],
                    })
                    tracks = concat_cap_segments(ingest_asset, work)
                    display, mic = tracks["display"], tracks["mic"]
                else:
                    display, mic = asset["primary_video"], None
                if not display:
                    continue
                media = probe_video(Path(display))
                video = next(stream for stream in media["streams"] if stream["codec_type"] == "video")
                seconds = board["duration"]
                if float(media["format"]["duration"]) < seconds:
                    continue
                if not mic and not any(s["codec_type"] == "audio" for s in media["streams"]):
                    continue
                # Transcribe locally before external services see any recording.
                backend = "mlx-whisper" if shutil.which("mlx_whisper") else "whisper"
                if not shutil.which("mlx_whisper") and not shutil.which("whisper"):
                    return None
                clip = work / "clip.mp4"
                ffmpeg("-i", display, "-map", "0:v:0", "-an", "-t", str(seconds), *ENCODE_VIDEO, clip)
                voice = work / "raw-voice.wav"
                ffmpeg("-i", mic or display, "-vn", "-t", str(seconds), voice)
                transcript = transcribe_media(voice, cfg, backend=backend)
                spoken = transcript.get("full_text", "").strip()
                if not spoken or not transcript.get("words"):
                    continue
                check_copy(spoken, cfg)
                if not any(term in spoken.casefold() for term in TOPIC_TERMS[board["format"]]):
                    continue
                masked = work / "masked.mp4"
                masks = apply_video_redaction(
                    clip, masked, cfg, width=video["width"], height=video["height"],
                )
                if not masks["applied"]:
                    continue
                _check_frames(masked, out, cfg, check_copy)
                target = out / "base.mp4"
                ffmpeg("-i", masked, "-i", voice, "-map", "0:v:0", "-map", "1:a:0",
                       "-af", voice_filter(voice, duration=seconds), "-t", str(seconds),
                       "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", target)
                cues = [{"start": word["start"], "duration": max(0.07, word["end"] - word["start"]),
                         "voice": word["text"].strip()} for word in transcript["words"]]
                return BaseVideo(target, "redacted_recording", cues, {
                    "sha256": asset.get("sha256") or "", "uuid": uuid,
                    "uri": asset.get("source_kind") or "recording",
                })
        except (OSError, RuntimeError, ValueError, KeyError, StopIteration, subprocess.SubprocessError):
            # Reject this candidate and try a different recording or use the synthetic master.
            continue
    return None


def _mux_base(
    picture: Path, audio: Path, target: Path, duration: float, voice: str,
    *, size: tuple[int, int] | None = None,
) -> None:
    video_options = ("-c:v", "copy")
    if size is not None:
        width, height = size
        video_options = (
            "-vf", f"fps={FPS},scale={width}:{height}:force_original_aspect_ratio=decrease,"
                   f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,"
                   "tpad=stop_mode=clone:stop_duration=0.5",
            *ENCODE_VIDEO,
        )
    ffmpeg("-i", picture, "-i", audio, "-map", "0:v:0", "-map", "1:a:0",
           "-af", voice, "-t", str(duration), *video_options,
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", target)


def _avatar_base(
    board: dict, out: Path, *, key: str, voice_id: str, size: tuple[int, int],
    engine: str, sunra_model: str, template: Path | None, offline: bool,
) -> BaseVideo:
    if engine == "sunra" and offline:
        raise ValueError("Sunra requires online mode")
    if engine in {"auto", "sunra"} and sunra_model not in avatar_sunra.MODELS:
        raise ValueError(f"Unsupported Sunra avatar model: {sunra_model}")
    duration = board["duration"]
    failures = {}
    order = ("musetalk", "sunra", "ffmpeg") if engine == "auto" else (engine,)
    with tempfile.TemporaryDirectory(prefix=".avatar-build-", dir=out) as folder:
        work = Path(folder)
        cues = _synthesize(board, work, key, voice_id)
        audio = work / "narration.wav"
        voice = voice_filter(audio, duration=duration)
        picture = work / "picture.mp4"
        staged = work / "base.mp4"
        for renderer in order:
            metadata = {}
            try:
                if renderer == "musetalk":
                    if (offline and not avatar_local.on_avatar_host()) or not avatar_local.service_ready():
                        raise RuntimeError("Local MuseTalk avatar service is unavailable")
                    local_template = template
                    if template and template.suffix.lower() in {".jpg", ".jpeg"}:
                        local_template = work / "template.png"
                        ffmpeg("-i", template.resolve(), "-frames:v", "1", local_template)
                    metadata = avatar_local.render_avatar(audio, picture, template=local_template)
                elif renderer == "sunra":
                    if offline or template is None:
                        raise RuntimeError("Sunra requires online mode and an avatar template")
                    portrait = template
                    if template.suffix.lower() == ".mp4":
                        portrait = work / "portrait.png"
                        ffmpeg("-i", template.resolve(), "-frames:v", "1", portrait)
                    # Mono PCM fits Fabric's size limit without MP3 encoder padding at duration limits.
                    narration = work / "sunra-voice.wav"
                    ffmpeg("-i", audio, "-vn", "-ac", "1", "-ar", "32000", narration)
                    prompt = ""
                    if sunra_model == "happy-horse-1.1":
                        script = " ".join(beat["voice"] for beat in board["beats"])
                        prompt = f"Presenter speaking to camera. Speech only, no music. Say: {script}"
                    metadata = avatar_sunra.render_avatar(
                        portrait, narration, picture, model=sunra_model, prompt=prompt,
                    )
                else:
                    _picture(board, work, size, None, offline=True)

                avatar_size = size if renderer != "ffmpeg" else None
                if avatar_size is not None:
                    media = metadata.get("ffprobe") or probe_video(picture)
                    visual = next(s for s in media["streams"] if s["codec_type"] == "video")
                    video_seconds = float(visual.get("duration", media["format"]["duration"]))
                    if video_seconds < duration - 0.4:
                        raise RuntimeError("Avatar picture ended before the narration")
                    if "ffprobe" in metadata:
                        media["format"].pop("filename", None)
                _mux_base(picture, audio, staged, duration, voice, size=avatar_size)
            except (OSError, RuntimeError, ValueError, KeyError, StopIteration, subprocess.SubprocessError) as exc:
                if engine != "auto" or renderer == "ffmpeg":
                    raise
                reason = str(exc) if type(exc) is RuntimeError or isinstance(exc, avatar_sunra.SunraError) else type(exc).__name__
                failures[renderer] = {"reason": reason, **(getattr(exc, "metadata", None) or metadata)}
                continue

            target = out / "base.mp4"
            avatar = {"requested_engine": engine, **metadata, "fallbacks": failures}
            staged.replace(target)
            write_json_atomic(out / "base.json", {
                "renderer": renderer, "cues": cues, "source": None, "avatar": avatar,
            }, mode=0o600)
            return BaseVideo(target, renderer, cues, avatar=avatar)
    raise RuntimeError("No base renderer completed")


def build_base(
    board: dict, cfg: dict, out: Path, *, offline: bool,
    ledger: ProcessedLedger, check_copy, avatar_engine: str = "ffmpeg",
    sunra_model: str = "veed-fabric-1.0", avatar_template: str | None = None,
) -> BaseVideo:
    if avatar_engine not in AVATAR_ENGINES:
        raise ValueError(f"avatar_engine must be one of {', '.join(AVATAR_ENGINES)}")
    out.mkdir(parents=True, exist_ok=True)
    settings = cfg.get("base_video_retune") or {}
    mode = settings.get("base_mode", "auto")
    if mode not in {"auto", "raw", "programmatic"}:
        raise ValueError("base_mode must be auto, raw, or programmatic")
    if avatar_engine == "ffmpeg" and not offline and mode in {"auto", "raw"}:
        recording = _raw_base(board, cfg, out, ledger, check_copy)
        if recording:
            return recording
        if mode == "raw":
            raise RuntimeError("No unused Cap/Photos recording passed its local privacy check")

    paid = not offline and settings.get("paid_generation") is True
    project = (settings.get("infisical_project") or os.environ.get("INFISICAL_PROJECT", "")).strip()
    voice_id = os.environ.get("ELEVENLABS_VOICE_ID", "")
    key = get_secret("ELEVENLABS_API_KEY", "ELEVENLABS_API_KEY", project) if (paid and voice_id and project) else os.environ.get("ELEVENLABS_API_KEY", "")
    size = tuple(settings.get("base_size", (1080, 1920)))
    if avatar_engine != "ffmpeg":
        for beat in board["beats"]:
            check_copy(beat["voice"], cfg)
        template = avatar_template or settings.get("avatar_template")
        return _avatar_base(
            board, out, key=key, voice_id=voice_id, size=size, engine=avatar_engine,
            sunra_model=sunra_model, template=(Path(template) if Path(template).is_absolute() else (Path(__file__).resolve().parents[2] / template)) if template else None, offline=offline,
        )

    broll = _matte_broll(cfg, out, project, check_copy) if paid else None
    renderer = _picture(board, out, size, broll, offline=offline)
    cues = _synthesize(board, out, key, voice_id)
    audio = out / "narration.wav"
    target = out / "base.mp4"
    _mux_base(out / "picture.mp4", audio, target, board["duration"],
              voice_filter(audio, duration=board["duration"]))
    return BaseVideo(target, renderer, cues)


def main(argv: list[str] | None = None) -> int:
    from pipeline.config import load_brand_config
    from pipeline.programmatic.run_channel_loop import check_public_copy

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--storyboard", type=Path, required=True, help="One storyboard JSON object")
    parser.add_argument("--out", type=Path, required=True, help="Directory for the master")
    parser.add_argument("--brand", default="utlyze-receipts")
    parser.add_argument("--avatar-engine", choices=AVATAR_ENGINES, default="ffmpeg")
    parser.add_argument("--sunra-model", choices=avatar_sunra.MODELS, default=avatar_sunra.DEFAULT_MODEL)
    parser.add_argument("--avatar-template", "--template", help="MuseTalk MP4 loop or Sunra portrait PNG/JPG")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args(argv)
    cfg = load_brand_config(args.brand)
    cfg.setdefault("base_video_retune", {})["base_mode"] = "programmatic"
    base = build_base(
        json.loads(args.storyboard.read_text()), cfg, args.out, offline=args.offline,
        ledger=ProcessedLedger(args.out / "processed.json"), check_copy=check_public_copy,
        avatar_engine=args.avatar_engine, sunra_model=args.sunra_model, avatar_template=args.avatar_template,
    )
    print(base.path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
