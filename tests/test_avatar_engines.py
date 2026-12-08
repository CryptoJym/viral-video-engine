from __future__ import annotations

import io
import json
from pathlib import Path
import shlex
import subprocess

import pytest

from pipeline.programmatic import avatar_local, avatar_sunra, base_builder


@pytest.fixture
def inputs(tmp_path):
    portrait = tmp_path / "photo with spaces.png"
    narration = tmp_path / "narration.wav"
    portrait.write_bytes(b"portrait fixture")
    narration.write_bytes(b"voice fixture")
    return portrait, narration, tmp_path / "avatar.mp4"


def media(seconds, kind="video"):
    return {"streams": [{"codec_type": kind}], "format": {"duration": str(seconds)}}


@pytest.mark.parametrize(("model", "seconds", "resolution", "fields"), [
    ("veed-fabric-1.0", 60, "720p", {"start_image", "reference_audios", "prompt"}),
    ("veed-fabric-h3", 0.25, "1080p", {"start_image", "reference_audios"}),
    ("veed-fabric-h3", 14, "1080p", {"start_image", "reference_audios"}),
    ("seedance-2.5", 30, "1080p", {"reference_images", "reference_audios", "aspect_ratio", "duration", "prompt"}),
    ("happy-horse-1.1", 15, "1080p", {"start_image", "aspect_ratio", "duration", "prompt"}),
])
def test_sunra_dry_run_payload(monkeypatch, inputs, model, seconds, resolution, fields):
    def forbidden(*args, **kwargs):
        pytest.fail("Dry run reached Sunra or HTTP")

    monkeypatch.setattr(avatar_sunra, "_call", forbidden)
    monkeypatch.setattr(avatar_sunra, "urlopen", forbidden)
    monkeypatch.setattr(avatar_sunra, "probe_video", lambda _: media(seconds, "audio"))
    prompt = "Say: Try a sample." if model == "happy-horse-1.1" else ""
    payload = avatar_sunra.render_avatar(*inputs, model=model, resolution=resolution, prompt=prompt, dry_run=True)
    assert set(payload) == fields | {"auto_confirm", "model", "resolution", "project_id", "request_id"}
    assert payload["auto_confirm"] is False and payload["resolution"] == resolution
    assert payload.get("start_image") or payload["reference_images"] == [inputs[0].as_uri()]
    if "reference_audios" in fields:
        assert payload["reference_audios"] == [inputs[1].as_uri()]
    if "duration" in fields:
        assert payload["duration"] == seconds and payload["aspect_ratio"] == "9:16"
    assert not inputs[2].exists()


@pytest.mark.parametrize(("model", "seconds"), [
    ("veed-fabric-1.0", 60.01), ("veed-fabric-h3", 0.24), ("veed-fabric-h3", 14.01),
    ("seedance-2.5", 30.01), ("happy-horse-1.1", 2.99), ("happy-horse-1.1", 15.01),
])
def test_sunra_rejects_out_of_range_before_upload(monkeypatch, inputs, model, seconds):
    monkeypatch.setattr(avatar_sunra, "probe_video", lambda _: media(seconds, "audio"))
    monkeypatch.setattr(avatar_sunra, "_call", lambda *a, **kw: pytest.fail("Unexpected Sunra call"))
    with pytest.raises(ValueError, match="second range"):
        avatar_sunra.render_avatar(*inputs, model=model)


