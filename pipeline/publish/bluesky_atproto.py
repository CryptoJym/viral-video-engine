"""Direct Bluesky AT Protocol Video Publisher (`app.bsky.video.uploadVideo`).

Supports features beyond Zernio's 60s/50MB Bluesky cap:
- Native video uploads up to 10 minutes (600s) and 300 MB via `video.bsky.app`
- Native WebVTT (`.vtt`) caption blobs (`<= 20,000` bytes) attached to `app.bsky.embed.video.captions`
- Explicit `aspectRatio` preservation (16:9, 9:16, 1:1, 4:5)
- 2-post rich-card thread (`<= 300` graphemes each):
  - Post 1: Native video + inline clickable domain rich-text facets
  - Reply 1: Clickable external rich card pointing to flagship YouTube video + repo + website
- 1-step rollback `delete_record(uri)` via `com.atproto.repo.deleteRecord`
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from pipeline.config import scrub_secrets

MAX_VIDEO_DURATION_SEC = 600.0
MAX_VIDEO_SIZE_BYTES = 300 * 1024 * 1024
MAX_VTT_BYTES = 20_000
MAX_GRAPHEMES = 300

_URL_FACET_RE = re.compile(r"https?://[^\s)\]>]+")
_TAG_FACET_RE = re.compile(r"(?<!\w)#([A-Za-z0-9_]+)")


def enforce_grapheme_limit(text: str, limit: int = MAX_GRAPHEMES) -> str:
    """Truncate text cleanly to fit Bluesky's 300-grapheme / 3000-byte limit."""
    out = text.strip()
    if len(out) > limit:
        out = out[: limit - 1].rstrip() + "…"
    while len(out.encode("utf-8")) > 3000 and len(out) > 1:
        out = out[:-2].rstrip() + "…"
    return out


def build_richtext_facets(text: str) -> list[dict[str, Any]]:
    """Compute UTF-8 byte-offset ATProto rich-text facets for URLs and hashtags."""
    facets: list[dict[str, Any]] = []
    for match in _URL_FACET_RE.finditer(text):
        uri = match.group(0).rstrip(".,;:")
        byte_start = len(text[: match.start()].encode("utf-8"))
        byte_end = byte_start + len(uri.encode("utf-8"))
        facets.append(
            {
                "index": {"byteStart": byte_start, "byteEnd": byte_end},
                "features": [{"$type": "app.bsky.richtext.facet#link", "uri": uri}],
            }
        )
    for match in _TAG_FACET_RE.finditer(text):
        byte_start = len(text[: match.start()].encode("utf-8"))
        byte_end = len(text[: match.end()].encode("utf-8"))
        facets.append(
            {
                "index": {"byteStart": byte_start, "byteEnd": byte_end},
                "features": [{"$type": "app.bsky.richtext.facet#tag", "tag": match.group(1)}],
            }
        )
    return facets


