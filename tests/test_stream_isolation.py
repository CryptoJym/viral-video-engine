from __future__ import annotations

from collections import Counter
import datetime as dt
import io
import json
from pathlib import Path
import plistlib
from urllib.parse import parse_qs, urlsplit

import pytest

from pipeline.config import REPO_ROOT, load_brand_config
from pipeline.programmatic import run_channel_loop as loop
from pipeline.programmatic.storyboard import AI_DISCLOSURE
from pipeline.publish import zernio_client as zernio


NOW = dt.datetime.fromisoformat("2026-12-04T12:00:00-07:00")
DEADLINE = dt.datetime.fromisoformat("2026-12-04T18:00:00-07:00")
PROTECTED = {
    "tiktok-of1ai": "6a5fb568542d8bc5a695eda5",
    "youtube-utlyzeit": "6a1744fd2b2567671a510f33",
    "x-of1ai": "6a9472ef77555aae01171e42",
    "linkedin-james": "6aa31bd3726ebfe037d620f1",
    "linkedin-utlyze": "6a170d822b2567671a4d80dd",
    "facebook-utlyze": "6a9476fd77555aae01183eec",
}
CONNECTED = {
    "youtube": "6b01ed4d32b91e9d9cd4970b",
    "instagram": "6b01fe7e39203c233f09ab00",
    "threads": "6b0216b6661d9e30257cb23d",
}


def brief():
    return {"schema": "utlyze-trend-brief/1", "trends": [
        {"topic": "Workflow handoffs", "trend_tag": "workflow-handoffs", "publish_by_iso": DEADLINE.isoformat()},
    ]}


