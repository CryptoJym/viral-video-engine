"""Controlled A/B Experiment Tracker & Camille Proof Gate (`exp-2026-12-less-is-more`).

Measures whether clean 'Less is More' packaging + Official TikTok Draft Inbox
(`tiktokSettings.draft: true`) or clean Direct API matches native iPhone performance
on @of1ai (and preemptively via Instagram Trial Reels) before onboarding external creators.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sqlite3
import statistics
import sys
import uuid
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.config import load_brand_config, load_dotenv, resolve_path, write_json_atomic
from pipeline.publish.live_verify import verify_live_url
from pipeline.publish.zernio_client import ZernioClient

DEFAULT_EXPERIMENT_FILE = os.environ.get("AB_EXPERIMENT_FILE") or "~/viral-video-engine/state/ab-experiment.json"
DEFAULT_SOCIAL_DB = os.environ.get("AB_SOCIAL_DB") or "~/viral-video-engine/state/social_hq.db"

ALLOWED_ARMS = {
    "native_phone": "Apple Photos 'Ready to Post - TikTok' -> native iPhone upload",
    "tiktok_draft_inbox": "Official TikTok Draft Inbox API (tiktokSettings.draft=true) -> 1-tap native phone publish",
    "clean_direct_api": "Clean Less-is-More edit (0 URLs, 0 AI footer, 0 bars) -> Zernio Direct API",
    "ig_trial_reel": "Preemptive Instagram Reels via Meta Graph API Trial Reels (SS_PERFORMANCE)",
}


def _experiment_path(explicit: str | Path | None = None) -> Path:
    raw = explicit or os.environ.get("AB_EXPERIMENT_FILE") or DEFAULT_EXPERIMENT_FILE
    return resolve_path(raw)


def default_experiment_doc() -> dict[str, Any]:
    return {
        "schema": "less-is-more-ab/1",
        "experiment_id": "exp-2026-12-less-is-more",
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "owner": "James Brady (@of1ai)",
        "goal": (
            "Isolate delivery pipe vs. packaging on @of1ai (and preemptively IG Trial Reels) "
            "to prove automated 'Less is More' edits match organic reach before onboarding Camille."
        ),
        "locked_controls": {
            "caption_style": "authentic_short (<100 chars, 0 promo URLs, 0 false AI footer)",
            "visual_style": "full-bleed 9:16 portrait, Loop-2B Vision Frame Gate, clean MP4 metadata",
            "vetting_gate": "fail-closed 3-layer multimodal vetting (Vision + qwen3.8:27b-mlx)",
            "cadence_spacing": "max 1 A/B post per day (no burst cannibalization)",
            "duration_bucket_sec": [55, 180],
        },
        "arms": dict(ALLOWED_ARMS),
        "camille_proof_gate": {
            "min_verified_posts_per_arm": 4,
            "min_median_views_ratio_vs_native": 0.85,
            "min_like_rate_pct": 4.0,
            "target_arms": ["tiktok_draft_inbox", "clean_direct_api"],
        },
        "entries": [],
    }


def load_experiment(path: Path | None = None) -> dict[str, Any]:
    p = _experiment_path(path)
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    doc = default_experiment_doc()
    write_json_atomic(p, doc)
    return doc


def save_experiment(doc: dict[str, Any], path: Path | None = None) -> Path:
    p = _experiment_path(path)
    write_json_atomic(p, doc)
    return p


def register_entry(
    *,
    arm: str,
    title: str,
    video_path: str = "",
    caption: str = "",
    duration_sec: float | None = None,
    zernio_post_id: str | None = None,
    live_url: str | None = None,
    notes: str = "",
    experiment_file: Path | None = None,
) -> dict[str, Any]:
    if arm not in ALLOWED_ARMS:
        raise ValueError(f"Unknown arm {arm!r}; expected one of {sorted(ALLOWED_ARMS)}")
    doc = load_experiment(experiment_file)
    entry_id = f"ab-{dt.date.today().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6]}"
    entry = {
        "entry_id": entry_id,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "arm": arm,
        "title": str(title).strip(),
        "caption": str(caption).strip(),
        "video_path": str(video_path).strip(),
        "duration_sec": float(duration_sec) if duration_sec is not None else None,
        "zernio_post_id": str(zernio_post_id).strip() if zernio_post_id else None,
        "live_url": str(live_url).strip() if live_url else None,
        "live_verified_at": None,
        "metrics": None,
        "status": "live" if live_url else ("in_draft_inbox" if arm == "tiktok_draft_inbox" else "ready"),
        "notes": notes,
    }
    doc.setdefault("entries", []).append(entry)
    save_experiment(doc, experiment_file)
    return entry


def record_live_url(
    entry_id: str,
    live_url: str,
    *,
    verify: bool = True,
    experiment_file: Path | None = None,
) -> dict[str, Any]:
    doc = load_experiment(experiment_file)
    target = None
    for e in doc.get("entries") or []:
        if e.get("entry_id") == entry_id:
            target = e
            break
    if target is None:
        raise KeyError(f"Experiment entry not found: {entry_id}")
    v_res = verify_live_url(live_url) if verify else {"live": True, "skipped": True}
    target["live_url"] = live_url.strip()
    target["live_verification"] = v_res
    if v_res.get("live"):
        target["live_verified_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        target["status"] = "live_verified"
    save_experiment(doc, experiment_file)
    return target


def _extract_post_id_from_url(url: str | None) -> str | None:
    if not url:
        return None
    m = re.search(r"/(?:video|reel|p)/([A-Za-z0-9_-]+)", url)
    return m.group(1) if m else None


def _sync_metrics_from_db(doc: dict[str, Any], db_path: Path) -> dict[str, Any]:
    baseline = {"organic_n": 0, "organic_median_views": 404.0, "organic_like_rate_pct": 4.58}
    if not db_path.is_file():
        return baseline
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    try:
        # Recent organic baseline on @of1ai
        org_rows = con.execute(
            """
            SELECT p.views, p.likes
            FROM posts p JOIN accounts a ON a.account_id = p.account_id
            WHERE p.platform='tiktok' AND a.handle='@of1ai' AND COALESCE(p.is_automated, 0)=0
              AND p.published_at >= '2026-11-15'
            """
        ).fetchall()
        if org_rows:
            vs = [int(r["views"] or 0) for r in org_rows]
            ls = [int(r["likes"] or 0) for r in org_rows]
            baseline = {
                "organic_n": len(vs),
                "organic_median_views": round(float(statistics.median(vs)), 1),
                "organic_like_rate_pct": round((sum(ls) / max(sum(vs), 1)) * 100.0, 2),
            }

        for e in doc.get("entries") or []:
            pid = _extract_post_id_from_url(e.get("live_url"))
            zid = e.get("zernio_post_id")
            row = None
            if pid:
                row = con.execute(
                    "SELECT views, likes, comments, shares, saves, duration_sec, published_at FROM posts WHERE platform_post_id = ? LIMIT 1",
                    (pid,),
                ).fetchone()
            if row is None and zid:
                row = con.execute(
                    "SELECT views, likes, comments, shares, saves, duration_sec, published_at FROM posts WHERE zernio_post_id = ? LIMIT 1",
                    (zid,),
                ).fetchone()
            if row is not None:
                v = int(row["views"] or 0)
                l = int(row["likes"] or 0)
                c = int(row["comments"] or 0)
                s = int(row["shares"] or 0)
                e["metrics"] = {
                    "views": v,
                    "likes": l,
                    "comments": c,
                    "shares": s,
                    "saves": int(row["saves"] or 0),
                    "like_rate_pct": round((l / max(v, 1)) * 100.0, 2),
                    "published_at": row["published_at"],
                    "synced_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                }
                if e.get("status") != "live_verified":
                    e["status"] = "live_synced"
    finally:
        con.close()
    return baseline



def resolve_autopost_experiment_file(
    ap_cfg: dict[str, Any] | None = None,
    explicit: str | Path | None = None,
) -> Path:
    """Resolve the A/B experiment JSON path without hardcoding machine-local paths."""
    if explicit:
        return resolve_path(explicit)
    cfg = ap_cfg or {}
    env_key = str(cfg.get("experiment_file_env") or "AB_EXPERIMENT_FILE").strip()
    env_val = os.environ.get(env_key) if env_key else None
    raw = env_val or cfg.get("experiment_file") or DEFAULT_EXPERIMENT_FILE
    return resolve_path(str(raw))


def evaluate_clean_direct_autopost_gate(
    rendered_info: dict[str, Any],
    brand_cfg: dict[str, Any],
    *,
    today_local_iso: str,
    clip_publish_ok: bool = True,
    experiment_file: Path | None = None,
) -> tuple[bool, str]:
    """Check all 6 safety gates before auto-publishing a triple-loop clip via Clean Direct API."""
    ap_cfg = (
        ((brand_cfg.get("native_handpost_pack") or {}).get("phone_override_mode") or {})
        .get("clean_direct_ab_autopost")
        or {}
    )
    if not bool(ap_cfg.get("enabled")):
        return False, "autopost_disabled"
    if not clip_publish_ok:
        return False, "clip_quality_floor_failed"
    if bool(ap_cfg.get("require_loop3_qc_passed", True)):
        if not bool(rendered_info.get("qc_passed")):
            return False, "loop3_qc_failed"
        l3 = rendered_info.get("loop3_review") or {}
        if l3.get("ran") and not bool(l3.get("ready_to_publish")):
            return False, "loop3_editorial_rejected"
        min_score = float(ap_cfg.get("min_loop3_overall_score", 7.0))
        score = l3.get("overall_score")
        if score is not None and float(score) < min_score:
            return False, f"loop3_score_below_min:{score}<{min_score}"

    exp_path = resolve_autopost_experiment_file(ap_cfg, explicit=experiment_file)
    doc = load_experiment(exp_path)
    entries = [e for e in (doc.get("entries") or []) if e.get("arm") == "clean_direct_api"]

    target_cap = int(ap_cfg.get("target_arm_cap", 5))
    if len(entries) >= target_cap:
        return False, f"ab_experiment_cap_reached:{len(entries)}>={target_cap}"

    max_per_day = int(ap_cfg.get("max_posts_per_day", 1))
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(str(brand_cfg.get("timezone") or "America/Denver"))
    today_count = 0
    for e in entries:
        raw_ts = str(e.get("created_at") or "")
        if not raw_ts:
            continue
        try:
            day_local = dt.datetime.fromisoformat(raw_ts.replace("Z", "+00:00")).astimezone(tz).date().isoformat()
        except ValueError:
            day_local = raw_ts[:10]
        if day_local == today_local_iso:
            today_count += 1
    if today_count >= max_per_day:
        return False, f"daily_autopost_cap_reached:{today_count}>={max_per_day}"

    return True, "ok"


def build_scoreboard(
    *,
    experiment_file: Path | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    doc = load_experiment(experiment_file)
    actual_db = resolve_path(db_path or DEFAULT_SOCIAL_DB)
    baseline = _sync_metrics_from_db(doc, actual_db)
    save_experiment(doc, experiment_file)

    gate = doc.get("camille_proof_gate") or {}
    min_n = int(gate.get("min_verified_posts_per_arm") or 4)
    min_ratio = float(gate.get("min_median_views_ratio_vs_native") or 0.85)
    min_lr = float(gate.get("min_like_rate_pct") or 4.0)

    arm_stats: dict[str, Any] = {}
    for arm in ALLOWED_ARMS:
        entries = [e for e in (doc.get("entries") or []) if e.get("arm") == arm]
        measured = [e for e in entries if isinstance(e.get("metrics"), dict) and e["metrics"].get("views") is not None]
        vs = [int(e["metrics"]["views"]) for e in measured]
        ls = [int(e["metrics"]["likes"]) for e in measured]
        cs = [int(e["metrics"]["comments"]) for e in measured]
        shs = [int(e["metrics"]["shares"]) for e in measured]
        arm_stats[arm] = {
            "registered": len(entries),
            "measured": len(measured),
            "median_views": round(float(statistics.median(vs)), 1) if vs else None,
            "mean_views": round(float(statistics.mean(vs)), 1) if vs else None,
            "like_rate_pct": round((sum(ls) / max(sum(vs), 1)) * 100.0, 2) if vs else None,
            "avg_comments": round(float(statistics.mean(cs)), 1) if cs else None,
            "avg_shares": round(float(statistics.mean(shs)), 1) if shs else None,
            "hits_1k": sum(1 for v in vs if v >= 1000),
        }

    # Reference median: Arm A native_phone if >= 2 measured, else @of1ai recent organic baseline
    native_med = (
        arm_stats["native_phone"]["median_views"]
        if arm_stats["native_phone"]["measured"] >= 2 and arm_stats["native_phone"]["median_views"]
        else baseline["organic_median_views"]
    )
    verdict = "COLLECTING_DATA"
    winning_arm: str | None = None
    gate_notes: list[str] = []
    for target_arm in (gate.get("target_arms") or ["tiktok_draft_inbox", "clean_direct_api"]):
        st = arm_stats.get(target_arm) or {}
        if st.get("measured", 0) < min_n:
            gate_notes.append(f"{target_arm}: {st.get('measured', 0)}/{min_n} measured posts")
            continue
        ratio = (float(st["median_views"] or 0.0) / max(float(native_med or 1.0), 1.0))
        lr = float(st["like_rate_pct"] or 0.0)
        if ratio >= min_ratio and lr >= min_lr:
            verdict = "READY_FOR_CAMILLE"
            winning_arm = target_arm
            gate_notes.append(f"{target_arm}: PASS (median ratio {ratio:.2f}x >= {min_ratio}x, like rate {lr:.2f}% >= {min_lr}%)")
        else:
            if verdict != "READY_FOR_CAMILLE":
                verdict = "TUNE_NEEDED"
            gate_notes.append(f"{target_arm}: BELOW GATE (median ratio {ratio:.2f}x, like rate {lr:.2f}%)")

    return {
        "experiment_id": doc.get("experiment_id"),
        "reference_native_median_views": native_med,
        "recent_organic_baseline": baseline,
        "arms": arm_stats,
        "camille_proof_verdict": verdict,
        "winning_arm": winning_arm,
        "gate_notes": gate_notes,
        "experiment_file": str(_experiment_path(experiment_file)),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ab_experiment", description="Controlled Less-is-More A/B experiment CLI")
    parser.add_argument("--experiment-file", default="", help="Override path to ab-experiment.json")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="Initialize experiment JSON if missing")

    p_reg = sub.add_parser("register", help="Register a video entry under an A/B arm")
    p_reg.add_argument("--arm", required=True, choices=sorted(ALLOWED_ARMS))
    p_reg.add_argument("--title", required=True)
    p_reg.add_argument("--video", default="")
    p_reg.add_argument("--caption", default="")
    p_reg.add_argument("--duration", type=float, default=None)
    p_reg.add_argument("--zernio-id", default="")
    p_reg.add_argument("--url", default="")
    p_reg.add_argument("--notes", default="")

    p_url = sub.add_parser("record-url", help="Attach & verify live URL for a registered entry")
    p_url.add_argument("--entry-id", required=True)
    p_url.add_argument("--url", required=True)
    p_url.add_argument("--no-verify", action="store_true")

    p_draft = sub.add_parser("push-draft", help="Send a clean vertical MP4 to TikTok mobile Draft Inbox & register Arm B")
    p_draft.add_argument("--brand", default="utlyze-receipts")
    p_draft.add_argument("--video", required=True)
    p_draft.add_argument("--caption", required=True)
    p_draft.add_argument("--title", default="")
    p_draft.add_argument("--dry-run", action="store_true")

    p_direct = sub.add_parser("push-direct", help="Publish a triple-loop clean MP4 hands-free via Clean Direct API & register Arm C")
    p_direct.add_argument("--brand", default="utlyze-receipts")
    p_direct.add_argument("--video", required=True)
    p_direct.add_argument("--caption", default="")
    p_direct.add_argument("--title", default="")
    p_direct.add_argument("--duration", type=float, default=None)
    p_direct.add_argument("--dry-run", action="store_true")

    p_rep = sub.add_parser("report", help="Sync social_hq.db metrics and print Camille Proof Gate scoreboard")
    p_rep.add_argument("--db", default="")

    args = parser.parse_args(argv)
    exp_file = Path(args.experiment_file) if args.experiment_file else None

    if args.cmd == "init":
        doc = load_experiment(exp_file)
        print(json.dumps({"ok": True, "experiment_id": doc["experiment_id"], "file": str(_experiment_path(exp_file))}, indent=2))
        return 0

    if args.cmd == "register":
        entry = register_entry(
            arm=args.arm,
            title=args.title,
            video_path=args.video,
            caption=args.caption,
            duration_sec=args.duration,
            zernio_post_id=args.zernio_id or None,
            live_url=args.url or None,
            notes=args.notes,
            experiment_file=exp_file,
        )
        print(json.dumps(entry, indent=2))
        return 0

    if args.cmd == "record-url":
        entry = record_live_url(args.entry_id, args.url, verify=not args.no_verify, experiment_file=exp_file)
        print(json.dumps(entry, indent=2))
        return 0

    if args.cmd == "push-draft":
        load_dotenv(Path(os.environ["AB_ACCOUNTS_ENV"]).expanduser() if os.environ.get("AB_ACCOUNTS_ENV") else None)
        cfg = load_brand_config(args.brand)
        pub = cfg.get("publishing") or {}
        acct = str((pub.get("account_defaults") or {}).get("tiktok") or (pub.get("accounts") or {}).get("tiktok") or "").strip()
        if not acct or acct.startswith("${"):
            print(json.dumps({"ok": False, "error": "missing_tiktok_account_id"}), file=sys.stderr)
            return 2
        zc = ZernioClient()
        vpath = resolve_path(args.video)
        res = zc.send_to_tiktok_draft_inbox(vpath, account_id=acct, caption=args.caption, brand_cfg=cfg, dry_run=args.dry_run)
        if res.get("ok") and not args.dry_run:
            entry = register_entry(
                arm="tiktok_draft_inbox",
                title=args.title or args.caption[:60],
                video_path=str(vpath),
                caption=res.get("caption") or args.caption,
                zernio_post_id=str(res.get("post_id") or "") or None,
                notes="Pushed via official Zernio TikTok Draft Inbox (tiktokSettings.draft=true)",
                experiment_file=exp_file,
            )
            res["ab_entry"] = entry
        print(json.dumps(res, indent=2))
        return 0 if res.get("ok") else 1

    if args.cmd == "push-direct":
        load_dotenv(Path(os.environ["AB_ACCOUNTS_ENV"]).expanduser() if os.environ.get("AB_ACCOUNTS_ENV") else None)
        cfg = load_brand_config(args.brand)
        pub = cfg.get("publishing") or {}
        acct = str((pub.get("account_defaults") or {}).get("tiktok") or (pub.get("accounts") or {}).get("tiktok") or "").strip()
        if not acct or acct.startswith("${"):
            print(json.dumps({"ok": False, "error": "missing_tiktok_account_id"}), file=sys.stderr)
            return 2
        zc = ZernioClient()
        vpath = resolve_path(args.video)
        res = zc.publish_clean_direct_tiktok(vpath, account_id=acct, caption=args.caption, brand_cfg=cfg, dry_run=args.dry_run)
        if res.get("ok") and not args.dry_run:
            entry = register_entry(
                arm="clean_direct_api",
                title=args.title or (args.caption[:60] if args.caption else vpath.stem),
                video_path=str(vpath),
                caption=res.get("caption") or args.caption,
                duration_sec=args.duration,
                zernio_post_id=str(res.get("post_id") or "") or None,
                live_url=res.get("live_url"),
                notes="Published hands-free via Clean Direct API (triple-loop Less-is-More edit, 0 URLs, 0 AI footer)",
                experiment_file=exp_file,
            )
            res["ab_entry"] = entry
        print(json.dumps(res, indent=2))
        return 0 if res.get("ok") else 1

    if args.cmd == "report":
        board = build_scoreboard(experiment_file=exp_file, db_path=Path(args.db) if args.db else None)
        print(json.dumps(board, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
