#!/usr/bin/env python3
"""Viral Video Engine — Daily Portable CLI Entrypoint.

Examples:
  python3 pipeline/run_daily.py --doctor
  python3 pipeline/run_daily.py --brand utlyze-receipts --dry-run
  python3 pipeline/run_daily.py --brand camille-momtok --dry-run
  python3 pipeline/run_daily.py --brand utlyze-receipts --flagship-youtube --draft
  python3 pipeline/run_daily.py --undo <run-id>
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.adapters.apple_photos import (  # noqa: E402
    check_apple_photos_status,
    export_photos_asset,
    mark_asset_audited,
    scan_apple_photos,
    tag_asset_album,
)
from pipeline.adapters.cloud_sync import ProcessedLedger, mine_apify_comments, sync_cloud_sources  # noqa: E402
from pipeline.adapters.local_cap import concat_cap_segments, ffprobe_media, scan_local_and_cap  # noqa: E402
from pipeline.atomize import (  # noqa: E402
    atomize_into_daily_five,
    build_scheduled_iso_times,
    load_trend_brief,
    resolve_edit_passes,
)
from pipeline.broll.router import check_broll_providers, route_broll  # noqa: E402
from pipeline.config import (  # noqa: E402
    get_runs_dir,
    list_brands,
    get_state_dir,
    load_brand_config,
    load_dotenv,
    resolve_path,
    scrub_secrets,
    write_json_atomic,
)
from pipeline.publish.bluesky_atproto import BlueskyAtprotoPublisher  # noqa: E402
from pipeline.publish.zernio_client import ZernioClient, build_multiplatform_payload  # noqa: E402
from pipeline.edit_loops import export_native_handpost_pack, render_and_refine_vertical_clip, write_loop_roi_sidecar  # noqa: E402
from pipeline.redact import apply_video_redaction, audit_privacy  # noqa: E402
from pipeline.transcribe_and_cut import (  # noqa: E402
    apply_edl_and_loudnorm,
    detect_available_transcribe_backends,
    detect_and_filter_mistakes,
    transcribe_media,
)
from pipeline.vetting import (  # noqa: E402
    VettingLedger,
    validate_rendered_clip_for_publish,
    vet_video_intent,
    vetting_config,
)
from pipeline.ab_experiment import evaluate_clean_direct_autopost_gate, register_entry as register_ab_entry, resolve_autopost_experiment_file  # noqa: E402
from pipeline.youtube_longform import build_flagship_package  # noqa: E402


def _cmd_version(cmd: list[str], *, cwd: Path | None = None) -> str | None:
    try:
        proc = subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True, timeout=10, check=False)
        out = [line.strip() for line in (proc.stdout or proc.stderr).splitlines() if line.strip()]
        return out[0] if proc.returncode == 0 and out else None
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None


def _remotion_version() -> str | None:
    pkg_json = REPO_ROOT / "node_modules" / "remotion" / "package.json"
    if pkg_json.is_file():
        try:
            return str(json.loads(pkg_json.read_text(encoding="utf-8")).get("version") or "")
        except (OSError, json.JSONDecodeError):
            return None
    return None


def run_doctor(brand_id: str | None = None) -> int:
    """Inspect local binaries, render toolchains, brands, and optional provider keys."""
    load_dotenv()
    hf_local = REPO_ROOT / "node_modules" / ".bin" / "hyperframes"
    remotion_local = REPO_ROOT / "node_modules" / ".bin" / "remotion"
    tsc_local = REPO_ROOT / "node_modules" / ".bin" / "tsc"

    core_checks = {
        "python3": sys.version.split()[0],
        "ffmpeg": _cmd_version(["ffmpeg", "-version"]),
        "ffprobe": _cmd_version(["ffprobe", "-version"]),
        "node": _cmd_version(["node", "--version"]),
        "npm": _cmd_version(["npm", "--version"]),
        "hyperframes_local": _cmd_version([str(hf_local), "--version"]) if hf_local.exists() else None,
        "remotion_local": _remotion_version() if remotion_local.exists() else None,
        "tsc_local": _cmd_version([str(tsc_local), "--version"]) if tsc_local.exists() else None,
        "rclone": _cmd_version(["rclone", "--version"]),
        "uv": _cmd_version(["uv", "--version"]),
    }

    brands = list_brands()
    brand_checks: dict[str, Any] = {}
    targets = [brand_id] if brand_id else brands
    first_brand_cfg: dict[str, Any] | None = None
    for b in targets:
        try:
            cfg = load_brand_config(b)
            if first_brand_cfg is None or b == "utlyze-receipts":
                first_brand_cfg = cfg
            hf_tpl = resolve_path(cfg.get("hyperframes_template") or "")
            brand_checks[b] = {
                "ok": True,
                "display_name": cfg.get("display_name"),
                "daily_target_count": cfg.get("daily_target_count"),
                "broll_mode": (cfg.get("broll") or {}).get("mode"),
                "privacy_mandatory": bool((cfg.get("privacy_redaction") or {}).get("mandatory")),
                "hyperframes_template_exists": (hf_tpl / "index.html").is_file(),
                "apple_photos_enabled": bool(((cfg.get("ingest") or {}).get("apple_photos") or {}).get("enabled", False)),
            }
        except Exception as exc:
            brand_checks[b] = {"ok": False, "error": str(exc)}

    zernio = ZernioClient()
    bsky = BlueskyAtprotoPublisher()
    trend_brief_path = os.environ.get("TREND_BRIEF_JSON", "").strip()
    providers = {
        "zernio_api_key_set": zernio.is_configured(),
        "bluesky_atproto_configured": bsky.is_configured(),
        "apify_token_set": bool(os.environ.get("APIFY_TOKEN", "").strip()),
        "trend_brief_json_configured": bool(trend_brief_path),
        "apple_photos": check_apple_photos_status(first_brand_cfg),
        "transcribe": detect_available_transcribe_backends(),
        "broll": check_broll_providers(),
    }

    core_ok = bool(core_checks["python3"] and core_checks["ffmpeg"] and core_checks["ffprobe"] and core_checks["node"])
    all_brands_ok = bool(brand_checks) and all(v.get("ok") for v in brand_checks.values())

    report = {
        "ok": core_ok and all_brands_ok,
        "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "repo_root": str(REPO_ROOT),
        "core_toolchain": core_checks,
        "brands": brand_checks,
        "providers": providers,
        "notes": [
            "Core local engine checks PASS when Python, FFmpeg/FFprobe, Node, and brand configs are present.",
            "Optional API keys (ZERNIO_API_KEY, GEMINI_API_KEY, APIFY_TOKEN, BLUESKY_APP_PASSWORD) are only needed for live publishing/mining.",
        ],
    }
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


def run_undo(run_id: str) -> int:
    """One-step rollback for a recorded run: delete published/draft posts & clear ledger entries."""
    load_dotenv()
    receipt_path = get_runs_dir() / run_id / "receipt.json"
    if not receipt_path.is_file():
        print(json.dumps({"ok": False, "error": f"Run receipt not found: {receipt_path}"}, indent=2))
        return 1

    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    zernio = ZernioClient()
    bsky = BlueskyAtprotoPublisher()
    ledger = ProcessedLedger()

    zernio_deleted: list[dict[str, Any]] = []
    for post_id in receipt.get("published_zernio_post_ids") or []:
        if zernio.is_configured():
            zernio_deleted.append(zernio.delete_post(str(post_id)))
        else:
            zernio_deleted.append({"ok": False, "post_id": post_id, "error": "ZERNIO_API_KEY not set"})

    bsky_deleted: list[dict[str, Any]] = []
    for uri in receipt.get("published_bluesky_uris") or []:
        if bsky.is_configured():
            bsky_deleted.append(bsky.delete_record(str(uri)))
        else:
            bsky_deleted.append({"ok": False, "uri": uri, "error": "Bluesky credentials not set"})

    ledger_removed = ledger.remove_run(run_id)
    undo_receipt = {
        "ok": True,
        "run_id": run_id,
        "undone_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "zernio_deleted": zernio_deleted,
        "bluesky_deleted": bsky_deleted,
        "ledger_entries_removed": ledger_removed,
    }
    write_json_atomic(receipt_path.parent / "undo_receipt.json", undo_receipt)
    print(json.dumps(undo_receipt, indent=2))
    return 0


def run_pipeline(args: argparse.Namespace) -> int:
    """Execute the daily viral video pipeline for one brand."""
    load_dotenv()
    brand_cfg = load_brand_config(args.brand)
    brand_id = str(brand_cfg["brand_id"])

    mode = "dry-run" if args.dry_run else ("schedule" if args.schedule else "draft")
    ts_slug = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    run_id = f"{brand_id}-{ts_slug}"
    run_dir = get_runs_dir() / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    staging_dir = run_dir / "staging"

    ledger = ProcessedLedger()

    # 1. Multi-Source Ingest: Cloud + Apple Photos + Cap Raw Bundles + ~/Downloads
    cloud_report = sync_cloud_sources(brand_cfg, staging_dir, dry_run=args.dry_run)
    photos_scan = scan_apple_photos(brand_cfg, ledger=ledger, dry_run=args.dry_run)
    local_scan = scan_local_and_cap(
        brand_cfg,
        extra_dirs=[staging_dir / "gdrive", staging_dir / "dropbox"],
        probe=not args.dry_run,
    )
    trend_brief = load_trend_brief(getattr(args, "trend_brief", "") or None)

    photos_export_report: dict[str, Any] | None = None
    photos_audit_transition: dict[str, Any] | None = None
    selected_asset: dict[str, Any] | None = None
    vcfg = vetting_config(brand_cfg)
    vetting_enabled = bool(vcfg.get("enabled", True)) and not bool(getattr(args, "skip_vetting", False))
    vetting_ledger = VettingLedger()
    vetting_rejected_candidates: list[dict[str, Any]] = []
    selected_vetting: dict[str, Any] | None = None

    if args.input:
        in_path = resolve_path(args.input)
        explicit_asset = {
            "source_kind": "explicit_input",
            "source_origin": "explicit_input",
            "name": in_path.stem,
            "root_path": str(in_path.parent),
            "primary_video": str(in_path),
            "sha256": f"explicit:{in_path.name}",
            "click_cues": [],
        }
        if not args.dry_run and vetting_enabled:
            vet_res = vet_video_intent(
                in_path,
                explicit_asset,
                brand_cfg,
                work_dir=staging_dir / "vetting" / "explicit",
                dry_run=False,
            )
            vetting_ledger.record(vet_res, brand_id=brand_id, asset=explicit_asset)
            if not vet_res.get("approved"):
                vetting_rejected_candidates.append(
                    {"filename": in_path.name, "source_origin": "explicit_input", **vet_res}
                )
            else:
                selected_asset = explicit_asset
                selected_vetting = vet_res
        else:
            selected_asset = explicit_asset
    else:
        prefer_cap = bool((brand_cfg.get("ingest") or {}).get("prefer_raw_cap_tracks", False))
        merged_candidates: list[dict[str, Any]] = []
        merged_candidates.extend(photos_scan.get("assets") or [])
        merged_candidates.extend(local_scan.get("assets") or [])

        def _candidate_rank(item: dict[str, Any]) -> tuple[int, float]:
            kind = str(item.get("source_kind") or "")
            if kind == "apple_photos" and item.get("in_approved_album"):
                tier = -1
            elif kind == "apple_photos" and item.get("in_intake_album"):
                tier = 0
            elif kind == "cap_bundle" and prefer_cap:
                tier = 1
            elif kind == "apple_photos":
                tier = 1
            else:
                tier = 2
            return (tier, -float(item.get("mtime") or 0.0))

        merged_candidates.sort(key=_candidate_rank)

        include_backlog = bool(getattr(args, "include_backlog", False))
        for cand_idx, asset in enumerate(merged_candidates):
            sha = str(asset.get("sha256") or "")
            ap_uuid = str(asset.get("apple_photos_uuid") or "")
            in_approved = bool(asset.get("in_approved_album"))
            if not args.dry_run:
                is_fresh, stale_reason = _is_fresh_drop_candidate(asset, brand_cfg, include_backlog=include_backlog)
                if not is_fresh:
                    continue
            if not args.dry_run and not in_approved and ledger.has_asset(sha256_hex=sha, apple_photos_uuid=ap_uuid, brand_id=brand_id):
                continue
            if not args.dry_run and vetting_enabled and not in_approved:
                prior_vet = vetting_ledger.is_rejected_or_held(
                    apple_photos_uuid=ap_uuid or None,
                    sha256=sha or None,
                    brand_id=brand_id,
                )
                if prior_vet is not None:
                    vetting_rejected_candidates.append(
                        {
                            "filename": asset.get("original_filename") or asset.get("name"),
                            "apple_photos_uuid": ap_uuid or None,
                            "cached_vetting_rejection": True,
                            "verdict": prior_vet.get("verdict"),
                            "reason": prior_vet.get("reason"),
                        }
                    )
                    continue

            candidate_asset = asset
            if asset.get("source_kind") == "apple_photos":
                if args.dry_run:
                    photos_export_report = export_photos_asset(
                        asset,
                        staging_dir / "apple_photos",
                        brand_cfg,
                        dry_run=True,
                        probe=False,
                    )
                    selected_asset = asset
                    break
                export_res = export_photos_asset(
                    asset,
                    staging_dir / "apple_photos",
                    brand_cfg,
                    dry_run=False,
                    probe=True,
                )
                photos_export_report = {k: v for k, v in export_res.items() if k != "asset"}
                if not export_res.get("ok") or not isinstance(export_res.get("asset"), dict):
                    continue
                exported_asset = export_res["asset"]
                exported_sha = str(exported_asset.get("sha256") or "")
                if exported_sha and not in_approved and ledger.has_sha(exported_sha, brand_id=brand_id):
                    photos_audit_transition = mark_asset_audited(ap_uuid, brand_cfg, dry_run=False)
                    continue
                candidate_asset = exported_asset

            if not args.dry_run and vetting_enabled:
                vet_res = vet_video_intent(
                    Path(str(candidate_asset["primary_video"])),
                    candidate_asset,
                    brand_cfg,
                    work_dir=staging_dir / "vetting" / f"cand-{cand_idx:02d}",
                    dry_run=False,
                )
                vetting_ledger.record(vet_res, brand_id=brand_id, asset=candidate_asset)
                if not vet_res.get("approved"):
                    verdict_str = str(vet_res.get("verdict") or "HOLD_FOR_REVIEW")
                    cand_sha = str(candidate_asset.get("sha256") or sha or "")
                    cand_uuid = str(candidate_asset.get("apple_photos_uuid") or ap_uuid or "")
                    if cand_sha or cand_uuid:
                        ledger.record(
                            cand_sha,
                            brand_id=brand_id,
                            source_uri=str(candidate_asset.get("primary_video") or ""),
                            run_id=run_id,
                            apple_photos_uuid=cand_uuid or None,
                            source_origin=f"vetting_{verdict_str.lower()}",
                        )
                    album_tag_res = None
                    if candidate_asset.get("source_kind") == "apple_photos" and cand_uuid:
                        mark_asset_audited(cand_uuid, brand_cfg, dry_run=False)
                        dest_album = (
                            vcfg["review_album"]
                            if verdict_str == "HOLD_FOR_REVIEW"
                            else vcfg["rejected_album"]
                        )
                        album_tag_res = tag_asset_album(cand_uuid, dest_album, dry_run=False)
                    vetting_rejected_candidates.append(
                        {
                            "filename": candidate_asset.get("original_filename") or candidate_asset.get("name"),
                            "apple_photos_uuid": cand_uuid or None,
                            "source_origin": candidate_asset.get("source_origin"),
                            "album_tag": album_tag_res,
                            **vet_res,
                        }
                    )
                    continue
                selected_vetting = vet_res

            selected_asset = candidate_asset
            break

    # Fail closed cleanly if no candidate passed content-intent vetting (never schedule unvetted media)
    if not args.dry_run and selected_asset is None:
        receipt = {
            "ok": True,
            "status": "no_vetted_candidates",
            "run_id": run_id,
            "brand_id": brand_id,
            "display_name": brand_cfg.get("display_name"),
            "mode": mode,
            "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "run_dir": str(run_dir),
            "content_vetting": {
                "enabled": vetting_enabled,
                "selected": None,
                "rejected_count": len(vetting_rejected_candidates),
                "rejected_candidates": vetting_rejected_candidates,
            },
            "published_zernio_post_ids": [],
            "published_bluesky_uris": [],
        }
        receipt_file = run_dir / "receipt.json"
        write_json_atomic(receipt_file, receipt)
        print(
            json.dumps(
                {
                    "ok": True,
                    "status": "no_vetted_candidates",
                    "run_id": run_id,
                    "brand_id": brand_id,
                    "mode": mode,
                    "vetting_rejected_count": len(vetting_rejected_candidates),
                    "rejected_summaries": [
                        {
                            "filename": r.get("filename"),
                            "verdict": r.get("verdict"),
                            "reason": r.get("reason"),
                        }
                        for r in vetting_rejected_candidates
                    ],
                    "receipt_file": str(receipt_file),
                },
                indent=2,
            )
        )
        return 0

    # 2. Transcription + Mistake Filter
    if selected_asset and not args.dry_run:
        media_for_tx = Path(str(selected_asset.get("mic_audio") or selected_asset["primary_video"]))
        transcript = transcribe_media(media_for_tx, brand_cfg, dry_run=False)
    else:
        transcript = transcribe_media(Path("dry-run-placeholder.mp4"), brand_cfg, dry_run=True)

    cleaned_words, removed_mistakes = detect_and_filter_mistakes(transcript.get("words") or [], brand_cfg)
    transcript["words"] = cleaned_words
    transcript["removed_mistakes_count"] = len(removed_mistakes)

    # 3. Privacy Redaction & Leak Audit
    is_camera_only = bool(
        selected_asset
        and (
            str(selected_asset.get("source_origin") or "") == "apple_photos"
            or (
                int(selected_asset.get("height") or 0) > int(selected_asset.get("width") or 0)
                and not selected_asset.get("camera_video")
            )
        )
    )
    privacy = audit_privacy(
        brand_cfg,
        transcript_text=str(transcript.get("full_text") or ""),
        width=int((selected_asset or {}).get("width") or 3840),
        height=int((selected_asset or {}).get("height") or 2160),
        run_ocr=False,
        is_camera_only=is_camera_only,
    )
    if privacy.blocked:
        receipt = {
            "ok": False,
            "blocked_by": "privacy_leak_audit",
            "run_id": run_id,
            "brand_id": brand_id,
            "mode": mode,
            "privacy": privacy.to_dict(),
        }
        write_json_atomic(run_dir / "receipt.json", receipt)
        print(json.dumps(receipt, indent=2))
        return 2

    # 4. Optional Flagship 16:9 YouTube Hub Build
    flagship_manifest: dict[str, Any] | None = None
    flagship_url: str | None = None
    want_flagship = bool(args.flagship_youtube or (brand_cfg.get("publishing") or {}).get("flagship_youtube_first"))
    if want_flagship:
        flagship_manifest = build_flagship_package(
            brand_cfg,
            transcript,
            run_dir / "flagship-youtube",
            source_asset=selected_asset,
            dry_run=args.dry_run,
        )
        flagship_url = flagship_manifest.get("canonical_youtube_url")

    # 5. Comment-Miner + Trend-Bridge + 1-to-5 Daily Short-Form Atomization with Loop-ROI Metadata
    pub_cfg = brand_cfg.get("publishing") or {}
    disabled_platforms = {
        str(p).strip().lower()
        for p in (pub_cfg.get("disabled_platforms") or [])
        if str(p).strip()
    }
    raw_accounts = pub_cfg.get("accounts") or {}
    active_targets = {
        k: str(v).strip()
        for k, v in raw_accounts.items()
        if str(v or "").strip() and k.lower() not in disabled_platforms
    }
    target_channels_for_roi = list(active_targets.keys()) or [
        k for k in raw_accounts.keys() if k.lower() not in disabled_platforms
    ]
    source_origin = str((selected_asset or {}).get("source_origin") or "local_inbox")
    resolved_loops, edit_passes_applied = resolve_edit_passes(brand_cfg, getattr(args, "loops", None))

    mined_comments = mine_apify_comments(brand_cfg, dry_run=args.dry_run)
    click_cues = list((selected_asset or {}).get("click_cues") or [])
    daily_clips = atomize_into_daily_five(
        transcript,
        brand_cfg,
        click_cues=click_cues,
        mined_comments=mined_comments,
        flagship_youtube_url=flagship_url,
        trend_brief=trend_brief,
        source_origin=source_origin,
        loop_count=resolved_loops,
        target_channels=target_channels_for_roi,
    )

    # 6. B-Roll Plan per clip (enforces `none` for Camille!)
    broll_plans = []
    for clip in daily_clips:
        res = route_broll(
            brand_cfg,
            concept_prompt=clip["hook"]["onscreen_headline"],
            duration_sec=3,
            aspect_ratio="9:16",
            output_dir=run_dir / "broll",
            dry_run=args.dry_run,
        )
        broll_plans.append({"slot_index": clip["slot_index"], "broll": res.to_dict()})

    # 7. Mandatory Privacy Redaction + Real Media Cut & Loudnorm (skipped in --dry-run)
    rendered_clips: list[dict[str, Any]] = []
    redaction_exec: dict[str, Any] = {
        "applied": False,
        "status": "planned_dry_run" if (args.dry_run and privacy.regions_applied) else "not_required",
    }
    if not args.dry_run and selected_asset and selected_asset.get("primary_video"):
        src_video = Path(str(selected_asset["primary_video"]))
        src_mic = Path(str(selected_asset["mic_audio"])) if selected_asset.get("mic_audio") else None
        if selected_asset.get("source_kind") == "cap_bundle" and len(selected_asset.get("segments") or []) > 1:
            # Stitch multi-segment Cap bundle before redaction & slicing clips
            from pipeline.adapters.local_cap import CapSegment, IngestAsset

            segs = [CapSegment(**{k: v for k, v in s.items() if k != "click_cues"}) for s in selected_asset["segments"]]
            asset_obj = IngestAsset(
                source_kind="cap_bundle",
                name=selected_asset["name"],
                root_path=selected_asset["root_path"],
                primary_video=selected_asset["primary_video"],
                camera_video=selected_asset.get("camera_video"),
                mic_audio=selected_asset.get("mic_audio"),
                segments=segs,
            )
            stitched = concat_cap_segments(asset_obj, run_dir / "cap-stitched")
            if stitched.get("display"):
                src_video = Path(stitched["display"])
            if stitched.get("mic"):
                src_mic = Path(stitched["mic"])

        src_cam = Path(str(selected_asset["camera_video"])) if selected_asset.get("camera_video") else None
        # Mandatory privacy shield BEFORE slicing any short-form clip (skipped for portrait/iPhone camera-only feeds)
        if privacy.regions_applied and not is_camera_only:
            probed = ffprobe_media(src_video)
            src_w = int(probed.get("width") or selected_asset.get("width") or 3840)
            src_h = int(probed.get("height") or selected_asset.get("height") or 2160)
            redacted_master = run_dir / "redacted-master.mp4"
            redaction_exec = apply_video_redaction(
                src_video,
                redacted_master,
                brand_cfg,
                width=src_w,
                height=src_h,
                is_camera_only=is_camera_only,
            )
            src_video = redacted_master

        min_edit_loops = max(3, int(resolved_loops or 3))
        for clip in daily_clips:
            out_mp4 = run_dir / "clips" / f"slot-{clip['slot_index']:02d}-{clip['format_id'].lower()}.mp4"
            cut_res = render_and_refine_vertical_clip(
                src_video,
                out_mp4,
                clip,
                transcript,
                brand_cfg,
                camera_video=src_cam,
                external_audio=src_mic,
                min_loops=min_edit_loops,
            )
            rendered_clips.append({"slot_index": clip["slot_index"], "redacted_source": bool(redaction_exec.get("applied")), **cut_res})

    # 8. Publishing Payloads (Zernio + optional direct Bluesky ATProto)
    timezone_name = str(brand_cfg.get("timezone") or os.environ.get("ZERNIO_TIMEZONE") or "America/Denver")
    zernio = ZernioClient()
    sched_date_arg = str(getattr(args, "schedule_date", "") or "").strip()
    sched_date = dt.date.fromisoformat(sched_date_arg) if sched_date_arg else None
    schedule_collision_rolled_from: str | None = None
    slots_local_time = list((brand_cfg.get("schedule") or {}).get("slots_local_time") or [])
    existing_zernio_posts: list[dict[str, Any]] | None = None
    if not args.dry_run and zernio.is_configured():
        existing_zernio_posts = list(zernio.list_scheduled_posts()) + list(zernio.list_recent_published_posts())

    from zoneinfo import ZoneInfo

    today_local = dt.datetime.now(ZoneInfo(timezone_name)).date()
    pack_cfg = brand_cfg.get("native_handpost_pack") or {}
    override_cfg = pack_cfg.get("phone_override_mode") or {}
    phone_override_on = bool(pack_cfg.get("enabled")) and bool(override_cfg.get("enabled"))
    same_day_export = phone_override_on and bool(override_cfg.get("same_day_export", True))
    hold_crosspost_until_winner = (
        phone_override_on
        and bool(override_cfg.get("hold_crosspost_until_phone_winner", True))
        and not bool(getattr(args, "force_crosspost", False))
    )

    if mode == "schedule" and not sched_date_arg and zernio.is_configured() and not hold_crosspost_until_winner:
        pack_all_slots = bool(pack_cfg.get("all_slots"))
        hybrid_skips_tt = bool(pack_cfg.get("enabled")) and "tiktok" in [str(x).lower() for x in (pack_cfg.get("skip_platforms") or [])]
        daily_cap = max(1, int(brand_cfg.get("daily_target_count") or 5))
        guard_platform = "tiktok"
        if "tiktok" in disabled_platforms or (pack_all_slots and hybrid_skips_tt):
            guard_platform = "youtube" if "youtube" in active_targets else (next(iter(active_targets.keys()), "youtube"))
            incoming_count = daily_cap
        else:
            incoming_count = max(1, daily_cap - (1 if hybrid_skips_tt else 0))
        open_date, _day_counts = zernio.find_next_open_schedule_date(
            today_local,
            platform=guard_platform,
            max_per_day=daily_cap,
            timezone_name=timezone_name,
            slots_local_time=slots_local_time,
            incoming_count=incoming_count,
            min_lead_minutes=15,
        )
        if open_date != today_local:
            schedule_collision_rolled_from = today_local.isoformat()
        sched_date = open_date
    elif same_day_export and not sched_date_arg:
        sched_date = today_local
    schedule_iso = build_scheduled_iso_times(
        (brand_cfg.get("schedule") or {}).get("slots_local_time") or [],
        run_date=sched_date,
    )
    bsky = BlueskyAtprotoPublisher()
    publish_plans: list[dict[str, Any]] = []
    published_zernio_ids: list[str] = []
    published_bsky_uris: list[str] = []

    pack_cfg = brand_cfg.get("native_handpost_pack") or {}
    pack_enabled = bool(pack_cfg.get("enabled"))
    pack_slot = int(pack_cfg.get("slot_index") or 1)
    pack_all_slots = bool(pack_cfg.get("all_slots"))
    pack_skip = {str(x).lower() for x in (pack_cfg.get("skip_platforms") or [])}
    native_handpost_exports: list[dict[str, Any]] = []
    dedupe_skipped_count = 0
    dedupe_window_days = int((brand_cfg.get("schedule") or {}).get("dedupe_window_days") or 14)
    dedupe_ledger_path = get_state_dir() / "zernio-queue-dedupe.json"

    batch_craft_scores = [
        float((c.get("roi_metadata") or {}).get("craft_score") or 0.0)
        for c in daily_clips
    ]
    batch_avg_craft = round(sum(batch_craft_scores) / len(batch_craft_scores), 2) if batch_craft_scores else 0.0
    batch_publish_blocked_reason: str | None = None
    explicit_approved = bool((selected_vetting or {}).get("explicit_human_approval"))
    if (
        not args.dry_run
        and vetting_enabled
        and not explicit_approved
        and batch_avg_craft < float(vcfg["min_batch_craft_score"])
    ):
        batch_publish_blocked_reason = (
            f"avg_craft_score_below_floor:{batch_avg_craft}<{float(vcfg['min_batch_craft_score'])}"
        )

    for idx, clip in enumerate(daily_clips):
        sched_at = schedule_iso[idx] if idx < len(schedule_iso) else None
        video_ref = (
            rendered_clips[idx]["output"]
            if idx < len(rendered_clips)
            else f"https://example.invalid/dry-run/slot-{clip['slot_index']:02d}.mp4"
        )
        clip_publish_ok = True
        clip_quality_issues: list[str] = []
        if batch_publish_blocked_reason:
            clip_publish_ok = False
            clip_quality_issues.append(batch_publish_blocked_reason)
        elif not args.dry_run and vetting_enabled and not explicit_approved and idx < len(rendered_clips):
            clip_publish_ok, clip_quality_issues = validate_rendered_clip_for_publish(
                clip, rendered_clips[idx], brand_cfg
            )

        is_native_export_slot = pack_enabled and (
            phone_override_on or bool(pack_cfg.get("export_all_slots")) or int(clip.get("slot_index") or 0) == pack_slot
        )
        skip_native_plats = pack_enabled and (pack_all_slots or is_native_export_slot)
        clip_active_targets = {
            k: v for k, v in active_targets.items()
            if k.lower() not in disabled_platforms and (not skip_native_plats or k.lower() not in pack_skip)
        }
        native_pack_res = None
        if is_native_export_slot:
            export_day_iso = today_local.isoformat() if same_day_export else (sched_date.isoformat() if sched_date else None)
            if clip_publish_ok or args.dry_run:
                native_pack_res = export_native_handpost_pack(
                    Path(video_ref) if idx < len(rendered_clips) else Path(f"/tmp/dry-run-slot-{clip['slot_index']}.mp4"),
                    clip,
                    brand_cfg,
                    effective_date=export_day_iso,
                    dry_run=args.dry_run,
                )
                if getattr(args, "tiktok_draft_inbox", False) and (clip_publish_ok or args.dry_run):
                    tt_acct = str((pub_cfg.get("account_defaults") or {}).get("tiktok") or (pub_cfg.get("accounts") or {}).get("tiktok") or "").strip()
                    if tt_acct and not tt_acct.startswith("${") and (args.dry_run or zernio.is_configured()):
                        draft_res = zernio.send_to_tiktok_draft_inbox(
                            Path(video_ref) if idx < len(rendered_clips) else Path(f"/tmp/dry-run-slot-{clip['slot_index']}.mp4"),
                            account_id=tt_acct,
                            caption=str(clip.get("caption_draft") or ""),
                            brand_cfg=brand_cfg,
                            dry_run=args.dry_run,
                        )
                        native_pack_res = {**native_pack_res, "tiktok_draft_inbox": draft_res}
                # 100% hands-free Clean Direct API A/B autopost (Slot #1 only, gated by all 6 safety checks)
                if (
                    not args.dry_run
                    and int(clip.get("slot_index") or 0) == pack_slot
                    and idx < len(rendered_clips)
                    and zernio.is_configured()
                ):
                    ap_cfg = (override_cfg.get("clean_direct_ab_autopost") or {})
                    ap_ok, ap_reason = evaluate_clean_direct_autopost_gate(
                        rendered_clips[idx],
                        brand_cfg,
                        today_local_iso=today_local.isoformat(),
                        clip_publish_ok=clip_publish_ok,
                    )
                    if ap_ok:
                        tt_acct = str(
                            (pub_cfg.get("account_defaults") or {}).get("tiktok")
                            or (pub_cfg.get("accounts") or {}).get("tiktok")
                            or ""
                        ).strip()
                        if tt_acct and not tt_acct.startswith("${"):
                            direct_res = zernio.publish_clean_direct_tiktok(
                                Path(rendered_clips[idx]["output"]),
                                account_id=tt_acct,
                                caption=str(clip.get("caption_draft") or ""),
                                brand_cfg=brand_cfg,
                                dry_run=False,
                            )
                            if direct_res.get("ok"):
                                exp_file = resolve_autopost_experiment_file(ap_cfg)
                                ab_ent = register_ab_entry(
                                    arm="clean_direct_api",
                                    title=f"{(selected_asset or {}).get('original_filename') or 'drop'} Triple-Loop Organic",
                                    video_path=str(rendered_clips[idx]["output"]),
                                    caption=str(direct_res.get("caption") or ""),
                                    duration_sec=float(rendered_clips[idx].get("measured_duration_sec") or clip.get("duration_sec") or 0.0),
                                    zernio_post_id=str(direct_res.get("post_id") or "") or None,
                                    live_url=direct_res.get("live_url"),
                                    notes="Auto-published hands-free after 3-loop organic review & 6-gate safety check",
                                    experiment_file=exp_file,
                                )
                                direct_res["ab_entry_id"] = ab_ent["entry_id"]
                                if direct_res.get("post_id"):
                                    published_zernio_ids.append(str(direct_res["post_id"]))
                            native_pack_res = {**native_pack_res, "clean_direct_ab_autopost": direct_res}
                    else:
                        native_pack_res = {**native_pack_res, "clean_direct_ab_autopost_skipped": ap_reason}
                native_handpost_exports.append({"slot_index": clip["slot_index"], **native_pack_res})
            else:
                native_pack_res = {"exported": False, "blocked_quality_floor": clip_quality_issues}

        preview_targets = clip_active_targets or (
            {
                k: v for k, v in {"tiktok": "DRY_RUN_TIKTOK_ACCOUNT", "youtube": "DRY_RUN_YT_ACCOUNT"}.items()
                if k.lower() not in disabled_platforms and (not skip_native_plats or k.lower() not in pack_skip)
            }
        )
        payload, warnings = build_multiplatform_payload(
            brand_cfg=brand_cfg,
            content=clip["caption_draft"],
            video_url=video_ref,
            targets=preview_targets,
            title=clip["hook"]["onscreen_headline"],
            tags=[h.lstrip("#") for h in clip.get("hashtags") or []],
            first_comment=(
                f"Full video & free repo: {brand_cfg.get('website', '')}"
                if brand_id != "camille-momtok"
                else None
            ),
            flagship_youtube_url=flagship_url,
            video_duration_sec=clip["duration_sec"],
        )

        bsky_plan = None
        if "bluesky" in raw_accounts:
            bsky_plan = bsky.build_thread_plan(
                post_1_text=f"{clip['hook']['onscreen_headline']}\n\nFull build & templates below + at {brand_cfg.get('website', '')} {' '.join(clip['hashtags'][:2])}",
                reply_1_text=f"Full YouTube walkthrough:\n{flagship_url or brand_cfg.get('website', '')}\n\nRepo: {brand_cfg.get('repo_url', '')}",
                alt_text=clip["transcript_excerpt"][:200],
                width=1080,
                height=1920,
                flagship_youtube_url=flagship_url,
                flagship_title=clip["hook"]["onscreen_headline"],
            )

        clip_roi = dict(clip.get("roi_metadata") or {})
        resolved_target_list = list(active_targets.keys()) or list(preview_targets.keys())
        clip_roi["target_channels"] = resolved_target_list
        clip_roi["target_channel"] = (
            resolved_target_list[0] if len(resolved_target_list) == 1 else ",".join(resolved_target_list)
        )

        action_result: dict[str, Any] = {
            "slot_index": clip["slot_index"],
            "scheduled_for": sched_at,
            "mode": mode,
            "warnings": warnings,
            "roi_metadata": clip_roi,
            "trend_bridge": clip.get("trend_bridge"),
            "zernio_payload_preview": scrub_secrets(payload),
            "bluesky_atproto_plan": bsky_plan,
        }

        if native_pack_res is not None:
            action_result["native_handpost_pack"] = native_pack_res
        if not clip_publish_ok:
            action_result["publish_blocked_quality_floor"] = clip_quality_issues
        if hold_crosspost_until_winner:
            action_result["crosspost_held_for_phone_first"] = True
        if (
            clip_publish_ok
            and not hold_crosspost_until_winner
            and not args.dry_run
            and zernio.is_configured()
            and clip_active_targets
            and idx < len(rendered_clips)
        ):
            uploaded = zernio.upload_media(Path(rendered_clips[idx]["output"]))
            live_payload, live_warnings = build_multiplatform_payload(
                brand_cfg=brand_cfg,
                content=clip["caption_draft"],
                video_url=uploaded["url"],
                targets=clip_active_targets,
                title=clip["hook"]["onscreen_headline"],
                tags=[h.lstrip("#") for h in clip.get("hashtags") or []],
                flagship_youtube_url=flagship_url,
                video_duration_sec=clip["duration_sec"],
            )
            res = zernio.create_post(
                live_payload,
                mode=mode,
                scheduled_for=sched_at if mode == "schedule" else None,
                timezone=timezone_name,
                disabled_platforms=disabled_platforms,
                dedupe_against=existing_zernio_posts,
                dedupe_ledger_path=dedupe_ledger_path,
                dedupe_window_days=dedupe_window_days,
                media_sha256=str(uploaded.get("sha256") or "") or None,
                title=clip["hook"]["onscreen_headline"],
            )
            if res.get("aborted") == "duplicate_in_queue":
                dedupe_skipped_count += 1
            action_result["zernio_result"] = {**res, "roi_metadata": clip_roi}
            action_result["warnings"] = live_warnings
            if res.get("post_id"):
                published_zernio_ids.append(str(res["post_id"]))

        publish_plans.append(action_result)

    same_day_automation_yield: dict[str, Any] | None = None
    if (
        phone_override_on
        and bool(override_cfg.get("yield_today_zernio_automation_on_drop", True))
        and not args.dry_run
        and zernio.is_configured()
        and any(e.get("exported") for e in native_handpost_exports)
    ):
        brand_acct_ids = {
            str(v).strip()
            for v in list((pub_cfg.get("accounts") or {}).values()) + list((pub_cfg.get("account_defaults") or {}).values())
            if str(v or "").strip() and not str(v).startswith("${")
        }
        bdir_raw = os.environ.get(str(override_cfg.get("yield_backup_dir_env") or "").strip(), "").strip() or override_cfg.get("yield_backup_dir")
        same_day_automation_yield = zernio.yield_automation_for_date(
            today_local,
            brand_account_ids=brand_acct_ids,
            platforms=override_cfg.get("yield_platforms"),
            timezone_name=timezone_name,
            backup_dir=Path(str(bdir_raw)).expanduser() if bdir_raw else (get_state_dir() / "yielded-automation"),
            dry_run=False,
        )

    if not args.dry_run and selected_asset:
        ap_uuid = str(selected_asset.get("apple_photos_uuid") or "")
        sha_val = str(selected_asset.get("sha256") or "")
        if sha_val or ap_uuid:
            ledger.record(
                sha_val,
                brand_id=brand_id,
                source_uri=str(selected_asset.get("primary_video") or ""),
                run_id=run_id,
                apple_photos_uuid=ap_uuid or None,
                source_origin=source_origin,
            )
        if selected_asset.get("source_kind") == "apple_photos" and ap_uuid:
            photos_audit_transition = mark_asset_audited(ap_uuid, brand_cfg, dry_run=False)
    elif args.dry_run and selected_asset and selected_asset.get("source_kind") == "apple_photos":
        ap_uuid = str(selected_asset.get("apple_photos_uuid") or "")
        if ap_uuid:
            photos_audit_transition = mark_asset_audited(ap_uuid, brand_cfg, dry_run=True)

    craft_scores = [
        float((c.get("roi_metadata") or {}).get("craft_score") or 0.0)
        for c in daily_clips
    ]
    matched_trend_tags = sorted(
        {
            str((c.get("roi_metadata") or {}).get("trend_tag"))
            for c in daily_clips
            if (c.get("roi_metadata") or {}).get("trend_tag")
        }
    )
    roi_summary = {
        "loop_count": resolved_loops,
        "edit_passes_applied": edit_passes_applied,
        "source_origin": source_origin,
        "avg_craft_score": round(sum(craft_scores) / len(craft_scores), 2) if craft_scores else 0.0,
        "hook_types": [(c.get("roi_metadata") or {}).get("hook_type") for c in daily_clips],
        "trend_brief_loaded": bool(trend_brief.get("loaded")),
        "trend_brief_count": int(trend_brief.get("trend_count") or 0),
        "matched_trend_tags": matched_trend_tags,
        "target_channels": target_channels_for_roi,
    }

    receipt = {
        "ok": True,
        "run_id": run_id,
        "brand_id": brand_id,
        "display_name": brand_cfg.get("display_name"),
        "mode": mode,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "run_dir": str(run_dir),
        "ingest": {
            "cloud": cloud_report,
            "apple_photos": {
                "enabled": photos_scan.get("enabled"),
                "available": photos_scan.get("available"),
                "intake_album": photos_scan.get("intake_album"),
                "audited_album": photos_scan.get("audited_album"),
                "intake_album_exists": photos_scan.get("intake_album_exists"),
                "audited_album_exists": photos_scan.get("audited_album_exists"),
                "lookback_days": photos_scan.get("lookback_days"),
                "total_non_trashed_videos": photos_scan.get("total_non_trashed_videos"),
                "found": photos_scan.get("count", 0),
                "skipped": photos_scan.get("skipped") or [],
                "intake_album_sync": photos_scan.get("intake_album_sync"),
                "export_report": photos_export_report,
                "audit_transition": photos_audit_transition,
            },
            "local_and_cap_found": local_scan.get("count", 0),
            "local_and_cap_skipped": local_scan.get("skipped") or [],
            "selected_asset": scrub_secrets(selected_asset),
        },
        "trend_brief": {
            "loaded": bool(trend_brief.get("loaded")),
            "trend_count": int(trend_brief.get("trend_count") or 0),
            "generated_at": trend_brief.get("generated_at"),
            "matched_trend_tags": matched_trend_tags,
        },
        "roi_summary": roi_summary,
        "transcript": {
            "backend": transcript.get("backend"),
            "duration_sec": transcript.get("duration_sec"),
            "word_count": len(transcript.get("words") or []),
            "removed_mistakes_count": len(removed_mistakes),
        },
        "privacy": {**privacy.to_dict(), "redaction_execution": redaction_exec},
        "flagship_youtube": flagship_manifest,
        "daily_clips_count": len(daily_clips),
        "daily_clips": daily_clips,
        "broll_plans": broll_plans,
        "rendered_clips": rendered_clips,
        "publish_plans": publish_plans,
        "disabled_platforms": sorted(disabled_platforms),
        "dedupe_skipped_count": dedupe_skipped_count,
        "published_zernio_post_ids": published_zernio_ids,
        "published_bluesky_uris": published_bsky_uris,
        "undo_command": f"python3 pipeline/run_daily.py --undo {run_id}",
    }
    receipt["content_vetting"] = {
        "enabled": vetting_enabled,
        "selected": selected_vetting,
        "rejected_count": len(vetting_rejected_candidates),
        "rejected_candidates": vetting_rejected_candidates,
        "batch_publish_blocked_reason": batch_publish_blocked_reason,
    }
    if phone_override_on:
        receipt["phone_override_mode"] = {
            "enabled": True,
            "cadence_mode": override_cfg.get("cadence_mode", "drop_driven_same_day"),
            "same_day_export": same_day_export,
            "hold_crosspost_until_phone_winner": hold_crosspost_until_winner,
            "same_day_automation_yield": same_day_automation_yield,
        }
    if native_handpost_exports:
        receipt["native_handpost_exports"] = native_handpost_exports
    if schedule_collision_rolled_from:
        receipt["schedule_collision_rolled_from"] = schedule_collision_rolled_from
        receipt["schedule_effective_date"] = sched_date.isoformat() if sched_date else None
    sidecar_path = None
    if not args.dry_run:
        sidecar_path = write_loop_roi_sidecar(
            run_id,
            brand_cfg,
            source_origin=source_origin,
            resolved_loops=resolved_loops,
            daily_clips=daily_clips,
            rendered_clips=rendered_clips,
            publish_plans=publish_plans,
        )
        if sidecar_path:
            receipt["loop_roi_sidecar_path"] = str(sidecar_path)
    receipt_file = run_dir / "receipt.json"
    write_json_atomic(receipt_file, receipt)

    summary = {
        "ok": True,
        "run_id": run_id,
        "brand_id": brand_id,
        "mode": mode,
        "selected_source_origin": source_origin,
        "apple_photos_found": photos_scan.get("count", 0),
        "local_and_cap_found": local_scan.get("count", 0),
        "local_and_cap_skipped_count": len(local_scan.get("skipped") or []),
        "loop_count": resolved_loops,
        "avg_craft_score": roi_summary["avg_craft_score"],
        "trend_brief_loaded": roi_summary["trend_brief_loaded"],
        "matched_trend_tags": matched_trend_tags,
        "daily_clips_count": len(daily_clips),
        "formats": [f"{c['slot_index']}:{c['format_id']}@{c['slot_local_time']}({c['duration_sec']}s)" for c in daily_clips],
        "privacy_passed": privacy.passed,
        "redaction_regions": len(privacy.regions_applied),
        "broll_mode": (brand_cfg.get("broll") or {}).get("mode"),
        "flagship_youtube_planned": flagship_manifest is not None,
        "receipt_file": str(receipt_file),
        "undo_command": receipt["undo_command"],
    }
    print(json.dumps(summary, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="viral-video-engine",
        description="Portable daily viral video automation engine (5 videos/day + 16:9 YouTube hub).",
    )
    parser.add_argument("--brand", default="utlyze-receipts", help="Brand ID under brands/<brand>/brand.json")
    parser.add_argument("--list-brands", action="store_true", help="List available brand configs and exit")
    parser.add_argument("--doctor", action="store_true", help="Run toolchain, brand, and provider readiness checks")
    parser.add_argument("--dry-run", action="store_true", help="Run full planning pipeline without spending credits or posting")
    parser.add_argument("--draft", action="store_true", help="Create Zernio drafts (safe default when not --dry-run)")
    parser.add_argument("--schedule", action="store_true", help="Schedule posts to configured Zernio time slots")
    parser.add_argument("--schedule-date", default="", help="Optional YYYY-MM-DD local date for --schedule slots (defaults to today)")
    parser.add_argument("--flagship-youtube", action="store_true", help="Build 16:9 flagship YouTube hub before slicing shorts")
    parser.add_argument("--input", default="", help="Optional explicit local video file or .cap bundle path")
    parser.add_argument("--loops", type=int, choices=[1, 2, 3], default=None, help="Refinement loop tier (1|2|3) recorded in ROI metadata")
    parser.add_argument("--trend-brief", default="", help="Optional path to daily trend-bridge JSON (overrides TREND_BRIEF_JSON)")
    parser.add_argument("--skip-vetting", action="store_true", help="Manual override to bypass pre-ingest content-intent vetting gate")
    parser.add_argument("--force-crosspost", action="store_true", help="Override phone-first crosspost hold and schedule non-TikTok platforms on Zernio")
    parser.add_argument("--tiktok-draft-inbox", action="store_true", help="Also push clean vertical clip(s) directly to creator TikTok mobile app Inbox (tiktokSettings.draft=true)")
    parser.add_argument("--yield-today", action="store_true", help="Yield/cancel today's scheduled Zernio automation posts for this brand (with lossless undo backup)")
    parser.add_argument("--has-new-candidates", action="store_true", help="Fast read-only check: exit 0 if any un-audited, un-rejected video is waiting, exit 10 otherwise")
    parser.add_argument("--include-backlog", action="store_true", help="Allow older archive videos (> fresh_drop_max_age_hours) in drop-driven phone-override mode")
    parser.add_argument("--undo", default="", metavar="RUN_ID", help="One-step rollback for a prior run ID")
    return parser



def _is_fresh_drop_candidate(
    asset: dict[str, Any],
    brand_cfg: dict[str, Any],
    *,
    now_utc: dt.datetime | None = None,
    include_backlog: bool = False,
) -> tuple[bool, str | None]:
    """In drop-driven phone-override mode, only process fresh drops (<= fresh_drop_max_age_hours)
    or videos explicitly placed in `Approved for TikTok` so old archive clips never flood the phone."""
    if include_backlog or asset.get("in_approved_album"):
        return True, None
    override_cfg = ((brand_cfg.get("native_handpost_pack") or {}).get("phone_override_mode") or {})
    if not bool(override_cfg.get("enabled")):
        return True, None
    max_hours = float(override_cfg.get("fresh_drop_max_age_hours") or 0)
    if max_hours <= 0:
        return True, None
    now_dt = now_utc or dt.datetime.now(dt.timezone.utc)
    ref_ts: float | None = None
    for key in ("added_at", "created_at"):
        raw = str(asset.get(key) or "").strip()
        if raw:
            try:
                parsed = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=dt.timezone.utc)
                ref_ts = max(ref_ts or 0.0, parsed.timestamp())
            except ValueError:
                pass
    if ref_ts is None and asset.get("mtime"):
        try:
            ref_ts = float(asset["mtime"])
        except (TypeError, ValueError):
            ref_ts = None
    if ref_ts is None:
        return True, None
    age_hours = (now_dt.timestamp() - ref_ts) / 3600.0
    if age_hours > max_hours:
        return False, f"stale_outside_fresh_drop_window:{age_hours:.1f}h>{max_hours:.0f}h"
    return True, None


def run_yield_today(brand_id: str, *, dry_run: bool = False) -> int:
    from zoneinfo import ZoneInfo

    load_dotenv()
    brand_cfg = load_brand_config(brand_id)
    tz_name = str(brand_cfg.get("timezone") or "America/Denver")
    today_local = dt.datetime.now(ZoneInfo(tz_name)).date()
    pub_cfg = brand_cfg.get("publishing") or {}
    override_cfg = ((brand_cfg.get("native_handpost_pack") or {}).get("phone_override_mode") or {})
    brand_acct_ids = {
        str(v).strip()
        for v in list((pub_cfg.get("accounts") or {}).values()) + list((pub_cfg.get("account_defaults") or {}).values())
        if str(v or "").strip() and not str(v).startswith("${")
    }
    bdir_raw = os.environ.get(str(override_cfg.get("yield_backup_dir_env") or "").strip(), "").strip() or override_cfg.get("yield_backup_dir")
    zc = ZernioClient()
    res = zc.yield_automation_for_date(
        today_local,
        brand_account_ids=brand_acct_ids,
        platforms=override_cfg.get("yield_platforms"),
        timezone_name=tz_name,
        backup_dir=Path(str(bdir_raw)).expanduser() if bdir_raw else (get_state_dir() / "yielded-automation"),
        dry_run=dry_run,
    )
    print(json.dumps(res, indent=2))
    return 0 if res.get("ok") else 1


def run_has_new_candidates(brand_id: str) -> int:
    load_dotenv()
    brand_cfg = load_brand_config(brand_id)
    ledger = ProcessedLedger()
    vet_ledger = VettingLedger()
    photos_scan = scan_apple_photos(brand_cfg, ledger=ledger, dry_run=True)
    local_scan = scan_local_and_cap(brand_cfg, probe=False)
    waiting: list[dict[str, Any]] = []
    for asset in list(photos_scan.get("assets") or []) + list(local_scan.get("assets") or []):
        is_fresh, _ = _is_fresh_drop_candidate(asset, brand_cfg, include_backlog=False)
        if not is_fresh:
            continue
        sha = str(asset.get("sha256") or "")
        ap_uuid = str(asset.get("apple_photos_uuid") or "")
        in_approved = bool(asset.get("in_approved_album"))
        if not in_approved and ledger.has_asset(sha256_hex=sha, apple_photos_uuid=ap_uuid, brand_id=brand_id):
            continue
        if not in_approved and vet_ledger.is_rejected_or_held(apple_photos_uuid=ap_uuid or None, sha256=sha or None, brand_id=brand_id):
            continue
        waiting.append({"filename": asset.get("original_filename") or asset.get("name"), "source_kind": asset.get("source_kind")})
    print(json.dumps({"has_new": bool(waiting), "count": len(waiting), "next": waiting[:5]}))
    return 0 if waiting else 10


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.list_brands:
        print(json.dumps({"brands": list_brands()}, indent=2))
        return 0
    if args.doctor:
        return run_doctor(args.brand if "--brand" in (argv or sys.argv[1:]) else None)
    if args.undo:
        return run_undo(args.undo)
    if args.yield_today:
        return run_yield_today(args.brand, dry_run=args.dry_run)
    if args.has_new_candidates:
        return run_has_new_candidates(args.brand)
    return run_pipeline(args)


if __name__ == "__main__":
    raise SystemExit(main())
