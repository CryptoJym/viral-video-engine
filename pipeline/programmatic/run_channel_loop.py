"""Render, review, and queue an Utlyze channel batch. Default delivery is draft."""

from __future__ import annotations

import argparse
import datetime as dt
import fcntl
from functools import lru_cache
import hashlib
import importlib.util
import inspect
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from pipeline.adapters.cloud_sync import ProcessedLedger
from pipeline.config import get_runs_dir, get_state_dir, load_brand_config, resolve_path, write_json_atomic
from pipeline.programmatic.base_builder import BaseVideo, build_base
from pipeline.programmatic.channel_retuner import CHANNELS, retune_channels
from pipeline.programmatic.linkedin_carousel import linkedin_copy, write_carousel
from pipeline.programmatic.storyboard import (
    AI_DISCLOSURE, LANDING_PAGE, build_storyboards, channel_utm, cta_url, lab_followup, parse_deadline,
)
from pipeline.publish.zernio_client import ZernioClient, build_multiplatform_payload, post_body_for_mode
from pipeline.redact import scan_text_for_leaks

REDLINES_PATH = Path("/Users/utlyze/Projects/marketing-automations-20261121/common/redlines.py")
# Mirrors the shared public NDA identifiers when running away from Studio0.
NDA = re.compile(
    r"\b(?:canine\s*concepts?|namaste|rocky\s*road|orchard\s*valley|puppy\s*path|bernedoodle|"
    r"freely\s*sweet|adam\s*colvin|emily\s*scott|emily\s*kibble|sora\s*fit|people\s*trail|"
    r"informdata|vuplicity|pontiac|bo\s*wang|new\s*reward|mountain\s*west|pn\s*medical|breather\s*pro|"
    r"romp\s*stomp|wasatch\s*crest|jobsight|ofs\s*interiors|two\s*birds|looheru|proglass|"
    r"crc\s*construction|dfpb|high\s*desert|schultz|roof\s*doctor|air\s*express|geoplus|white\s*dove|"
    r"solution\s*stream|peos?|(?:project\s*)?genie(?:\s*[34])?|gabi|gabby|julie\s*nielsen|"
    r"win\s*scott|faraby|brianna|dawn\s*kolvig|kishan|zaya|caleb|jonas|barclay|greg\s*mortensen)\b",
    re.IGNORECASE,
)
SECRET = re.compile(
    r"(?:\b(?:sk-|xai-|ghp_|github_pat_|AKIA|eyJ)[A-Za-z0-9_.-]{16,}|"
    r"\b(?:bearer\s+|(?:api[_ -]?key|password|secret|token)\s*[:=]\s*)\S+|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----)", re.IGNORECASE,
)
VENDOR = re.compile(r"\bzernio", re.IGNORECASE)
PRIVATE_ART = re.compile(r"\bart[-\s]*(?:\+|&|and|-)?[-\s]*war\b", re.IGNORECASE)
PROHIBITED_PRICE = re.compile(
    r"(?:\$|USD\s*)(?:\s*\d)|\b(?:2[,. ]?000|200|two (?:thousand|hundred))"
    r"\s*(?:dollars?|USD|/\s*(?:h|hr|hour)\b|per\s*hour)",
    re.IGNORECASE,
)
HASHTAG = re.compile(r"(?<![\w/])#[\w-]+")
LAB_BRAND = "utlyze-ai-lab"
MAIN_BRAND = "utlyze-receipts"
LAB_HANDLE = "utlyzelabs"
LAB_ACCOUNTS = {
    "youtube": "6b01ed4d32b91e9d9cd4970b",
    "instagram": "6b01fe7e39203c233f09ab00",
    "threads": "6b0216b6661d9e30257cb23d",
}
LAB_ACCOUNT_ENV = {"tiktok": "ZERNIO_LAB_TIKTOK", "twitter": "ZERNIO_LAB_X"}
PROTECTED_MAIN_ACCOUNT_IDS = frozenset({
    "6a5fb568542d8bc5a695eda5", "6a1744fd2b2567671a510f33", "6a9472ef77555aae01171e42",
    "6aa31bd3726ebfe037d620f1", "6a170d822b2567671a4d80dd", "6a9476fd77555aae01183eec",
})


