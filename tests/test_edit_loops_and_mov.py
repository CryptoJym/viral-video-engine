from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from unittest import mock

from pipeline.adapters.local_cap import ffprobe_media
from pipeline.config import load_brand_config
from pipeline.edit_loops import find_better_hook_start, remap_words_to_edl, write_loop_roi_sidecar, write_tiktok_native_ass
from pipeline.publish.zernio_client import ZernioClient
from pipeline.redact import audit_privacy


def test_ffprobe_media_swaps_rotated_portrait_dimensions():
    fake_json = json.dumps(
        {
            "format": {"duration": "202.45", "bit_rate": "10460301"},
            "streams": [
                {
                    "codec_type": "video",
                    "codec_name": "hevc",
                    "width": 1920,
                    "height": 1080,
                    "avg_frame_rate": "30000/1001",
                    "color_transfer": "arib-std-b67",
                    "side_data_list": [{"side_data_type": "Display Matrix", "rotation": -90}],
                },
                {"codec_type": "audio", "codec_name": "aac"},
                {"codec_type": "audio", "codec_name": "apple_apac"},
            ],
        }
    )
    fake_proc = mock.Mock(returncode=0, stdout=fake_json)
    with mock.patch("pipeline.adapters.local_cap.subprocess.run", return_value=fake_proc):
        info = ffprobe_media(Path("/tmp/fake_iphone.mov"))
    assert info["width"] == 1080
    assert info["height"] == 1920
    assert info["coded_width"] == 1920
    assert info["coded_height"] == 1080
    assert info["rotation"] == -90
    assert info["color_transfer"] == "arib-std-b67"
    assert info["bit_rate_mbps"] == 10.46


def test_camera_only_skips_desktop_blur_but_keeps_transcript_leak_scan():
    cfg = load_brand_config("utlyze-receipts")
    clean = audit_privacy(cfg, transcript_text="We automated 5 clips a day.", width=1080, height=1920, is_camera_only=True)
    assert clean.passed is True
    assert clean.regions_applied == []
    assert clean.ffmpeg_filter == ""

    leaked = audit_privacy(cfg, transcript_text="Email me at secret@example.com right now", width=1080, height=1920, is_camera_only=True)
    assert leaked.blocked is True
    assert leaked.regions_applied == []


def test_find_better_hook_start_trims_dead_air_and_weak_opener():
    words = [
        {"word": "Because", "start": 2.4, "end": 2.8},
        {"word": "when", "start": 2.8, "end": 3.0},
        {"word": "you", "start": 3.0, "end": 3.2},
        {"word": "pause.", "start": 3.2, "end": 3.6},
        {"word": "Three", "start": 3.8, "end": 4.1},
        {"word": "things", "start": 4.1, "end": 4.4},
        {"word": "changed.", "start": 4.4, "end": 4.9},
    ]
    new_s, reasons = find_better_hook_start(words, 0.0, 25.0)
    assert new_s == 3.72
    assert any("trimmed_opening_dead_air" in r for r in reasons)
    assert any("skipped_weak_opener:because" in r for r in reasons)


def test_zernio_collision_guard_rolls_past_full_days():
    client = ZernioClient(api_key="test-key")
    scheduled = []
    for day in ("2026-12-07", "2026-12-08"):
        for hr in ("16:30", "19:30", "21:30", "23:30", "01:30"):
            ts = f"{day}T{hr}:00-07:00"
            scheduled.append({"scheduledFor": ts, "platforms": [{"platform": "tiktok"}]})
    # Day 2026-12-09 has only 2 scheduled
    scheduled.append({"scheduledFor": "2026-12-09T10:00:00-07:00", "platforms": [{"platform": "tiktok"}]})
    scheduled.append({"scheduledFor": "2026-12-09T14:00:00-07:00", "platforms": [{"platform": "tiktok"}]})

    with mock.patch.object(client, "list_scheduled_posts", return_value=scheduled):
        open_day, counts = client.find_next_open_schedule_date(dt.date(2026, 12, 7), platform="tiktok", max_per_day=5)
    assert open_day == dt.date(2026, 12, 9)
    assert counts["2026-12-07"] == 5
    assert counts["2026-12-08"] == 5
    assert counts["2026-12-09"] == 2


