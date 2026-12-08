from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from pipeline.config import load_brand_config
from pipeline.publish.zernio_client import ZernioClient
from pipeline.vetting import (
    VettingLedger,
    classify_intent_with_ollama,
    evaluate_deterministic_vetting,
    is_filler_headline,
    validate_rendered_clip_for_publish,
)


def test_deterministic_rejects_server_room_internal_ops() -> None:
    cfg = load_brand_config("utlyze-receipts")
    signals = {
        "frame_count": 6,
        "face_frame_count": 0,
        "face_frame_ratio": 0.0,
        "mean_luma": 127.0,
        "visible_frame_ratio": 1.0,
        "sample_word_count": 90,
        "wpm": 44.0,
        "internal_ops_cues": ["server_room", "server_racks", "run_diagnostics"],
        "transcript_text": "This is the server room. There's the racks. To run diagnostics.",
    }
    res = evaluate_deterministic_vetting(signals, {"source_kind": "apple_photos"}, cfg)
    assert res is not None
    assert res["approved"] is False
    assert res["verdict"] == "REJECT_INTERNAL_OPS"


def test_deterministic_rejects_zero_face_phone_walkaround_but_allows_cap_screen() -> None:
    cfg = load_brand_config("utlyze-receipts")
    signals = {
        "frame_count": 6,
        "face_frame_count": 0,
        "face_frame_ratio": 0.0,
        "mean_luma": 110.0,
        "visible_frame_ratio": 1.0,
        "sample_word_count": 150,
        "wpm": 140.0,
        "internal_ops_cues": [],
        "transcript_text": "Look at how this workflow runs across all nine machines cleanly.",
    }
    phone_res = evaluate_deterministic_vetting(signals, {"source_kind": "apple_photos"}, cfg)
    assert phone_res is not None
    assert phone_res["approved"] is False
    assert phone_res["verdict"] == "REJECT_NO_SPEAKER_ON_CAMERA"

    cap_res = evaluate_deterministic_vetting(signals, {"source_kind": "cap_bundle"}, cfg)
    assert cap_res is None  # proceeds to semantic classifier


def test_deterministic_holds_pitch_black_car_video() -> None:
    cfg = load_brand_config("utlyze-receipts")
    signals = {
        "frame_count": 6,
        "face_frame_count": 2,
        "face_frame_ratio": 0.33,
        "mean_luma": 7.0,
        "visible_frame_ratio": 0.0,
        "sample_word_count": 180,
        "wpm": 145.0,
        "internal_ops_cues": [],
        "transcript_text": "We had a breaker trip at 2am in the office.",
    }
    res = evaluate_deterministic_vetting(signals, {"source_kind": "apple_photos"}, cfg)
    assert res is not None
    assert res["approved"] is False
    assert res["verdict"] == "HOLD_FOR_REVIEW"


def test_deterministic_explicit_approved_album_override() -> None:
    cfg = load_brand_config("utlyze-receipts")
    signals = {"frame_count": 6, "face_frame_ratio": 0.0, "mean_luma": 10.0, "sample_word_count": 10, "wpm": 10.0}
    res = evaluate_deterministic_vetting(signals, {"source_kind": "apple_photos", "in_approved_album": True}, cfg)
    assert res is not None
    assert res["approved"] is True
    assert res["explicit_human_approval"] is True


def test_ollama_classifier_approves_social_and_fails_closed_on_uncertainty_or_error() -> None:
    cfg = load_brand_config("utlyze-receipts")
    signals = {
        "duration_sec": 80.0,
        "frame_count": 6,
        "face_frame_count": 6,
        "face_frame_ratio": 1.0,
        "mean_luma": 35.0,
        "sample_word_count": 200,
        "wpm": 160.0,
        "transcript_text": "This is my third video of the morning, I want to show you our AI workflow.",
        "contact_sheet_path": None,
    }
    asset = {"source_origin": "apple_photos", "original_filename": "IMG_5040.MOV"}

    def ok_post(_url, _body, _timeout):
        return {
            "message": {
                "content": json.dumps(
                    {
                        "verdict": "APPROVE_SOCIAL",
                        "intended_for_public_social": True,
                        "confidence": 0.94,
                        "detected_purpose": "Founder car vlog",
                        "reason": "Direct to audience",
                    }
                )
            }
        }

    ok_res = classify_intent_with_ollama(signals, asset, cfg, http_post=ok_post)
    assert ok_res["approved"] is True
    assert ok_res["verdict"] == "APPROVE_SOCIAL"

    def low_conf_post(_url, _body, _timeout):
        return {
            "message": {
                "content": json.dumps(
                    {
                        "verdict": "APPROVE_SOCIAL",
                        "intended_for_public_social": True,
                        "confidence": 0.55,
                        "detected_purpose": "Uncertain",
                        "reason": "Too dark",
                    }
                )
            }
        }

    low_res = classify_intent_with_ollama(signals, asset, cfg, http_post=low_conf_post)
    assert low_res["approved"] is False
    assert low_res["verdict"] == "HOLD_FOR_REVIEW"

    def err_post(_url, _body, _timeout):
        raise TimeoutError("ollama timed out")

    err_res = classify_intent_with_ollama(signals, asset, cfg, http_post=err_post)
    assert err_res["approved"] is False
    assert err_res["verdict"] == "HOLD_FOR_REVIEW"


