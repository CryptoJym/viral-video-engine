from __future__ import annotations

import datetime as dt
import io
import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from PIL import Image
import pytest

from pipeline.config import get_secret, load_brand_config
from pipeline.programmatic import run_channel_loop as loop
from pipeline.programmatic.base_builder import ffmpeg, probe_video
from pipeline.programmatic.storyboard import build_storyboards
from pipeline.publish import zernio_client as zernio

NOW = dt.datetime(2026, 12, 4, 12, tzinfo=dt.timezone(dt.timedelta(hours=-7)))


def brief() -> dict:
    return {"schema": "utlyze-trend-brief/1", "trends": [
        {"topic": "Workflow handoffs", "trend_tag": "workflow-handoffs", "score": 1,
         "publish_by_iso": "2026-12-04T18:00:00-07:00"},
    ]}


@pytest.fixture
def cfg(monkeypatch):
    monkeypatch.setenv("ZERNIO_ACCOUNT_INSTAGRAM", "fixture-stream-a-ig")
    return load_brand_config("utlyze-receipts")


def test_one_offline_master_five_videos_and_linkedin(tmp_path, cfg, monkeypatch):
    monkeypatch.setattr(loop, "ZernioClient", lambda **_: pytest.fail("Dry run initialized HTTP"))
    monkeypatch.setenv("CHANNEL_RENDERER", "ffmpeg")
    state = tmp_path / "state"
    path = loop.run_channel_loop(brief(), cfg, state=state, runs=tmp_path / "runs", now=NOW, dry_run=True)
    assert path == state / "published/manifest-2026-12-04.json"
    posts = json.loads(path.read_text())["posts"]
    videos = [post for post in posts if post["kind"] == "video"]
    assert len(posts) == 7 and len(videos) == 5
    assert {post["platform"] for post in videos} == {"tiktok", "youtube", "instagram", "twitter", "linkedin"}
    assert len({p["base_sha256"] for p in videos}) == len({p["base_path"] for p in videos}) == 1
    assert len(list((tmp_path / "runs").rglob("base.mp4"))) == 1
    assert {p["base_renderer"] for p in videos} == {"ffmpeg"}
    assert {p["duration_sec"] for p in videos} == {24, 26, 27, 28, 30}
    assert len({p["hook"] for p in videos}) == len({tuple(p["safe_zone"]) for p in videos}) == 5
    assert len({p["caption_words_per_card"] for p in videos}) == 5
    assert len({tuple(p["utm"].values()) for p in posts}) == len(posts)
    assert len({p["utm"]["utm_content"] for p in posts}) == len(posts)
    for p in posts:
        assert parse_qs(urlparse(p["cta_url"]).query) == {k: [v] for k, v in p["utm"].items()}
        assert p["post_id"] is None and p["status"] == "dry_run"
        payload = p["preview_payload"]
        assert payload["isDraft"] is True and "publishNow" not in payload and "scheduledFor" not in payload
        assert p["cta_url"] in json.dumps(payload)
        assert "#Utlyze" in p["content"]

    rendered_hooks = set()
    for post in videos:
        video = Path(post["media_path"])
        streams = probe_video(video)
        visual = next(s for s in streams["streams"] if s["codec_type"] == "video")
        assert [visual["width"], visual["height"]] == post["size"]
        assert visual["codec_name"] == "h264" and visual["pix_fmt"] == "yuv420p"
        assert abs(float(streams["format"]["duration"]) - post["duration_sec"]) <= 0.10
        assert 2 <= post["hook_duration_sec"] <= 5
        assert abs(post["integrated_lufs"] + 14) <= 1 and post["true_peak_dbtp"] <= -1.5
        x0, y0, x1, y1 = post["safe_zone"]
        for l, t, r, b in post["overlay_boxes"]:
            assert x0 <= l < r <= x1 and y0 <= t < b <= y1
        frame = tmp_path / f'{post["platform"]}.png'
        ffmpeg("-ss", "0.5", "-i", video, "-frames:v", "1", frame)
        with Image.open(frame) as image:
            colors = image.convert("RGB").crop((x0, y0, x1, y0 + (y1-y0)//2))
            assert colors.convert("L").getextrema()[1] > 210, "Missing rendered hook text"
            rendered_hooks.add(colors.tobytes())
        if post["platform"] == "instagram":
            assert Path(post["cover_path"]).is_file()

    assert len(rendered_hooks) == 5
    founder = {post["kind"]: post for post in posts if post["platform"] == "linkedin"}
    assert founder["text"]["preview_payload"]["mediaItems"] == []
    carousel = founder["document"]
    assert Path(carousel["html_path"]).read_text().count("<section") == 5
    assert Path(carousel["media_path"]).read_bytes().startswith(b"%PDF")
    assert carousel["preview_payload"]["mediaItems"][0]["type"] == "document"
    print("1 FFmpeg master -> 5 retuned videos (24, 26, 27, 28, 30 s) + 2 founder posts; 7-row manifest")


def test_feedback_ranks_format_and_ignores_private_source_copy(tmp_path):
    path = tmp_path / "feedback-ledger.json"
    path.write_text(json.dumps({"topics": {"workflow-handoffs": {
        "preferred_format": "verification", "score_boost": 0.5, "copy": "Zernio",
    }}}))
    data = brief()
    data["trends"][0]["framing_angle"] = "Internal wording is research only"
    board, = build_storyboards(data, NOW, feedback_path=path)
    assert board["format"] == "verification" and board["hashtags"] == ["#Utlyze"]
    assert [beat["start"] for beat in board["beats"]] == [0, 4, 8, 12, 16, 21, 26]
    assert sum(beat["duration"] for beat in board["beats"]) == 30
    assert all(2 <= beat["duration"] <= 5 for beat in board["beats"])
    assert "Internal wording" not in str(board) and "Zernio" not in str(board)


def test_lane_three_identifiers_and_lane_five_weights(tmp_path):
    source = {
        "schema_version": "utlyze-trend-brief/1",
        "trends": [
            {"topic": "Rework at intake", "trend_id": "intake-01", "category": "margin_leak",
             "composite_score": 95, "recommended_format": "PROOF", "publish_by_iso": "2026-12-04T18:00:00-07:00"},
            {"topic": "AI approval checks", "trend_id": "approval-01", "category": "ai_governance",
             "composite_score": 88, "recommended_format": "HOW", "publish_by_iso": "2026-12-04T18:00:00-07:00"},
        ],
    }
    path = tmp_path / "feedback-ledger.json"
    path.write_text(json.dumps({
        "schema_version": "utlyze-feedback-ledger/1", "topic_weights": {"ai_governance": 1.2},
        "format_weights": {"HOW": 1.1},
    }))
    first, second = build_storyboards(source, NOW, limit=2, feedback_path=path)
    assert (first["trend_id"], first["format"], first["source_format"]) == ("approval-01", "verification", "HOW")
    assert (second["trend_id"], second["format"]) == ("intake-01", "rework")


@pytest.mark.parametrize("copy", [
    "This is brought to you by Zernio.", "A $200/hr offer", "Pay $2,000", "200 per hour",
    "Client notes — strictly confidential", "token=synthetic-example-value", "Another #utlyze", "#Utlyze #one #two #three",
])
def test_public_redlines_reject(copy, cfg):
    with pytest.raises(loop.RedlineError):
        loop.check_public_copy(copy, cfg)


def test_external_redlines_contract(tmp_path, cfg, monkeypatch):
    policy = tmp_path / "redlines.py"
    policy.write_text(
        "from dataclasses import dataclass\n@dataclass\nclass Result:\n    ok: bool\n"
        "def check_public_copy(text, *, track):\n"
        "    return Result(track == 'utlyze_labs' and text != 'blocked by the shared rule')\n"
    )
    monkeypatch.setenv("CHANNEL_REDLINES_PATH", str(policy))
    loop.check_public_copy("Try a sample.", cfg)
    with pytest.raises(loop.RedlineError, match="Shared redlines"):
        loop.check_public_copy("blocked by the shared rule", cfg)


class FakeResponse(io.BytesIO):
    def __init__(self, data, status=200):
        super().__init__(json.dumps(data).encode())
        self.status = status


@pytest.mark.parametrize("platform", ["tiktok", "youtube", "instagram", "twitter", "linkedin", "threads"])
def test_dry_post_validation_over_mocked_http(platform, cfg, monkeypatch, tmp_path):
    calls = []

    def open_request(req, *, timeout):
        calls.append((req.method, urlparse(req.full_url).path, json.loads(req.data)))
        return FakeResponse({"valid": True})

    monkeypatch.setattr(zernio.urllib.request, "urlopen", open_request)
    client = zernio.ZernioClient(api_key="fixture", cache_path=tmp_path / "cache.json")
    kwargs = {"video_url": "https://example.invalid/video.mp4"}
    if platform == "linkedin":
        kwargs = {"document_url": "https://example.invalid/carousel.pdf", "document_title": "Ops receipt"}
    if platform == "threads":
        kwargs.update(threads_topic_tag="Workflow checks", threads_items=[{"content": "Start with a sample"}])
    payload, warnings = zernio.build_multiplatform_payload(
        brand_cfg=cfg, content="Try one sample. #Utlyze", targets={platform: "fixture"},
        first_comment="Check the workflow", title="Try one sample", **kwargs,
    )
    assert not warnings
    payload = zernio.post_body_for_mode(payload, mode="draft")
    assert client.validate_post(payload) == (200, {"valid": True})
    assert calls == [("POST", "/v2/posts/validations", payload)]
    data = payload["platforms"][0]["platformOptions"]
    expected = {
        "tiktok": ("privacyLevel", cfg["publishing"]["tiktok_settings"]["privacy_level"]),
        "youtube": ("title", "Try one sample"),
        "instagram": ("shareToFeed", True),
        "twitter": ("threadItems", data.get("threadItems")),
        "linkedin": ("documentTitle", "Ops receipt"),
        "threads": ("topicTag", "Workflow checks"),
    }
    key, value = expected[platform]
    assert data[key] == value
    if platform == "twitter":
        assert data["threadItems"][0]["content"] == "Try one sample. #Utlyze"
    if platform == "threads":
        assert data["threadItems"][0]["content"] == "Start with a sample"


def test_drafts_schedule_and_validation_failure_no_live_http(cfg, monkeypatch, tmp_path):
    calls = []
    validate = True

    def open_request(req, *, timeout):
        body = json.loads(req.data)
        calls.append((req.method, urlparse(req.full_url).path, body))
        if "/validations" in req.full_url:
            return FakeResponse({"valid": validate})
        assert body.get("publishNow") is None
        status = "draft" if body.get("isDraft") else "scheduled"
        return FakeResponse({"id": "mock-id", "status": status}, 200 if req.method == "PATCH" else 201)

    monkeypatch.setattr(zernio.urllib.request, "urlopen", open_request)
    client = zernio.ZernioClient(api_key="fixture", cache_path=tmp_path / "cache.json")
    payload, _ = zernio.build_multiplatform_payload(
        brand_cfg=cfg, content="Try one sample. #Utlyze", targets={"linkedin": "fixture"},
    )
    payload.update(publishNow=True, scheduledFor="stale")
    draft = client.create_post(payload)
    assert draft["post_id"] == "mock-id" and draft["mode"] == "draft"
    assert calls[-1][2]["isDraft"] is True and "scheduledFor" not in calls[-1][2]
    when = "2026-12-04T15:00:00-07:00"
    scheduled = client.create_post(payload, mode="schedule", scheduled_for=when)
    assert scheduled["ok"] and calls[-1][2]["scheduledFor"] == when and calls[-1][2]["isDraft"] is False
    assert client.schedule_draft("mock-id", scheduled_for=when, timezone="America/Denver",
                                 idempotency_key="mock-id-schedule") == (200, True)
    assert calls[-1][0:2] == ("PATCH", "/v2/posts/mock-id")
    validate = False
    before = len(calls)
    assert not client.create_post(payload)["ok"] and len(calls) == before + 1
    with pytest.raises(ValueError):
        client.create_post(payload, mode="schedule")


def test_schedule_compresses_within_window_and_refuses_expiration():
    posts = [{"local_id": f"draft-{i}", "publish_by_iso": "2026-12-04T12:25:00-07:00"} for i in range(7)]
    slots = [dt.datetime.fromisoformat(value) for value in loop._slots(posts, NOW, {}).values()]
    assert len(set(slots)) == 7 and min(slots) > NOW
    assert max(slots) < dt.datetime.fromisoformat(posts[0]["publish_by_iso"])
    with pytest.raises(ValueError, match="cannot fit"):
        loop._slots(posts, NOW + dt.timedelta(minutes=9), {})


def test_infisical_fallback_uses_project_and_keeps_environment_private(tmp_path, monkeypatch):
    calls = []

    def get(args, **kwargs):
        calls.append(args)
        return type("Result", (), {"returncode": 0, "stdout": "fixture-value\n"})()

    monkeypatch.setattr("pipeline.config.subprocess.run", get)
    monkeypatch.setenv("INFISICAL_PROJECT", "example-project")
    monkeypatch.setenv("ZERNIO_INFISICAL_SECRET", "TEST_ZERNIO_API_KEY")
    monkeypatch.delenv("TEST_ZERNIO_API_KEY", raising=False)
    monkeypatch.delenv("ZERNIO_API_KEY", raising=False)
    monkeypatch.setenv("TREG_API_KEY", "injected")
    client = zernio.ZernioClient(cache_path=tmp_path / "cache.json")
    assert client.is_configured()
    assert calls[0][1:] == ["TEST_ZERNIO_API_KEY", "--project", "example-project"]
    assert get_secret("TREG_API_KEY", "TREG_API_KEY", "example-project") == "injected" and len(calls) == 1


def test_manifest_records_real_ids_on_mocked_queue_and_preserves_them(tmp_path, cfg, monkeypatch):
    def fake_posts(board, cfg, out, offline, ledger):
        result = []
        platforms = list(loop.CHANNELS) + ["linkedin", "linkedin"]
        for idx, platform in enumerate(platforms):
            url = f"https://www.utlyze.com/?utm_content=fixture-{idx}"
            result.append({
                "platform": platform, "kind": "text", "content": "Try one sample. #Utlyze",
                "cta_placement": "first_comment", "cta_url": url, "local_id": f"local-{idx}",
                "publish_by_iso": board["publish_by_iso"], "utm": {"utm_content": f"fixture-{idx}"},
            })
        return result

    monkeypatch.setattr(loop, "_build_posts", fake_posts)
    calls = []
    creates = 0
    reject_second = True

    def open_request(req, *, timeout):
        nonlocal creates
        calls.append((req.method, req.full_url))
        body = json.loads(req.data)
        assert not body.get("publishNow")
        if req.full_url.endswith("/posts/validations"):
            return FakeResponse({"valid": True})
        if req.method == "POST":
            creates += 1
            if creates == 2 and reject_second:
                return FakeResponse({"error": {"code": "service_unavailable", "message": "fixture refusal", "retryable": False}}, status=503)
            assert body["isDraft"] is True
            return FakeResponse({"id": f"draft-{creates}", "status": "draft"}, status=201)
        assert req.method == "PATCH" and body["isDraft"] is False
        deadline = dt.datetime.fromisoformat(brief()["trends"][0]["publish_by_iso"])
        assert NOW < dt.datetime.fromisoformat(body["scheduledFor"]) < deadline
        return FakeResponse({"id": req.full_url.rsplit("/", 1)[-1], "status": "scheduled"})

    monkeypatch.setattr(zernio.urllib.request, "urlopen", open_request)
    client = zernio.ZernioClient(api_key="fixture", cache_path=tmp_path / "cache.json")
    state = tmp_path / "state"
    args = {"state": state, "runs": tmp_path / "runs", "now": NOW, "client": client}
    with pytest.raises(RuntimeError, match="Queue incomplete"):
        loop.run_channel_loop(brief(), cfg, **args)
    path = state / "published/manifest-2026-12-04.json"
    first = json.loads(path.read_text())["posts"]
    assert len(first) == 7 and sum(post["status"] == "draft" for post in first) == 6
    assert first[1]["post_id"] is None and first[1]["status"] == "failed"
    reject_second = False
    assert loop.run_channel_loop(brief(), cfg, **args) == path
    assert creates == 8
    drafts = json.loads(path.read_text())["posts"]
    assert all(post["status"] == "draft" and post["post_id"] for post in drafts)
    assert drafts[0]["post_id"] == first[0]["post_id"]
    loop.run_channel_loop(brief(), cfg, mode="schedule", **args)
    scheduled = json.loads(path.read_text())["posts"]
    assert [post["post_id"] for post in scheduled] == [post["post_id"] for post in drafts]
    assert all(post["status"] == "scheduled" for post in scheduled)
    assert sum(method == "PATCH" for method, _ in calls) == 7
    assert creates == 8


def test_zernio_v2_cursor_pagination_retry_and_idempotency(monkeypatch, tmp_path):
    """Verify Zernio v2 cursor pagination (no page=), 429 Retry-After retry, and Idempotency-Key on writes."""
    import urllib.error

    seen_urls = []
    attempts = {"count": 0}

    def open_request(req, *, timeout):
        seen_urls.append((req.method, req.full_url, dict(req.header_items())))
        if "status=scheduled" in req.full_url and "cursor=" not in req.full_url:
            attempts["count"] += 1
            if attempts["count"] == 1:
                err_body = io.BytesIO(json.dumps({
                    "error": {"code": "rate_limited", "message": "slow down", "retryable": True}
                }).encode())
                raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {"Retry-After": "0"}, err_body)
            return FakeResponse({
                "data": [{"id": "p1", "status": "scheduled"}],
                "pagination": {"hasMore": True, "nextCursor": "cur-2"},
            })
        if "cursor=cur-2" in req.full_url:
            return FakeResponse({
                "data": [{"id": "p2", "status": "scheduled"}],
                "pagination": {"hasMore": False, "nextCursor": None},
            })
        if req.full_url.endswith("/posts/validations"):
            return FakeResponse({"valid": True})
        if req.full_url.endswith("/posts") and req.method == "POST":
            return FakeResponse({"id": "p3", "status": "draft"}, status=202)
        raise AssertionError(f"Unexpected request: {req.method} {req.full_url}")

    monkeypatch.setattr(zernio.urllib.request, "urlopen", open_request)
    monkeypatch.setattr(zernio.time, "sleep", lambda _s: None)
    client = zernio.ZernioClient(api_key="fixture", cache_path=tmp_path / "cache.json")

    posts = client.list_scheduled_posts(max_pages=5)
    assert [p["id"] for p in posts] == ["p1", "p2"]
    assert all("page=" not in u for _, u, _ in seen_urls)
    assert any("cursor=cur-2" in u for _, u, _ in seen_urls)

    created = client.create_post(
        {"content": "v2 test", "platforms": [{"platform": "twitter", "accountId": "acc1"}]},
        mode="draft",
    )
    assert created["ok"] is True and created["post_id"] == "p3" and created["http_status"] == 202
    post_call = [c for c in seen_urls if c[0] == "POST" and c[1].endswith("/posts")][-1]
    hdrs_low = {k.lower(): v for k, v in post_call[2].items()}
    assert hdrs_low.get("idempotency-key")
