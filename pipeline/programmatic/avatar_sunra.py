"""Generate a talking head through the signed-in personal Sunra CLI."""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from uuid import uuid4

from pipeline.programmatic.avatar_local import probe_video

DEFAULT_MODEL = "veed-fabric-1.0"
# Min/max seconds apply to the input speech or, for native audio, the requested clip.
MODELS = {
    DEFAULT_MODEL: (0, 60, "720p"),
    "veed-fabric-h3": (0.25, 14, "1080p"),
    "seedance-2.5": (2, 30, "720p"),
    "happy-horse-1.1": (3, 15, "1080p"),
}
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".wav": "audio/wav", ".mp3": "audio/mpeg"}


class SunraError(RuntimeError):
    """A Sunra failure with any known job metadata retained for auto fallback."""

    def __init__(self, message: str, metadata: dict | None = None):
        super().__init__(message)
        self.metadata = metadata


def _call(tool: str, payload: dict, *, spend: bool = False, timeout: int = 90) -> dict:
    cli = shutil.which(os.environ.get("SUNRA_CLI_BIN", "sunra"))
    if not cli:
        raise SunraError("Sunra CLI is unavailable on PATH")
    command = [cli, "call", tool, "-", "--json", "--no-download", "--timeout", str(timeout)]
    if spend:
        command.append("--yes")
    try:
        result = subprocess.run(command, input=json.dumps(payload), check=True,
                                capture_output=True, text=True, timeout=timeout + 5)
        envelope = json.loads(result.stdout)
        data = envelope.get("structuredContent")
        if data is None and envelope.get("content"):
            data = json.loads(envelope["content"][0]["text"])
        if data is None:
            data = envelope
        if envelope.get("isError") or not isinstance(data, dict):
            raise SunraError(f"Sunra {tool} refused the request")
        return data
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError, AttributeError) as exc:
        # CLI output can contain signed URLs or account details.
        raise SunraError(f"Sunra {tool} failed ({type(exc).__name__})") from None


def _https(url: object) -> str:
    if not isinstance(url, str) or urlparse(url).scheme != "https" or not urlparse(url).hostname:
        raise SunraError("Sunra returned a missing or invalid HTTPS URL")
    return url


def _upload(path: Path) -> str:
    signed = _call("get_upload_url", {"filename": path.name, "content_type": MIME[path.suffix.lower()]})
    try:
        put_url = _https(signed.get("upload_url"))
        asset_url = _https(signed.get("asset_url"))
        with path.open("rb") as content:
            headers = dict(signed.get("headers") or {})
            if not any(name.lower() == "content-length" for name in headers):
                headers["Content-Length"] = str(os.fstat(content.fileno()).st_size)
            request = Request(put_url, data=content, headers=headers, method="PUT")
            with urlopen(request, timeout=120):
                pass
    except (OSError, ValueError):
        raise SunraError(f"Sunra {MIME[path.suffix.lower()]} upload failed") from None
    return asset_url


def _payload(
    model: str, portrait: str, audio: str | None, duration: float,
    *, project_id: str, request_id: str, resolution: str, prompt: str, dry_run: bool,
) -> dict:
    payload = {"model": model, "project_id": project_id, "resolution": resolution,
               "request_id": request_id, "auto_confirm": not dry_run}
    if model in {DEFAULT_MODEL, "veed-fabric-h3"}:
        payload.update(start_image=portrait, reference_audios=[audio])
        if model == DEFAULT_MODEL:
            # create_video requires a nonblank prompt; the Fabric 1.0 model ignores it.
            payload["prompt"] = "Animate the portrait using the supplied speech."
        elif prompt:
            payload["prompt"] = prompt
    elif model == "seedance-2.5":
        payload.update(aspect_ratio="9:16", duration=max(4, math.ceil(duration)),
                       reference_images=[portrait], reference_audios=[audio],
                       prompt=prompt or "Locked camera. The presenter speaks the supplied narration.")
    else:
        payload.update(aspect_ratio="9:16", duration=math.ceil(duration),
                       start_image=portrait, prompt=prompt)
    return payload


