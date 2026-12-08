"""Pluggable cloud ingest (Google Drive multi-remote + Dropbox) and SHA-256 ledger.

Supports:
- Google Drive via `rclone` (multiple comma-separated remotes with expired OAuth detection)
- Dropbox via `rclone` OR direct scoped Dropbox HTTP API v2 (with OAuth refresh token flow)
- Atomic SHA-256 idempotency ledger (`state/processed.json`) so re-runs never duplicate edits/posts
- Optional Apify TikTok comment-miner for creator Comment-Reply spotlight slots
"""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from pipeline.adapters.local_cap import DEFAULT_VIDEO_EXTENSIONS, sha256_file
from pipeline.config import get_state_dir, scrub_secrets, write_json_atomic


class ProcessedLedger:
    """Persistent SHA-256 idempotency ledger stored in `state/processed.json`."""

    def __init__(self, ledger_path: Path | None = None) -> None:
        self.path = ledger_path or (get_state_dir() / "processed.json")
        self._data: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {"version": 1, "entries": {}}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("entries"), dict):
                return raw
        except (OSError, json.JSONDecodeError):
            pass
        return {"version": 1, "entries": {}}

    def has_sha(self, sha256_hex: str, *, brand_id: str | None = None) -> bool:
        entry = self._data["entries"].get(sha256_hex)
        if not entry:
            return False
        if brand_id and entry.get("brand_id") and entry.get("brand_id") != brand_id:
            return False
        return True

    def has_uuid(self, apple_photos_uuid: str, *, brand_id: str | None = None) -> bool:
        target = (apple_photos_uuid or "").strip()
        if not target:
            return False
        for entry in (self._data.get("entries") or {}).values():
            if not isinstance(entry, dict):
                continue
            if brand_id and entry.get("brand_id") and entry.get("brand_id") != brand_id:
                continue
            if entry.get("apple_photos_uuid") == target or entry.get("remote_id") == target:
                return True
        return False

    def has_asset(
        self,
        *,
        sha256_hex: str = "",
        apple_photos_uuid: str = "",
        brand_id: str | None = None,
    ) -> bool:
        if apple_photos_uuid and self.has_uuid(apple_photos_uuid, brand_id=brand_id):
            return True
        if sha256_hex and self.has_sha(sha256_hex, brand_id=brand_id):
            return True
        return False

    def record(
        self,
        sha256_hex: str,
        *,
        brand_id: str,
        source_uri: str,
        run_id: str,
        remote_id: str | None = None,
        apple_photos_uuid: str | None = None,
        source_origin: str | None = None,
    ) -> None:
        key = sha256_hex or (f"apple-photos-uuid:{apple_photos_uuid}" if apple_photos_uuid else "")
        if not key:
            return
        self._data["entries"][key] = {
            "brand_id": brand_id,
            "source_uri": source_uri,
            "remote_id": remote_id or apple_photos_uuid,
            "apple_photos_uuid": apple_photos_uuid,
            "source_origin": source_origin,
            "run_id": run_id,
            "processed_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        }
        write_json_atomic(self.path, self._data)

    def remove_run(self, run_id: str) -> int:
        entries = self._data.get("entries") or {}
        to_delete = [k for k, v in entries.items() if isinstance(v, dict) and v.get("run_id") == run_id]
        for key in to_delete:
            del entries[key]
        if to_delete:
            write_json_atomic(self.path, self._data)
        return len(to_delete)

    def count(self) -> int:
        return len(self._data.get("entries") or {})


def _rclone_env() -> dict[str, str]:
    env = dict(os.environ)
    custom_cfg = os.environ.get("RCLONE_CONFIG", "").strip()
    if custom_cfg:
        env["RCLONE_CONFIG"] = str(Path(custom_cfg).expanduser())
    return env


def _run_rclone(args: list[str], *, timeout: int = 120) -> tuple[int, str, str]:
    rclone_bin = shutil.which("rclone")
    if not rclone_bin:
        return 127, "", "rclone binary not installed on PATH"
    try:
        proc = subprocess.run(
            [rclone_bin, *args],
            env=_rclone_env(),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired:
        return 124, "", f"rclone timed out after {timeout}s"


def sync_rclone_remote(
    remote_spec: str,
    staging_dir: Path,
    *,
    extensions: tuple[str, ...] = DEFAULT_VIDEO_EXTENSIONS,
    skip_sponsored: list[str] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Sync video files from an `rclone` remote (Google Drive or Dropbox) into local staging."""
    staging_dir.mkdir(parents=True, exist_ok=True)
    rc, stdout, stderr = _run_rclone(["lsjson", remote_spec, "--files-only", "--no-modtime"], timeout=60)
    if rc != 0:
        err_low = stderr.lower()
        remediation = ""
        if "invalid_grant" in err_low or "token expired" in err_low:
            remote_name = remote_spec.split(":", 1)[0]
            remediation = (
                f"OAuth refresh token expired for `{remote_name}:`. "
                f"Run `rclone config reconnect {remote_name}:` (and ensure OAuth consent screen is in Production)."
            )
        return {
            "remote": remote_spec,
            "ok": False,
            "error": stderr.strip()[:300] or f"rclone exited with code {rc}",
            "remediation": remediation,
            "downloaded": [],
        }

    try:
        items = json.loads(stdout or "[]")
    except json.JSONDecodeError:
        items = []

    sponsored_markers = [s.upper() for s in (skip_sponsored or [])]
    matched: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict) or item.get("IsDir"):
            continue
        name = str(item.get("Name") or "")
        if not any(name.lower().endswith(ext) for ext in extensions):
            continue
        if any(m in name.upper() for m in sponsored_markers):
            continue
        matched.append(item)

    downloaded: list[dict[str, Any]] = []
    if dry_run:
        return {
            "remote": remote_spec,
            "ok": True,
            "dry_run": True,
            "matched_count": len(matched),
            "downloaded": [m.get("Name") for m in matched[:20]],
        }

    for item in matched:
        rel_path = str(item.get("Path") or item.get("Name"))
        src = f"{remote_spec.rstrip('/')}/{rel_path}" if ":" in remote_spec else f"{remote_spec}:{rel_path}"
        dst_file = staging_dir / Path(rel_path).name
        if not dst_file.exists():
            c_rc, _c_out, c_err = _run_rclone(["copyto", src, str(dst_file)], timeout=300)
            if c_rc != 0:
                downloaded.append({"file": rel_path, "ok": False, "error": c_err.strip()[:200]})
                continue
        downloaded.append(
            {
                "file": str(dst_file),
                "remote_id": item.get("ID"),
                "sha256": sha256_file(dst_file, quick_bytes=1 << 20),
                "ok": True,
            }
        )

    return {
        "remote": remote_spec,
        "ok": True,
        "matched_count": len(matched),
        "downloaded": downloaded,
    }


def _dropbox_access_token() -> str:
    token = os.environ.get("DROPBOX_ACCESS_TOKEN", "").strip()
    if token:
        return token
    refresh = os.environ.get("DROPBOX_REFRESH_TOKEN", "").strip()
    app_key = os.environ.get("DROPBOX_APP_KEY", "").strip()
    app_secret = os.environ.get("DROPBOX_APP_SECRET", "").strip()
    if not (refresh and app_key and app_secret):
        return ""
    body = urllib.parse.urlencode(
        {
            "grant_type": "refresh_token",
            "refresh_token": refresh,
            "client_id": app_key,
            "client_secret": app_secret,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://api.dropboxapi.com/oauth2/token",
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
        return str(payload.get("access_token") or "")


def sync_dropbox_direct(
    folder_path: str,
    staging_dir: Path,
    *,
    extensions: tuple[str, ...] = DEFAULT_VIDEO_EXTENSIONS,
    skip_sponsored: list[str] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Pull raw videos from Dropbox via direct HTTP API v2 when a scoped token is configured."""
    try:
        token = _dropbox_access_token()
    except Exception as exc:
        return {"provider": "dropbox_api", "ok": False, "error": f"token_refresh_failed: {exc}", "downloaded": []}

    if not token:
        return {
            "provider": "dropbox_api",
            "ok": False,
            "error": "No DROPBOX_RCLONE_REMOTE or DROPBOX_ACCESS_TOKEN/REFRESH_TOKEN configured.",
            "downloaded": [],
        }

    staging_dir.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(
        "https://api.dropboxapi.com/2/files/list_folder",
        data=json.dumps({"path": folder_path, "recursive": False}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            listing = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return {"provider": "dropbox_api", "ok": False, "error": f"HTTP {exc.code}", "downloaded": []}
    except Exception as exc:
        return {"provider": "dropbox_api", "ok": False, "error": str(exc)[:200], "downloaded": []}

    sponsored_markers = [s.upper() for s in (skip_sponsored or [])]
    entries = [
        e
        for e in (listing.get("entries") or [])
        if e.get(".tag") == "file"
        and any(str(e.get("name") or "").lower().endswith(ext) for ext in extensions)
        and not any(m in str(e.get("name") or "").upper() for m in sponsored_markers)
    ]

    if dry_run:
        return {
            "provider": "dropbox_api",
            "ok": True,
            "dry_run": True,
            "matched_count": len(entries),
            "downloaded": [e.get("name") for e in entries[:20]],
        }

    downloaded: list[dict[str, Any]] = []
    for entry in entries:
        path_lower = str(entry.get("path_lower") or entry.get("path_display"))
        dst_file = staging_dir / str(entry.get("name"))
        if not dst_file.exists():
            dl_req = urllib.request.Request(
                "https://content.dropboxapi.com/2/files/download",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Dropbox-API-Arg": json.dumps({"path": path_lower}),
                },
                method="POST",
            )
            with urllib.request.urlopen(dl_req, timeout=300) as resp, dst_file.open("wb") as out:
                shutil.copyfileobj(resp, out)
        downloaded.append(
            {
                "file": str(dst_file),
                "remote_id": entry.get("id"),
                "sha256": sha256_file(dst_file, quick_bytes=1 << 20),
                "ok": True,
            }
        )

    return {
        "provider": "dropbox_api",
        "ok": True,
        "matched_count": len(entries),
        "downloaded": downloaded,
    }


def sync_cloud_sources(
    brand_cfg: dict[str, Any],
    staging_dir: Path,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Run all configured cloud ingest adapters (Google Drive multi-remote + Dropbox)."""
    ingest = brand_cfg.get("ingest") or {}
    extensions = tuple(ext.lower() for ext in (ingest.get("extensions") or DEFAULT_VIDEO_EXTENSIONS))
    skip_sponsored = list(ingest.get("skip_sponsored_filenames") or [])
    reports: list[dict[str, Any]] = []

    # 1. Google Drive multi-remote via rclone
    remotes: list[str] = list(ingest.get("google_drive_remotes") or [])
    env_key = ingest.get("google_drive_remotes_env") or "GDRIVE_RCLONE_REMOTES"
    env_remotes = [r.strip() for r in os.environ.get(env_key, "").split(",") if r.strip()]
    for r in env_remotes:
        if r not in remotes:
            remotes.append(r)

    for remote in remotes:
        reports.append(
            sync_rclone_remote(
                remote,
                staging_dir / "gdrive",
                extensions=extensions,
                skip_sponsored=skip_sponsored,
                dry_run=dry_run,
            )
        )

    # 2. Dropbox via rclone remote OR scoped Dropbox API
    dbx_env_key = ingest.get("dropbox_remote_env") or "DROPBOX_RCLONE_REMOTE"
    dbx_remote = (os.environ.get(dbx_env_key, "").strip() or str(ingest.get("dropbox_remote") or "").strip())
    if dbx_remote:
        reports.append(
            sync_rclone_remote(
                dbx_remote,
                staging_dir / "dropbox",
                extensions=extensions,
                skip_sponsored=skip_sponsored,
                dry_run=dry_run,
            )
        )
    elif os.environ.get("DROPBOX_ACCESS_TOKEN") or os.environ.get("DROPBOX_REFRESH_TOKEN"):
        dbx_folder = os.environ.get("DROPBOX_SOURCE_FOLDER") or str(ingest.get("dropbox_folder") or "/Raw-Intake")
        reports.append(
            sync_dropbox_direct(
                dbx_folder,
                staging_dir / "dropbox",
                extensions=extensions,
                skip_sponsored=skip_sponsored,
                dry_run=dry_run,
            )
        )

    return {
        "configured_sources": len(reports),
        "reports": scrub_secrets(reports),
    }


def mine_apify_comments(brand_cfg: dict[str, Any], *, dry_run: bool = False) -> list[dict[str, str]]:
    """Fetch high-signal viewer question comments via Apify for Comment-Reply spotlight clips."""
    miner = brand_cfg.get("apify_comment_miner") or {}
    if not miner.get("enabled"):
        return []
    token_env = str(miner.get("token_env") or "APIFY_TOKEN")
    token = os.environ.get(token_env, "").strip()
    handle = str(miner.get("profile_handle") or brand_cfg.get("handle") or "").lstrip("@")
    triggers = [t.lower() for t in (miner.get("question_triggers") or ["?"])]
    excludes = [t.lower() for t in (miner.get("exclude_toxic_terms") or [])]

    def _load_local_questions() -> list[dict[str, str]]:
        repo_root = Path(__file__).resolve().parent.parent.parent
        candidates = [miner.get("local_questions_file"), miner.get("fallback_questions_file")]
        for raw_rel in candidates:
            if not raw_rel:
                continue
            qpath = Path(str(raw_rel)).expanduser()
            if not qpath.is_absolute():
                qpath = repo_root / qpath
            if not qpath.is_file():
                continue
            rows: list[dict[str, str]] = []
            try:
                if qpath.suffix.lower() == ".json":
                    parsed = json.loads(qpath.read_text(encoding="utf-8"))
                    for item in parsed if isinstance(parsed, list) else []:
                        if isinstance(item, str) and item.strip():
                            rows.append({"author": "@viewer_question", "text": item.strip(), "source": f"local_file:{qpath.name}"})
                        elif isinstance(item, dict) and str(item.get("text") or "").strip():
                            rows.append({
                                "author": str(item.get("author") or "@viewer_question"),
                                "text": str(item["text"]).strip(),
                                "source": f"local_file:{qpath.name}",
                            })
                else:
                    for line in qpath.read_text(encoding="utf-8").splitlines():
                        s = line.strip()
                        if not s or s.startswith("#"):
                            continue
                        author = "@viewer_question"
                        text = s
                        if s.startswith("@") and ":" in s[:40]:
                            a_part, t_part = s.split(":", 1)
                            if a_part.strip() and t_part.strip():
                                author = a_part.strip()
                                text = t_part.strip()
                        rows.append({"author": author, "text": text, "source": f"local_file:{qpath.name}"})
            except (OSError, json.JSONDecodeError):
                continue
            if rows:
                return rows[:15]
        return []

    if dry_run or not token or not handle:
        local_qs = _load_local_questions()
        if local_qs:
            return local_qs
        return [
            {
                "author": "@viewer_question",
                "text": f"Wait how do you actually pull this off every day @{handle or 'creator'}?",
                "source": "dry_run_placeholder" if dry_run else "no_apify_token",
            }
        ]

    actor = str(miner.get("actor_id") or "clockworks/tiktok-comments-scraper").replace("/", "~")
    max_comments = int(miner.get("max_comments") or 50)
    url = f"https://api.apify.com/v2/acts/{urllib.parse.quote(actor)}/run-sync-get-dataset-items?token={urllib.parse.quote(token)}"
    payload = {
        "postURLs": [f"https://www.tiktok.com/@{handle}"],
        "commentsPerPost": max_comments,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            items = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return []

    questions: list[dict[str, str]] = []
    for item in items if isinstance(items, list) else []:
        text = str(item.get("text") or "").strip()
        low = text.lower()
        if not text or len(text) < 10 or len(text) > 160:
            continue
        if any(bad in low for bad in excludes):
            continue
        if any(tr in low for tr in triggers):
            questions.append(
                {
                    "author": "@" + str(item.get("uniqueId") or item.get("author") or "viewer").lstrip("@"),
                    "text": text,
                    "likes": str(item.get("diggCount") or 0),
                    "source": "apify_live",
                }
            )
    questions.sort(key=lambda q: int(q.get("likes") or 0), reverse=True)
    return questions[:15]
