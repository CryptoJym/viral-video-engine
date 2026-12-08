"""Portable macOS Apple Photos video ingest adapter (non-destructive).

Features:
- Strictly read-only `Photos.sqlite` scanning (`ZKIND = 1`, non-trashed, non-hidden)
  with dynamic album-asset join-table discovery across macOS Photos DB versions.
- Primary intake: videos inside `Recent Recordings` album PLUS newly synced recent
  videos within `lookback_days` (default: 7) that are NOT in `Already Audited Recordings`
  and NOT in excluded personal albums (e.g., `Family`, `Private`, `Personal`).
- Automatically adds newly discovered phone videos into `Recent Recordings` for
  visibility (skipped cleanly in `--dry-run`).
- On-demand iCloud download & local export via `osxphotos` / `uv run --with osxphotos`
  (`--download-missing`) with clean AppleScript `export ... with using originals` fallback.
- Dual deduplication by Apple Photos UUID + SHA-256 in `state/processed.json`.
- Zero-deletion guarantee: NEVER issues AppleScript `delete` on any photo, video,
  or album. After successful processing, safely adds the item to
  `Already Audited Recordings` so it is excluded from all future intake runs.
- Gracefully degrades on non-macOS systems or machines without a Photos library.
"""

from __future__ import annotations

import datetime as dt
import fnmatch
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from pipeline.adapters.local_cap import DEFAULT_VIDEO_EXTENSIONS, ffprobe_media, sha256_file
from pipeline.config import resolve_path

CORE_DATA_EPOCH = dt.datetime(2001, 1, 1, tzinfo=dt.timezone.utc)
DEFAULT_LIBRARY_PATH = "~/Pictures/Photos Library.photoslibrary"
DEFAULT_INTAKE_ALBUM = "Recent Recordings"
DEFAULT_AUDITED_ALBUM = "Already Audited Recordings"
DEFAULT_APPROVED_ALBUM = "Approved for TikTok"
DEFAULT_EXCLUDE_ALBUMS = (
    "Family",
    "Private",
    "Personal",
    "Ready to Post - TikTok",
    "Vetting Rejected - Not for Social",
    "Needs Review - Social",
    "Internal Ops",
    "Diagnostics",
)
DEFAULT_LOOKBACK_DAYS = 7
DEFAULT_MIN_DURATION_SEC = 20.0

_JOIN_TABLE_RE = re.compile(r"^Z_\d+ASSETS$")
_ALBUM_COL_RE = re.compile(r"^Z_\d+ALBUMS$")
_ASSET_COL_RE = re.compile(r"^Z_\d+ASSETS$")


def _core_data_to_utc(raw_ts: Any) -> dt.datetime | None:
    if raw_ts is None:
        return None
    try:
        val = float(raw_ts)
    except (TypeError, ValueError):
        return None
    if val <= 0:
        return None
    return CORE_DATA_EPOCH + dt.timedelta(seconds=val)