def test_clip_quality_floor_blocks_humming_and_short_clips(tmp_path: Path) -> None:
    cfg = load_brand_config("utlyze-receipts")
    assert is_filler_headline("Hmm. Hmm. Hmm. And you have this.") is True
    assert is_filler_headline("Why AI-Native Agencies Must Architect Memory") is False

    bad_clip = {
        "hook": {"onscreen_headline": "Hmm. Hmm. And you have this."},
        "transcript_excerpt": "Hmm. Hmm. And you have this.",
    }
    ok, issues = validate_rendered_clip_for_publish(
        bad_clip,
        {"output": str(tmp_path / "missing.mp4"), "actual_duration_sec": 4.67},
        cfg,
    )
    assert ok is False
    assert any("rendered_duration_too_short" in i for i in issues)
    assert any("filler_headline" in i for i in issues)


def test_vetting_ledger_persistence(tmp_path: Path) -> None:
    ledger = VettingLedger(tmp_path / "vetting.json")
    asset = {"apple_photos_uuid": "ABCD-1234", "sha256": "deadbeef", "original_filename": "IMG_5074.MOV"}
    ledger.record({"approved": False, "verdict": "REJECT_INTERNAL_OPS", "reason": "office"}, brand_id="utlyze-receipts", asset=asset)
    reloaded = VettingLedger(tmp_path / "vetting.json")
    hit = reloaded.is_rejected_or_held(apple_photos_uuid="abcd-1234", brand_id="utlyze-receipts")
    assert hit is not None
    assert hit["verdict"] == "REJECT_INTERNAL_OPS"


def test_find_next_open_schedule_date_counts_published_and_rolls_past_slots(monkeypatch) -> None:
    zc = ZernioClient(api_key="test-key")
    # Dec 7 has 3 already published + 2 scheduled = 5 total; Dec 8 has 5 scheduled -> next open must be Dec 9!
    monkeypatch.setattr(
        zc,
        "list_recent_published_posts",
        lambda: [
            {"_id": "p1", "scheduledFor": "2026-12-07T16:30:00Z", "platforms": [{"platform": "tiktok"}]},
            {"_id": "p2", "scheduledFor": "2026-12-07T19:30:00Z", "platforms": [{"platform": "tiktok"}]},
            {"_id": "p3", "scheduledFor": "2026-12-07T23:30:00Z", "platforms": [{"platform": "tiktok"}]},
        ],
    )
    monkeypatch.setattr(
        zc,
        "list_scheduled_posts",
        lambda: [
            {"_id": "s1", "scheduledFor": "2026-12-08T01:30:00Z", "platforms": [{"platform": "tiktok"}]},
            {"_id": "s2", "scheduledFor": "2026-12-08T03:30:00Z", "platforms": [{"platform": "tiktok"}]},
            {"_id": "s3", "scheduledFor": "2026-12-08T16:30:00Z", "platforms": [{"platform": "tiktok"}]},
            {"_id": "s4", "scheduledFor": "2026-12-08T19:30:00Z", "platforms": [{"platform": "tiktok"}]},
            {"_id": "s5", "scheduledFor": "2026-12-08T23:30:00Z", "platforms": [{"platform": "tiktok"}]},
            {"_id": "s6", "scheduledFor": "2026-12-09T01:30:00Z", "platforms": [{"platform": "tiktok"}]},
            {"_id": "s7", "scheduledFor": "2026-12-09T03:30:00Z", "platforms": [{"platform": "tiktok"}]},
        ],
    )
    # Test 1: At 16:12 MST on Dec 7 with 09:30 slot already past, even if Dec 7 had 0 posts it rolls to Dec 8, and since Dec 8 is full (5), rolls to Dec 9!
    now_4pm = dt.datetime(2026, 12, 7, 16, 12, tzinfo=ZoneInfo("America/Denver"))
    open_date, counts = zc.find_next_open_schedule_date(
        dt.date(2026, 12, 7),
        platform="tiktok",
        max_per_day=5,
        timezone_name="America/Denver",
        slots_local_time=["09:30", "12:30", "16:30", "18:30", "20:30"],
        incoming_count=4,
        min_lead_minutes=15,
        now=now_4pm,
    )
    assert counts["2026-12-07"] == 5
    assert counts["2026-12-08"] == 5
    assert open_date == dt.date(2026, 12, 9)

    # Test 2: Even on an empty day, if now is 16:12 MST and first slot is 09:30, MUST NOT pick today (no past-slot firing!)
    monkeypatch.setattr(zc, "list_recent_published_posts", lambda: [])
    monkeypatch.setattr(zc, "list_scheduled_posts", lambda: [])
    open_date2, _ = zc.find_next_open_schedule_date(
        dt.date(2026, 12, 7),
        platform="tiktok",
        max_per_day=5,
        timezone_name="America/Denver",
        slots_local_time=["09:30", "12:30", "16:30", "18:30", "20:30"],
        incoming_count=4,
        min_lead_minutes=15,
        now=now_4pm,
    )
    assert open_date2 == dt.date(2026, 12, 8)