@pytest.fixture
def lab(monkeypatch):
    monkeypatch.setattr("pipeline.config.load_dotenv", lambda: {})
    for name in ("ZERNIO_LAB_TIKTOK", "ZERNIO_LAB_X"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(zernio.urllib.request, "urlopen", lambda *a, **kw: pytest.fail("Unexpected HTTP"))
    return load_brand_config("utlyze-ai-lab")


def run(cfg, tmp_path, **kwargs):
    return loop.run_channel_loop(brief(), cfg, state=tmp_path / "state", runs=tmp_path / "runs",
                                 now=NOW, **kwargs)


@pytest.mark.parametrize("protected", PROTECTED.values(), ids=PROTECTED.keys())
def test_protected_id_stops_before_credentials_media_or_post(tmp_path, lab, monkeypatch, protected):
    # Even a correctly named optional env var cannot approve a blocked ID.
    monkeypatch.setenv("ZERNIO_LAB_X", protected)
    lab["publishing"]["lab_accounts"]["twitter"] = protected
    lab.pop("protected_main_account_ids")
    monkeypatch.setattr(loop, "ZernioClient", lambda **_: pytest.fail("Client initialized"))
    with pytest.raises(loop.StreamIsolationError, match="protected main account"):
        run(lab, tmp_path)
    assert not list(tmp_path.iterdir())


def test_lab_launch_policy_and_exact_bindings(lab):
    source = json.loads((REPO_ROOT / "brands/utlyze-ai-lab/brand.json").read_text())
    assert source["publishing"]["lab_accounts"] == {
        **CONNECTED, "tiktok": "${ZERNIO_LAB_TIKTOK}", "twitter": "${ZERNIO_LAB_X}",
    }
    assert set(lab["protected_main_account_ids"]) == set(PROTECTED.values())
    assert not lab["publishing"].get("accounts")
    main = load_brand_config("utlyze-receipts")
    assert (main["stream"], main["human_only"], main["utm_campaign_prefix"]) == ("human_main", True, "receipts")
    plist = plistlib.loads((REPO_ROOT / "launchd/com.utlyze.channel-designer.plist").read_bytes())
    args = plist["ProgramArguments"]
    assert args[args.index("--brand") + 1] == "utlyze-ai-lab"
    assert args[args.index("--mode") + 1] in {"draft", "schedule"}
    assert args[args.index("--min-posts") + 1] == "5"
    assert plist["StartCalendarInterval"] == {"Hour": 12, "Minute": 0}


def test_unknown_binding_and_schedule_fail_closed(tmp_path, lab):
    lab_draft_only = json.loads(json.dumps(lab))
    lab_draft_only["publish_mode"] = "draft"
    with pytest.raises(loop.StreamIsolationError, match="draft-only"):
        run(lab_draft_only, tmp_path, mode="schedule")
    lab["publishing"]["lab_accounts"]["youtube"] = "f" * 24
    with pytest.raises(loop.StreamIsolationError, match="Unapproved"):
        run(lab, tmp_path)


@pytest.mark.parametrize("handle", ["of1ai", "@utlyzelabs"])
def test_optional_binding_requires_active_lab_handle(tmp_path, lab, monkeypatch, handle):
    account_id = "a" * 24
    monkeypatch.setenv("ZERNIO_LAB_TIKTOK", account_id)
    lab["publishing"]["lab_accounts"]["tiktok"] = account_id

    def list_accounts(request, *, timeout):
        assert request.method == "GET" and request.full_url.startswith("https://provider.example.invalid/accounts")
        response = io.BytesIO(json.dumps({"data": [
            {"id": account_id, "username": handle, "platform": "tiktok", "status": "connected"},
        ], "pagination": {"hasMore": False, "nextCursor": None}}).encode())
        response.status = 200
        return response

    monkeypatch.setattr(zernio.urllib.request, "urlopen", list_accounts)
    client = zernio.ZernioClient(api_key="fixture", base_url="https://provider.example.invalid",
                                 cache_path=tmp_path / "unused.json")
    if handle == "@utlyzelabs":
        loop._verify_optional_lab_targets(client, loop._lab_targets(lab))
    else:
        monkeypatch.setattr(loop, "build_base", lambda *a, **kw: pytest.fail("Unexpected render"))
        with pytest.raises(loop.StreamIsolationError, match="active @utlyzelabs"):
            run(lab, tmp_path, client=client)


@pytest.mark.parametrize(
    "change", [{"content": "#Utlyze"}, {"cta_url": "https://www.utlyze.com/"}, {"utm": {}}],
    ids=["missing-disclosure", "missing-cta-tracking", "missing-utm"],
)
def test_lab_payload_rejects_missing_disclosure_or_tracking(lab, change):
    board = {"campaign": "ai_lab_test", "trend_tag": "sample", "made_with_ai": True}
    utm = loop.channel_utm(board, "youtube", "shorts")
    post = {"platform": "youtube", "made_with_ai": True, "content": AI_DISCLOSURE,
            "utm": utm, "cta_url": loop.cta_url(utm), **change}
    with pytest.raises(loop.StreamIsolationError, match="disclosure or tracking"):
        loop._checked_payload(post, board, lab, object())


def test_three_lab_accounts_create_five_staggered_drafts(tmp_path, lab, monkeypatch):
    monkeypatch.setenv("CHANNEL_RENDERER", "ffmpeg")
    # Legacy account overrides do not apply to the lab.
    monkeypatch.setenv("ZERNIO_ACCOUNT_YOUTUBE", PROTECTED["youtube-utlyzeit"])
    created = []

    def response(body=None, status=200):
        result = io.BytesIO(json.dumps(body or {}).encode())
        result.status = status
        return result

    def open_request(request, *, timeout):
        host = urlsplit(request.full_url).hostname
        assert host in {"provider.example.invalid", "media.example.invalid"}
        route = urlsplit(request.full_url).path
        if route == "/media/uploads":
            name = json.loads(request.data)["filename"]
            url = f"https://media.example.invalid/{name}"
            return response({"uploadUrl": url, "publicUrl": url})
        if request.method == "PUT":
            assert host == "media.example.invalid"
            return response(status=204)
        if route == "/media/uploads/up-1/complete":
            return response({"id": "up-1", "url": "https://cdn.example.invalid/video.mp4", "status": "completed"})
        if route in {"/media/validations", "/posts/validations"}:
            return response({"valid": True})
        assert (request.method, route) == ("POST", "/posts")
        payload = json.loads(request.data)
        assert payload["isDraft"] is True and "publishNow" not in payload and "scheduledFor" not in payload
        created.append(payload)
        return response({"id": f"draft-{len(created)}"}, status=201)

    monkeypatch.setattr(zernio.urllib.request, "urlopen", open_request)
    client = zernio.ZernioClient(api_key="fixture", base_url="https://provider.example.invalid",
                                 cache_path=tmp_path / "upload-cache.json")
    manifest = run(lab, tmp_path, client=client)
    assert manifest.name == "manifest-ai-lab-2026-12-04.json"
    posts = json.loads(manifest.read_text())["posts"]
    assert len(posts) == len(created) == 5
    assert Counter(post["platform"] for post in posts) == {"youtube": 2, "instagram": 2, "threads": 1}
    assert len({post["utm"]["utm_content"] for post in posts}) == 5
    slots = sorted(dt.datetime.fromisoformat(post["planned_for"]) for post in posts)
    assert NOW < slots[0] and slots[-1] < DEADLINE
    assert all(second - first == dt.timedelta(minutes=45) for first, second in zip(slots, slots[1:]))
    for platform in ("youtube", "instagram"):
        pair = [post for post in posts if post["platform"] == platform]
        assert len({post["spoken_hook"] for post in pair}) == 2
        assert len({post["base_sha256"] for post in pair}) == 2
        assert all(Path(post["media_path"]).is_file() for post in pair)
    for post, payload in zip(posts, created):
        assert post["status"] == "draft" and post["made_with_ai"] is True
        assert post["persona"] == "Utlyze AI Ops Host"
        assert post["utm"]["utm_campaign"] == "ai_lab_2026-12-04"
        assert parse_qs(urlsplit(post["cta_url"]).query) == {key: [value] for key, value in post["utm"].items()}
        assert post["cta_url"] in payload["content"] and AI_DISCLOSURE in payload["content"]
        assert "#Utlyze" in payload["content"] and "Zernio" not in payload["content"]
        target, = payload["platforms"]
        assert target["accountId"] == CONNECTED[post["platform"]]
        if target["platform"] == "youtube":
            assert target["platformOptions"]["containsSyntheticMedia"] is True
        if target["platform"] == "instagram":
            assert target["platformOptions"]["isAiGenerated"] is True


@pytest.mark.parametrize("supports_engine", [False, True], ids=["legacy-builder", "avatar-builder"])
def test_optional_accounts_and_avatar_cli(tmp_path, lab, monkeypatch, supports_engine):
    optional = {"tiktok": "a" * 24, "twitter": "b" * 24}
    monkeypatch.setenv("ZERNIO_LAB_TIKTOK", optional["tiktok"])
    monkeypatch.setenv("ZERNIO_LAB_X", optional["twitter"])
    monkeypatch.setenv("VIDEO_ENGINE_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("VIDEO_ENGINE_RUNS_DIR", str(tmp_path / "runs"))
    source = tmp_path / "trend.json"
    source.write_text(json.dumps(brief()))
    engines = []

    def legacy_base(board, cfg, out, *, offline, ledger, check_copy):
        out.mkdir()
        path = out / "base.mp4"
        path.touch()
        return loop.BaseVideo(path, "ffmpeg", [])

    def avatar_base(*args, avatar_engine, **kwargs):
        engines.append(avatar_engine)
        return legacy_base(*args, **kwargs)

    def retune(base, board, out, channels):
        for channel in channels:
            utm = loop.channel_utm(board, channel, "video")
            yield {
                "platform": channel, "kind": "video", "hook": "Keep the result.",
                "cta_placement": "reply" if channel == "twitter" else "caption",
                "utm": utm, "cta_url": loop.cta_url(utm),
            }

    monkeypatch.setattr(loop, "build_base", avatar_base if supports_engine else legacy_base)
    monkeypatch.setattr(loop, "retune_channels", lambda *args: list(retune(*args)))
    run_at = loop.run_channel_loop
    monkeypatch.setattr(loop, "run_channel_loop", lambda *args, **kwargs: run_at(*args, now=NOW, **kwargs))
    assert loop.main(["--brand", "utlyze-ai-lab", "--trend-brief", str(source), "--dry-run",
                      "--avatar-engine", "musetalk", "--min-posts", "5"]) == 0
    assert engines == (["musetalk"] if supports_engine else [])
    manifest = tmp_path / "state/published/manifest-ai-lab-2026-12-04.json"
    posts = json.loads(manifest.read_text())["posts"]
    assert len(posts) == 5
    assert {p["platform"]: p["preview_payload"]["platforms"][0]["accountId"] for p in posts} == {
        **CONNECTED, **optional,
    }
    data = {p["platform"]: p["preview_payload"]["platforms"][0].get("platformOptions", {}) for p in posts}
    assert data["tiktok"]["videoMadeWithAi"] is True
    assert data["twitter"]["madeWithAi"] is True
    assert AI_DISCLOSURE in data["twitter"]["threadItems"][0]["content"]
    assert "utm_campaign=ai_lab_" in data["twitter"]["threadItems"][1]["content"]


def test_synthetic_main_video_stops_before_upload():
    main = load_brand_config("utlyze-receipts")
    with pytest.raises(loop.StreamIsolationError, match="requires human footage"):
        loop._checked_payload(
            {"platform": "youtube", "kind": "video", "base_renderer": "ffmpeg", "media_path": "unused.mp4"},
            {}, main, object(),
        )
