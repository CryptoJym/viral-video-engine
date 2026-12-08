"""Collect public social signals, then rank recent evidence for the SMB brief."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from math import ceil, isfinite, log10
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from zoneinfo import ZoneInfo
import json
import logging
import re

from .treg_client import CREATOR_INFO_ALIAS, TregAuthError, TregError


SCHEMA_VERSION = "utlyze-trend-brief/1"
DENVER = ZoneInfo("America/Denver")
LOGGER = logging.getLogger(__name__)
SIGNALS = ("tiktok", "x", "instagram", "youtube", "linkedin", "creator_graph", "creator_analytics")
HOSTS = {
    "tiktok": ("tiktok.com",),
    "x": ("x.com", "twitter.com"),
    "instagram": ("instagram.com",),
    "youtube": ("youtube.com", "youtu.be"),
    "linkedin": ("linkedin.com",),
}


@dataclass(frozen=True)
class Item:
    platform: str
    kind: str
    url: str
    creator: str
    excerpt: str
    posted_at: datetime | None
    views: int
    likes: int
    engagement: int
    user_id: str
    sec_user_id: str
    video_id: str
    followers: int


def _dict(value):
    return value if isinstance(value, dict) else {}


def _get(row, *keys):
    for key in keys:
        value = row.get(key)
        if value is not None and value != "":
            return value
    return None


def _text(*values):
    for value in values:
        if isinstance(value, str) and value.strip():
            return " ".join(value.split())
    return ""


def _id(value):
    if isinstance(value, str) and re.fullmatch(r"[\w.\-]+", value, flags=re.ASCII):
        return value
    if type(value) is int and value >= 0:
        return str(value)
    return ""


def _count(value):
    try:
        if isinstance(value, str):
            value = value.replace(",", "")
            suffix = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([kmb])(?:\s+views)?", value, flags=re.I)
            if suffix:
                value = float(suffix[1]) * {"k": 1000, "m": 1_000_000, "b": 1_000_000_000}[suffix[2].lower()]
        return max(0, int(value))
    except (OverflowError, TypeError, ValueError):
        return 0


def _posted_at(value):
    if isinstance(value, dict):
        value = _get(value, "timestamp", "date")
    try:
        if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdecimal()):
            stamp = float(value)
            if stamp >= 100_000_000_000:
                stamp /= 1000
            return datetime.fromtimestamp(stamp, timezone.utc)
        if isinstance(value, str):
            try:
                parsed = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
            except ValueError:
                parsed = parsedate_to_datetime(value)
            return parsed.replace(tzinfo=parsed.tzinfo or timezone.utc).astimezone(timezone.utc)
    except (OverflowError, OSError, TypeError, ValueError):
        pass
    return None


def _public_url(value, platform):
    try:
        parts = urlsplit(_text(value))
        host = parts.hostname or ""
        if parts.scheme not in ("https", "http") or not parts.path or not any(
            host == domain or host.endswith("." + domain) for domain in HOSTS[platform]
        ):
            return ""
        query = ""
        if platform == "youtube" and parts.path == "/watch":
            video = _id(parse_qs(parts.query).get("v", [""])[0])
            if not video:
                return ""
            query = "?" + urlencode({"v": video})
        return f"https://{host}{parts.path}{query}"
    except ValueError:
        return ""


def _rows(payload, collections):
    """Follow only known provider envelopes, never nested related/profile objects."""
    if isinstance(payload, list):
        yield from (row for row in payload if isinstance(row, dict))
        return
    if isinstance(payload, dict):
        for key in ("output", *collections, "data"):
            child = payload.get(key)
            if isinstance(child, (list, dict)) and (child or key == "output"):
                yield from _rows(child, collections)
                return
        if collections == () or "video_meta" in payload:
            yield payload


def _analytics_rows(payload):
    for row in _rows(payload, ("segments", "timed_lists", "videos", "items", "list")):
        if "video_meta" in row or any(k in row for k in ("item_id", "video_id", "title")):
            yield row
        elif isinstance(row.get("timed_lists"), list):
            yield from _analytics_rows(row["timed_lists"])


def _normalize(row, platform, kind, subject=""):
    row = _dict(row.get("node") or row.get("aweme_info") or row.get("item") or row)
    author = _dict(_get(row, "author", "user", "owner", "creator", "channel"))
    snippet = _dict(row.get("snippet"))
    legacy = _dict(row.get("legacy"))
    if legacy:
        x_user = _dict(_dict(_dict(row.get("core")).get("user_results")).get("result"))
        author = {**_dict(x_user.get("legacy")), **_dict(x_user.get("core")), **author}
        row = {**legacy, **row}
    if kind == "profile":
        row = {**row, **_dict(row.get("creator_info"))}
        author = row
    handle = _id(_get(author, "username", "screen_name", "unique_id", "uniqueId", "handle"))
    handle = handle or _id(_get(row, "username", "authorUsername", "channelHandle", "screen_name"))
    creator = _text(handle, author.get("name"), author.get("nickname"), author.get("full_name"),
                    snippet.get("channelTitle"), row.get("channelName"), row.get("channelTitle"),
                    row.get("authorName"), row.get("creator"), row.get("author"), row.get("owner"), subject)
    caption = row.get("caption")
    captions = _dict(row.get("edge_media_to_caption")).get("edges") or []
    if not caption and isinstance(captions, list) and captions:
        caption = _dict(_dict(captions[0]).get("node")).get("text")
    video_meta = _dict(row.get("video_meta"))
    excerpt = _text(row.get("hashtagName"), row.get("hashtag"), row.get("trendingSearchWord"),
                    row.get("full_text"), row.get("fullText"), row.get("text"), caption,
                    _dict(caption).get("text"), row.get("content"), row.get("commentary"),
                    row.get("desc"), snippet.get("title"), row.get("title"), video_meta.get("name"),
                    row.get("description"), row.get("biography"), row.get("bio"))
    if snippet.get("title") and snippet.get("description"):
        excerpt += " " + _text(snippet["description"])

    metrics = {}
    for key in ("statistics", "stats", "engagement", "public_metrics"):
        metrics.update(_dict(row.get(key)))
    metrics.update(row)
    views = _count(_get(metrics, "views", "view_count", "viewCount", "play_count", "playCount",
                        "video_view_count", "video_play_count", "play_count_24h", "vv", "vv_cnt")
                   or _dict(row.get("views")).get("count"))
    if isinstance(metrics.get("views"), dict):
        views = _count(metrics["views"].get("count"))
    likes = _count(_get(metrics, "likes", "like_count", "likeCount", "digg_count", "diggCount", "favorite_count")
                   or _dict(row.get("edge_liked_by")).get("count"))
    engagement = likes + _count(_get(metrics, "comment_count", "commentCount", "comments", "reply_count", "replyCount", "replies"))
    engagement += _count(_get(metrics, "share_count", "shareCount", "shares", "retweet_count", "retweetCount", "retweets", "repost_count", "reposts"))
    posted = _posted_at(_get(row, "published_at", "publishedAt", "datePublished", "postedAt", "publishedDate",
                            "posted_at", "create_time", "createTime", "created_at", "createdAt", "taken_at",
                            "taken_at_timestamp", "createdUtc", "created", "date", "timestamp", "publishDate", "pubDate")
                        or video_meta.get("publish_time") or snippet.get("publishedAt"))
    user_id = _id(_get(author, "uid", "id", "user_id", "id_str", "rest_id", "userId") or _get(row, "user_id", "author_user_id"))
    sec_user_id = _id(_get(author, "sec_uid", "secUid", "sec_user_id") or row.get("sec_user_id"))
    video = _id(_dict(snippet.get("resourceId")).get("videoId") or _dict(row.get("id")).get("videoId") or
                _get(row, "videoId", "video_id", "item_id", "aweme_id", "id_str", "rest_id", "id") or video_meta.get("item_id"))
    url = _public_url(_get(row, "url", "postUrl", "post_url", "webVideoUrl", "share_url",
                           "video_url", "videoUrl", "linkedinUrl", "linkedin_url", "permalink", "link")
                      or _dict(row.get("share_info")).get("share_url"), platform)
    if not url and kind == "post":
        if platform == "tiktok" and video:
            url = f"https://www.tiktok.com/@{handle or '_'}/video/{video}"
        elif platform == "x" and video:
            url = f"https://x.com/{handle or 'i/web'}/status/{video}"
        elif platform == "instagram":
            shortcode = _id(_get(row, "shortcode", "code"))
            if shortcode:
                url = f"https://www.instagram.com/p/{shortcode}/"
        elif platform == "youtube" and video:
            url = f"https://www.youtube.com/watch?v={video}"
    if platform == "youtube" and url:
        parts = urlsplit(url)
        video = (parse_qs(parts.query).get("v") or [video])[0] if parts.path == "/watch" else (
            _id(parts.path.rstrip("/").split("/")[-1]) or video
        )
    if kind == "pulse":
        if not excerpt:
            return None
        if "trendingSearchWord" in row:
            url = "https://www.tiktok.com/search?" + urlencode({"q": excerpt})
        elif _id(excerpt.lstrip("#")):
            url = "https://www.tiktok.com/tag/" + excerpt.lstrip("#")
    if kind == "post" and not excerpt and not url:
        return None
    if kind == "profile" and not creator:
        return None
    followers = _count(_get(row, "followers", "follower_count", "followers_count", "subscribers"))
    return Item(platform, kind, url, creator, excerpt[:480], posted, views, likes, engagement,
                user_id, sec_user_id, video, followers)


class Sweep:
    """One bounded pass, with dependent probes driven by IDs from the first page."""

    def __init__(self, client, profile):
        self.client = client
        self.profile = profile
        self.seeds = profile["seeds"]
        self.counts = dict.fromkeys(SIGNALS, 0)
        self.errors = Counter()
        self.skips = {}

    def _call(self, signal, endpoint, **params):
        try:
            return self.client.call(endpoint, **params)
        except TregAuthError:
            raise
        except TregError as exc:
            self.errors[signal] += 1
            LOGGER.warning("%s", exc)
            return {}

    def _items(self, signal, endpoint, platform, fields, *, kind="post", subject="", **params):
        payload = self._call(signal, endpoint, **params)
        rows = _analytics_rows(payload) if "video-list-analytics" in endpoint else _rows(payload, fields)
        items = [item for row in rows if (item := _normalize(row, platform, kind, subject))]
        self.counts[signal] += len(items)
        return items

    def tiktok(self):
        items = self._items("tiktok", "tikhub.x.tiktok-ads-get-trends-hashtag-list", "tiktok", ("items",),
                            kind="pulse", limit=20, country_code=self.profile["region"], time_range=7)
        items += self._items("tiktok", "tikhub.x.tiktok-web-fetch-trending-searchwords", "tiktok",
                             ("trending_search_words",), kind="pulse")
        items += self._items("tiktok", "anyapi.tiktok.trending_hashtags", "tiktok", ("items",), kind="pulse",
                             limit=20, period=7, region=self.profile["region"])
        for topic in self.profile["topics"]:
            items += self._items("tiktok", "treg.tiktok.search.videos", "tiktok", ("videos", "search_item_list", "aweme_list"), q=topic["query"], limit=12)
        return items

    def x(self):
        name = self.seeds["x_username"]
        items = self._items("x", "treg.x.user.profile", "x", (), kind="profile", username=name)
        items += self._items("x", "treg.x.user.posts", "x", ("posts",), subject=name, username=name)
        for topic in self.profile["topics"]:
            items += self._items("x", "treg.x.search.posts", "x", ("posts",), q=topic["query"])
        return items

    def instagram(self):
        name = self.seeds["instagram_username"]
        items = self._items("instagram", "treg.instagram.user.profile", "instagram", (), kind="profile", username=name)
        items += self._items("instagram", "treg.instagram.user.posts", "instagram", ("posts",),
                             subject=name, username=name)
        items += self._items("instagram", "treg.instagram.hashtag.posts", "instagram", ("posts",),
                             hashtag=self.seeds["instagram_hashtag"])
        for topic in self.profile["topics"]:
            items += self._items("instagram", "treg.instagram.search.reels", "instagram", ("reels",), q=topic["query"])
        return items

    def youtube(self):
        channel = self.seeds["youtube_channel_id"]
        items = self._items("youtube", "treg.youtube.channel.profile", "youtube", (), kind="profile", channel_id=channel)
        uploads = self._items("youtube", "youtube.youtube.channel.videos.uploads", "youtube", ("items",),
                              part="snippet", playlistId="UU" + channel[2:], maxResults=12)
        shorts = self._items("youtube", "scrapecreators.x.v1-youtube-shorts-trending", "youtube",
                             ("shorts", "videos", "items", "results"))
        ids = list(dict.fromkeys(item.video_id for item in uploads + shorts if re.fullmatch(r"[\w-]{11}", item.video_id, re.ASCII)))
        if ids:
            items += self._items("youtube", "youtube.youtube.video.detail", "youtube", ("items",),
                                 part="snippet,statistics", id=",".join(ids[:50]))
        else:
            self.skips["youtube.video.detail"] = "no video IDs"
        return items + uploads + shorts

    def linkedin(self):
        person = self.seeds["linkedin_person"]
        company = self.seeds["linkedin_company"]
        items = self._items("linkedin", "treg.linkedin.user.posts", "linkedin", ("posts",), subject=person.rstrip("/").split("/")[-1], linkedin_url=person)
        items += self._items("linkedin", "treg.linkedin.company.profile", "linkedin", (), kind="profile", linkedin_url=company)
        items += self._items("linkedin", "tikhub.x.linkedin-web-v2-get-company-posts", "linkedin",
                             ("posts", "items", "elements", "updates"), subject=company.rstrip("/").split("/")[-1], url=company, sort_by="recent")
        for index, topic in enumerate(self.profile["topics"]):
            if index % 2:
                items += self._items("linkedin", "harvestapi.linkedin.post.search", "linkedin",
                                     ("elements",), search=topic["query"], postedLimit="week", page=1)
            else:
                items += self._items("linkedin", "scrapecreators.x.v1-linkedin-search-posts", "linkedin",
                                     ("posts",), query=topic["query"], date_posted="last-week")
        return items

    def creator_graph(self, creator):
        items = []
        targets = [
            ("x", "tikhub.x.twitter-web-fetch-user-followers", self.seeds["x_username"],
             {"screen_name": self.seeds["x_username"]}),
            ("instagram", "tikhub.x.instagram-v2-fetch-user-followers", self.seeds["instagram_username"],
             {"username": self.seeds["instagram_username"]}),
        ]
        if creator:
            params = {"user_id": creator.user_id} if creator.user_id.isdecimal() or not creator.sec_user_id else {"sec_user_id": creator.sec_user_id}
            targets.append(("tiktok", "tikhub.x.tiktok-app-v3-fetch-user-follower-list",
                            creator.creator, {**params, "count": 10, "min_time": 0}))
        else:
            self.skips["tiktok.followers"] = "no creator ID in TikTok search results"
        for platform, endpoint, name, params in targets:
            payload = self._call("creator_graph", endpoint, **params)
            # Follower pages corroborate creator identity and scale. Individual follower rows stay out of the brief.
            data = _dict(_dict(payload).get("data"))
            data = _dict(data.get("data")) or data
            sample = data.get("followers", data.get("items"))
            total = _get(data, "total", "followers_count", "follower_count")
            if isinstance(sample, list) or total is not None:
                self.counts["creator_graph"] += 1
                items.append(Item(platform, "profile", "", name, "", None, 0, 0, 0, "", "", "", _count(total)))
        return items

    def creator_analytics(self, creator, now, cookie=""):
        items = []
        if creator and creator.user_id.isdecimal():
            items += self._items("creator_analytics", CREATOR_INFO_ALIAS, "tiktok", (),
                                 kind="profile", subject=creator.creator, user_id=creator.user_id)
        else:
            self.skips["tiktok.creator_info"] = "no numeric user ID in TikTok search results"
        if cookie:
            since = now.astimezone(DENVER).date() - timedelta(days=3)
            items += self._items("creator_analytics", "tikhub.x.tiktok-creator-get-video-list-analytics",
                                 "tiktok", ("segments",), cookie=cookie, start_date=since.strftime("%m-%d-%Y"), page=0)
        else:
            self.skips["tiktok.creator_video_list"] = "TREG_TIKTOK_CREATOR_COOKIE unavailable"
        return items

    def collect(self, now, cookie=""):
        tiktok = self.tiktok()
        candidates = [item for item in tiktok if item.creator and (item.user_id or item.sec_user_id)]
        creator = max(candidates, key=lambda item: (item.user_id.isdecimal(), _velocity(item, now)), default=None)
        return (tiktok + self.x() + self.instagram() + self.youtube() + self.linkedin()
                + self.creator_graph(creator) + self.creator_analytics(creator, now, cookie))


@dataclass(frozen=True)
class Feedback:
    version: str
    topic_weights: dict
    hook_weights: dict

    def multiplier(self, topic, format_name):
        topic_keys = (topic["topic"], _slug(topic["topic"]), topic["category"], topic["query"])
        hook_keys = (topic["hook"], _slug(topic["hook"]), format_name)
        return _weight(self.topic_weights, topic_keys) * _weight(self.hook_weights, hook_keys)


def _weight(weights, keys):
    normalized = {str(key).casefold(): value for key, value in weights.items()}
    for key in keys:
        raw = normalized.get(key.casefold())
        if isinstance(raw, dict):
            raw = raw.get("multiplier", raw.get("weight"))
        if isinstance(raw, bool):
            continue
        try:
            value = float(raw)
        except (OverflowError, TypeError, ValueError):
            continue
        if isfinite(value) and value >= 0:
            return value
    return 1.0


def load_feedback(path: Path) -> Feedback:
    try:
        data = _dict(json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return Feedback("absent", {}, {})
    except (OSError, ValueError):
        LOGGER.warning("Feedback ledger unreadable. Using neutral weights.")
        return Feedback("unreadable", {}, {})
    weights = _dict(data.get("weights"))
    version = _get(data, "version", "ledger_version", "schema_version", "updated_at_iso")
    return Feedback(
        str(version) if isinstance(version, (str, int)) else "unversioned",
        _dict(data.get("topic_weights", weights.get("topics"))),
        _dict(data.get("hook_weights", weights.get("hooks"))),
    )


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")


def _words(text):
    text = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", text)
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    return " " + _slug(text).replace("-", " ") + " "


def _matches(text, terms):
    return sum(_words(term) in text for term in terms)


def _hours(item, now):
    if item.posted_at is None:
        return None
    age = (now - item.posted_at).total_seconds() / 3600
    return age if age >= 0 else None


def _velocity(item, now):
    age = _hours(item, now)
    if item.kind != "post" or age is None:
        return 0
    rate = (item.views + 12 * item.engagement) / max(1, age)
    return min(80, 20 * log10(1 + rate))


def _authority(excerpt):
    if re.search(r"\b\d[\d,.]*\s*(?:%|hours?\b|minutes?\b|days?\b|dollars?\b)|\$\s*\d", excerpt):
        return 92, "PROOF"
    if re.search(r"\b(?:myth|stop|instead|wrong|rarely|backfires)\b", excerpt, re.I):
        return 85, "MYTH"
    if re.search(r"\b(?:framework|checklist|policy|scorecard|approval gate)\b", excerpt, re.I):
        return 80, "FRAME"
    if re.search(r"\b(?:how to|step|walkthrough|tutorial|example)\b", excerpt, re.I):
        return 72, "HOW"
    return 50, "LESSON"


@dataclass(frozen=True)
class ItemScore:
    smb_ops_relevance: int
    viral_velocity: float
    authority_angle_score: int
    feedback_multiplier: float
    recommended_format: str

    @property
    def composite(self):
        return (0.50 * self.smb_ops_relevance + 0.30 * self.viral_velocity
                + 0.20 * self.authority_angle_score) * self.feedback_multiplier


def score_item(item, topic, profile, feedback, now, platforms=1):
    terms = _words(item.excerpt)
    topic_hits = _matches(terms, topic["terms"])
    domain_hits = _matches(terms, profile["operations_terms"])
    consumer_hits = _matches(terms, profile["consumer_terms"])
    relevance = max(0, min(100, 50 * min(1, topic_hits) + 13 * domain_hits
                           + 10 * max(0, topic_hits - 1) - 37 * consumer_hits))
    authority, format_name = _authority(item.excerpt)
    velocity = min(100, _velocity(item, now) + 5 * max(0, platforms - 1))
    return ItemScore(relevance, velocity, authority, feedback.multiplier(topic, format_name), format_name)


def _graph_notes(evidence, items):
    labels = []
    creators = {(item.platform, _slug(item.creator)) for item in evidence if item.creator}
    audience_sizes = defaultdict(int)
    for item in items:
        key = item.platform, _slug(item.creator)
        if item.kind == "profile" and key in creators:
            audience_sizes[key] = max(audience_sizes[key], item.followers)
    for item in evidence:
        audience = audience_sizes.get((item.platform, _slug(item.creator)))
        label = f"{item.creator} ({item.platform}, {audience:,} followers or subscribers)" if audience else ""
        if label and label not in labels:
            labels.append(label)
    return ", ".join(labels[:3]) if labels else "No matching creator audience counts."


def _evidence_key(item):
    if item.kind == "post" and item.video_id and item.platform in {"tiktok", "x", "youtube"}:
        return item.platform, item.video_id
    return item.platform, item.url.rstrip("/")


def make_brief(items, profile, feedback, now, spend_usd):
    ranked = []
    date = now.astimezone(DENVER).strftime("%Y%m%d")
    for topic in profile["topics"]:
        eligible = {}
        for item in items:
            score = score_item(item, topic, profile, feedback, now)
            if score.smb_ops_relevance < 50 or not item.url or item.kind not in {"post", "pulse"}:
                continue
            age = _hours(item, now)
            if item.posted_at is not None and (age is None or age >= profile["lookback_hours"]):
                continue
            key = _evidence_key(item)
            prior = eligible.get(key)
            if prior is None or (item.posted_at is not None, item.views, item.engagement) > (
                prior.posted_at is not None, prior.views, prior.engagement
            ):
                eligible[key] = item
        timed = [item for item in eligible.values() if item.kind == "post" and item.posted_at is not None]
        if not timed:
            continue

        platforms = {item.platform for item in timed}
        scored = [(item, score_item(item, topic, profile, feedback, now, len(platforms))) for item in timed]
        scored.sort(key=lambda entry: entry[1].composite, reverse=True)
        _, lead_score = scored[0]
        # Deadline starts from the last timed observation. Undated lists and
        # repeated sweeps cannot refresh the window.
        lifetime = 18 if lead_score.viral_velocity >= 75 else 30
        lifetime += 6 * (len(platforms) - 1)
        deadline = max(item.posted_at for item in timed) + timedelta(hours=lifetime)
        if deadline <= now:
            continue

        # Include the best post from each confirmed platform before repeated sources.
        evidence = []
        represented = set()
        for item, _ in scored:
            if item.platform not in represented:
                evidence.append(item)
                represented.add(item.platform)
        evidence.extend(item for item, _ in scored if item not in evidence)
        evidence.extend(item for item in eligible.values() if item.posted_at is None)
        evidence = evidence[:8]
        trend_id = f"{_slug(topic['topic'])}-{date}-01"
        ranked.append((lead_score.composite, {
            "trend_id": trend_id,
            "topic": topic["topic"],
            "category": topic["category"],
            "composite_score": round(min(100, lead_score.composite), 1),
            "viral_window_hours": ceil((deadline - now).total_seconds() / 3600),
            "publish_by_iso": deadline.isoformat(timespec="seconds"),
            "source_platforms": sorted({item.platform for item in evidence}),
            "evidence_items": [
                {"platform": item.platform, "url": item.url, "creator": item.creator,
                 "views": item.views, "likes": item.likes, "excerpt": item.excerpt}
                for item in evidence
            ],
            "smb_owner_hook": topic["hook"],
            "authority_angle": topic["angle"],
            "recommended_format": lead_score.recommended_format,
            "funnel_cta_url": (f"{profile['funnel_url']}?utm_source={{platform}}&utm_medium={{medium}}"
                               "&utm_campaign={trend_id}&utm_content={post_id}"),
            "branded_hashtag": profile["branded_hashtag"],
            "topic_hashtags": topic["hashtags"],
            "creator_graph_notes": _graph_notes(evidence, items),
        }))
    ranked.sort(key=lambda entry: (-entry[0], entry[1]["trend_id"]))
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at_iso": now.isoformat(timespec="seconds"),
        "brand_id": profile["brand_id"],
        "target_icp": profile["target_icp"],
        "feedback_ledger_version": feedback.version,
        "treg_spend_usd": spend_usd,
        "trends": [trend for _, trend in ranked],
    }