def _photos_config(brand_cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    ingest = (brand_cfg or {}).get("ingest") or {}
    cfg = dict(ingest.get("apple_photos") or {})

    env_enabled = os.environ.get("APPLE_PHOTOS_ENABLED", "").strip().lower()
    if env_enabled in ("0", "false", "no", "off"):
        enabled = False
    elif env_enabled in ("1", "true", "yes", "on"):
        enabled = True
    else:
        enabled = bool(cfg.get("enabled", False))

    library_raw = (
        os.environ.get("APPLE_PHOTOS_LIBRARY", "").strip()
        or str(cfg.get("library_path") or DEFAULT_LIBRARY_PATH)
    )
    intake_album = (
        os.environ.get("APPLE_PHOTOS_INTAKE_ALBUM", "").strip()
        or str(cfg.get("intake_album") or DEFAULT_INTAKE_ALBUM)
    )
    audited_album = (
        os.environ.get("APPLE_PHOTOS_AUDITED_ALBUM", "").strip()
        or str(cfg.get("audited_album") or DEFAULT_AUDITED_ALBUM)
    )

    lookback_raw = os.environ.get("APPLE_PHOTOS_LOOKBACK_DAYS", "").strip()
    try:
        lookback_days = int(lookback_raw) if lookback_raw else int(cfg.get("lookback_days", DEFAULT_LOOKBACK_DAYS))
    except ValueError:
        lookback_days = DEFAULT_LOOKBACK_DAYS

    exclude_env = os.environ.get("APPLE_PHOTOS_EXCLUDE_ALBUMS", "").strip()
    if exclude_env:
        exclude_albums = [item.strip() for item in exclude_env.split(",") if item.strip()]
    else:
        exclude_albums = [str(a).strip() for a in (cfg.get("exclude_albums") or DEFAULT_EXCLUDE_ALBUMS) if str(a).strip()]

    try:
        min_duration_sec = float(cfg.get("min_duration_sec", DEFAULT_MIN_DURATION_SEC))
    except (TypeError, ValueError):
        min_duration_sec = DEFAULT_MIN_DURATION_SEC

    return {
        "enabled": enabled,
        "library_path": resolve_path(library_raw),
        "intake_album": intake_album,
        "audited_album": audited_album,
        "approved_album": str(
            os.environ.get("APPLE_PHOTOS_APPROVED_ALBUM", "").strip()
            or cfg.get("approved_album")
            or DEFAULT_APPROVED_ALBUM
        ),
        "lookback_days": max(1, lookback_days),
        "exclude_albums": exclude_albums,
        "min_duration_sec": max(0.0, min_duration_sec),
        "auto_add_discovered_to_intake": bool(cfg.get("auto_add_discovered_to_intake", True)),
        "prefer_osxphotos": bool(cfg.get("prefer_osxphotos", True)),
        "skip_patterns": list(ingest.get("skip_patterns") or []),
        "skip_sponsored_filenames": [s.upper() for s in (ingest.get("skip_sponsored_filenames") or [])],
    }


def _discover_album_join_table(cur: sqlite3.Cursor) -> tuple[str, str, str] | None:
    """Dynamically locate the `Z_<N>ASSETS` album-to-asset join table across macOS versions."""
    tables = [
        row[0]
        for row in cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'Z_%ASSETS'"
        ).fetchall()
    ]
    for tbl in sorted(tables):
        if not _JOIN_TABLE_RE.match(tbl):
            continue
        cols = [row[1] for row in cur.execute(f'PRAGMA table_info("{tbl}")').fetchall()]
        album_col = next((c for c in cols if _ALBUM_COL_RE.match(c)), None)
        asset_col = next((c for c in cols if _ASSET_COL_RE.match(c)), None)
        if album_col and asset_col:
            return tbl, album_col, asset_col
    return None


def _open_photos_db_readonly(db_path: Path) -> tuple[sqlite3.Connection, tempfile.TemporaryDirectory[str] | None]:
    """Open `Photos.sqlite` strictly read-only, falling back to a temp snapshot if WAL-locked."""
    uri = f"file:{db_path.as_posix()}?mode=ro"
    try:
        con = sqlite3.connect(uri, uri=True, timeout=5.0)
        con.row_factory = sqlite3.Row
        con.execute("SELECT 1 FROM ZASSET LIMIT 1").fetchone()
        return con, None
    except sqlite3.OperationalError:
        tmpdir = tempfile.TemporaryDirectory(prefix="vve-photos-ro-")
        tmp_db = Path(tmpdir.name) / "Photos.sqlite"
        shutil.copy2(db_path, tmp_db)
        for suffix in ("-wal", "-shm"):
            sidecar = Path(str(db_path) + suffix)
            if sidecar.is_file():
                try:
                    shutil.copy2(sidecar, Path(str(tmp_db) + suffix))
                except OSError:
                    pass
        con = sqlite3.connect(f"file:{tmp_db.as_posix()}?mode=ro", uri=True, timeout=5.0)
        con.row_factory = sqlite3.Row
        return con, tmpdir


def _run_osascript(script: str, argv: list[str] | None = None, *, timeout: int = 120) -> tuple[int, str, str]:
    osascript_bin = shutil.which("osascript")
    if not osascript_bin:
        return 127, "", "osascript binary not available"
    cmd = [osascript_bin, "-e", script]
    if argv:
        cmd.extend(argv)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except subprocess.TimeoutExpired:
        return 124, "", f"osascript timed out after {timeout}s"


