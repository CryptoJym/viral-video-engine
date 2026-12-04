"""Portable Zernio Unified Social Publishing API v1 Client.

Reads credentials from the environment or the configured Infisical project.
Features:
- Presigned media upload (`POST /media/presign` -> PUT -> `POST /tools/validate/media`)
  with 6-day local SHA-256 deduplication cache (`state/zernio-uploads.json`).
- Pre-flight zero-spend validation (`POST /tools/validate/post`).
- Full `platformSpecificData` builders for YouTube (long-form & Shorts), TikTok,
  Instagram Reels, X (zero-link Post 1 + link Reply 1 thread), and Bluesky threads.
- Safe `--draft` default vs `--schedule` / `--now`, idempotency keys, and 1-step `delete_post`.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import mimetypes
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from pipeline.adapters.local_cap import sha256_file
from pipeline.config import get_secret, get_state_dir, scrub_secrets, write_json_atomic

DEFAULT_BASE_URL = "https://zernio.com/api/v1"
USER_AGENT = "viral-video-engine-zernio/0.1"
_URL_RE = re.compile(r"https?://\S+", re.I)


def _media_type_for(mime: str, name: str) -> str:
    m = (mime or "").lower()
    low = (name or "").lower()
    if m.startswith("video/") or low.endswith((".mp4", ".mov", ".m4v", ".webm")):
        return "video"
    if m == "image/gif" or low.endswith(".gif"):
        return "gif"
    if m.startswith("image/") or low.endswith((".png", ".jpg", ".jpeg", ".webp")):
        return "image"
    return "document"


def sanitize_x_post_1(text: str) -> str:
    """Enforce X distribution rules on Post 1: zero external links and no leading `@`."""
    cleaned = _URL_RE.sub("", text).strip()
    while cleaned.startswith("@"):
        cleaned = cleaned.lstrip("@").strip()
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned[:270].strip()


def trim_bluesky_graphemes(text: str, limit: int = 300) -> str:
    """Enforce Bluesky's strict 300-grapheme (and <=3000 UTF-8 byte) post limit."""
    out = text.strip()
    if len(out) > limit:
        out = out[: limit - 1].rstrip() + "…"
    while len(out.encode("utf-8")) > 3000 and len(out) > 1:
        out = out[:-2].rstrip() + "…"
    return out