@pytest.mark.parametrize("final_status", ["COMPLETED", "FAILED"])
def test_sunra_cli_put_poll_download(monkeypatch, inputs, final_status):
    calls = []
    puts = []
    states = iter(("RUNNING", final_status))
    portrait, audio, output = inputs
    monkeypatch.delenv("SUNRA_PROJECT_ID", raising=False)
    monkeypatch.setattr(avatar_sunra.shutil, "which", lambda _: "/mock/sunra")
    monkeypatch.setattr(avatar_sunra, "probe_video",
                        lambda path: media(18, "audio" if path == audio else "video"))

    def cli(command, *, input, **kwargs):
        assert command[:2] == ["/mock/sunra", "call"]
        assert "--json" in command and "--no-download" in command
        tool = command[2]
        payload = json.loads(input)
        assert ("--yes" in command) == (tool == "create_video")
        calls.append(tool)
        if tool == "create_project":
            response = {"project_id": "fixture-project"}
        elif tool == "get_upload_url":
            extension = Path(payload["filename"]).suffix
            assert payload["content_type"] == {".png": "image/png", ".wav": "audio/wav"}[extension]
            response = {"upload_url": f"https://upload.invalid/file{extension}",
                        "asset_url": f"https://media.invalid/file{extension}",
                        "headers": {"Content-Type": payload["content_type"], "X-Test-Signed": "fixture"}}
        elif tool == "create_video":
            assert payload["project_id"] == "fixture-project" and payload["request_id"]
            assert payload["auto_confirm"] is True
            assert payload["model"] == avatar_sunra.DEFAULT_MODEL
            assert payload["start_image"] == "https://media.invalid/file.png"
            assert payload["reference_audios"] == ["https://media.invalid/file.wav"]
            assert "duration" not in payload
            response = {"task_id": "fixture-job", "estimated_credits": 12}
        else:
            assert tool == "get_job" and payload == {"task_id": "fixture-job"}
            response = {"status": next(states), "urls": ["https://media.invalid/video.mp4?fixture=1"],
                        "credits_charged": 11}
        return subprocess.CompletedProcess(command, 0, json.dumps({"structuredContent": response}), "")

    def http(request, *, timeout):
        if isinstance(request, str):
            assert request == "https://media.invalid/video.mp4?fixture=1"
            return io.BytesIO(b"mock mp4")
        assert request.get_method() == "PUT" and request.get_header("X-test-signed") == "fixture"
        content = request.data.read()
        assert request.get_header("Content-length") == str(len(content))
        puts.append(content)
        return io.BytesIO()

    monkeypatch.setattr(avatar_sunra.subprocess, "run", cli)
    monkeypatch.setattr(avatar_sunra, "urlopen", http)
    if final_status == "COMPLETED":
        metadata = avatar_sunra.render_avatar(*inputs, poll_interval=0)
        assert output.read_bytes() == b"mock mp4"
    else:
        with pytest.raises(avatar_sunra.SunraError, match="failed") as failure:
            avatar_sunra.render_avatar(*inputs, poll_interval=0)
        metadata = failure.value.metadata
        assert not output.exists()
    assert (metadata["task_id"], metadata["estimated_credits"], metadata["reported_credits"]) == ("fixture-job", 12, 11)
    assert puts == [portrait.read_bytes(), audio.read_bytes()]
    assert calls == ["create_project", "get_upload_url", "get_upload_url", "create_video", "get_job", "get_job"]


@pytest.mark.parametrize("render_fails", [False, True])
def test_musetalk_remote_stages_copies_and_cleans(monkeypatch, inputs, render_fails):
    portrait, audio, output = inputs
    monkeypatch.setenv("AVATAR_LOCAL_HOST", "render-host")
    monkeypatch.setattr(avatar_local, "on_avatar_host", lambda: False)
    calls = []
    folder = "/tmp/vve-avatar.AbC12def"
    runner = str(avatar_local.SERVICE / "run-render.sh")

    def run(command, *, timeout, **kwargs):
        calls.append(command)
        stdout = ""
        if command[0] == "ssh":
            assert command[1:3] == ["-o", "BatchMode=yes"]
            assert command[-2] == "render-host"
            args = shlex.split(command[-1])
            if args[2:] == [runner, "--health"]:
                stdout = '{"ok": true}'
            elif args[2] == "mktemp":
                stdout = folder + "\n"
            elif args[2] == runner:
                assert args == ["within", "300", runner, "--template", f"{folder}/template.png",
                                "--audio", f"{folder}/voice.wav", "--out", f"{folder}/render.mp4"]
                if render_fails:
                    raise subprocess.CalledProcessError(1, command)
            else:
                assert args[2:] == ["rm", "-r", "--", folder]
        elif command[0] == "scp" and command[-2].startswith("render-host:"):
            assert command[-2] == f"render-host:{folder}/render.mp4"
            Path(command[-1]).write_bytes(b"mock mp4")
        elif command[0] == "scp":
            expected = {str(audio.resolve()): f"render-host:{folder}/voice.wav",
                        str(portrait.resolve()): f"render-host:{folder}/template.png"}
            assert command[-1] == expected[command[-2]]
        else:
            assert command[0] == "ffprobe"
            stdout = json.dumps(media(4))
        return subprocess.CompletedProcess(command, 0, stdout, "")

    monkeypatch.setattr(avatar_local.subprocess, "run", run)
    assert avatar_local.service_ready()
    if render_fails:
        with pytest.raises(subprocess.CalledProcessError):
            avatar_local.render_avatar(audio, output, template=portrait)
        assert not output.exists()
    else:
        metadata = avatar_local.render_avatar(audio, output, template=portrait)
        assert metadata["latency_sec"] >= 0 and metadata["ffprobe"]["format"]["duration"] == "4"
        assert output.read_bytes() == b"mock mp4"
    ssh_calls = [c for c in calls if c[0] == "ssh"]
    assert shlex.split(ssh_calls[-1][-1])[-1] == folder