def test_ass_and_sidecar_writer(tmp_path: Path):
    cfg = load_brand_config("utlyze-receipts")
    words = [
        {"word": "We", "start": 10.2, "end": 10.4},
        {"word": "tested", "start": 10.4, "end": 10.8},
        {"word": "five", "start": 10.8, "end": 11.1},
        {"word": "loops.", "start": 11.1, "end": 11.5},
    ]
    edl = {"segments": [{"start": 10.0, "end": 12.0}]}
    mapped = remap_words_to_edl(words, edl)
    assert len(mapped) == 4
    assert mapped[0]["start"] == 0.2
    ass_info = write_tiktok_native_ass(mapped, tmp_path / "test.ass")
    assert ass_info["cue_count"] == 2
    sidecar = write_loop_roi_sidecar(
        "test-run-01",
        cfg,
        source_origin="apple_photos",
        resolved_loops=2,
        daily_clips=[{"slot_index": 1, "format_id": "PROOF", "duration_sec": 30.0, "roi_metadata": {"hook_type": "proof_number"}}],
        rendered_clips=[{"slot_index": 1, "loops_executed": 2, "loop2_reencoded": True, "measured_lufs": -14.1, "measured_width": 1080, "measured_height": 1920, "layout_mode": "full_bleed_portrait"}],
        publish_plans=[{"slot_index": 1, "mode": "draft", "zernio_result": {"post_id": "z123"}}],
        manifests_dir=tmp_path,
    )
    assert sidecar is not None and sidecar.is_file()
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    assert data["posts"][0]["loop_count"] == 2
    assert data["posts"][0]["audio_lufs"] == -14.1


def test_zernio_payload_normalizes_aliases_and_deduplicates():
    from pipeline.publish.zernio_client import build_multiplatform_payload

    cfg = load_brand_config("utlyze-receipts")
    payload, warnings = build_multiplatform_payload(
        brand_cfg=cfg,
        content="Test receipt post",
        video_url="https://example.invalid/clip.mp4",
        targets={
            "tiktok": "6a5fb568542d8bc5a695eda5",
            "youtube": "6a1744fd2b2567671a510f33",
            "linkedin": "6aa31bd3726ebfe037d620f1",
            "linkedin_founder": "6aa31bd3726ebfe037d620f1",  # duplicate of linkedin -> deduped
            "linkedin_company": "6a170d822b2567671a4d80dd",  # normalized to linkedin
            "bogus_channel": "12345",
        },
    )
    plats = [(p["platform"], p["accountId"]) for p in payload["platforms"]]
    assert ("linkedin", "6aa31bd3726ebfe037d620f1") in plats
    assert ("linkedin", "6a170d822b2567671a4d80dd") in plats
    assert len([p for p in plats if p == ("linkedin", "6aa31bd3726ebfe037d620f1")]) == 1
    assert all(p[0] in {"tiktok", "youtube", "linkedin"} for p in plats)
    assert any("bogus_channel" in w for w in warnings)


def test_utlyze_receipts_hybrid_5day_and_widened_targets():
    cfg = load_brand_config("utlyze-receipts")
    pack = cfg.get("native_handpost_pack") or {}
    assert pack.get("enabled") is True
    assert pack.get("slot_index") == 1
    assert "tiktok" in (pack.get("skip_platforms") or [])
    for fmt in cfg.get("formats") or []:
        assert int(fmt["min_sec"]) >= 55
        assert int(fmt["max_sec"]) >= 120
    # Stream A accounts strictly exclude Stream B @utlyzelabs IDs
    lab_ids = {"6b01ed4d32b91e9d9cd4970b", "6b01fe7e39203c233f09ab00", "6b0216b6661d9e30257cb23d"}
    defaults = set((cfg.get("publishing") or {}).get("account_defaults", {}).values())
    assert defaults.isdisjoint(lab_ids)
