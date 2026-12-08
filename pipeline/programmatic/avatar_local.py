"""Render a MuseTalk avatar locally or over SSH on a configured render host."""

from __future__ import annotations

import itertools
import json
import os
from pathlib import Path
import re
import shlex
import socket
import subprocess
import tempfile
import time

AVATAR_HOST = os.environ.get("AVATAR_LOCAL_HOST", "avatar-host").strip() or "avatar-host"
SERVICE = Path(os.environ.get("AVATAR_LOCAL_SERVICE", "~/services/utlyze-avatar-engine")).expanduser()
SSH = ("ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", AVATAR_HOST)
SCP = ("scp", "-B", "-o", "ConnectTimeout=5")
TEMPLATE_SUFFIXES = {".mp4", ".png"}
_template_index = itertools.count(int(time.time()))


def probe_video(path: Path) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        check=True, capture_output=True, text=True, timeout=30,
    )
    return json.loads(result.stdout)


def _host() -> str:
    return os.environ.get("AVATAR_LOCAL_HOST", AVATAR_HOST).strip() or AVATAR_HOST

def on_avatar_host() -> bool:
    host = _host().casefold()
    return bool(host) and socket.gethostname().split(".")[0].casefold() == host


def _run(*args: str | Path, timeout: int) -> str:
    return subprocess.run(
        list(map(str, args)), check=True, capture_output=True, text=True, timeout=timeout,
    ).stdout


def _ssh(*args: str | Path, seconds: int = 15) -> str:
    command = shlex.join(["within", str(seconds), *map(str, args)])
    ssh_cmd = ("ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", _host())
    return _run(*ssh_cmd, command, timeout=seconds + 10)


def service_ready() -> bool:
    runner = SERVICE / "run-render.sh"
    try:
        status = (_run(runner, "--health", timeout=15) if on_avatar_host()
                  else _ssh(runner, "--health"))
        return json.loads(status).get("ok") is True
    except (OSError, subprocess.SubprocessError, ValueError, AttributeError):
        return False
    return True


def _choose_template(*, local: bool) -> Path:
    directory = SERVICE / "templates"
    if local:
        files = [p for p in directory.iterdir() if p.is_file()] if directory.is_dir() else []
    else:
        files = [Path(p) for p in _ssh(
            "find", directory, "-maxdepth", "1", "-type", "f", "-print",
        ).splitlines()]
    # Rotate through gesture loops. Use a still when there are no loops installed.
    loops = sorted(p for p in files if p.suffix.lower() == ".mp4")
    candidates = loops or sorted(p for p in files if p.suffix.lower() == ".png")
    if not candidates:
        raise RuntimeError("MuseTalk avatar host has no templates installed")
    return candidates[next(_template_index) % len(candidates)]


def _validate(path: Path, extensions: set[str]) -> Path:
    if path.suffix.lower() not in extensions or not path.is_file():
        raise ValueError(f"MuseTalk requires an existing {' or '.join(sorted(extensions))} file")
    return path.resolve()


def _render_remote(template: Path, audio: Path, output: Path, *, upload_template: bool) -> None:
    directory = _ssh("mktemp", "-d", "/tmp/vve-avatar.XXXXXXXX").strip()
    if not re.fullmatch(r"/tmp/vve-avatar\.[A-Za-z0-9]{8}", directory):
        raise RuntimeError("MuseTalk avatar host returned an invalid temp path")
    try:
        remote_audio = f"{directory}/voice{audio.suffix.lower()}"
        remote_video = f"{directory}/render.mp4"
        _run(*SCP, audio, f"{_host()}:{remote_audio}", timeout=60)
        if upload_template:
            remote_template = f"{directory}/template{template.suffix.lower()}"
            _run(*SCP, template, f"{_host()}:{remote_template}", timeout=60)
        else:
            remote_template = str(template)
        _ssh(SERVICE / "run-render.sh", "--template", remote_template, "--audio", remote_audio,
             "--out", remote_video, seconds=300)
        _run(*SCP, f"{_host()}:{remote_video}", output, timeout=60)
    finally:
        _ssh("rm", "-r", "--", directory)


def render_avatar(audio: Path, output: Path, *, template: Path | None = None) -> dict:
    started = time.monotonic()
    audio = _validate(Path(audio), {".wav", ".mp3"})
    local = on_avatar_host()
    selected = (_validate(Path(template), TEMPLATE_SUFFIXES) if template is not None
                else _choose_template(local=local))
    output = Path(output).resolve()
    if output.suffix.lower() != ".mp4" or output in {audio, selected}:
        raise ValueError("MuseTalk output must be a separate MP4 path")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".musetalk-", dir=output.parent) as folder:
        staged = Path(folder) / "render.mp4"
        if local:
            _run(SERVICE / "run-render.sh", "--template", selected, "--audio", audio,
                 "--out", staged, timeout=300)
        else:
            _render_remote(selected, audio, staged, upload_template=template is not None)
        media = probe_video(staged)
        if not any(s["codec_type"] == "video" for s in media["streams"]):
            raise RuntimeError("MuseTalk returned a file without a video stream")
        media["format"]["filename"] = str(output)
        staged.replace(output)
    return {
        "model": "musetalk-1.5", "template": selected.name,
        "latency_sec": round(time.monotonic() - started, 3), "ffprobe": media,
    }
