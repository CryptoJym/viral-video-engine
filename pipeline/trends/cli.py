"""Run with python -m pipeline.trends.cli. Dry runs only write with --out."""

import argparse
from datetime import datetime, timedelta, timezone
import fcntl
import json
import logging
import os
from pathlib import Path
import sys
import tempfile

from .researcher import DENVER, Sweep, load_feedback, make_brief
from .treg_client import CREATOR_INFO_ALIAS, TregClient, TregError


ROOT = Path(__file__).resolve().parents[2]
FEEDBACK_LEDGER = Path(os.environ.get("FEEDBACK_LEDGER_PATH") or (ROOT / "state" / "feedback-ledger.json")).expanduser()
LATEST = Path("state/trends/latest-trend-brief.json")


class FixtureClient:
    """Synthetic, age-relative responses travel through the live parsers and scorer."""

    def __init__(self, now, profile):
        self.date = (now - timedelta(hours=2)).isoformat()
        self.topics = {topic["query"]: topic for topic in profile["topics"]}
        self.default_topic = profile["topics"][0]
        self.calls = 0
        self.spend_usd = 0.0

    def call(self, endpoint, **params):
        self.calls += 1
        query = params.get("q") or params.get("query") or params.get("search")
        topic = self.topics.get(query, self.default_topic)
        text = f"{topic['terms'][0]} for small business. Our CRM handoff took 6 hours."
        number = str(list(self.topics.values()).index(topic) + 1)
        row = {"text": text, "created_at": self.date, "views": 8000, "likes": 110}
        profile = {"username": "zapier", "name": "Fixture Creator", "followers": 3000}
        if endpoint == "treg.tiktok.search.videos":
            return {"output": {"videos": [
                {"aweme_id": "900" + number, "desc": text, "create_time": self.date,
                 "author": {"unique_id": "fixture-creator", "uid": "1234"},
                 "statistics": {"play_count": 8000, "digg_count": 110}}
            ]}}
        if endpoint == "tikhub.x.tiktok-ads-get-trends-hashtag-list":
            return {"data": {"items": [{"hashtagName": "AIOperations", "vv": 8000}]}}
        if endpoint == "tikhub.x.tiktok-web-fetch-trending-searchwords":
            return {"data": {"trending_search_words": [{"trendingSearchWord": "business process automation"}]}}
        if endpoint == "anyapi.tiktok.trending_hashtags":
            return {"output": {"data": {"items": [{"hashtag": "crmautomation", "views": 8000}]}}}
        if endpoint.startswith("treg.x."):
            if endpoint.endswith("profile"):
                return {"output": profile}
            return {"output": {"posts": [{**row, "id_str": "100" + number, "user": profile}]}}
        if endpoint.startswith("treg.instagram."):
            if endpoint.endswith("profile"):
                return {"output": profile}
            key = "reels" if endpoint.endswith("reels") else "posts"
            return {"output": {key: [{**row, "code": "IG" + number, "owner": profile}]}}
        if endpoint == "treg.youtube.channel.profile":
            return {"output": {"name": "Fixture Channel", "subscribers": "2.3K"}}
        if endpoint == "scrapecreators.x.v1-youtube-shorts-trending":
            return {"shorts": [{"id": "A0B1C2D3E4F", "title": text, "publishedAt": self.date}]}
        if endpoint.startswith("youtube."):
            video = {"id": "A0B1C2D3E4F", "snippet": {"title": text, "publishedAt": self.date,
                     "channelTitle": "Fixture Channel", "resourceId": {"videoId": "A0B1C2D3E4F"}},
                     "statistics": {"viewCount": "18000", "likeCount": "42"}}
            return {"items": [video]}
        if endpoint == "treg.linkedin.company.profile":
            return {"output": profile}
        if "linkedin" in endpoint:
            key = "elements" if endpoint.startswith("harvestapi.") else "posts"
            return {key: [{**row, "linkedinUrl": "https://www.linkedin.com/posts/fixture-" + number,
                           "author": profile}]}
        if endpoint == CREATOR_INFO_ALIAS:
            return {"data": {"creator_info": {"unique_id": "fixture-creator", "follower_count": 1200}}}
        if "video-list-analytics" in endpoint:
            return {"data": {"segments": [{"timed_lists": [
                {"video_meta": {"item_id": "9001", "name": text, "publish_time": self.date}, "vv_cnt": 500}
            ]}]}}
        if "instagram" in endpoint and "followers" in endpoint:
            return {"data": {"data": {"items": [{"id": "2"}]}}}
        if "follower" in endpoint:
            return {"data": {"followers": [{"id": "2"}], "total": 3200}}
        raise AssertionError(endpoint)

    def telemetry(self):
        return {"treg_calls": 0, "fixture_calls": self.calls, "treg_spend_usd": 0.0}