def _media_item_id(uuid: str) -> str:
    clean = uuid.strip()
    if "/" in clean:
        return clean
    return f"{clean}/L0/001"


def ensure_photos_albums(
    intake_album: str = DEFAULT_INTAKE_ALBUM,
    audited_album: str = DEFAULT_AUDITED_ALBUM,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Idempotently ensure both non-destructive Photos albums exist (zero deletion)."""
    if sys.platform != "darwin":
        return {"ok": False, "skipped": True, "reason": "non_macos"}
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "albums": [intake_album, audited_album],
            "note": "Dry run never mutates Apple Photos albums.",
        }

    script = """
on run argv
  set results to {}
  tell application "Photos"
    repeat with albumName in argv
      set aName to (albumName as text)
      if not (exists album aName) then
        make new album named aName
        set end of results to (aName & ":created")
      else
        set end of results to (aName & ":exists")
      end if
    end repeat
  end tell
  set AppleScript's text item delimiters to ","
  return results as text
end run
""".strip()
    rc, out, err = _run_osascript(script, [intake_album, audited_album], timeout=60)
    statuses = [part.strip() for part in out.split(",") if part.strip()] if out else []
    return {
        "ok": rc == 0,
        "statuses": statuses,
        "error": err if rc != 0 else None,
    }


def add_assets_to_album(
    uuids: list[str],
    album_name: str,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Non-destructively add media items (by UUID) to an Apple Photos album.

    NEVER calls `delete` on any media item or album.
    """
    clean_uuids = [u.strip() for u in uuids if u and u.strip()]
    if not clean_uuids:
        return {"ok": True, "album": album_name, "added": [], "dry_run": dry_run}
    if sys.platform != "darwin":
        return {"ok": False, "album": album_name, "added": [], "error": "non_macos"}
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "album": album_name,
            "planned_uuids": clean_uuids,
            "added": [],
        }

    script = """
on run argv
  set targetAlbumName to item 1 of argv
  set addedIds to {}
  set failedIds to {}
  tell application "Photos"
    if not (exists album targetAlbumName) then
      make new album named targetAlbumName
    end if
    set targetAlbum to album targetAlbumName
    repeat with idx from 2 to (count of argv)
      set rawId to item idx of argv
      try
        set itemObj to media item id rawId
        add {itemObj} to targetAlbum
        set end of addedIds to rawId
      on error
        set end of failedIds to rawId
      end try
    end repeat
  end tell
  set AppleScript's text item delimiters to ","
  return "ADDED:" & (addedIds as text) & "|FAILED:" & (failedIds as text)
end run
""".strip()
    media_ids = [_media_item_id(u) for u in clean_uuids]
    rc, out, err = _run_osascript(script, [album_name, *media_ids], timeout=120)
    added: list[str] = []
    failed: list[str] = []
    if rc == 0 and "ADDED:" in out:
        added_part, _, failed_part = out.partition("|FAILED:")
        added_raw = added_part.replace("ADDED:", "", 1).strip()
        failed_raw = failed_part.strip()
        if added_raw:
            added = [x.strip().split("/", 1)[0] for x in added_raw.split(",") if x.strip()]
        if failed_raw:
            failed = [x.strip().split("/", 1)[0] for x in failed_raw.split(",") if x.strip()]
    return {
        "ok": rc == 0 and not failed,
        "album": album_name,
        "added": added,
        "failed": failed,
        "error": err if rc != 0 else None,
    }


def _find_local_original(library_path: Path, uuid: str, stored_filename: str | None) -> Path | None:
    """Return local original file path inside `<library>/originals/` if downloaded on disk."""
    if not uuid:
        return None
    bucket = uuid[0].upper()
    originals_bucket = library_path / "originals" / bucket
    if not originals_bucket.is_dir():
        return None
    if stored_filename:
        direct = originals_bucket / stored_filename
        if direct.is_file() and direct.stat().st_size > 0:
            return direct
    for ext in DEFAULT_VIDEO_EXTENSIONS:
        for candidate in (originals_bucket / f"{uuid}{ext}", originals_bucket / f"{uuid}{ext.upper()}"):
            if candidate.is_file() and candidate.stat().st_size > 0:
                return candidate
    return None