class BlueskyAtprotoPublisher:
    """Zero-dependency direct ATProto video + WebVTT + 2-post thread client."""

    def __init__(
        self,
        handle: str | None = None,
        app_password: str | None = None,
        *,
        pds_url: str | None = None,
    ) -> None:
        self.handle = (handle or os.environ.get("BLUESKY_HANDLE", "")).strip()
        self.app_password = (app_password or os.environ.get("BLUESKY_APP_PASSWORD", "")).strip()
        self.pds_url = (pds_url or os.environ.get("BLUESKY_PDS_URL") or "https://bsky.social").rstrip("/")
        self._did: str = ""
        self._access_jwt: str = ""

    def is_configured(self) -> bool:
        return bool(self.handle and self.app_password)

    def _xrpc(
        self,
        base_url: str,
        method: str,
        nsid: str,
        *,
        params: dict[str, str] | None = None,
        json_body: Any = None,
        raw_bytes: bytes | None = None,
        content_type: str | None = None,
        bearer: str | None = None,
        timeout: int = 120,
    ) -> tuple[int, dict[str, Any]]:
        url = f"{base_url.rstrip('/')}/xrpc/{nsid}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers: dict[str, str] = {"User-Agent": "viral-video-engine-atproto/0.1"}
        if bearer:
            headers["Authorization"] = f"Bearer {bearer}"
        data: bytes | None = None
        if json_body is not None:
            data = json.dumps(json_body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif raw_bytes is not None:
            data = raw_bytes
            headers["Content-Type"] = content_type or "application/octet-stream"

        req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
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

    def create_session(self) -> dict[str, Any]:
        if not self.is_configured():
            raise RuntimeError("BLUESKY_HANDLE and BLUESKY_APP_PASSWORD must be set in .env")
        st, data = self._xrpc(
            self.pds_url,
            "POST",
            "com.atproto.server.createSession",
            json_body={"identifier": self.handle, "password": self.app_password},
        )
        if st != 200 or not data.get("accessJwt") or not data.get("did"):
            raise RuntimeError(f"Bluesky createSession failed ({st}): {json.dumps(scrub_secrets(data))}")
        self._did = str(data["did"])
        self._access_jwt = str(data["accessJwt"])
        return {"did": self._did, "handle": data.get("handle")}

    def _get_video_service_token(self) -> str:
        st, data = self._xrpc(
            self.pds_url,
            "GET",
            "com.atproto.server.getServiceAuth",
            params={
                "aud": "did:web:video.bsky.app",
                "lxm": "com.atproto.repo.uploadBlob",
                "exp": str(int(time.time()) + 30 * 60),
            },
            bearer=self._access_jwt,
        )
        if st != 200 or not data.get("token"):
            raise RuntimeError(f"Bluesky getServiceAuth failed ({st}): {json.dumps(scrub_secrets(data))}")
        return str(data["token"])

    def upload_video(self, video_path: Path, *, duration_sec: float | None = None) -> dict[str, Any]:
        """Upload MP4 video (<=10 min, <=300 MB) to `video.bsky.app` and poll until ready."""
        if not video_path.is_file():
            raise FileNotFoundError(f"Video not found: {video_path}")
        size = video_path.stat().st_size
        if size > MAX_VIDEO_SIZE_BYTES:
            raise ValueError(f"Bluesky video size {size} exceeds 300 MB ATProto limit")
        if duration_sec is not None and duration_sec > MAX_VIDEO_DURATION_SEC:
            raise ValueError(f"Bluesky video duration {duration_sec}s exceeds 600s ATProto limit")

        if not self._access_jwt:
            self.create_session()
        service_token = self._get_video_service_token()

        st, job = self._xrpc(
            "https://video.bsky.app",
            "POST",
            "app.bsky.video.uploadVideo",
            params={"did": self._did, "name": video_path.name},
            raw_bytes=video_path.read_bytes(),
            content_type="video/mp4",
            bearer=service_token,
            timeout=600,
        )
        if st not in (200, 201, 409):
            raise RuntimeError(f"Bluesky uploadVideo failed ({st}): {json.dumps(scrub_secrets(job))}")

        job_status = job.get("jobStatus") if isinstance(job.get("jobStatus"), dict) else job
        job_id = job_status.get("jobId")
        if job_status.get("blob"):
            return job_status["blob"]
        if not job_id:
            raise RuntimeError(f"Bluesky uploadVideo returned no jobId: {json.dumps(scrub_secrets(job))}")

        deadline = time.time() + 300
        while time.time() < deadline:
            st_p, polled = self._xrpc(
                "https://video.bsky.app",
                "GET",
                "app.bsky.video.getJobStatus",
                params={"jobId": str(job_id)},
                bearer=service_token,
            )
            js = polled.get("jobStatus") if isinstance(polled.get("jobStatus"), dict) else polled
            state = str(js.get("state") or "")
            if state == "JOB_STATE_COMPLETED" or js.get("blob"):
                return js["blob"]
            if state == "JOB_STATE_FAILED":
                raise RuntimeError(f"Bluesky video processing failed: {js.get('error') or js.get('message')}")
            time.sleep(3)
        raise TimeoutError(f"Timed out waiting for Bluesky video job {job_id}")

    def upload_vtt_caption(self, vtt_path: Path, *, lang: str = "en") -> dict[str, Any]:
        """Upload a WebVTT (`.vtt`) caption blob (`<= 20,000` bytes) via `uploadBlob`."""
        if not vtt_path.is_file():
            raise FileNotFoundError(f"WebVTT file not found: {vtt_path}")
        raw = vtt_path.read_bytes()
        if len(raw) > MAX_VTT_BYTES:
            raise ValueError(f"Bluesky VTT file ({len(raw)} bytes) exceeds 20,000-byte ATProto cap")
        if not self._access_jwt:
            self.create_session()
        st, data = self._xrpc(
            self.pds_url,
            "POST",
            "com.atproto.repo.uploadBlob",
            raw_bytes=raw,
            content_type="text/vtt",
            bearer=self._access_jwt,
        )
        if st != 200 or not data.get("blob"):
            raise RuntimeError(f"Bluesky uploadBlob (.vtt) failed ({st}): {json.dumps(scrub_secrets(data))}")
        return {"lang": lang, "file": data["blob"]}

    def build_thread_plan(
        self,
        *,
        post_1_text: str,
        reply_1_text: str,
        alt_text: str,
        width: int,
        height: int,
        flagship_youtube_url: str | None = None,
        flagship_title: str = "Full YouTube Walkthrough",
        flagship_description: str = "Watch the full build with chapters, subtitles, and open-source repo.",
    ) -> dict[str, Any]:
        """Build validated 2-post ATProto thread payloads (safe for dry-run inspection)."""
        p1 = enforce_grapheme_limit(post_1_text)
        p2 = enforce_grapheme_limit(reply_1_text)
        return {
            "post_1": {
                "text": p1,
                "graphemes": len(p1),
                "facets": build_richtext_facets(p1),
                "alt": alt_text[:1000],
                "aspectRatio": {"width": int(width), "height": int(height)},
            },
            "reply_1": {
                "text": p2,
                "graphemes": len(p2),
                "facets": build_richtext_facets(p2),
                "external_card": (
                    {
                        "$type": "app.bsky.embed.external",
                        "external": {
                            "uri": flagship_youtube_url,
                            "title": flagship_title[:120],
                            "description": flagship_description[:240],
                        },
                    }
                    if flagship_youtube_url
                    else None
                ),
            },
        }

    def publish_video_thread(
        self,
        *,
        video_path: Path,
        post_1_text: str,
        reply_1_text: str,
        alt_text: str,
        width: int = 1080,
        height: int = 1920,
        duration_sec: float | None = None,
        vtt_path: Path | None = None,
        flagship_youtube_url: str | None = None,
        flagship_title: str = "Full YouTube Walkthrough",
        flagship_description: str = "Watch the full build with chapters and open-source templates.",
    ) -> dict[str, Any]:
        """Upload video + optional `.vtt` captions and publish a 2-post rich-card thread."""
        if not self._access_jwt:
            self.create_session()
        plan = self.build_thread_plan(
            post_1_text=post_1_text,
            reply_1_text=reply_1_text,
            alt_text=alt_text,
            width=width,
            height=height,
            flagship_youtube_url=flagship_youtube_url,
            flagship_title=flagship_title,
            flagship_description=flagship_description,
        )
        video_blob = self.upload_video(video_path, duration_sec=duration_sec)
        captions = [self.upload_vtt_caption(vtt_path)] if (vtt_path and vtt_path.is_file()) else []

        now_iso = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        embed: dict[str, Any] = {
            "$type": "app.bsky.embed.video",
            "video": video_blob,
            "alt": plan["post_1"]["alt"],
            "aspectRatio": plan["post_1"]["aspectRatio"],
        }
        if captions:
            embed["captions"] = captions

        rec_1: dict[str, Any] = {
            "$type": "app.bsky.feed.post",
            "text": plan["post_1"]["text"],
            "createdAt": now_iso,
            "embed": embed,
        }
        if plan["post_1"]["facets"]:
            rec_1["facets"] = plan["post_1"]["facets"]

        st1, res1 = self._xrpc(
            self.pds_url,
            "POST",
            "com.atproto.repo.createRecord",
            json_body={"repo": self._did, "collection": "app.bsky.feed.post", "record": rec_1},
            bearer=self._access_jwt,
        )
        if st1 != 200 or not res1.get("uri"):
            raise RuntimeError(f"Bluesky Post 1 createRecord failed ({st1}): {json.dumps(scrub_secrets(res1))}")

        root_ref = {"uri": res1["uri"], "cid": res1["cid"]}
        rec_2: dict[str, Any] = {
            "$type": "app.bsky.feed.post",
            "text": plan["reply_1"]["text"],
            "createdAt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "reply": {"root": root_ref, "parent": root_ref},
        }
        if plan["reply_1"]["facets"]:
            rec_2["facets"] = plan["reply_1"]["facets"]
        if plan["reply_1"]["external_card"]:
            rec_2["embed"] = plan["reply_1"]["external_card"]

        st2, res2 = self._xrpc(
            self.pds_url,
            "POST",
            "com.atproto.repo.createRecord",
            json_body={"repo": self._did, "collection": "app.bsky.feed.post", "record": rec_2},
            bearer=self._access_jwt,
        )
        return {
            "ok": st1 == 200 and st2 == 200,
            "post_1": res1,
            "reply_1": res2,
            "captions_attached": bool(captions),
        }

    def delete_record(self, at_uri: str) -> dict[str, Any]:
        """One-step rollback: delete a published Bluesky post by `at://did/collection/rkey`."""
        if not self._access_jwt:
            self.create_session()
        parts = at_uri.removeprefix("at://").split("/")
        if len(parts) < 3:
            raise ValueError(f"Invalid AT URI: {at_uri}")
        repo, collection, rkey = parts[0], parts[1], parts[2]
        st, data = self._xrpc(
            self.pds_url,
            "POST",
            "com.atproto.repo.deleteRecord",
            json_body={"repo": repo, "collection": collection, "rkey": rkey},
            bearer=self._access_jwt,
        )
        return {"ok": st == 200, "uri": at_uri, "http_status": st, "response": scrub_secrets(data)}
