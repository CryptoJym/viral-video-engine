"""Portable Zernio Unified Social Publishing API v2 Client.

Reads credentials from the environment or the configured Infisical project.
Features:
- Presigned media upload (`POST /media/uploads` -> PUT -> `POST /media/uploads/{id}/complete` -> `POST /media/validations`)
  with 6-day local SHA-256 deduplication cache (`state/zernio-uploads.json`).
- Pre-flight zero-spend validation (`POST /posts/validations`).
- Full `platformOptions` builders for YouTube (long-form & Shorts), TikTok,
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

DEFAULT_BASE_URL = "https://api.zernio.com/v2"
USER_AGENT = "viral-video-engine-zernio/0.2"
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



def normalize_post_fingerprint(
    content: str,
    *,
    title: str | None = None,
    media_sha256: str | None = None,
) -> dict[str, str]:
    """Build deterministic content + title + media hashes for queue deduplication."""
    norm_content = re.sub(r"[^a-z0-9]+", " ", str(content or "").lower()).strip()
    norm_title = re.sub(r"[^a-z0-9]+", " ", str(title or "").lower()).strip()
    lead = norm_content[:140]
    content_hash = hashlib.sha256(lead.encode("utf-8")).hexdigest()[:24] if lead else ""
    title_hash = hashlib.sha256(norm_title.encode("utf-8")).hexdigest()[:24] if norm_title else ""
    return {
        "content_hash": content_hash,
        "title_hash": title_hash,
        "media_sha256": str(media_sha256 or "").strip(),
    }


_TIKTOK_V2_KEY_MAP = {
    "privacy_level": "privacyLevel",
    "allow_comment": "allowComment",
    "allow_duet": "allowDuet",
    "allow_stitch": "allowStitch",
    "content_preview_confirmed": "contentPreviewConfirmed",
    "express_consent_given": "expressConsentGiven",
    "video_made_with_ai": "videoMadeWithAi",
    "auto_add_music": "autoAddMusic",
    "commercial_content_type": "commercialContentType",
    "brand_partner_promote": "brandPartnerPromote",
    "is_brand_organic_post": "isBrandOrganicPost",
    "video_cover_timestamp_ms": "videoCoverTimestampMs",
    "photo_cover_index": "photoCoverIndex",
    "thumbnail_url": "thumbnailUrl",
}


def _tiktok_options_v2(cfg: dict[str, Any]) -> dict[str, Any]:
    return {_TIKTOK_V2_KEY_MAP.get(k, k): v for k, v in cfg.items() if v is not None}


class ZernioClient:
    """Zero-dependency HTTP client for Zernio API v2."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str | None = None,
        cache_path: Path | None = None,
    ) -> None:
        infisical_project = os.environ.get("INFISICAL_PROJECT", "").strip()
        infisical_secret = os.environ.get("ZERNIO_INFISICAL_SECRET", "ZERNIO_API_KEY").strip() or "ZERNIO_API_KEY"
        self.api_key = (
            (api_key or os.environ.get("ZERNIO_API_KEY", "")).strip()
            or (get_secret(infisical_secret, infisical_secret, infisical_project) if infisical_project else "")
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
        can_retry_write = bool(headers and any(k.lower() == "idempotency-key" for k in headers))
        retries = 3 if (method.upper() == "GET" or can_retry_write) else 1
        last_err: Exception | None = None
        for attempt in range(retries):
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    raw = resp.read().decode("utf-8", "replace")
                    return resp.status, (json.loads(raw) if raw.strip() else {})
            except urllib.error.HTTPError as exc:
                raw = exc.read().decode("utf-8", "replace")
                try:
                    parsed = json.loads(raw or "{}")
                except ValueError:
                    parsed = {"error": {"message": raw[:300]}}
                err_obj = parsed.get("error") if isinstance(parsed, dict) and isinstance(parsed.get("error"), dict) else {}
                if attempt + 1 < retries and (exc.code == 429 or err_obj.get("retryable") is True):
                    ra = exc.headers.get("Retry-After") if exc.headers else None
                    try:
                        wait = min(30.0, max(1.0, float(ra))) if ra else float(2 * (attempt + 1))
                    except ValueError:
                        wait = float(2 * (attempt + 1))
                    time.sleep(wait)
                    continue
                return exc.code, parsed
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_err = exc
                if attempt + 1 < retries and method.upper() == "GET":
                    time.sleep(2 * (attempt + 1))
                else:
                    break
        return 0, {"error": {"code": "network_error", "message": str(last_err)[:240]}}

    def _list_cursor(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        max_pages: int = 5,
    ) -> tuple[int, list[dict[str, Any]], dict[str, Any]]:
        items: list[dict[str, Any]] = []
        cursor: str | None = None
        last_body: dict[str, Any] = {}
        for _ in range(max_pages):
            qp = dict(params or {})
            if cursor:
                qp["cursor"] = cursor
            st, data = self._request("GET", path, params=qp or None)
            if st != 200 or not isinstance(data, dict):
                return st, items, data if isinstance(data, dict) else {}
            last_body = data
            batch = data.get("data") if isinstance(data.get("data"), list) else (data.get("posts") or data.get("accounts") or [])
            if not isinstance(batch, list):
                break
            items.extend(batch)
            pag = data.get("pagination") if isinstance(data.get("pagination"), dict) else {}
            if not pag.get("hasMore") or not pag.get("nextCursor"):
                break
            cursor = str(pag["nextCursor"])
        return 200, items, last_body

    def list_accounts(self) -> tuple[int, dict[str, Any]]:
        status, items, err = self._list_cursor("/accounts", params={"limit": 100}, max_pages=10)
        if status != 200:
            return status, scrub_secrets(err)
        return status, scrub_secrets({"data": items, "accounts": items})

    def list_scheduled_posts(self, *, max_pages: int = 5) -> list[dict[str, Any]]:
        """Fetch currently scheduled Zernio posts to prevent >5/day double-booking collisions."""
        st, posts, _ = self._list_cursor("/posts", params={"status": "scheduled", "limit": 50}, max_pages=max_pages)
        return posts if st == 200 else []

    def list_recent_published_posts(self, *, limit: int = 50, max_pages: int = 3) -> list[dict[str, Any]]:
        """Return recent published Zernio posts so daily caps include posts already published today."""
        if not self.is_configured():
            return []
        st, posts, _ = self._list_cursor("/posts", params={"status": "published", "limit": min(100, int(limit))}, max_pages=max_pages)
        return posts if st == 200 else []

    def find_next_open_schedule_date(
        self,
        start_date: Any,
        *,
        platform: str = "tiktok",
        max_per_day: int = 5,
        timezone_name: str = "America/Denver",
        max_lookahead_days: int = 21,
        slots_local_time: list[str] | None = None,
        incoming_count: int = 1,
        min_lead_minutes: int = 15,
        now: Any = None,
    ) -> tuple[Any, dict[str, int]]:
        """Return earliest local date >= start_date that fits incoming_count posts without past-slot firing.

        Counts BOTH scheduled and already-published posts for each local date, and rolls
        past today if any requested slot in slots_local_time is already in the past (or
        within min_lead_minutes of now), preventing immediate accidental publication.
        """
        import datetime as _dt
        from zoneinfo import ZoneInfo

        tz = ZoneInfo(timezone_name)
        now_local = now.astimezone(tz) if isinstance(now, _dt.datetime) else _dt.datetime.now(tz)
        today_local = now_local.date()

        counts: dict[str, int] = {}
        seen_ids: set[str] = set()
        all_posts = list(self.list_scheduled_posts()) + list(self.list_recent_published_posts())
        for post in all_posts:
            pid = str(post.get("id") or post.get("_id") or "")
            if pid and pid in seen_ids:
                continue
            if pid:
                seen_ids.add(pid)
            raw_ts = str(post.get("scheduledFor") or post.get("publishedAt") or "").strip()
            if not raw_ts:
                continue
            try:
                parsed = _dt.datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=tz)
                local_day = parsed.astimezone(tz).date().isoformat()
            except ValueError:
                local_day = raw_ts[:10]
            plats = [str(pl.get("platform") or "").lower() for pl in (post.get("platforms") or []) if isinstance(pl, dict)]
            if platform.lower() in plats:
                counts[local_day] = counts.get(local_day, 0) + 1

        candidate = start_date
        if slots_local_time and candidate <= today_local:
            cutoff = now_local + _dt.timedelta(minutes=max(0, int(min_lead_minutes)))
            any_past = False
            for hhmm in slots_local_time:
                try:
                    hh, mm = [int(p) for p in str(hhmm).strip().split(":")[:2]]
                    slot_dt = _dt.datetime(candidate.year, candidate.month, candidate.day, hh, mm, tzinfo=tz)
                    if slot_dt < cutoff:
                        any_past = True
                        break
                except (ValueError, TypeError):
                    continue
            if any_past:
                candidate = today_local + _dt.timedelta(days=1)

        need = max(1, int(incoming_count))
        for _ in range(max_lookahead_days):
            existing = counts.get(candidate.isoformat(), 0)
            if existing + need <= max_per_day:
                return candidate, counts
            candidate = candidate + _dt.timedelta(days=1)
        return candidate, counts


    def yield_automation_for_date(
        self,
        target_date: Any,
        *,
        brand_account_ids: set[str] | list[str],
        platforms: list[str] | set[str] | None = None,
        timezone_name: str = "America/Denver",
        backup_dir: Path | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Cancel/yield scheduled automated Zernio posts on target_date so direct phone posting overrides automation.

        Strictly filters to posts whose platform account IDs belong to `brand_account_ids`
        (never touches client accounts such as Summit Concrete) and writes a lossless JSON
        backup before deleting anything.
        """
        import datetime as _dt
        from zoneinfo import ZoneInfo

        tz = ZoneInfo(timezone_name)
        day_iso = target_date.isoformat() if hasattr(target_date, "isoformat") else str(target_date)[:10]
        allowed_accts = {str(a).strip() for a in (brand_account_ids or []) if str(a).strip()}
        wanted_plats = {str(p).strip().lower() for p in (platforms or []) if str(p).strip()} if platforms else None

        if not self.is_configured() or not allowed_accts:
            return {
                "ok": True,
                "target_date": day_iso,
                "matched_count": 0,
                "yielded_post_ids": [],
                "backup_file": None,
                "dry_run": dry_run,
                "skipped": "unconfigured_or_no_brand_accounts",
            }

        matched_posts: list[dict[str, Any]] = []
        for post in self.list_scheduled_posts():
            raw_ts = str(post.get("scheduledFor") or "").strip()
            if not raw_ts:
                continue
            try:
                parsed = _dt.datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=tz)
                local_day = parsed.astimezone(tz).date().isoformat()
            except ValueError:
                local_day = raw_ts[:10]
            if local_day != day_iso:
                continue

            post_plats = post.get("platforms") or []
            if not post_plats:
                continue
            acct_ids: list[str] = []
            plat_names: set[str] = set()
            for pl in post_plats:
                if not isinstance(pl, dict):
                    continue
                plat_names.add(str(pl.get("platform") or "").lower())
                acc = pl.get("accountId")
                aid = str(acc.get("id") or acc.get("_id") or "") if isinstance(acc, dict) else str(acc or "")
                if aid:
                    acct_ids.append(aid)

            # Strict brand isolation: every account on the post must belong to this brand
            if not acct_ids or not all(aid in allowed_accts for aid in acct_ids):
                continue
            if wanted_plats is not None and not (plat_names & wanted_plats):
                continue
            matched_posts.append(post)

        backup_file: str | None = None
        if matched_posts and backup_dir is not None and not dry_run:
            bdir = Path(backup_dir).expanduser()
            bdir.mkdir(parents=True, exist_ok=True)
            ts = _dt.datetime.now(tz).strftime("%Y%m%d-%H%M%S")
            bpath = bdir / f"yielded-{day_iso}-{ts}.json"
            bpath.write_text(json.dumps(matched_posts, indent=2), encoding="utf-8")
            backup_file = str(bpath)

        yielded_ids: list[str] = []
        errors: list[dict[str, Any]] = []
        for post in matched_posts:
            pid = str(post.get("id") or post.get("_id") or "")
            if not pid:
                continue
            if dry_run:
                yielded_ids.append(pid)
                continue
            res = self.delete_post(pid)
            if res.get("ok"):
                yielded_ids.append(pid)
            else:
                errors.append({"post_id": pid, "result": res})

        return {
            "ok": len(errors) == 0,
            "target_date": day_iso,
            "matched_count": len(matched_posts),
            "yielded_post_ids": yielded_ids,
            "errors": errors,
            "backup_file": backup_file,
            "dry_run": dry_run,
        }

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
            "/media/uploads",
            body={"filename": file_path.name, "contentType": mime, "size": size},
            headers={"Idempotency-Key": f"vve-up-{digest[:24]}"},
        )
        pub_url = pre.get("url") or pre.get("publicUrl")
        if st not in (200, 201) or not pre.get("uploadUrl") or not pub_url:
            raise RuntimeError(f"Zernio media upload init failed ({st}): {json.dumps(scrub_secrets(pre))}")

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

        upload_id = pre.get("id")
        if upload_id:
            st_c, comp = self._request("POST", f"/media/uploads/{urllib.parse.quote(str(upload_id), safe='')}/complete")
            if st_c not in (200, 201):
                raise RuntimeError(f"Zernio media upload complete failed ({st_c}): {json.dumps(scrub_secrets(comp))}")
            pub_url = comp.get("url") or pub_url

        if validate and mtype in ("video", "image", "gif"):
            st_v, val = self._request("POST", "/media/validations", body={"url": pub_url})
            if st_v != 200 or not val.get("valid"):
                raise RuntimeError(f"Zernio media validation failed ({st_v}): {json.dumps(scrub_secrets(val))}")

        cache[digest] = {
            "url": pub_url,
            "type": mtype,
            "filename": file_path.name,
            "size": size,
            "at": time.time(),
        }
        write_json_atomic(self.cache_path, cache, mode=0o600)
        return {"type": mtype, "url": pub_url, "cached": False, "sha256": digest}

    def validate_post(self, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        status, data = self._request("POST", "/posts/validations", body=payload)
        return status, scrub_secrets(data)

    def find_duplicate_post(
        self,
        content: str,
        *,
        platforms: list[str] | set[str],
        title: str | None = None,
        media_sha256: str | None = None,
        existing_posts: list[dict[str, Any]] | None = None,
        dedupe_ledger_path: Path | None = None,
        window_days: int = 14,
    ) -> dict[str, Any] | None:
        """Detect duplicate caption/media queued or recently published on overlapping platforms."""
        target_plats = {str(p).strip().lower() for p in platforms if str(p).strip()}
        if not target_plats:
            return None
        fp = normalize_post_fingerprint(content, title=title, media_sha256=media_sha256)
        cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=max(1, int(window_days)))

        for post in existing_posts or []:
            raw_plats = [
                str(pl.get("platform") or "").strip().lower()
                for pl in (post.get("platforms") or [])
                if isinstance(pl, dict)
            ]
            overlap = sorted(target_plats.intersection(raw_plats))
            if not overlap:
                continue
            raw_ts = str(post.get("scheduledFor") or post.get("publishedAt") or post.get("createdAt") or "").strip()
            if raw_ts:
                try:
                    parsed = dt.datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
                    if parsed.tzinfo is None:
                        parsed = parsed.replace(tzinfo=dt.timezone.utc)
                    if parsed < cutoff:
                        continue
                except ValueError:
                    pass
            other_content = str(post.get("content") or post.get("text") or "")
            other_fp = normalize_post_fingerprint(other_content)
            if fp["content_hash"] and fp["content_hash"] == other_fp["content_hash"]:
                return {
                    "source": "zernio_live",
                    "post_id": str(post.get("id") or post.get("_id") or ""),
                    "platforms": overlap,
                    "match": "content_hash",
                    "content_hash": fp["content_hash"],
                }

        if dedupe_ledger_path and dedupe_ledger_path.is_file():
            try:
                ledger = json.loads(dedupe_ledger_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                ledger = {}
            entries = ledger.get("entries") if isinstance(ledger, dict) else []
            for entry in entries or []:
                if not isinstance(entry, dict):
                    continue
                at_raw = str(entry.get("at") or "")
                if at_raw:
                    try:
                        parsed = dt.datetime.fromisoformat(at_raw.replace("Z", "+00:00"))
                        if parsed.tzinfo is None:
                            parsed = parsed.replace(tzinfo=dt.timezone.utc)
                        if parsed < cutoff:
                            continue
                    except ValueError:
                        pass
                e_plats = {str(p).strip().lower() for p in (entry.get("platforms") or [])}
                overlap = sorted(target_plats.intersection(e_plats))
                if not overlap:
                    continue
                if fp["content_hash"] and entry.get("content_hash") == fp["content_hash"]:
                    return {
                        "source": "local_ledger",
                        "post_id": str(entry.get("post_id") or ""),
                        "platforms": overlap,
                        "match": "content_hash",
                        "content_hash": fp["content_hash"],
                    }
                if fp["media_sha256"] and entry.get("media_sha256") == fp["media_sha256"]:
                    return {
                        "source": "local_ledger",
                        "post_id": str(entry.get("post_id") or ""),
                        "platforms": overlap,
                        "match": "media_sha256",
                        "media_sha256": fp["media_sha256"],
                    }
        return None

    def record_queued_post(
        self,
        dedupe_ledger_path: Path,
        *,
        post_id: str,
        content: str,
        platforms: list[str],
        title: str | None = None,
        media_sha256: str | None = None,
        scheduled_for: str | None = None,
    ) -> None:
        """Persist queued post fingerprint atomically to prevent un-deduped multi-day queues."""
        now = dt.datetime.now(dt.timezone.utc)
        cutoff = now - dt.timedelta(days=30)
        entries: list[dict[str, Any]] = []
        if dedupe_ledger_path.is_file():
            try:
                raw = json.loads(dedupe_ledger_path.read_text(encoding="utf-8"))
                for item in (raw.get("entries") or []) if isinstance(raw, dict) else []:
                    if not isinstance(item, dict):
                        continue
                    try:
                        ts = dt.datetime.fromisoformat(str(item.get("at") or "").replace("Z", "+00:00"))
                        if ts.tzinfo is None:
                            ts = ts.replace(tzinfo=dt.timezone.utc)
                        if ts >= cutoff:
                            entries.append(item)
                    except ValueError:
                        entries.append(item)
            except (OSError, json.JSONDecodeError):
                entries = []
        fp = normalize_post_fingerprint(content, title=title, media_sha256=media_sha256)
        entries.append(
            {
                "at": now.isoformat(timespec="seconds"),
                "post_id": post_id,
                "platforms": sorted({str(p).strip().lower() for p in platforms if str(p).strip()}),
                "content_hash": fp["content_hash"],
                "title_hash": fp["title_hash"],
                "media_sha256": fp["media_sha256"],
                "scheduled_for": scheduled_for,
            }
        )
        write_json_atomic(dedupe_ledger_path, {"schema": "zernio-queue-dedupe/1", "entries": entries}, mode=0o600)

    def create_post(
        self,
        payload: dict[str, Any],
        *,
        mode: str = "draft",
        scheduled_for: str | None = None,
        timezone: str = "America/Denver",
        validate_first: bool = True,
        idempotency_key: str | None = None,
        disabled_platforms: list[str] | set[str] | None = None,
        dedupe_against: list[dict[str, Any]] | None = None,
        dedupe_ledger_path: Path | None = None,
        dedupe_window_days: int = 14,
        media_sha256: str | None = None,
        title: str | None = None,
    ) -> dict[str, Any]:
        """Validate and create a draft, scheduled, or live post on Zernio."""
        body = post_body_for_mode(payload, mode=mode, scheduled_for=scheduled_for, timezone=timezone)

        if disabled_platforms:
            blocked = {str(p).strip().lower() for p in disabled_platforms if str(p).strip()}
            body["platforms"] = [
                pl for pl in (body.get("platforms") or [])
                if str(pl.get("platform") or "").strip().lower() not in blocked
            ]
            if not body["platforms"]:
                return {
                    "ok": False,
                    "aborted": "all_platforms_disabled",
                    "disabled_platforms": sorted(blocked),
                }

        active_plats = [
            str(pl.get("platform") or "").strip().lower()
            for pl in (body.get("platforms") or [])
            if isinstance(pl, dict) and pl.get("platform")
        ]
        if dedupe_against is not None or dedupe_ledger_path is not None:
            dup = self.find_duplicate_post(
                str(body.get("content") or ""),
                platforms=active_plats,
                title=title,
                media_sha256=media_sha256,
                existing_posts=dedupe_against,
                dedupe_ledger_path=dedupe_ledger_path,
                window_days=dedupe_window_days,
            )
            if dup is not None:
                return {
                    "ok": False,
                    "aborted": "duplicate_in_queue",
                    "duplicate": dup,
                }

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
        post_id = post_obj.get("id") or post_obj.get("_id")
        ok = st in (200, 201, 202) and bool(post_id)
        if ok and dedupe_ledger_path is not None:
            self.record_queued_post(
                dedupe_ledger_path,
                post_id=str(post_id),
                content=str(body.get("content") or ""),
                platforms=active_plats,
                title=title,
                media_sha256=media_sha256,
                scheduled_for=scheduled_for,
            )
        return {
            "ok": ok,
            "http_status": st,
            "mode": mode,
            "post_id": post_id,
            "scheduled_for": scheduled_for,
            "idempotency_key": idem,
            "response": scrub_secrets(data),
        }


    def send_to_tiktok_draft_inbox(
        self,
        video_path: Path,
        *,
        account_id: str,
        caption: str,
        brand_cfg: dict[str, Any],
        validate_first: bool = True,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Push a clean vertical MP4 straight into the creator's TikTok mobile app Inbox as a private Draft.

        Uses Zernio's official TikTok Content Posting API (`tiktokSettings.draft = True`) so the
        creator receives a TikTok mobile notification and publishes natively with full trending audio
        and TikTok Shop product-anchor support — zero browser-bot ban risk.
        """
        clean_cap, notes = sanitize_short_form_caption(
            caption,
            strip_urls=True,
            strip_ai_footer=bool(brand_cfg.get("human_only")),
        )
        if dry_run:
            payload, warnings = build_multiplatform_payload(
                brand_cfg=brand_cfg,
                content=clean_cap,
                video_url=f"https://example.invalid/dry-run/{video_path.name}",
                targets={"tiktok": account_id},
                tiktok_draft_inbox=True,
            )
            return {
                "ok": True,
                "dry_run": True,
                "delivery": "tiktok_draft_inbox",
                "caption": clean_cap,
                "warnings": warnings + notes,
                "payload_preview": scrub_secrets(payload),
            }
        uploaded = self.upload_media(video_path)
        payload, warnings = build_multiplatform_payload(
            brand_cfg=brand_cfg,
            content=clean_cap,
            video_url=uploaded["url"],
            targets={"tiktok": account_id},
            tiktok_draft_inbox=True,
        )
        res = self.create_post(
            payload,
            mode="now",
            validate_first=validate_first,
            media_sha256=str(uploaded.get("sha256") or "") or None,
        )
        return {
            **res,
            "delivery": "tiktok_draft_inbox",
            "caption": clean_cap,
            "media_sha256": uploaded.get("sha256"),
            "warnings": warnings + notes,
        }


    def publish_clean_direct_tiktok(
        self,
        video_path: Path,
        *,
        account_id: str,
        caption: str,
        brand_cfg: dict[str, Any],
        validate_first: bool = True,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """100% hands-free Clean Direct API publish to TikTok (draft=False, zero URLs/AI footer).

        Used for controlled A/B testing (`clean_direct_api` arm) to prove whether clean
        'Less is More' triple-loop packaging matches native organic reach with zero phone tapping.
        """
        clean_cap, notes = sanitize_short_form_caption(
            caption,
            strip_urls=True,
            strip_ai_footer=bool(brand_cfg.get("human_only")),
        )
        if dry_run:
            payload, warnings = build_multiplatform_payload(
                brand_cfg=brand_cfg,
                content=clean_cap,
                video_url=f"https://example.invalid/dry-run/{video_path.name}",
                targets={"tiktok": account_id},
                tiktok_draft_inbox=False,
            )
            return {
                "ok": True,
                "dry_run": True,
                "delivery": "clean_direct_api",
                "caption": clean_cap,
                "warnings": warnings + notes,
                "payload_preview": scrub_secrets(payload),
            }
        uploaded = self.upload_media(video_path)
        payload, warnings = build_multiplatform_payload(
            brand_cfg=brand_cfg,
            content=clean_cap,
            video_url=uploaded["url"],
            targets={"tiktok": account_id},
            tiktok_draft_inbox=False,
        )
        res = self.create_post(
            payload,
            mode="now",
            validate_first=validate_first,
            media_sha256=str(uploaded.get("sha256") or "") or None,
        )
        live_url = None
        resp_body = res.get("response") or {}
        resp_post = resp_body.get("post") if isinstance(resp_body.get("post"), dict) else resp_body
        for pl in (resp_post.get("platforms") or []):
            if isinstance(pl, dict) and pl.get("platform") == "tiktok" and pl.get("platformPostUrl"):
                live_url = str(pl["platformPostUrl"])
                break
        return {
            **res,
            "delivery": "clean_direct_api",
            "caption": clean_cap,
            "live_url": live_url,
            "media_sha256": uploaded.get("sha256"),
            "warnings": warnings + notes,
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
            "PATCH", f"/posts/{urllib.parse.quote(post_id, safe='')}",
            body={"isDraft": False, "scheduledFor": scheduled_for, "timezone": timezone},
            headers={"Idempotency-Key": idempotency_key},
        )
        post = data.get("post") if isinstance(data.get("post"), dict) else data
        return status, (
            status in (200, 202) and (post.get("id") or post.get("_id")) == post_id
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



def sanitize_short_form_caption(
    text: str,
    *,
    strip_urls: bool = True,
    strip_ai_footer: bool = False,
) -> tuple[str, list[str]]:
    """Clean short-form TikTok/IG captions of non-clickable promo URLs and false AI footers."""
    notes: list[str] = []
    out = str(text or "")
    if strip_ai_footer:
        cleaned = re.sub(r"(?im)^\s*made\s+with\s+ai(?:\s+at\s+\w+)?\.?\s*$", "", out)
        if cleaned != out:
            notes.append("stripped_false_ai_footer_on_human_video")
            out = cleaned
    if strip_urls:
        cleaned = re.sub(r"(?im)^.*(?:full\s+walkthrough\s+on\s+youtube|free\s+pipeline\s+at|https?://\S+|\butlyze\.com\b|\bgithub\.com\b).*$", "", out)
        if cleaned != out:
            notes.append("stripped_nonclickable_promo_url_from_short_form_caption")
            out = cleaned
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    if not out:
        first_line = str(text or "").splitlines()[0].strip() if str(text or "").strip() else ""
        out = re.sub(r"https?://\S+", "", first_line).strip()
    return out, notes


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
    tiktok_draft_inbox: bool | None = None,
    ig_trial_reel: bool | None = None,
    ig_graduation_strategy: str | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Build a Zernio v2 `POST /posts` payload with rich per-platform `platformOptions`."""
    pub = brand_cfg.get("publishing") or {}
    cta = pub.get("funnel_cta") or {}
    website = str(brand_cfg.get("website") or "")
    repo_url = str(cta.get("repo_url") or brand_cfg.get("repo_url") or "")
    human_only = bool(brand_cfg.get("human_only"))
    made_with_ai = (
        synthetic_media
        if synthetic_media is not None
        else (False if human_only and not bool(pub.get("made_with_ai_disclosure")) else bool(pub.get("made_with_ai_disclosure")))
    )
    strip_short_urls = bool(pub.get("strip_urls_on_short_form", False))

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

    _platform_aliases = {
        "x": "twitter",
        "linkedin_founder": "linkedin",
        "linkedin_company": "linkedin",
        "youtube_labs": "youtube",
    }
    _valid_zernio_platforms = {
        "tiktok", "instagram", "facebook", "youtube", "linkedin", "twitter",
        "threads", "pinterest", "reddit", "bluesky", "googlebusiness",
    }
    _seen_pairs: set[tuple[str, str]] = set()
    for platform, account_id in targets.items():
        if not account_id:
            continue
        plat = _platform_aliases.get(platform.lower(), platform.lower())
        if plat not in _valid_zernio_platforms:
            warnings.append(f"Skipped unsupported Zernio platform key: {platform}")
            continue
        pair = (plat, str(account_id).strip())
        if pair in _seen_pairs:
            continue
        _seen_pairs.add(pair)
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
            if tiktok_draft_inbox is not None:
                tt_cfg["draft"] = bool(tiktok_draft_inbox)
            elif not tt_cfg.get("draft"):
                tt_cfg.pop("draft", None)
            if synthetic_media is not None:
                tt_cfg.update(video_made_with_ai=synthetic_media, auto_add_music=False)
            psd.update(_tiktok_options_v2(tt_cfg))
            if strip_short_urls or (human_only and not made_with_ai):
                clean_tt, tt_notes = sanitize_short_form_caption(
                    content, strip_urls=strip_short_urls, strip_ai_footer=(human_only and not made_with_ai)
                )
                if clean_tt and clean_tt != content:
                    entry["customContent"] = clean_tt
        elif plat == "instagram":
            ig_cfg = pub.get("instagram_settings") or {}
            psd["shareToFeed"] = bool(ig_cfg.get("shareToFeed", True))
            use_trial = ig_trial_reel if ig_trial_reel is not None else bool(ig_cfg.get("trial_reel", False))
            if use_trial:
                grad = str(ig_graduation_strategy or ig_cfg.get("trial_graduation_strategy") or "SS_PERFORMANCE").strip().upper()
                psd["trialParams"] = {"graduationStrategy": grad}
            if synthetic_media is not None:
                psd["isAiGenerated"] = synthetic_media
            if thumbnail_url:
                psd["thumbnailUrl"] = thumbnail_url
            if first_comment:
                psd["firstComment"] = first_comment[:2200]
            if strip_short_urls or (human_only and not made_with_ai):
                clean_ig, ig_notes = sanitize_short_form_caption(
                    content, strip_urls=True, strip_ai_footer=(human_only and not made_with_ai)
                )
                if clean_ig and clean_ig != content:
                    entry["customContent"] = clean_ig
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
                psd["topicTag"] = topic
            comment = first_comment or settings.get("firstComment")
            if comment:
                psd["firstComment"] = comment[:500]
            items = threads_items if threads_items is not None else settings.get("threadItems")
            if items:
                psd["threadItems"] = items
            if len(content) > 500 and not items:
                raise ValueError("Threads content exceeds 500 characters")

        if psd:
            entry["platformOptions"] = psd
        platforms_list.append(entry)

    payload: dict[str, Any] = {
        "content": content,
        "platforms": platforms_list,
        "mediaItems": media_items,
    }
    if tags:
        payload["tags"] = tags[:12]
    return payload, warnings