def scan_apple_photos(
    brand_cfg: dict[str, Any] | None = None,
    *,
    ledger: Any = None,
    dry_run: bool = False,
    max_items: int = 20,
) -> dict[str, Any]:
    """Read-only `Photos.sqlite` video discovery for `Recent Recordings` + recent synced videos."""
    cfg = _photos_config(brand_cfg)
    brand_id = str((brand_cfg or {}).get("brand_id") or "")

    if not cfg["enabled"]:
        return {
            "enabled": False,
            "available": False,
            "reason": "disabled_in_config",
            "assets": [],
            "skipped": [],
            "count": 0,
        }

    if sys.platform != "darwin":
        return {
            "enabled": True,
            "available": False,
            "reason": "non_macos_host",
            "assets": [],
            "skipped": [],
            "count": 0,
        }

    library_path: Path = cfg["library_path"]
    db_path = library_path / "database" / "Photos.sqlite"
    if not db_path.is_file():
        return {
            "enabled": True,
            "available": False,
            "reason": f"photos_db_not_found:{db_path.name}",
            "assets": [],
            "skipped": [],
            "count": 0,
        }

    intake_album = cfg["intake_album"]
    audited_album = cfg["audited_album"]
    approved_album = cfg["approved_album"]
    exclude_lower = {a.lower() for a in cfg["exclude_albums"]} | {a.lower() for a in DEFAULT_EXCLUDE_ALBUMS}
    lookback_days = cfg["lookback_days"]
    min_dur = cfg["min_duration_sec"]
    cutoff_utc = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=lookback_days)

    con: sqlite3.Connection | None = None
    tmpdir: tempfile.TemporaryDirectory[str] | None = None
    try:
        con, tmpdir = _open_photos_db_readonly(db_path)
        cur = con.cursor()

        # 1. Read non-trashed album catalog (both user ZKIND=2 and shared ZKIND=1505)
        album_rows = cur.execute(
            """
            SELECT Z_PK, ZTITLE, ZKIND
            FROM ZGENERICALBUM
            WHERE ZTITLE IS NOT NULL AND COALESCE(ZTRASHEDSTATE, 0) = 0
            """
        ).fetchall()
        album_id_to_title: dict[int, str] = {}
        intake_album_ids: set[int] = set()
        audited_album_ids: set[int] = set()
        approved_album_ids: set[int] = set()
        excluded_album_ids: dict[int, str] = {}

        for row in album_rows:
            pk = int(row["Z_PK"])
            title = str(row["ZTITLE"]).strip()
            album_id_to_title[pk] = title
            low = title.lower()
            if low == intake_album.lower():
                intake_album_ids.add(pk)
            if low == audited_album.lower():
                audited_album_ids.add(pk)
            if low == approved_album.lower():
                approved_album_ids.add(pk)
            if low in exclude_lower:
                excluded_album_ids[pk] = title

        # 2. Map asset Z_PK -> set of album Z_PKs dynamically
        asset_to_albums: dict[int, set[int]] = {}
        join_info = _discover_album_join_table(cur)
        if join_info:
            join_tbl, album_col, asset_col = join_info
            for a_pk, alb_pk in cur.execute(f'SELECT "{asset_col}", "{album_col}" FROM "{join_tbl}"').fetchall():
                if a_pk is None or alb_pk is None:
                    continue
                asset_to_albums.setdefault(int(a_pk), set()).add(int(alb_pk))

        # 3. Query non-trashed, non-hidden videos (ZKIND = 1)
        video_rows = cur.execute(
            """
            SELECT
                a.Z_PK,
                a.ZUUID,
                a.ZFILENAME,
                aa.ZORIGINALFILENAME,
                aa.ZORIGINALFILESIZE,
                a.ZDATECREATED,
                a.ZADDEDDATE,
                a.ZDURATION,
                a.ZWIDTH,
                a.ZHEIGHT
            FROM ZASSET a
            LEFT JOIN ZADDITIONALASSETATTRIBUTES aa ON aa.ZASSET = a.Z_PK
            WHERE a.ZKIND = 1
              AND COALESCE(a.ZTRASHEDSTATE, 0) = 0
              AND COALESCE(a.ZHIDDEN, 0) = 0
            ORDER BY COALESCE(a.ZDATECREATED, a.ZADDEDDATE, 0) DESC
            """
        ).fetchall()

        total_videos = len(video_rows)
        in_intake_total = 0
        in_audited_total = 0
        candidates: list[dict[str, Any]] = []
        skipped: list[dict[str, str]] = []
        newly_discovered_for_intake: list[str] = []

        for row in video_rows:
            pk = int(row["Z_PK"])
            uuid = str(row["ZUUID"] or "").strip()
            if not uuid:
                continue
            member_album_ids = asset_to_albums.get(pk, set())
            album_names = sorted({album_id_to_title[aid] for aid in member_album_ids if aid in album_id_to_title})
            in_intake = bool(member_album_ids & intake_album_ids)
            in_audited = bool(member_album_ids & audited_album_ids)
            in_approved = bool(member_album_ids & approved_album_ids)
            excluded_hits = [excluded_album_ids[aid] for aid in member_album_ids if aid in excluded_album_ids]

            if in_intake:
                in_intake_total += 1
            if in_audited:
                in_audited_total += 1

            orig_name = str(row["ZORIGINALFILENAME"] or row["ZFILENAME"] or f"{uuid}.mov")
            stored_name = str(row["ZFILENAME"] or "")
            created_dt = _core_data_to_utc(row["ZDATECREATED"])
            added_dt = _core_data_to_utc(row["ZADDEDDATE"])
            ref_dt = created_dt or added_dt
            is_recent = bool(
                (created_dt and created_dt >= cutoff_utc) or (added_dt and added_dt >= cutoff_utc)
            )

            # Only consider items in `Approved for TikTok`, `Recent Recordings`, or within lookback window
            if not in_approved and not in_intake and not is_recent:
                continue

            if in_audited:
                skipped.append({"uuid": uuid, "filename": orig_name, "reason": "already_audited_album"})
                continue

            if excluded_hits and not in_approved:
                skipped.append(
                    {
                        "uuid": uuid,
                        "filename": orig_name,
                        "reason": f"excluded_personal_album:{','.join(sorted(set(excluded_hits)))}",
                    }
                )
                continue

            if ledger is not None and hasattr(ledger, "has_uuid"):
                if ledger.has_uuid(uuid, brand_id=brand_id or None):
                    skipped.append({"uuid": uuid, "filename": orig_name, "reason": "already_in_processed_ledger"})
                    continue

            upper_name = orig_name.upper()
            if any(marker in upper_name for marker in cfg["skip_sponsored_filenames"]):
                skipped.append({"uuid": uuid, "filename": orig_name, "reason": "sponsored_filename_guard"})
                continue

            if any(fnmatch.fnmatch(orig_name, pat) for pat in cfg["skip_patterns"]):
                skipped.append({"uuid": uuid, "filename": orig_name, "reason": "skip_pattern"})
                continue

            duration_sec = round(float(row["ZDURATION"] or 0.0), 3)
            if duration_sec < min_dur:
                skipped.append(
                    {"uuid": uuid, "filename": orig_name, "reason": f"below_min_duration:{duration_sec}s"}
                )
                continue

            local_orig = _find_local_original(library_path, uuid, stored_name)
            needs_intake_add = (not in_intake) and is_recent
            if needs_intake_add:
                newly_discovered_for_intake.append(uuid)

            mtime = ref_dt.timestamp() if ref_dt else 0.0
            candidates.append(
                {
                    "source_kind": "apple_photos",
                    "source_origin": "apple_photos",
                    "apple_photos_uuid": uuid,
                    "media_item_id": _media_item_id(uuid),
                    "name": Path(orig_name).stem,
                    "original_filename": orig_name,
                    "stored_filename": stored_name,
                    "root_path": str(library_path),
                    "primary_video": str(local_orig) if local_orig else f"apple-photos://{uuid}",
                    "local_original_exists": local_orig is not None,
                    "needs_icloud_download": local_orig is None,
                    "camera_video": None,
                    "mic_audio": None,
                    "sha256": f"apple-photos-uuid:{uuid}",
                    "mtime": mtime,
                    "created_at": created_dt.isoformat(timespec="seconds") if created_dt else None,
                    "added_at": added_dt.isoformat(timespec="seconds") if added_dt else None,
                    "size_bytes": int(row["ZORIGINALFILESIZE"] or 0),
                    "duration_sec": duration_sec,
                    "width": int(row["ZWIDTH"]) if row["ZWIDTH"] else None,
                    "height": int(row["ZHEIGHT"]) if row["ZHEIGHT"] else None,
                    "fps": None,
                    "in_intake_album": in_intake,
                "in_approved_album": in_approved,
                    "needs_intake_album_add": needs_intake_add,
                    "albums": album_names,
                    "segments": [],
                    "click_cues": [],
                    "notes": [
                        "in_recent_recordings_album" if in_intake else f"discovered_within_{lookback_days}d",
                        "local_original_ready" if local_orig else "icloud_download_required",
                    ],
                }
            )

        # Prioritize explicit `Recent Recordings` entries first, then newest by timestamp
        candidates.sort(key=lambda item: (0 if item["in_intake_album"] else 1, -float(item["mtime"] or 0.0)))

        intake_sync: dict[str, Any] = {
            "auto_add_enabled": cfg["auto_add_discovered_to_intake"],
            "newly_discovered_count": len(newly_discovered_for_intake),
            "added": [],
            "dry_run": dry_run,
        }
        if newly_discovered_for_intake and cfg["auto_add_discovered_to_intake"]:
            intake_sync = {
                "auto_add_enabled": True,
                "newly_discovered_count": len(newly_discovered_for_intake),
                **add_assets_to_album(newly_discovered_for_intake[:max_items], intake_album, dry_run=dry_run),
            }

        return {
            "enabled": True,
            "available": True,
            "dry_run": dry_run,
            "library_name": library_path.name,
            "intake_album": intake_album,
            "audited_album": audited_album,
            "intake_album_exists": bool(intake_album_ids),
            "audited_album_exists": bool(audited_album_ids),
            "lookback_days": lookback_days,
            "exclude_albums": cfg["exclude_albums"],
            "total_non_trashed_videos": total_videos,
            "in_intake_album_count": in_intake_total,
            "in_audited_album_count": in_audited_total,
            "intake_album_sync": intake_sync,
            "assets": candidates[:max_items],
            "skipped": skipped,
            "count": min(len(candidates), max_items),
        }
    except Exception as exc:
        return {
            "enabled": True,
            "available": False,
            "reason": f"photos_scan_error:{type(exc).__name__}:{str(exc)[:180]}",
            "assets": [],
            "skipped": [],
            "count": 0,
        }
    finally:
        if con is not None:
            con.close()
        if tmpdir is not None:
            tmpdir.cleanup()