def test_musetalk_local_uses_rotating_gesture_loops(monkeypatch, inputs, tmp_path):
    _, audio, output = inputs
    templates = tmp_path / "templates"
    templates.mkdir()
    for name in ("still.png", "loop 1.mp4", "loop 2.mp4"):
        (templates / name).touch()
    monkeypatch.setattr(avatar_local, "SERVICE", tmp_path)
    monkeypatch.setenv("AVATAR_LOCAL_HOST", "render-host")
    monkeypatch.setattr(avatar_local, "on_avatar_host", lambda: True)
    monkeypatch.setattr(avatar_local, "_template_index", iter((0, 1)))

    def run(command, **kwargs):
        if command[0] == "ffprobe":
            return subprocess.CompletedProcess(command, 0, json.dumps(media(4)), "")
        assert command[0] == str(tmp_path / "run-render.sh")
        assert command[1:2] == ["--template"] and command[3:5] == ["--audio", str(audio)]
        Path(command[-1]).write_bytes(b"mock mp4")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(avatar_local.subprocess, "run", run)
    assert [avatar_local.render_avatar(audio, output)["template"] for _ in range(2)] == ["loop 1.mp4", "loop 2.mp4"]


@pytest.mark.parametrize(("local_ready", "sunra_ready", "expected"), [
    (True, True, "musetalk"), (False, True, "sunra"), (False, False, "ffmpeg"),
])
def test_auto_base_fallback_and_voice_only_master(tmp_path, monkeypatch, inputs, local_ready, sunra_ready, expected):
    portrait = inputs[0]
    board = {"topic": "Fixture", "duration": 3, "beats": [
        {"start": 0, "duration": 3, "voice": "Read the sample.", "role": "hook"},
    ]}
    cfg = {"base_video_retune": {"base_size": (144, 256)}}
    checks = []

    def synthesize(board, work, key, voice_id):
        base_builder.ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:duration=3",
                            work / "narration.wav")
        return board["beats"]

    def picture(output):
        # The provider track is silent. The voice master must use our narration.
        base_builder.ffmpeg("-f", "lavfi", "-i", "color=s=144x256:r=30:d=3",
                            "-f", "lavfi", "-i", "anullsrc", "-t", "3", "-c:v", "libx264", output)

    def local_render(audio, output, *, template):
        assert local_ready and template == portrait and audio.name == "narration.wav"
        checks.append("musetalk")
        picture(output)
        return {"model": "musetalk-1.5"}

    def sunra_render(template, audio, output, *, model, prompt):
        assert not local_ready and template == portrait and audio.suffix == ".wav"
        checks.append("sunra")
        metadata = {"model": model, "task_id": "fixture", "resolution": "720p",
                    "estimated_credits": 9, "reported_credits": 8}
        if not sunra_ready:
            raise avatar_sunra.SunraError("Fixture failed", metadata)
        picture(output)
        return metadata

    monkeypatch.setattr(base_builder, "_synthesize", synthesize)
    monkeypatch.setattr(avatar_local, "service_ready", lambda: local_ready)
    monkeypatch.setattr(avatar_local, "render_avatar", local_render)
    monkeypatch.setattr(avatar_sunra, "render_avatar", sunra_render)
    base = base_builder.build_base(board, cfg, tmp_path / "build", offline=False, ledger=None,
                                  check_copy=lambda *_: None, avatar_engine="auto", avatar_template=str(portrait))
    assert base.renderer == expected
    assert checks == (["musetalk"] if local_ready else ["sunra"])
    metadata = json.loads((base.path.parent / "base.json").read_text())
    assert metadata["renderer"] == expected and metadata["avatar"] == base.avatar
    assert abs(float(base_builder.loudness(base.path)["input_i"]) + 14) <= 0.5
    if expected == "sunra":
        assert base.avatar["task_id"] == "fixture" and base.avatar["reported_credits"] == 8
    if expected == "ffmpeg":
        assert base.avatar["fallbacks"]["sunra"]["task_id"] == "fixture"