class ZernioClient:
    """Zero-dependency HTTP client for Zernio API v1."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str | None = None,
        cache_path: Path | None = None,
    ) -> None:
        self.api_key = (
            (api_key or os.environ.get("ZERNIO_API_KEY", "")).strip()
            or get_secret("FREELY_ZERNIO_API_KEY", "FREELY_ZERNIO_API_KEY", "new-reward")
        )
        self.base_url = (base_url or os.environ.get("ZERNIO_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.cache_path = cache_path or (get_state_dir() / "zernio-uploads.json")

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _request(
        self,
        method: str,
        path: str,
        *,
        body: Any = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: int = 120,
    ) -> tuple[int, dict[str, Any]]:
        if not self.api_key:
            return 0, {"error": "ZERNIO_API_KEY is not set"}

        url = self.base_url + path
        if params:
            q = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
            if q:
                url += "?" + q

        hdrs = {
            "Authorization": f"Bearer {self.api_key}",
            "User-Agent": USER_AGENT,
        }
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        if headers:
            hdrs.update(headers)

        req = urllib.request.Request(url, data=data, headers=hdrs, method=method.upper())
        retries = 3 if method.upper() == "GET" else 1
        last_err: Exception | None = None
        for attempt in range(retries):
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    raw = resp.read().decode("utf-8", "replace")
                    return resp.status, (json.loads(raw) if raw.strip() else {})
            except urllib.error.HTTPError as exc:
                raw = exc.read().decode("utf-8", "replace")
                try:
                    return exc.code, json.loads(raw or "{}")
                except ValueError:
                    return exc.code, {"error": raw[:300]}
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_err = exc
                if attempt + 1 < retries:
                    time.sleep(2 * (attempt + 1))
        return 0, {"error": str(last_err)[:240]}

    def list_accounts(self) -> tuple[int, dict[str, Any]]:
        status, data = self._request("GET", "/accounts")
        return status, scrub_secrets(data)

    def upload_media(self, file_path: Path, *, validate: bool = True) -> dict[str, Any]:
        """Upload a local media file via presigned URL with 6-day SHA-256 deduplication."""
        if not file_path.is_file():
            raise FileNotFoundError(f"Media file not found: {file_path}")
        digest = sha256_file(file_path)
        size = file_path.stat().st_size
        mime, _ = mimetypes.guess_type(file_path.name)
        if file_path.suffix.lower() in (".vtt",):
            mime = "text/vtt"
        elif file_path.suffix.lower() in (".srt",):
            mime = "application/x-subrip"
        mime = mime or "application/octet-stream"
        mtype = _media_type_for(mime, file_path.name)

        cache: dict[str, Any] = {}
        if self.cache_path.is_file():
            try:
                cache = json.loads(self.cache_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                cache = {}

        hit = cache.get(digest)
        if isinstance(hit, dict) and hit.get("url") and (time.time() - float(hit.get("at", 0))) < 6 * 86400:
            return {"type": hit.get("type", mtype), "url": hit["url"], "cached": True, "sha256": digest}

        st, pre = self._request(
            "POST",
            "/media/presign",
            body={"filename": file_path.name, "contentType": mime, "size": size},
        )
        if st not in (200, 201) or not pre.get("uploadUrl") or not pre.get("publicUrl"):
            raise RuntimeError(f"Zernio presign failed ({st}): {json.dumps(scrub_secrets(pre))}")

        with file_path.open("rb") as fh:
            put_req = urllib.request.Request(
                pre["uploadUrl"],
                data=fh,
                method="PUT",
                headers={"Content-Type": mime, "Content-Length": str(size)},
            )
            with urllib.request.urlopen(put_req, timeout=600) as resp:
                if resp.status not in (200, 201, 204):
                    raise RuntimeError(f"Zernio media PUT returned HTTP {resp.status}")

        if validate and mtype in ("video", "image", "gif"):
            st_v, val = self._request("POST", "/tools/validate/media", body={"url": pre["publicUrl"]})
            if st_v != 200 or not val.get("valid"):
                raise RuntimeError(f"Zernio media validation failed ({st_v}): {json.dumps(scrub_secrets(val))}")

        cache[digest] = {
            "url": pre["publicUrl"],
            "type": mtype,
            "filename": file_path.name,
            "size": size,
            "at": time.time(),
        }
        write_json_atomic(self.cache_path, cache, mode=0o600)
        return {"type": mtype, "url": pre["publicUrl"], "cached": False, "sha256": digest}

    def validate_post(self, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        status, data = self._request("POST", "/tools/validate/post", body=payload)
        return status, scrub_secrets(data)

    def create_post(
        self,
        payload: dict[str, Any],
        *,
        mode: str = "draft",
        scheduled_for: str | None = None,
        timezone: str = "America/Denver",
        validate_first: bool = True,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        """Validate and create a draft, scheduled, or live post on Zernio."""
        body = post_body_for_mode(payload, mode=mode, scheduled_for=scheduled_for, timezone=timezone)

        if validate_first:
            st_v, val = self.validate_post(body)
            if st_v != 200 or val.get("valid") is not True:
                return {
                    "ok": False,
                    "aborted": "validation_failed",
                    "http_status": st_v,
                    "validation": val,
                }

        idem = idempotency_key or (
            "vve-" + hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()[:24]
        )
        st, data = self._request("POST", "/posts", body=body, headers={"Idempotency-Key": idem})
        post_obj = data.get("post") if isinstance(data.get("post"), dict) else data
        post_id = post_obj.get("_id") or post_obj.get("id")
        return {
            "ok": st in (200, 201) and bool(post_id),
            "http_status": st,
            "mode": mode,
            "post_id": post_id,
            "scheduled_for": scheduled_for,
            "idempotency_key": idem,
            "response": scrub_secrets(data),
        }

    def delete_post(self, post_id: str) -> dict[str, Any]:
        """One-step rollback: delete a draft or scheduled Zernio post by ID."""
        st, data = self._request("DELETE", f"/posts/{urllib.parse.quote(post_id, safe='')}")
        return {
            "ok": st in (200, 204),
            "http_status": st,
            "post_id": post_id,
            "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "response": scrub_secrets(data),
        }

    def schedule_draft(
        self, post_id: str, *, scheduled_for: str, timezone: str, idempotency_key: str,
    ) -> tuple[int, bool]:
        """Promote an existing draft in place so the analytics post ID stays stable."""
        status, data = self._request(
            "PUT", f"/posts/{urllib.parse.quote(post_id, safe='')}",
            body={"isDraft": False, "scheduledFor": scheduled_for, "timezone": timezone},
            headers={"Idempotency-Key": idempotency_key},
        )
        post = data.get("post") or {}
        return status, (
            status == 200 and (post.get("_id") or post.get("id")) == post_id
            and post.get("status") == "scheduled"
        )


def post_body_for_mode(
    payload: dict[str, Any], *, mode: str = "draft",
    scheduled_for: str | None = None, timezone: str = "America/Denver",
) -> dict[str, Any]:
    """Apply the same delivery flags to validation and post creation."""
    body = json.loads(json.dumps(payload))
    for key in ("publishNow", "scheduledFor", "timezone", "isDraft", "queuedFromProfile"):
        body.pop(key, None)
    if mode == "draft":
        body["isDraft"] = True
        for platform in body.get("platforms", []):
            platform.pop("scheduledFor", None)
    elif mode == "schedule" and scheduled_for:
        body.update(isDraft=False, scheduledFor=scheduled_for, timezone=timezone)
    elif mode == "now":
        body["publishNow"] = True
    else:
        raise ValueError("Use draft, now, or schedule with a scheduled time")
    return body


def build_multiplatform_payload(
    *,
    brand_cfg: dict[str, Any],
    content: str,
    targets: dict[str, str],
    video_url: str | None = None,
    document_url: str | None = None,
    document_title: str | None = None,
    title: str | None = None,
    tags: list[str] | None = None,
    thumbnail_url: str | None = None,
    subtitle_url: str | None = None,
    subtitle_lang: str = "en",
    first_comment: str | None = None,
    flagship_youtube_url: str | None = None,
    video_duration_sec: float | None = None,
    video_size_mb: float | None = None,
    x_reply: str | None = None,
    threads_topic_tag: str | None = None,
    threads_items: list[dict[str, Any]] | None = None,
    synthetic_media: bool | None = None,
    youtube_visibility: str | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Build a Zernio `POST /posts` payload with rich per-platform `platformSpecificData`."""
    pub = brand_cfg.get("publishing") or {}
    cta = pub.get("funnel_cta") or {}
    website = str(brand_cfg.get("website") or "")
    repo_url = str(cta.get("repo_url") or brand_cfg.get("repo_url") or "")
    made_with_ai = synthetic_media if synthetic_media is not None else bool(pub.get("made_with_ai_disclosure"))

    warnings: list[str] = []
    platforms_list: list[dict[str, Any]] = []

    if document_url and (video_url or any(p.lower() != "linkedin" for p, a in targets.items() if a)):
        raise ValueError("A document requires a LinkedIn-only post with one PDF and no video")
    media_items: list[dict[str, Any]] = []
    if video_url:
        media_item: dict[str, Any] = {"type": "video", "url": video_url}
        if thumbnail_url:
            media_item["thumbnail"] = thumbnail_url
        if subtitle_url:
            media_item["subtitles"] = [{"url": subtitle_url, "language": subtitle_lang}]
        media_items.append(media_item)
    elif document_url:
        media_items.append({"type": "document", "url": document_url})

    reply_links = []
    if flagship_youtube_url:
        reply_links.append(f"Full walkthrough on YouTube:\n{flagship_youtube_url}")
    if repo_url:
        reply_links.append(f"Open-source repo & templates:\n{repo_url}")
    if website:
        reply_links.append(f"More resources:\n{website}")
    reply_text = "\n\n".join(reply_links) or "Full walkthrough + resources linked in bio."

    for platform, account_id in targets.items():
        if not account_id:
            continue
        plat = platform.lower()
        entry: dict[str, Any] = {"platform": plat, "accountId": account_id}
        psd: dict[str, Any] = {}

        if plat == "youtube":
            psd["title"] = (title or content.partition("\n")[0])[:100]
            psd["visibility"] = youtube_visibility or str(pub.get("youtube_default_visibility") or "unlisted")
            psd["categoryId"] = str(pub.get("youtube_category_id") or "28")
            psd["madeForKids"] = False
            if synthetic_media is not None:
                psd["containsSyntheticMedia"] = synthetic_media
            if first_comment:
                psd["firstComment"] = first_comment[:10000]
        elif plat == "tiktok":
            tt_defaults = {
                "privacy_level": "PUBLIC_TO_EVERYONE",
                "allow_comment": True,
                "allow_duet": True,
                "allow_stitch": True,
                "content_preview_confirmed": True,
                "express_consent_given": True,
            }
            tt_cfg = dict(tt_defaults)
            tt_cfg.update(pub.get("tiktok_settings") or {})
            if synthetic_media is not None:
                tt_cfg.update(video_made_with_ai=synthetic_media, auto_add_music=False)
            psd["tiktokSettings"] = tt_cfg
        elif plat == "instagram":
            ig_cfg = pub.get("instagram_settings") or {}
            psd["shareToFeed"] = bool(ig_cfg.get("shareToFeed", True))
            if synthetic_media is not None:
                psd["isAiGenerated"] = synthetic_media
            if thumbnail_url:
                psd["instagramThumbnail"] = thumbnail_url
            if first_comment:
                psd["firstComment"] = first_comment[:2200]
        elif plat in ("twitter", "x"):
            entry["platform"] = "twitter"
            x_post_1 = sanitize_x_post_1(content)
            psd["threadItems"] = [
                {"content": x_post_1, "mediaItems": [{"type": "video", "url": video_url}]}
                if video_url else {"content": x_post_1},
                {"content": (x_reply or reply_text)[:275]},
            ]
            if made_with_ai:
                psd["madeWithAi"] = True
            if video_duration_sec and video_duration_sec > 135:
                warnings.append("X video exceeds 135s safe Zernio envelope; trim for X sub-render.")
            if video_size_mb and video_size_mb > 500:
                warnings.append("X video exceeds 500 MB safe Zernio envelope.")
        elif plat == "bluesky":
            if (video_duration_sec and video_duration_sec > 60) or (video_size_mb and video_size_mb > 50):
                warnings.append(
                    "Bluesky clip exceeds Zernio's 60s/50MB cap; route to pipeline/publish/bluesky_atproto.py (supports 10m/300MB + .vtt)."
                )
            bsky_post_1 = trim_bluesky_graphemes(content, 300)
            bsky_reply_1 = trim_bluesky_graphemes(reply_text, 300)
            psd["threadItems"] = [
                {"content": bsky_post_1, "mediaItems": [{"type": "video", "url": video_url}]}
                if video_url else {"content": bsky_post_1},
                {"content": bsky_reply_1},
            ]
        elif plat == "linkedin":
            settings = pub.get("linkedin_settings") or {}
            for field in ("organizationUrn", "disableLinkPreview", "audience", "geoRestriction"):
                if field in settings:
                    psd[field] = settings[field]
            if document_url:
                psd["documentTitle"] = document_title or title or "Utlyze operations checklist"
            comment = first_comment or settings.get("firstComment")
            if comment:
                psd["firstComment"] = comment
            if not media_items:
                for field in ("poll", "reshareUrl"):
                    if field in settings:
                        psd[field] = settings[field]
        elif plat == "threads":
            settings = pub.get("threads_settings") or {}
            topic = threads_topic_tag or settings.get("topic_tag")
            if topic:
                if len(topic) > 50 or any(char in topic for char in ".&"):
                    raise ValueError("Invalid Threads topic tag")
                psd["topic_tag"] = topic
            comment = first_comment or settings.get("firstComment")
            if comment:
                psd["firstComment"] = comment[:500]
            items = threads_items if threads_items is not None else settings.get("threadItems")
            if items:
                psd["threadItems"] = items
            if len(content) > 500 and not items:
                raise ValueError("Threads content exceeds 500 characters")

        if psd:
            entry["platformSpecificData"] = psd
        platforms_list.append(entry)

    payload: dict[str, Any] = {
        "content": content,
        "platforms": platforms_list,
        "mediaItems": media_items,
    }
    if tags:
        payload["tags"] = tags[:12]
    return payload, warnings
