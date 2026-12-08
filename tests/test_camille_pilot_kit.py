"""Tests for Camille MomTok organic laptop pilot kit, zero-paid-key trainer, and repo privacy scrub."""

from __future__ import annotations

import json
from pathlib import Path
from unittest import mock

from pipeline.adapters.cloud_sync import mine_apify_comments
from pipeline.config import load_brand_config
from pipeline.edit_loops import export_native_handpost_pack
from pipeline.style_trainer import profile_reference_videos, record_analytics_feedback


def test_camille_brand_upgraded_to_organic_handpost_and_tiktok_shop():
    cfg = load_brand_config("camille-momtok")
    pub = cfg.get("publishing") or {}
    assert pub.get("provider") == "organic_local_handpost"
    assert pub.get("made_with_ai_disclosure") is False
    disabled = {p.lower() for p in (pub.get("disabled_platforms") or [])}
    assert "tiktok" in disabled
    assert "instagram" in disabled
    assert "tiktok" not in (pub.get("accounts") or {})
    assert "instagram" not in (pub.get("accounts") or {})
    shop = (pub.get("organic_delivery") or {}).get("tiktok_shop_mobile_draft_flow") or {}
    assert shop.get("enabled") is True

    pack = cfg.get("native_handpost_pack") or {}
    assert pack.get("enabled") is True
    assert pack.get("all_slots") is True
    assert pack.get("export_all_slots") is True
    assert pack.get("tiktok_shop_draft_prompt") is True
    assert pack.get("apple_photos_album") == "Ready to Post - Camille"


def test_mine_apify_comments_uses_local_questions_without_paid_key(monkeypatch):
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    cfg = load_brand_config("camille-momtok")
    qs = mine_apify_comments(cfg, dry_run=False)
    assert len(qs) >= 3
    assert all(q["source"].startswith("local_file:") for q in qs)
    assert all(q["author"].startswith("@") for q in qs)


def test_export_native_handpost_pack_includes_tiktok_shop_mobile_steps(tmp_path: Path):
    cfg = load_brand_config("camille-momtok")
    cfg["native_handpost_pack"]["export_dir"] = str(tmp_path / "ready")
    cfg["native_handpost_pack"]["apple_photos_album"] = ""
    cfg["native_handpost_pack"]["pilot"] = {"enabled": True, "pilot_dir": str(tmp_path / "pilot")}

    fake_mp4 = tmp_path / "clip.mp4"
    fake_mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42")
    clip = {
        "slot_index": 2,
        "format_id": "FORMAT_A",
        "duration_sec": 12.0,
        "hook": {"onscreen_headline": "Wait why did nobody tell me"},
        "caption_draft": "Okay be honest who else does this every morning",
        "hashtags": ["#momsoftiktok", "#momtok"],
    }
    res = export_native_handpost_pack(fake_mp4, clip, cfg, effective_date="2026-12-08", dry_run=False)
    assert res["exported"] is True
    cap_txt = Path(res["dest_caption"]).read_text(encoding="utf-8")
    assert "TIKTOK SHOP MOBILE-DRAFT TAGGING" in cap_txt
    assert "Add link" in cap_txt
    assert "https://www.tiktok.com/tiktokstudio/upload" in cap_txt
    assert Path(res["pilot_queue_path"]).is_file()


def test_style_trainer_profiles_videos_and_learns_from_feedback(tmp_path: Path):
    ref_dir = tmp_path / "refs"
    ref_dir.mkdir()
    (ref_dir / "top1.mp4").write_bytes(b"fake1")
    (ref_dir / "top2.mov").write_bytes(b"fake2")

    fake_probes = [
        {"duration_sec": 12.4, "width": 1080, "height": 1920, "fps": 30.0, "bit_rate_mbps": 6.2, "audio_codec": "aac", "has_audio": True},
        {"duration_sec": 44.0, "width": 1080, "height": 1920, "fps": 30.0, "bit_rate_mbps": 7.1, "audio_codec": "aac", "has_audio": True},
    ]
    out_prof = tmp_path / "style-profile.json"
    with mock.patch("pipeline.style_trainer.ffprobe_media", side_effect=fake_probes):
        prof = profile_reference_videos(ref_dir, brand_id="camille-momtok", output_path=out_prof)
    assert prof["reference_count"] == 2
    assert prof["portrait_ratio"] == 1.0
    assert prof["duration_stats_sec"]["min"] == 12.4
    assert prof["duration_stats_sec"]["max"] == 44.0
    assert out_prof.is_file()

    fb_path = tmp_path / "feedback.json"
    record_analytics_feedback(
        brand_id="camille-momtok",
        clip_id="c1",
        format_id="FORMAT_A",
        views=85000,
        note="crushed it, opener hit hard",
        ledger_path=fb_path,
    )
    res = record_analytics_feedback(
        brand_id="camille-momtok",
        clip_id="c2",
        format_id="FORMAT_D",
        views=1200,
        note="this edit was garbage and too fast",
        ledger_path=fb_path,
    )
    assert res["format_weights"]["FORMAT_A"] > res["format_weights"]["FORMAT_D"]
    assert any("FORMAT_A" in r for r in res["recommendations"])
    assert any("FORMAT_D" in r for r in res["recommendations"])


def test_public_brands_contain_no_internal_home_or_memory_paths():
    for brand_file in Path("brands").glob("*/brand.json"):
        raw = brand_file.read_text(encoding="utf-8")
        forbidden = ("/" + "Users/", "Library/" + "Memory")
        assert not any(tok in raw for tok in forbidden), f"Private host path leaked in {brand_file}"
