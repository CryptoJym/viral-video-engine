"""Tests for Less-is-More clean captions, TikTok Draft Inbox, IG Trial Reels, and A/B Proof Gate."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from unittest import mock

from pipeline.ab_experiment import build_scoreboard, record_live_url, register_entry
from pipeline.atomize import _build_caption_draft
from pipeline.config import load_brand_config
from pipeline.publish.zernio_client import (
    ZernioClient,
    build_multiplatform_payload,
    sanitize_short_form_caption,
)


def test_stream_a_strips_false_ai_footer_and_promo_urls_while_stream_b_keeps_ai_disclosure():
    stream_a = load_brand_config("utlyze-receipts")
    stream_b = load_brand_config("utlyze-ai-lab")

    assert stream_a["publishing"]["made_with_ai_disclosure"] is False
    assert stream_a["publishing"]["footer"] == ""
    assert stream_a["publishing"]["caption_style"] == "authentic_short"
    assert stream_a["publishing"]["tiktok_settings"]["draft"] is True
    assert stream_a["publishing"]["instagram_settings"]["trial_reel"] is True
    assert stream_a["publishing"]["instagram_settings"]["trial_graduation_strategy"] == "SS_PERFORMANCE"

    # Stream B synthetic/avatar channel must retain strict AI disclosure
    assert stream_b["publishing"]["made_with_ai_disclosure"] is True

    cap = _build_caption_draft(
        stream_a,
        "Neon is blazing faster than Opus",
        {"id": "MYTH"},
        flagship_youtube_url="https://youtu.be/abc123",
    )
    assert "Made with AI" not in cap
    assert "utlyze.com" not in cap
    assert "youtu.be" not in cap
    assert len(cap) <= 100
    assert cap == "Neon is blazing faster than Opus."


def test_sanitize_short_form_caption_and_payload_flags():
    cfg = load_brand_config("utlyze-receipts")
    dirty = (
        "Neon is blazing faster than Opus.\n\n"
        "Full walkthrough on YouTube (@utlyzeit) + free pipeline at utlyze.com.\n\n"
        "Made with AI at Utlyze"
    )
    clean, notes = sanitize_short_form_caption(dirty, strip_urls=True, strip_ai_footer=True)
    assert clean == "Neon is blazing faster than Opus."
    assert "stripped_false_ai_footer_on_human_video" in notes
    assert "stripped_nonclickable_promo_url_from_short_form_caption" in notes

    payload, warnings = build_multiplatform_payload(
        brand_cfg=cfg,
        content=dirty,
        video_url="https://media.zernio.com/test.mp4",
        targets={"tiktok": "tt-acc-1", "instagram": "ig-acc-1"},
        tiktok_draft_inbox=True,
        ig_trial_reel=True,
        ig_graduation_strategy="SS_PERFORMANCE",
    )
    by_plat = {p["platform"]: p for p in payload["platforms"]}
    assert by_plat["tiktok"]["platformSpecificData"]["tiktokSettings"]["draft"] is True
    assert "video_made_with_ai" not in by_plat["tiktok"]["platformSpecificData"]["tiktokSettings"]
    assert by_plat["tiktok"]["customContent"] == "Neon is blazing faster than Opus."

    assert by_plat["instagram"]["platformSpecificData"]["trialParams"] == {"graduationStrategy": "SS_PERFORMANCE"}
    assert "isAiGenerated" not in by_plat["instagram"]["platformSpecificData"]
    assert by_plat["instagram"]["customContent"] == "Neon is blazing faster than Opus."
    assert warnings == []


def test_send_to_tiktok_draft_inbox_dry_run_and_live_mock(tmp_path: Path):
    cfg = load_brand_config("utlyze-receipts")
    fake_mp4 = tmp_path / "clean.mp4"
    fake_mp4.write_bytes(b"mp4bytes")
    zc = ZernioClient(api_key="test-key")

    dry = zc.send_to_tiktok_draft_inbox(
        fake_mp4,
        account_id="tt-acc-1",
        caption="Real founder take\n\nMade with AI at Utlyze",
        brand_cfg=cfg,
        dry_run=True,
    )
    assert dry["ok"] is True
    assert dry["dry_run"] is True
    assert dry["caption"] == "Real founder take"
    assert dry["payload_preview"]["platforms"][0]["platformSpecificData"]["tiktokSettings"]["draft"] is True

    with (
        mock.patch.object(zc, "upload_media", return_value={"url": "https://cdn.zernio.com/c.mp4", "sha256": "abc123"}),
        mock.patch.object(zc, "create_post", return_value={"ok": True, "post_id": "draft-post-9"}) as m_create,
    ):
        live = zc.send_to_tiktok_draft_inbox(
            fake_mp4,
            account_id="tt-acc-1",
            caption="Real founder take",
            brand_cfg=cfg,
            dry_run=False,
        )
    assert live["ok"] is True
    assert live["post_id"] == "draft-post-9"
    assert m_create.call_args.kwargs["mode"] == "now"
    sent_payload = m_create.call_args.args[0]
    assert sent_payload["platforms"][0]["platformSpecificData"]["tiktokSettings"]["draft"] is True


def test_ab_experiment_scoreboard_and_camille_proof_gate(tmp_path: Path):
    exp_file = tmp_path / "ab-experiment.json"
    db_file = tmp_path / "social_hq.db"

    con = sqlite3.connect(str(db_file))
    con.execute("CREATE TABLE accounts (account_id TEXT PRIMARY KEY, platform TEXT, handle TEXT)")
    con.execute(
        """CREATE TABLE posts (
            post_uid TEXT PRIMARY KEY, account_id TEXT, platform TEXT, platform_post_id TEXT,
            zernio_post_id TEXT, views INT, likes INT, comments INT, shares INT, saves INT,
            duration_sec REAL, published_at TEXT, is_automated INT
        )"""
    )
    con.execute("INSERT INTO accounts VALUES ('a1', 'tiktok', '@of1ai')")
    # Baseline organic median = 500
    for i, v in enumerate((450, 500, 550)):
        con.execute(
            "INSERT INTO posts VALUES (?, 'a1', 'tiktok', ?, NULL, ?, ?, 5, 4, 2, 90, '2026-12-01T10:00:00Z', 0)",
            (f"org-{i}", f"9990{i}", v, int(v * 0.05)),
        )
    # 4 TikTok Draft Inbox entries hitting 480-600 views (ratio ~1.08x >= 0.85x) and 5.0% like rate (>= 4.0%)
    for i, v in enumerate((480, 520, 560, 600)):
        e = register_entry(
            arm="tiktok_draft_inbox",
            title=f"Test Draft {i}",
            caption=f"Clean caption {i}",
            experiment_file=exp_file,
        )
        record_live_url(
            e["entry_id"],
            f"https://www.tiktok.com/@of1ai/video/770000{i}",
            verify=False,
            experiment_file=exp_file,
        )
        con.execute(
            "INSERT INTO posts VALUES (?, 'a1', 'tiktok', ?, NULL, ?, ?, 6, 5, 3, 85, '2026-12-08T12:00:00Z', 0)",
            (f"ab-{i}", f"770000{i}", v, int(v * 0.05)),
        )
    con.commit()
    con.close()

    board = build_scoreboard(experiment_file=exp_file, db_path=db_file)
    assert board["camille_proof_verdict"] == "READY_FOR_CAMILLE"
    assert board["winning_arm"] == "tiktok_draft_inbox"
    assert board["arms"]["tiktok_draft_inbox"]["measured"] == 4
    assert board["arms"]["tiktok_draft_inbox"]["median_views"] == 540.0
    assert board["arms"]["tiktok_draft_inbox"]["like_rate_pct"] == 5.0


def test_organic_subtitle_style_and_loop3_multimodal_review_mock(tmp_path: Path):
    from pipeline.edit_loops import build_pil_caption_concat, run_loop3_multimodal_review

    cfg = load_brand_config("utlyze-receipts")
    sub_cfg = cfg["theme"]["organic_subtitle_style"]
    assert sub_cfg["style"] == "subtle_organic"
    assert sub_cfg["box_pill"] is False
    assert sub_cfg["font_size_px"] <= 48

    mapped = [
        {"word": "Neon", "start": 0.1, "end": 0.4},
        {"word": "is", "start": 0.4, "end": 0.6},
        {"word": "blazing", "start": 0.6, "end": 1.0},
        {"word": "faster.", "start": 1.0, "end": 1.5},
    ]
    res = build_pil_caption_concat(mapped, tmp_path / "caps", total_duration_sec=2.0, brand_cfg=cfg)
    assert res["cue_count"] == 1
    assert Path(res["concat_path"]).is_file()

    # Mock Loop-3 multimodal review
    fake_vid = tmp_path / "loop2.mp4"
    fake_vid.write_bytes(b"fake")

    def fake_ollama(_url, _body, _timeout):
        return {
            "message": {
                "content": json.dumps(
                    {
                        "ready_to_publish": True,
                        "overall_score": 8.6,
                        "visual_organic_score": 9.0,
                        "hook_score": 8.2,
                        "structure_score": 8.5,
                        "recommended_trim_start_sec": 0.0,
                        "recommended_trim_end_sec": 0.0,
                        "recommended_caption": "Neon is blazing faster than Opus.",
                        "issues": [],
                        "editorial_note": "Clean organic cut.",
                    }
                )
            }
        }

    with mock.patch("pipeline.edit_loops.ffprobe_media", return_value={"duration_sec": 65.0, "width": 1080, "height": 1920}):
        l3 = run_loop3_multimodal_review(fake_vid, mapped_words=mapped, brand_cfg=cfg, http_post=fake_ollama)
    assert l3["ran"] is True
    assert l3["ready_to_publish"] is True
    assert l3["overall_score"] == 8.6
    assert l3["recommended_caption"] == "Neon is blazing faster than Opus."


def test_publish_clean_direct_tiktok_forces_draft_false_and_strips_bloat(tmp_path: Path):
    cfg = load_brand_config("utlyze-receipts")
    fake_mp4 = tmp_path / "tripleloop.mp4"
    fake_mp4.write_bytes(b"mp4bytes")
    zc = ZernioClient(api_key="test-key")

    dry = zc.publish_clean_direct_tiktok(
        fake_mp4,
        account_id="tt-acc-1",
        caption="Neon is blazing faster than Opus.\n\nMade with AI at Utlyze",
        brand_cfg=cfg,
        dry_run=True,
    )
    assert dry["ok"] is True
    assert dry["delivery"] == "clean_direct_api"
    assert dry["caption"] == "Neon is blazing faster than Opus."
    assert dry["payload_preview"]["platforms"][0]["platformSpecificData"]["tiktokSettings"]["draft"] is False


def test_clean_direct_autopost_six_safety_gates(tmp_path: Path):
    from pipeline.ab_experiment import evaluate_clean_direct_autopost_gate

    cfg = load_brand_config("utlyze-receipts")
    exp_file = tmp_path / "ab.json"
    good_render = {"qc_passed": True, "loop3_review": {"ran": True, "ready_to_publish": True, "overall_score": 8.5}}

    # Passes when fresh day, score >= 7.0, qc_passed=True
    ok, reason = evaluate_clean_direct_autopost_gate(good_render, cfg, today_local_iso="2026-12-09", experiment_file=exp_file)
    assert ok is True and reason == "ok"

    # Blocks when Loop 3 score < 7.0
    low_render = {"qc_passed": True, "loop3_review": {"ran": True, "ready_to_publish": True, "overall_score": 6.2}}
    ok2, reason2 = evaluate_clean_direct_autopost_gate(low_render, cfg, today_local_iso="2026-12-09", experiment_file=exp_file)
    assert ok2 is False and "loop3_score_below_min" in reason2

    # Blocks 2nd post on the same Denver day (max 1/day!)
    register_entry(arm="clean_direct_api", title="Today's #1", experiment_file=exp_file)
    import datetime as _dt
    from zoneinfo import ZoneInfo
    today_denver = _dt.datetime.now(ZoneInfo("America/Denver")).date().isoformat()
    ok3, reason3 = evaluate_clean_direct_autopost_gate(good_render, cfg, today_local_iso=today_denver, experiment_file=exp_file)
    assert ok3 is False and "daily_autopost_cap_reached" in reason3


def test_resolve_autopost_experiment_file_env_override_and_tilde(tmp_path: Path, monkeypatch):
    from pipeline.ab_experiment import resolve_autopost_experiment_file

    cfg = load_brand_config("utlyze-receipts")
    ap_cfg = cfg["native_handpost_pack"]["phone_override_mode"]["clean_direct_ab_autopost"]
    override = tmp_path / "override-ab.json"
    monkeypatch.setenv("AB_EXPERIMENT_FILE", str(override))
    assert resolve_autopost_experiment_file(ap_cfg) == override

    monkeypatch.delenv("AB_EXPERIMENT_FILE", raising=False)
    fallback = resolve_autopost_experiment_file(ap_cfg)
    assert "~" not in str(fallback)
    assert str(fallback).endswith("viral-video-engine/state/ab-experiment.json")