def _find_exported_video(dest_dir: Path, before_files: set[Path]) -> Path | None:
    new_videos = [
        p
        for p in dest_dir.rglob("*")
        if p.is_file()
        and p.suffix.lower() in DEFAULT_VIDEO_EXTENSIONS
        and p.stat().st_size > 0
        and p.resolve() not in before_files
    ]
    if new_videos:
        new_videos.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return new_videos[0]
    existing_videos = [
        p
        for p in dest_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in DEFAULT_VIDEO_EXTENSIONS and p.stat().st_size > 0
    ]
    if existing_videos:
        existing_videos.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return existing_videos[0]
    return None


def _export_via_osxphotos(uuid: str, library_path: Path, dest_dir: Path, *, timeout: int = 600) -> tuple[bool, Path | None, str]:
    osxphotos_bin = shutil.which("osxphotos")
    uv_bin = shutil.which("uv")
    if osxphotos_bin:
        cmd_prefix = [osxphotos_bin]
    elif uv_bin:
        cmd_prefix = [uv_bin, "run", "--with", "osxphotos", "osxphotos"]
    else:
        return False, None, "neither osxphotos nor uv found on PATH"

    before = {p.resolve() for p in dest_dir.rglob("*") if p.is_file()}
    cmd = [
        *cmd_prefix,
        "export",
        str(dest_dir),
        "--library",
        str(library_path),
        "--uuid",
        uuid,
        "--download-missing",
        "--update",
        "--skip-live",
        "--skip-raw",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return False, None, f"osxphotos export timed out after {timeout}s"

    exported = _find_exported_video(dest_dir, before)
    if proc.returncode == 0 and exported is not None:
        return True, exported, "osxphotos_download_missing"
    err = (proc.stderr or proc.stdout or f"exit={proc.returncode}").strip()[:240]
    return False, exported, err


def _export_via_applescript(uuid: str, dest_dir: Path, *, timeout: int = 600) -> tuple[bool, Path | None, str]:
    before = {p.resolve() for p in dest_dir.rglob("*") if p.is_file()}
    script = """
on run argv
  set rawId to item 1 of argv
  set outFolder to POSIX file (item 2 of argv)
  tell application "Photos"
    set itemObj to media item id rawId
    export {itemObj} to outFolder with using originals
  end tell
  return "OK"
end run
""".strip()
    rc, _out, err = _run_osascript(script, [_media_item_id(uuid), str(dest_dir)], timeout=timeout)
    exported = _find_exported_video(dest_dir, before)
    if rc == 0 and exported is not None:
        return True, exported, "applescript_export_originals"
    return False, exported, err or f"applescript export exit={rc}"


def export_photos_asset(
    asset: dict[str, Any],
    dest_dir: Path,
    brand_cfg: dict[str, Any] | None = None,
    *,
    dry_run: bool = False,
    probe: bool = True,
) -> dict[str, Any]:
    """Download/export a single Apple Photos video on demand (with iCloud pull + fallback).

    Never downloads or mutates anything when `dry_run=True`.
    """
    cfg = _photos_config(brand_cfg)
    uuid = str(asset.get("apple_photos_uuid") or "").strip()
    if not uuid:
        return {"ok": False, "error": "missing_apple_photos_uuid"}

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "apple_photos_uuid": uuid,
            "needs_icloud_download": bool(asset.get("needs_icloud_download", True)),
            "method": "dry_run_skipped",
        }

    dest_dir.mkdir(parents=True, exist_ok=True)
    exported_path: Path | None = None
    method = ""
    attempts: list[dict[str, str]] = []

    # 1. Fast path: local original already downloaded inside Photos library
    local_orig = _find_local_original(cfg["library_path"], uuid, asset.get("stored_filename"))
    if local_orig is not None:
        safe_name = Path(str(asset.get("original_filename") or local_orig.name)).name
        dst_copy = dest_dir / f"{uuid[:8]}-{safe_name}"
        if not dst_copy.exists():
            shutil.copy2(local_orig, dst_copy)
        exported_path = dst_copy
        method = "local_library_original"

    # 2. Primary iCloud download path: `uv run --with osxphotos osxphotos export --download-missing`
    if exported_path is None and cfg["prefer_osxphotos"]:
        ok_osx, path_osx, detail_osx = _export_via_osxphotos(uuid, cfg["library_path"], dest_dir)
        attempts.append({"backend": "osxphotos", "ok": str(ok_osx), "detail": detail_osx})
        if ok_osx and path_osx is not None:
            exported_path = path_osx
            method = detail_osx

    # 3. Clean AppleScript `export ... with using originals` fallback
    if exported_path is None:
        ok_as, path_as, detail_as = _export_via_applescript(uuid, dest_dir)
        attempts.append({"backend": "applescript", "ok": str(ok_as), "detail": detail_as})
        if ok_as and path_as is not None:
            exported_path = path_as
            method = detail_as

    if exported_path is None or not exported_path.is_file():
        return {
            "ok": False,
            "apple_photos_uuid": uuid,
            "error": "export_failed_all_backends",
            "attempts": attempts,
        }

    file_sha = sha256_file(exported_path, quick_bytes=1 << 20)
    probe_info = ffprobe_media(exported_path) if probe else {}

    updated = dict(asset)
    updated["primary_video"] = str(exported_path)
    updated["sha256"] = file_sha
    updated["size_bytes"] = exported_path.stat().st_size
    updated["local_original_exists"] = True
    updated["needs_icloud_download"] = False
    if probe_info.get("duration_sec"):
        updated["duration_sec"] = probe_info["duration_sec"]
    if probe_info.get("width"):
        updated["width"] = probe_info["width"]
    if probe_info.get("height"):
        updated["height"] = probe_info["height"]
    if probe_info.get("fps"):
        updated["fps"] = probe_info["fps"]

    return {
        "ok": True,
        "apple_photos_uuid": uuid,
        "method": method,
        "exported_path": str(exported_path),
        "sha256": file_sha,
        "attempts": attempts,
        "asset": updated,
    }