def _atomic_json(path: Path, text: str) -> None:
    safe_text = text.encode("utf-8", errors="replace").decode("utf-8")
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
            temp = Path(file.name)
            file.write(safe_text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def write_brief(brief: dict, target: Path) -> Path:
    stamp = datetime.fromisoformat(brief["generated_at_iso"]).astimezone(DENVER).strftime("%Y%m%d-%H%M")
    archive = target.with_name(f"trend-brief-{stamp}.json")
    text = json.dumps(brief, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    target.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(target.parent, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        # A slow older sweep can still be archived but must not clobber current data.
        try:
            previous = datetime.fromisoformat(json.loads(target.read_text(encoding="utf-8"))["generated_at_iso"])
            incoming = datetime.fromisoformat(brief["generated_at_iso"])
            newer_latest = previous.tzinfo is not None and previous > incoming
        except (OSError, ValueError, TypeError, KeyError):
            newer_latest = False
        if newer_latest:
            if not archive.exists():
                _atomic_json(archive, text)
        else:
            _atomic_json(archive, text)
            if archive != target:
                _atomic_json(target, text)
    finally:
        os.close(fd)
    return archive


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--brand", default="utlyze-receipts", choices=("utlyze-receipts",))
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Use offline fixtures. Pass --out to save them.")
    mode.add_argument("--live", action="store_true", help="Run the priced Treg sweep.")
    parser.add_argument("--feedback-ledger", type=Path, default=FEEDBACK_LEDGER)
    parser.add_argument("--out", type=Path, help=f"Path for latest JSON (live default {LATEST}).")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    now = datetime.now(timezone.utc).replace(microsecond=0)
    profile_path = ROOT / "brands" / args.brand / "trend-profile.json"
    try:
        profile = json.loads(profile_path.read_text(encoding="utf-8"))
        feedback = load_feedback(args.feedback_ledger.expanduser())
    except (OSError, ValueError):
        parser.exit(1, "Could not read the trend profile.\n")

    client = FixtureClient(now, profile) if args.dry_run else TregClient(warning_usd=profile["spend_warning_usd"])
    sweep = Sweep(client, profile)
    default_latest = (ROOT / LATEST) if Path.cwd() == Path("/") else LATEST
    target = args.out.expanduser() if args.out else (default_latest if args.live else None)
    telemetry = {"mode": "dry-run" if args.dry_run else "live", "status": "failed"}
    try:
        cookie = "fixture-cookie" if args.dry_run else os.getenv("TREG_TIKTOK_CREATOR_COOKIE", "").strip()
        items = sweep.collect(now, cookie)
        generated = now if args.dry_run else datetime.now(timezone.utc).replace(microsecond=0)
        brief = make_brief(items, profile, feedback, generated, client.spend_usd)
        telemetry["trends"] = len(brief["trends"])
        if args.live and not brief["trends"] and sweep.errors:
            raise TregError("Incomplete sweep yielded no publishable trends. Latest brief retained.")
        if target is not None:
            archive = write_brief(brief, target)
            telemetry.update(latest=str(target), archive=str(archive))
        else:
            print(json.dumps(brief, indent=2, ensure_ascii=False))
        telemetry["status"] = "partial" if sweep.errors or sweep.skips else "ok"
        return 0
    except TregError as exc:
        logging.error("%s", exc)
        return 1
    except (OSError, ValueError) as exc:
        logging.error("Trend brief could not be written (%s).", type(exc).__name__)
        return 1
    finally:
        telemetry.update(client.telemetry(), signals=sweep.counts, failures=dict(sweep.errors), skipped=sweep.skips)
        if telemetry.get("treg_spend_warning"):
            logging.warning("Treg sweep went over its soft spend warning.")
        print(json.dumps(telemetry, sort_keys=True), file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
