import json
import subprocess
from pathlib import Path

from pipeline.redact import apply_video_redaction


def _probe_audio_codecs(path: Path) -> list[str]:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a",
            "-show_entries",
            "stream=codec_name",
            "-of",
            "json",
            str(path),
        ],
        text=True,
    )
    return [s["codec_name"] for s in json.loads(out).get("streams", [])]


def test_apply_video_redaction_selects_primary_audio_and_falls_back_to_aac(tmp_path: Path):
    brand_cfg = {
        "privacy_redaction": {
            "regions_normalized": [
                {"name": "top_bar", "x": 0.0, "y": 0.0, "w": 1.0, "h": 0.1}
            ]
        }
    }

    # Case 1: Multi-stream MOV with AAC primary audio + PCM secondary audio -> primary AAC copied cleanly
    multi_mov = tmp_path / "multi_audio.mov"
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=blue:s=320x240:d=0.5",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=0.5",
            "-f", "lavfi", "-i", "sine=frequency=880:duration=0.5",
            "-map", "0:v:0", "-map", "1:a:0", "-map", "2:a:0",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a:0", "aac", "-c:a:1", "pcm_s16le",
            str(multi_mov),
        ],
        check=True,
        capture_output=True,
    )
    out1 = tmp_path / "out_multi.mp4"
    res1 = apply_video_redaction(multi_mov, out1, brand_cfg, width=320, height=240)
    assert res1["applied"] is True
    assert out1.is_file() and out1.stat().st_size > 0
    assert _probe_audio_codecs(out1) == ["aac"]

    # Case 2: MOV whose PRIMARY audio is pcm_s16le (fails -c:a copy into MP4) -> automatic AAC fallback succeeds
    pcm_mov = tmp_path / "ima_primary.mov"
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=green:s=320x240:d=0.5",
            "-f", "lavfi", "-i", "sine=frequency=660:duration=0.5",
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "adpcm_ima_qt",
            str(pcm_mov),
        ],
        check=True,
        capture_output=True,
    )
    out2 = tmp_path / "out_pcm_fallback.mp4"
    res2 = apply_video_redaction(pcm_mov, out2, brand_cfg, width=320, height=240)
    assert res2["applied"] is True
    assert out2.is_file() and out2.stat().st_size > 0
    assert _probe_audio_codecs(out2) == ["aac"]
