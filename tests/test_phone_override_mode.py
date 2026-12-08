"""Tests for James's 2026-12-08 drop-driven same-day phone-override mode."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from unittest import mock

from pipeline.atomize import _clean_headline, atomize_into_daily_five, resolve_adaptive_clip_count
from pipeline.config import load_brand_config
from pipeline.publish.zernio_client import ZernioClient
from pipeline.run_daily import _is_fresh_drop_candidate


def test_brand_enables_drop_driven_phone_override_while_preserving_pilot():
    cfg = load_brand_config("utlyze-receipts")
    pack = cfg.get("native_handpost_pack") or {}
    override = pack.get("phone_override_mode") or {}
    assert override.get("enabled") is True
    assert override.get("cadence_mode") == "drop_driven_same_day"
    assert override.get("same_day_export") is True
    assert override.get("no_future_timeline") is True
    assert override.get("hold_crosspost_until_phone_winner") is True
    assert override.get("adaptive_clip_count_from_duration") is True
    assert override.get("yield_today_zernio_automation_on_drop") is True
    assert override.get("fresh_drop_max_age_hours") == 36
    # Herald pilot fields preserved intact
    assert (pack.get("pilot") or {}).get("enabled") is True


def test_adaptive_clip_count_prevents_fragmenting_short_80s_take():
    cfg = load_brand_config("utlyze-receipts")
    assert resolve_adaptive_clip_count(79.9, 5, cfg) == (1, True)
    assert resolve_adaptive_clip_count(220.0, 5, cfg) == (2, True)
    assert resolve_adaptive_clip_count(420.0, 5, cfg) == (3, True)
    assert resolve_adaptive_clip_count(650.0, 5, cfg) == (5, True)

    # Simulate an 80s phone take like IMG_5040.MOV -> must produce 1 complete clip, NOT 5 overlapping cuts
    words = [
        {"text": w, "start": round(i * 0.4, 2), "end": round((i + 1) * 0.4, 2)}
        for i, w in enumerate(
            (
                "What's great about this workflow is we show every single step live with real numbers "
                "and zero secrets so you can run your own AI automation cleanly at home today. "
            ).split()
            * 6
        )
    ]
    transcript = {"words": words, "duration_sec": 79.9, "full_text": " ".join(w["text"] for w in words)}
    clips = atomize_into_daily_five(transcript, cfg)
    assert len(clips) == 1
    assert clips[0]["start_sec"] == 0.0
    assert clips[0]["end_sec"] >= 75.0


def test_clean_headline_trims_dangling_tail_words():
    assert _clean_headline("I'm going to update my automation to") == "I'm going to update my automation"
    assert _clean_headline("Is a lot faster than Opus, like") == "Is a lot faster than Opus"
    assert _clean_headline("Daily basis, one is my downloads, one") == "Daily basis, one is my downloads"


def test_fresh_drop_window_filters_old_archive_but_honors_approved_album():
    cfg = load_brand_config("utlyze-receipts")
    now_utc = dt.datetime(2026, 12, 8, 17, 0, tzinfo=dt.timezone.utc)

    fresh = {"created_at": "2026-12-08T15:00:00+00:00", "in_approved_album": False}
    assert _is_fresh_drop_candidate(fresh, cfg, now_utc=now_utc)[0] is True

    stale = {"created_at": "2026-12-04T08:00:00+00:00", "in_approved_album": False}
    ok_stale, reason = _is_fresh_drop_candidate(stale, cfg, now_utc=now_utc)
    assert ok_stale is False
    assert "stale_outside_fresh_drop_window" in str(reason)

    # Explicitly placed in Approved for TikTok overrides age filter
    approved_old = {"created_at": "2026-11-17T08:00:00+00:00", "in_approved_album": True}
    assert _is_fresh_drop_candidate(approved_old, cfg, now_utc=now_utc)[0] is True

    # Manual --include-backlog flag overrides age filter
    assert _is_fresh_drop_candidate(stale, cfg, now_utc=now_utc, include_backlog=True)[0] is True


def test_yield_automation_for_date_isolates_brand_accounts_and_writes_backup(tmp_path: Path):
    client = ZernioClient(api_key="test-key")
    scheduled_posts = [
        # James's YouTube post today (Dec 8 12:30 MST = 19:30 UTC) -> MUST YIELD
        {
            "_id": "utlyze-today-1",
            "scheduledFor": "2026-12-08T19:30:00.000Z",
            "platforms": [{"platform": "youtube", "accountId": {"_id": "acct-yt-utlyze"}}],
        },
        # Client post today (Summit Concrete GBP) -> MUST NEVER TOUCH!
        {
            "_id": "client-summit-1",
            "scheduledFor": "2026-12-08T16:00:00.000Z",
            "platforms": [{"platform": "googlebusiness", "accountId": {"_id": "acct-summit-gbp"}}],
        },
        # James's YouTube post tomorrow (Dec 9) -> MUST NOT TOUCH TODAY!
        {
            "_id": "utlyze-tomorrow-1",
            "scheduledFor": "2026-12-09T19:30:00.000Z",
            "platforms": [{"platform": "youtube", "accountId": {"_id": "acct-yt-utlyze"}}],
        },
    ]

    deleted: list[str] = []
    with (
        mock.patch.object(client, "list_scheduled_posts", return_value=scheduled_posts),
        mock.patch.object(client, "delete_post", side_effect=lambda pid: (deleted.append(pid), {"ok": True})[1]),
    ):
        res = client.yield_automation_for_date(
            dt.date(2026, 12, 8),
            brand_account_ids={"acct-yt-utlyze", "acct-tt-utlyze"},
            platforms=["tiktok", "youtube", "twitter", "linkedin", "facebook"],
            timezone_name="America/Denver",
            backup_dir=tmp_path,
            dry_run=False,
        )

    assert res["ok"] is True
    assert res["matched_count"] == 1
    assert res["yielded_post_ids"] == ["utlyze-today-1"]
    assert deleted == ["utlyze-today-1"]
    assert res["backup_file"] is not None
    backup_data = json.loads(Path(res["backup_file"]).read_text(encoding="utf-8"))
    assert len(backup_data) == 1
    assert backup_data[0]["_id"] == "utlyze-today-1"