class RedlineError(ValueError):
    pass


class StreamIsolationError(ValueError):
    pass


def _is_lab(cfg: dict) -> bool:
    return cfg.get("brand_id") == LAB_BRAND or cfg.get("stream") == "ai_lab"


def _lab_targets(cfg: dict) -> dict[str, str]:
    """Pin the connected accounts and allow only the dedicated lab env bindings."""
    publishing = cfg.get("publishing", {})
    # The raw-footage CLI reads publishing.accounts and does not enforce this stream's policy.
    if publishing.get("accounts") or publishing.get("account_defaults"):
        raise StreamIsolationError("AI Lab publishing must go through the channel loop")
    accounts = publishing.get("lab_accounts")
    if not isinstance(accounts, dict):
        raise StreamIsolationError("AI Lab requires isolated publishing accounts")
    targets = {}
    for platform, value in accounts.items():
        if not isinstance(value, str):
            raise StreamIsolationError(f"Invalid AI Lab account for {platform}")
        account = value.strip().lower()
        if account in PROTECTED_MAIN_ACCOUNT_IDS:
            raise StreamIsolationError(f"AI Lab targets a protected main account on {platform}")
        if platform in LAB_ACCOUNT_ENV and not account:
            continue
        expected = LAB_ACCOUNTS.get(platform)
        if platform in LAB_ACCOUNT_ENV:
            expected = os.environ.get(LAB_ACCOUNT_ENV[platform], "").strip()
        if (value != expected or not re.fullmatch(r"[a-f0-9]{24}", value)
                or value in targets.values() or (platform in LAB_ACCOUNT_ENV and value in LAB_ACCOUNTS.values())):
            raise StreamIsolationError(f"Unapproved AI Lab account for {platform}")
        targets[platform] = value
    if not LAB_ACCOUNTS.keys() <= targets.keys():
        raise StreamIsolationError("AI Lab requires the three connected lab accounts")
    if (cfg.get("brand_id") != LAB_BRAND or cfg.get("stream") != "ai_lab"
            or cfg.get("human_only") or cfg.get("utm_campaign_prefix") != "ai_lab"
            or cfg.get("made_with_ai_disclosure") is not True or cfg.get("publish_mode") not in {"draft", "schedule"}
            or cfg.get("persona") != "Utlyze AI Ops Host"
            or cfg.get("base_video_retune", {}).get("base_mode") != "programmatic"):
        raise StreamIsolationError("AI Lab stream policy is missing or invalid")
    return targets


def _verify_optional_lab_targets(client: ZernioClient, targets: dict[str, str]) -> None:
    optional = LAB_ACCOUNT_ENV.keys() & targets.keys()
    if not optional:
        return
    status, response = client.list_accounts()
    accounts = response.get("accounts")
    if status != 200 or not isinstance(accounts, list):
        raise StreamIsolationError("Could not verify optional AI Lab accounts")
    for platform in sorted(optional):
        if not any(
            isinstance(account, dict)
            and (account.get("_id") or account.get("id")) == targets[platform]
            and account.get("platform") == platform
            and str(account.get("username")).lower().removeprefix("@") == LAB_HANDLE
            and account.get("isActive") is True
            for account in accounts
        ):
            raise StreamIsolationError(f"Optional AI Lab account for {platform} is not an active @utlyzelabs binding")