def _credits(row: dict, *keys: str) -> int | float | None:
    for key in keys:
        value = row.get(key)
        if type(value) in (int, float):
            return value
    return None


def _video_url(job: dict) -> str:
    url = job.get("out_video") or job.get("video_url") or job.get("output_url")
    if isinstance(url, list):
        url = next(iter(url), None)
    if not url:
        candidates: list[str] = []
        for item in job.get("urls") or []:
            if isinstance(item, str):
                candidates.append(item)
            elif isinstance(item, dict) and isinstance(item.get("url"), str):
                candidates.append(item["url"])
        for bucket in ("files", "outputs", "assets"):
            for item in job.get(bucket) or []:
                if isinstance(item, str):
                    candidates.append(item)
                elif isinstance(item, dict):
                    u = item.get("url") or item.get("asset_url") or item.get("download_url")
                    if isinstance(u, str):
                        candidates.append(u)
        url = next((item for item in candidates
                    if urlparse(item).path.lower().endswith(".mp4")), None)
        if url is None and len(candidates) == 1:
            url = candidates[0]
    return _https(url)


def _download(job: dict, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    url = _video_url(job)
    with tempfile.TemporaryDirectory(prefix=".sunra-", dir=output.parent) as folder:
        staged = Path(folder) / "render.mp4"
        try:
            with urlopen(url, timeout=120) as response, staged.open("wb") as file:
                shutil.copyfileobj(response, file)
        except (OSError, ValueError):
            # Retry with explicit User-Agent, then fall back to signed-in sunra CLI downloader.
            try:
                req = Request(url, headers={"User-Agent": "utlyze-video-engine/1.0"})
                with urlopen(req, timeout=120) as response, staged.open("wb") as file:
                    shutil.copyfileobj(response, file)
            except (OSError, ValueError):
                cli = shutil.which(os.environ.get("SUNRA_CLI_BIN", "sunra"))
                if not cli:
                    raise SunraError("Sunra output could not be downloaded as video") from None
                try:
                    subprocess.run([cli, "download", url], cwd=folder, check=True, capture_output=True, text=True, timeout=120)
                    mp4s = sorted(Path(folder).rglob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
                    if not mp4s:
                        raise SunraError("Sunra download produced no MP4 file")
                    mp4s[0].replace(staged)
                except (OSError, subprocess.SubprocessError, ValueError):
                    raise SunraError("Sunra output could not be downloaded as video") from None
        try:
            media = probe_video(staged)
            if not any(stream["codec_type"] == "video" for stream in media["streams"]):
                raise SunraError("Sunra returned a file without a video stream")
            staged.replace(output)
        except (OSError, subprocess.SubprocessError, ValueError):
            raise SunraError("Sunra output could not be downloaded as video") from None


def render_avatar(
    portrait: Path, audio: Path, output: Path, *, model: str = DEFAULT_MODEL,
    resolution: str | None = None, project_id: str | None = None, prompt: str = "",
    dry_run: bool = False, poll_timeout: float = 600, poll_interval: float = 8,
) -> dict:
    """Return job metadata or the create payload with local asset placeholders."""
    if model not in MODELS:
        raise ValueError(f"Unsupported Sunra avatar model: {model}")
    minimum, maximum, default_resolution = MODELS[model]
    resolution = resolution or default_resolution
    if resolution != default_resolution and (model, resolution) != ("seedance-2.5", "1080p"):
        raise ValueError(f"Unsupported avatar resolution for {model}: {resolution}")
    portrait, audio, output = Path(portrait), Path(audio), Path(output)
    if output.suffix.lower() != ".mp4" or output.resolve() in {portrait.resolve(), audio.resolve()}:
        raise ValueError("Sunra output must be a separate MP4 path")
    if portrait.suffix.lower() not in {".png", ".jpg", ".jpeg"} or not portrait.is_file():
        raise ValueError("Sunra requires a portrait PNG or JPG")
    if audio.suffix.lower() not in {".wav", ".mp3"} or not audio.is_file():
        raise ValueError("Sunra requires narration in WAV or MP3")
    media = probe_video(audio.resolve())
    duration = float(media["format"]["duration"])
    if (not any(s["codec_type"] == "audio" for s in media["streams"])
            or not math.isfinite(duration) or not minimum <= duration <= maximum or duration <= 0):
        raise ValueError(f"{model} requires audio in the {minimum}–{maximum} second range")
    native = model == "happy-horse-1.1"
    if native and not prompt.strip():
        raise ValueError(f"{model} needs a speech prompt for its native audio")
    if model == "veed-fabric-h3" and len(prompt) > 2000:
        raise ValueError("Fabric H3 motion prompt is limited to 2000 characters")
    if model == DEFAULT_MODEL and audio.stat().st_size >= 10_000_000:
        raise ValueError("Fabric 1.0 requires speech under 10 MB (use MP3 for longer clips)")
    project_id = project_id or os.environ.get("SUNRA_PROJECT_ID")
    if dry_run:
        return _payload(model, portrait.resolve().as_uri(), None if native else audio.resolve().as_uri(),
                        duration, project_id=project_id or "<sunra-project-id>",
                        request_id="<sunra-request-id>", resolution=resolution, prompt=prompt, dry_run=True)

    if not project_id:
        project = _call("create_project", {"name": f"vve-avatar-{uuid4().hex[:12]}"})
        project_id = project.get("project_id") or project.get("id") or (project.get("project") or {}).get("id")
        if not project_id:
            raise SunraError("Sunra did not return a project ID")
    portrait_url = _upload(portrait)
    audio_url = None if native else _upload(audio)
    request_id = uuid4().hex
    payload = _payload(model, portrait_url, audio_url, duration, project_id=project_id, request_id=request_id,
                       resolution=resolution, prompt=prompt, dry_run=False)
    metadata = {
        "model": model, "request_id": request_id, "resolution": resolution,
        "task_id": None, "estimated_credits": None, "reported_credits": None,
    }
    try:
        created = _call("create_video", payload, spend=True)
        task_id = created.get("task_id") or next(iter(created.get("task_ids") or []), None)
        if not task_id:
            raise SunraError("Sunra create_video returned no task ID")
        credit_keys = ("charged_credits", "credits_charged", "credits_used", "credits")
        metadata.update(task_id=task_id, estimated_credits=_credits(created, "estimated_credits"),
                        reported_credits=_credits(created, *credit_keys))
        deadline = time.monotonic() + poll_timeout
        while (remaining := deadline - time.monotonic()) > 0:
            job = _call("get_job", {"task_id": task_id}, timeout=min(30, max(1, math.ceil(remaining))))
            cost = _credits(job, *credit_keys)
            if cost is not None:
                metadata["reported_credits"] = cost
            if metadata["estimated_credits"] is None:
                metadata["estimated_credits"] = _credits(job, "estimated_credits")
            status = str(job.get("status", "")).lower()
            files_pending = bool(job.get("filesPending") or job.get("files_pending"))
            if status in {"completed", "succeeded", "done"} and not files_pending:
                _download(job, output)
                return metadata
            if status in {"failed", "error", "cancelled", "canceled", "expired"}:
                raise SunraError(f"Sunra job ended with status {status}")
            time.sleep(max(0, min(poll_interval, deadline - time.monotonic())))
        raise SunraError("Sunra job timed out")
    except SunraError as exc:
        raise SunraError(str(exc), metadata) from None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--portrait", type=Path, required=True)
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model", choices=MODELS, default=DEFAULT_MODEL)
    parser.add_argument("--resolution")
    parser.add_argument("--project-id")
    parser.add_argument("--prompt", default="")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print the payload with local file URLs without calling Sunra")
    args = vars(parser.parse_args(argv))
    args["output"] = args.pop("out")
    print(json.dumps(render_avatar(**args), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
