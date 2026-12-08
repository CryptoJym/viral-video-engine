"""Tests for James's 2026-12-07 GO: TikTok hand-post pilot, Threads spray cut, queue dedupe, and live-URL hit gate."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from unittest import mock

from pipeline.config import load_brand_config
from pipeline.publish.live_verify import evaluate_hit_gate, verify_live_url
from pipeline.publish.zernio_client import ZernioClient, normalize_post_fingerprint


def test_utlyze_receipts_disables_tiktok_and_threads_for_pilot():
    cfg = load_brand_config("utlyze-receipts")
    disabled = {p.lower() for p in (cfg.get("publishing") or {}).get("disabled_platforms") or []}
    assert "tiktok" in disabled
    assert "threads" in disabled
    pack = cfg.get("native_handpost_pack") or {}
    assert pack.get("enabled") is True
    assert pack.get("all_slots") is True
    assert "tiktok" in (pack.get("skip_platforms") or [])
    pilot = pack.get("pilot") or {}
    assert pilot.get("enabled") is True
    assert pilot.get("takes_per_week") == 3
    assert pilot.get("start_date") == "2026-12-08"
    assert pilot.get("end_date") == "2026-12-21"


def test_create_post_strips_and_blocks_disabled_platforms():
    client = ZernioClient(api_key="test-key")
    payload = {
        "content": "Test post",
        "platforms": [
            {"platform": "tiktok", "accountId": "tt-1"},
            {"platform": "threads", "accountId": "th-1"},
        ],
    }
    res = client.create_post(payload, mode="draft", disabled_platforms=["tiktok", "threads"])
    assert res["ok"] is False
    assert res["aborted"] == "all_platforms_disabled"


def test_queue_dedupe_blocks_live_and_local_duplicates(tmp_path: Path):
    client = ZernioClient(api_key="test-key")
    ledger = tmp_path / "zernio-queue-dedupe.json"
    now_iso = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")

    # Live Zernio duplicate detection (normalized punctuation/whitespace match)
    existing = [
        {
            "_id": "live-post-99",
            "scheduledFor": now_iso,
            "content": "A handoff with no owner is easy to miss. Made with AI at Utlyze.",
            "platforms": [{"platform": "youtube"}],
        }
    ]
    payload = {
        "content": "a handoff with no owner is easy to miss! Made with AI at Utlyze",
        "platforms": [{"platform": "youtube", "accountId": "yt-1"}],
    }
    res = client.create_post(
        payload,
        mode="draft",
        validate_first=False,
        dedupe_against=existing,
        dedupe_ledger_path=ledger,
    )
    assert res["ok"] is False
    assert res["aborted"] == "duplicate_in_queue"
    assert res["duplicate"]["source"] == "zernio_live"
    assert res["duplicate"]["post_id"] == "live-post-99"

    # Non-duplicate succeeds and records into local ledger, blocking immediate re-queue
    unique_payload = {
        "content": "Brand new opener-first build receipt from today.",
        "platforms": [{"platform": "youtube", "accountId": "yt-1"}],
    }
    with mock.patch.object(client, "_request", return_value=(201, {"post": {"_id": "new-post-1"}})):
        res1 = client.create_post(
            unique_payload,
            mode="draft",
            validate_first=False,
            dedupe_against=existing,
            dedupe_ledger_path=ledger,
            media_sha256="deadbeef1234",
        )
    assert res1["ok"] is True
    assert res1["post_id"] == "new-post-1"

    # Re-queuing same media_sha256 with different caption on same platform is blocked by local ledger
    same_media_payload = {
        "content": "Completely different caption but identical video file.",
        "platforms": [{"platform": "youtube", "accountId": "yt-1"}],
    }
    res2 = client.create_post(
        same_media_payload,
        mode="draft",
        validate_first=False,
        dedupe_against=existing,
        dedupe_ledger_path=ledger,
        media_sha256="deadbeef1234",
    )
    assert res2["ok"] is False
    assert res2["aborted"] == "duplicate_in_queue"
    assert res2["duplicate"]["source"] == "local_ledger"
    assert res2["duplicate"]["match"] == "media_sha256"


def test_normalize_post_fingerprint_ignores_punctuation_and_case():
    fp1 = normalize_post_fingerprint("Hello, World!!  Test.")
    fp2 = normalize_post_fingerprint("hello world test")
    assert fp1["content_hash"] == fp2["content_hash"]


def test_evaluate_hit_gate_scores_hits_and_top_tenth():
    dist = [100, 200, 300, 400, 463, 500, 700, 1000, 2000, 5000]
    loser = evaluate_hit_gate(210, account_median=463, account_views=dist)
    assert loser["is_hit"] is False
    assert loser["in_top_tenth"] is False
    assert loser["eligible_for_syndication"] is False

    winner = evaluate_hit_gate(6000, account_median=463, account_views=dist)
    assert winner["is_hit"] is True
    assert winner["in_top_tenth"] is True
    assert winner["eligible_for_syndication"] is True


def test_verify_live_url_rejects_invalid_scheme_and_handles_200():
    bad = verify_live_url("not-a-url")
    assert bad["live"] is False
    assert bad["error"] == "invalid_url_scheme"

    fake_resp = mock.MagicMock()
    fake_resp.status = 200
    fake_resp.geturl.return_value = "https://www.tiktok.com/@of1ai/video/123"
    fake_resp.__enter__.return_value = fake_resp
    fake_resp.__exit__.return_value = False
    with mock.patch("pipeline.publish.live_verify.urllib.request.urlopen", return_value=fake_resp):
        ok = verify_live_url("https://www.tiktok.com/@of1ai/video/123")
    assert ok["live"] is True
    assert ok["http_status"] == 200