@lru_cache(maxsize=4)
def _load_redlines(path: Path):
    spec = importlib.util.spec_from_file_location("_channel_shared_redlines", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load shared redlines module")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.check_public_copy


def _shared_path() -> Path | None:
    override = os.environ.get("CHANNEL_REDLINES_PATH")
    path = Path(override) if override else REDLINES_PATH
    if path.is_file():
        return path.resolve()
    if override:
        raise RuntimeError("Configured redlines file is missing")
    return None


def check_public_copy(copy: str, cfg: dict) -> None:
    """Run shared policy when installed and apply local privacy rules on every host."""
    if not copy.strip():
        raise RedlineError("Redlines rejected empty copy")
    tags = HASHTAG.findall(copy)
    if tags and (tags.count("#Utlyze") != 1 or len(tags) > 3 or
                 any(tag.lower().startswith("#utlyze") and tag != "#Utlyze" for tag in tags)):
        raise RedlineError("Redlines rejected hashtags")
    patterns = (
        (VENDOR, "public vendor name"), (PROHIBITED_PRICE, "pricing"),
        (NDA, "restricted identifier"), (SECRET, "secret"), (PRIVATE_ART, "internal creative source"),
    )
    for pattern, label in patterns:
        if pattern.search(copy):
            raise RedlineError(f"Redlines rejected {label}")
    if scan_text_for_leaks(copy, cfg, source="channel_copy"):
        raise RedlineError("Redlines rejected private copy")
    path = _shared_path()
    if path and not _load_redlines(path)(copy, track="utlyze_labs").ok:
        raise RedlineError("Shared redlines rejected public copy")


def _check_board(board: dict, cfg: dict) -> None:
    check_public_copy(board["topic"], cfg)
    check_public_copy(board["trend_tag"], cfg)
    check_public_copy(board["trend_id"], cfg)
    check_public_copy(board["cta"], cfg)
    check_public_copy(" ".join(beat["voice"] for beat in board["beats"]), cfg)
    for profile in CHANNELS.values():
        check_public_copy(profile.hook, cfg)


def _video_copy(post: dict, board: dict) -> str:
    lines = {
        "tiktok": "Try the check on one workflow today.",
        "youtube": "Keep this check for the next change you ship.",
        "instagram": "Save this for the next time your team reviews a workflow.",
        "twitter": "Try it on a sample and keep the result.",
        "linkedin": "Give the next person a result they can check for themselves.",
    }
    platform = post["platform"]
    if board.get("made_with_ai"):
        opening = board["beats"][0]["voice"]
        return f'{opening}\n{board["footer"]}\n\n{board["topic"]}. {lines[platform]}\n\n#Utlyze'
    footer = f"\n{AI_DISCLOSURE}" if post["base_renderer"] != "redacted_recording" else ""
    return f'{post["hook"]}\n\n{board["topic"]}. {lines[platform]}{footer}\n\n{" ".join(board["hashtags"])}'


def _checked_payload(post: dict, board: dict, cfg: dict, client: ZernioClient | None = None) -> dict:
    target = post["platform"]
    lab = _is_lab(cfg)
    if lab:
        account = _lab_targets(cfg).get(target)
        if not account:
            raise StreamIsolationError(f"No isolated AI Lab account for {target}")
        url = urlsplit(post.get("cta_url", ""))
        utm = post.get("utm") or {}
        campaign = utm.get("utm_campaign", "")
        if (post.get("made_with_ai") is not True or board.get("made_with_ai") is not True
                or AI_DISCLOSURE not in post.get("content", "").splitlines()
                or not isinstance(campaign, str) or not campaign.startswith("ai_lab_") or campaign != board.get("campaign")
                or utm.get("utm_source") != target or not utm.get("utm_content")
                or url._replace(query="", fragment="").geturl() != LANDING_PAGE or url.fragment
                or parse_qs(url.query, keep_blank_values=True) != {key: [value] for key, value in utm.items()}):
            raise StreamIsolationError("AI Lab disclosure or tracking is missing or invalid")
    else:
        accounts = cfg["publishing"]["accounts"]
        account = accounts.get(target)
        if target == "linkedin":
            account = (os.environ.get("ZERNIO_ACCOUNT_LINKEDIN_FOUNDER")
                       or os.environ.get("ZERNIO_ACCOUNT_LINKEDIN")
                       or accounts.get("linkedin_founder") or account)
        if not account:
            raise ValueError(f"Missing publishing account for {target}")
        if client is not None and (post.get("made_with_ai") or board.get("made_with_ai") or
                                   (post["kind"] == "video" and post.get("base_renderer") != "redacted_recording")):
            raise StreamIsolationError("Receipts delivery requires human footage")

    content = post["content"]
    cta = f'Open the Utlyze Team Builder\n{post["cta_url"]}'
    placement = post["cta_placement"]
    if placement == "caption":
        content = f"{content}\n\n{cta}"
    title = f'{board["topic"][:78]} | Utlyze'
    check_public_copy(content, cfg)
    check_public_copy(cta, cfg)
    check_public_copy(title, cfg)
    for page in post.get("pages", []):
        check_public_copy(" ".join(page), cfg)
    if post.get("document_title"):
        check_public_copy(post["document_title"], cfg)

    def media_url(field: str) -> str | None:
        if not post.get(field):
            return None
        path = Path(post[field])
        if client:
            return client.upload_media(path)["url"]
        return f"https://media.example.invalid/{path.name}"

    attachment = media_url("media_path")
    payload, warnings = build_multiplatform_payload(
        brand_cfg=cfg, content=content, targets={target: account}, title=title,
        video_url=attachment if post["kind"] == "video" else None,
        document_url=attachment if post["kind"] == "document" else None,
        document_title=post.get("document_title"),
        thumbnail_url=media_url("cover_path"),
        first_comment=cta if placement == "first_comment" else None,
        x_reply=cta if placement == "reply" else None,
        video_duration_sec=post.get("duration_sec"),
        synthetic_media=True if lab else (
            post["base_renderer"] != "redacted_recording" if post["kind"] == "video" else None
        ),
        youtube_visibility="public" if target == "youtube" and not lab else None,
    )
    if warnings:
        raise ValueError(f"Payload exceeds media limits for {target}")
    return payload


def _slots(posts: list[dict], now: dt.datetime, settings: dict) -> dict[str, str]:
    """Pack posts by deadline, keeping every new slot strictly inside its window."""
    if not posts:
        return {}
    first = now + dt.timedelta(minutes=settings.get("schedule_lead_minutes", 15))
    spacing = dt.timedelta(minutes=settings.get("schedule_spacing_minutes", 45))
    minimum = dt.timedelta(minutes=1)
    if first <= now or spacing < minimum:
        raise ValueError("Invalid schedule lead or spacing")
    ordered = sorted(posts, key=lambda post: parse_deadline(post["publish_by_iso"]))
    latest = [parse_deadline(post["publish_by_iso"]) - minimum for post in ordered]
    for index in range(len(latest) - 2, -1, -1):
        latest[index] = min(latest[index], latest[index + 1] - minimum)
    if latest[0] < first:
        raise ValueError("The remaining publish windows cannot fit the batch")
    result = {}
    slot = first
    for post, last in zip(ordered, latest):
        slot = min(slot, last)
        result[post["local_id"]] = slot.isoformat(timespec="seconds")
        slot += spacing
    return result


def _build_posts(
    board: dict, cfg: dict, out: Path, offline: bool, ledger: ProcessedLedger, *,
    lab_channels: list[str] | None = None, builder_options: dict | None = None,
) -> list[dict]:
    _check_board(board, cfg)
    base_out = out / "master"
    metadata_path = base_out / "base.json"
    if metadata_path.is_file():
        saved = json.loads(metadata_path.read_text())
        base = BaseVideo(base_out / "base.mp4", **saved)
    else:
        # An interrupted master cannot be mistaken for a complete one.
        with tempfile.TemporaryDirectory(prefix=".build-", dir=out) as folder:
            staged = Path(folder) / "master"
            base = build_base(board, cfg, staged, offline=offline, ledger=ledger,
                              check_copy=check_public_copy, **(builder_options or {}))
            for cue in base.cues:
                check_public_copy(cue["voice"], cfg)
            base_meta = {
                "renderer": base.renderer, "cues": base.cues, "source": base.source,
            }
            if getattr(base, "avatar", None) is not None:
                base_meta["avatar"] = base.avatar
            write_json_atomic(staged / "base.json", base_meta, mode=0o600)
            # Keep normalized picture/audio master only. Raw work never leaves staging.
            base_out.mkdir(exist_ok=True)
            base.path.replace(base_out / "base.mp4")
            (staged / "base.json").replace(metadata_path)
            base.path = base_out / "base.mp4"

    lab = lab_channels is not None
    recording = base.renderer == "redacted_recording" or bool(base.source)
    if (lab and recording) or (not lab and not offline and base.renderer != "redacted_recording"):
        raise StreamIsolationError("Master source does not match the selected stream")
    video_channels = (
        [channel for channel in lab_channels if channel != "threads"] if lab
        else cfg["base_video_retune"]["channels"]
    )
    posts = retune_channels(base, board, out / "channels", video_channels) if video_channels else []
    for post in posts:
        post["base_path"] = str(base.path)
        post["base_renderer"] = base.renderer
        post["content"] = _video_copy(post, board)
    if base.source:
        ledger.record(base.source["sha256"], brand_id=cfg["brand_id"], source_uri=base.source["uri"],
                      run_id=out.name, apple_photos_uuid=base.source["uuid"] or None)
    if lab and "threads" in lab_channels:
        opening, *beats = board["beats"]
        utm = channel_utm(board, "threads", "text", "organic_social")
        posts.append({
            "platform": "threads", "kind": "text", "cta_placement": "caption", "hook": opening["voice"],
            "content": f'{opening["voice"]}\n{board["footer"]}\n\n{beats[0]["voice"]} {beats[-2]["voice"]}\n\n#Utlyze',
            "utm": utm, "cta_url": cta_url(utm),
        })
    # Founder text and PDFs are synthetic samples. Only ship real footage on Receipts.
    for post in linkedin_copy(board) if not lab and offline else []:
        _checked_payload(post, board, cfg)
        if post["kind"] == "document":
            html, pdf = write_carousel(post, out)
            post.update(html_path=str(html), media_path=str(pdf))
        posts.append(post)

    for post in posts:
        if lab:
            post.update(made_with_ai=True, persona=board["persona"], spoken_hook=board["beats"][0]["voice"])
        post["trend_tag"] = board["trend_tag"]
        post["trend_id"] = board.get("trend_id") or board["trend_tag"]
        post["publish_by_iso"] = board["publish_by_iso"]
        identity = (cfg["brand_id"], *post["utm"].values())
        post["local_id"] = "vve-" + hashlib.sha256("|".join(identity).encode()).hexdigest()[:24]
        _checked_payload(post, board, cfg)
    return posts


def run_channel_loop(
    brief: dict, cfg: dict, *, state: Path, runs: Path, mode: str = "draft",
    dry_run: bool = False, min_posts: int = 5, now: dt.datetime | None = None,
    client: ZernioClient | None = None, avatar_engine: str | None = None,
) -> Path:
    if mode not in {"draft", "schedule"} or min_posts < 1:
        raise ValueError("Use draft or schedule mode and a positive minimum")
    lab = _is_lab(cfg)
    if lab:
        targets = _lab_targets(cfg)
        if mode == "schedule" and cfg.get("publish_mode") != "schedule":
            raise StreamIsolationError("AI Lab delivery is draft-only")
    elif (cfg.get("brand_id") != MAIN_BRAND or cfg.get("stream") != "human_main"
          or cfg.get("human_only") is not True):
        raise StreamIsolationError("Receipts requires the human_main stream policy")
    tz = ZoneInfo(cfg.get("timezone", "America/Denver"))
    clock = (lambda: now.astimezone(tz)) if now is not None else (lambda: dt.datetime.now(tz))
    started = clock()
    settings = cfg["base_video_retune"]
    channels = settings["channels"]
    if lab:
        expected = LAB_ACCOUNTS.keys() | LAB_ACCOUNT_ENV.keys()
        if len(channels) != len(expected) or set(channels) != expected:
            raise StreamIsolationError("AI Lab channel profiles must match its account bindings")
        channels = [channel for channel in channels if channel in targets]
    elif len(channels) != len(CHANNELS) or set(channels) != set(CHANNELS):
        raise ValueError("The five required channel profiles must each appear once")
    minimum = max(min_posts, cfg.get("min_daily_posts", 5))
    posts_per_topic = len(channels) + (0 if lab or not dry_run else 2)
    topics_needed = (minimum + posts_per_topic - 1) // posts_per_topic
    if topics_needed > min(2, settings.get("max_base_videos", 2)):
        raise ValueError("The minimum cannot fit in the available channel slots")
    boards = build_storyboards(brief, started, limit=topics_needed,
                               utm_campaign_prefix=cfg.get("utm_campaign_prefix"),
                               persona=cfg["persona"] if lab else None)
    if lab and topics_needed == 2:
        boards = [boards[0], lab_followup(boards[-1])]
    if len(boards) < topics_needed:
        raise ValueError("Not enough unexpired topics to meet the post minimum")

    builder_options = {}
    if avatar_engine is not None:
        if avatar_engine not in {"auto", "musetalk", "sunra", "ffmpeg"}:
            raise ValueError("Unknown avatar engine")
        parameters = inspect.signature(build_base).parameters
        if "avatar_engine" in parameters or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in parameters.values()):
            builder_options["avatar_engine"] = avatar_engine

    output = state / "published"
    output.mkdir(parents=True, exist_ok=True)
    manifest_prefix = "manifest-ai-lab" if lab else "manifest"
    path = output / f"{manifest_prefix}-{started.date()}.json"
    with (output / ".channel-designer.lock").open("a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for board in boards:
            _check_board(board, cfg)
            if parse_deadline(board["publish_by_iso"]) <= clock():
                raise ValueError("Trend window elapsed while waiting for the lane lock")
        manifest = json.loads(path.read_text()) if path.is_file() else {
            "schema": "utlyze-published-manifest/1", "date": started.date().isoformat(),
            "timezone": str(tz), "posts": [],
        }
        rows = {post["local_id"]: post for post in manifest["posts"]}

        def save() -> None:
            manifest["posts"] = list(rows.values())
            write_json_atomic(path, manifest, mode=0o600)

        if not dry_run:
            client = client or ZernioClient(cache_path=state / "zernio-uploads.json")
            if not client.is_configured():
                raise RuntimeError("Publishing credential unavailable")
            if lab:
                _verify_optional_lab_targets(client, targets)
        ledger = ProcessedLedger(state / ("processed-offline.json" if dry_run else "processed.json"))
        built = []
        for index, board in enumerate(boards):
            tag = board["trend_tag"]
            cache_input = [board, builder_options] if builder_options else board
            key = hashlib.sha256(json.dumps(cache_input, sort_keys=True).encode()).hexdigest()[:10]
            prefix = "channel-ai-lab" if lab else "channel"
            root = runs / f'{prefix}-{"offline" if dry_run else "queue"}-{started.date()}-{tag}-{key}'
            root.mkdir(parents=True, exist_ok=True)
            write_json_atomic(root / "storyboard.json", board, mode=0o600)
            options = {"builder_options": builder_options} if builder_options else {}
            if lab:
                options["lab_channels"] = channels[:minimum - index * posts_per_topic]
            built.extend((post, board) for post in _build_posts(board, cfg, root, dry_run, ledger, **options))
        if lab and len({post["utm"]["utm_content"] for post, _ in built}) < minimum:
            raise StreamIsolationError("AI Lab batch is missing distinct posts")
        pending = []
        for post, board in built:
            key = post["local_id"]
            previous = rows.get(key, {})
            if previous.get("post_id"):
                if previous["status"] == "scheduled" or dry_run or mode == "draft":
                    continue
                # Use the original draft manifest and media when promoting.
                post = previous
            status = previous.get("status") if previous.get("post_id") else ("dry_run" if dry_run else "pending")
            reserved = previous.get("scheduled_for") if previous.get("status") != "dry_run" else None
            rows[key] = {
                **post, "post_id": previous.get("post_id"), "status": status,
                "mode": mode, "scheduled_for": reserved,
                "redlines": "shared+local" if _shared_path() else "local",
            }
            if lab and previous.get("planned_for"):
                rows[key]["planned_for"] = previous["planned_for"]
            pending.append((rows[key], board))
        if lab:
            # Drafts keep a local editorial slot; the provider never receives a schedule.
            unplanned = [post for post, _ in pending if not post.get("planned_for")]
            if unplanned:
                lead = dt.timedelta(minutes=settings.get("schedule_lead_minutes", 15))
                spacing = dt.timedelta(minutes=settings.get("schedule_spacing_minutes", 45))
                reserved = [parse_deadline(row["planned_for"]) for row in rows.values() if row.get("planned_for")]
                start = max(clock(), max(reserved) + spacing - lead) if reserved else clock()
                for key, planned in _slots(unplanned, start, settings).items():
                    rows[key]["planned_for"] = planned
        save()
        slots = _slots([post for post, _ in pending], clock(), settings) if mode == "schedule" else {}
        for post, _ in pending:
            if mode == "schedule":
                stored = post.get("scheduled_for")
                if not stored:
                    stored = slots[post["local_id"]]
                post["scheduled_for"] = stored
        save()
        if dry_run:
            for post, board in pending:
                payload = _checked_payload(post, board, cfg)
                post["preview_payload"] = post_body_for_mode(
                    payload, mode=mode, scheduled_for=post["scheduled_for"], timezone=str(tz),
                )
            save()
            return path

        failures = []
        for post, board in pending:
            platform, kind = post["platform"], post["kind"]
            try:
                if parse_deadline(post["publish_by_iso"]) <= clock():
                    raise ValueError("Trend publication window elapsed")
                scheduled = post.get("scheduled_for") if mode == "schedule" else None
                if scheduled and not clock() < parse_deadline(scheduled) < parse_deadline(post["publish_by_iso"]):
                    raise ValueError("Saved scheduled slot is outside the remaining trend window")
                payload = _checked_payload(post, board, cfg, client)
                if parse_deadline(post["publish_by_iso"]) <= clock() or (scheduled and parse_deadline(scheduled) <= clock()):
                    raise ValueError("Publication window elapsed during media upload")
                idem = f'{post["local_id"]}-{mode}'
                if post.get("post_id"):
                    body = post_body_for_mode(payload, mode=mode, scheduled_for=scheduled, timezone=str(tz))
                    status, validation = client.validate_post(body)
                    if status != 200 or validation.get("valid") is not True:
                        raise ValueError(f"Draft promotion validation failed (HTTP {status})")
                    status, ok = client.schedule_draft(
                        post["post_id"], scheduled_for=scheduled, timezone=str(tz), idempotency_key=idem,
                    )
                else:
                    receipt = client.create_post(payload, mode=mode, scheduled_for=scheduled,
                                                 timezone=str(tz), idempotency_key=idem)
                    status, ok = receipt["http_status"], receipt["ok"]
                    if ok:
                        post["post_id"] = receipt["post_id"]
                if not ok:
                    raise ValueError(f"Provider did not confirm the post (HTTP {status})")
                post["status"] = "scheduled" if mode == "schedule" else "draft"
                post.pop("error", None)
            except StreamIsolationError:
                raise
            except (ValueError, RuntimeError, OSError) as exc:
                post["error"] = type(exc).__name__
                if not post.get("post_id"):
                    post["status"] = "failed"
                failures.append(f"{platform}/{kind} ({type(exc).__name__})")
            save()
        if failures:
            raise RuntimeError(f"Queue incomplete for {', '.join(failures)}; see {path}")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--brand", default=MAIN_BRAND, choices=[MAIN_BRAND, LAB_BRAND])
    parser.add_argument("--trend-brief", type=Path)
    parser.add_argument("--mode", choices=["draft", "schedule"], default="draft")
    parser.add_argument("--min-posts", type=int, default=5)
    parser.add_argument("--avatar-engine", choices=["auto", "musetalk", "sunra", "ffmpeg"])
    parser.add_argument("--dry-run", action="store_true", help="Use local fixtures and render without network or uploads")
    args = parser.parse_args(argv)
    try:
        cfg = load_brand_config(args.brand)
        state = get_state_dir()
        source = args.trend_brief or os.environ.get("TREND_BRIEF_JSON") or state / "trends/latest-trend-brief.json"
        brief = json.loads(resolve_path(source).read_text(encoding="utf-8"))
        result = run_channel_loop(brief, cfg, state=state, runs=get_runs_dir(), mode=args.mode,
                                  min_posts=args.min_posts, dry_run=args.dry_run, avatar_engine=args.avatar_engine)
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Channel batch stopped: {exc}", file=sys.stderr)
        return 1
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