def mark_asset_audited(
    uuid: str,
    brand_cfg: dict[str, Any] | None = None,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Mark an Apple Photos video as audited by adding it to `Already Audited Recordings`.

    Non-destructive by construction: macOS Photos AppleScript provides additive
    `add` without a safe album-remove verb (and `delete` is NEVER called). Adding
    the item to `Already Audited Recordings` + recording its UUID/SHA-256 in
    `state/processed.json` guarantees it is excluded from all future runs without
    risking deletion of any original media.
    """
    cfg = _photos_config(brand_cfg)
    audited_album = cfg["audited_album"]
    intake_album = cfg["intake_album"]
    res = add_assets_to_album([uuid], audited_album, dry_run=dry_run)
    return {
        **res,
        "apple_photos_uuid": uuid,
        "intake_album": intake_album,
        "audited_album": audited_album,
        "transition_mode": "non_destructive_add_to_audited_and_exclude",
    }


def check_apple_photos_status(brand_cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Read-only readiness check for `run_daily.py --doctor`."""
    cfg = _photos_config(brand_cfg)
    library_path: Path = cfg["library_path"]
    db_path = library_path / "database" / "Photos.sqlite"
    status: dict[str, Any] = {
        "enabled": cfg["enabled"],
        "platform": sys.platform,
        "osascript_available": bool(shutil.which("osascript")),
        "uv_available": bool(shutil.which("uv")),
        "osxphotos_direct_available": bool(shutil.which("osxphotos")),
        "library_exists": library_path.is_dir(),
        "db_exists": db_path.is_file(),
        "intake_album": cfg["intake_album"],
        "audited_album": cfg["audited_album"],
        "lookback_days": cfg["lookback_days"],
        "exclude_albums": cfg["exclude_albums"],
        "intake_album_exists": False,
        "audited_album_exists": False,
        "non_trashed_videos": 0,
    }
    if sys.platform == "darwin" and db_path.is_file():
        scan = scan_apple_photos(brand_cfg, dry_run=True, max_items=5)
        status["db_readable"] = bool(scan.get("available"))
        status["intake_album_exists"] = bool(scan.get("intake_album_exists"))
        status["audited_album_exists"] = bool(scan.get("audited_album_exists"))
        status["non_trashed_videos"] = int(scan.get("total_non_trashed_videos") or 0)
        status["candidate_videos_ready"] = int(scan.get("count") or 0)
        if not scan.get("available"):
            status["reason"] = scan.get("reason")
    else:
        status["db_readable"] = False
    return status


def tag_asset_album(
    apple_photos_uuid: str,
    album_name: str,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Non-destructively add an Apple Photos video to a named album (e.g. Vetting Rejected / Needs Review)."""
    clean_uuid = str(apple_photos_uuid or "").strip()
    clean_album = str(album_name or "").strip()
    if not clean_uuid or not clean_album:
        return {"ok": False, "error": "missing_uuid_or_album"}
    if dry_run:
        return {"ok": True, "dry_run": True, "album": clean_album, "apple_photos_uuid": clean_uuid}
    res = add_assets_to_album([clean_uuid], clean_album, dry_run=False)
    return {**res, "apple_photos_uuid": clean_uuid}
