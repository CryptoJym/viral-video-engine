"""Treg REST transport and USD price pins from treg.to/catalog/endpoints (2026-12-04)."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


class TregError(RuntimeError):
    """A safe-to-log error; never contains headers, body, or request parameters."""


class TregAuthError(TregError):
    """The run cannot continue without credentials."""


class BlockedEndpointError(TregError):
    """An endpoint is forbidden before the client can do any I/O."""


BLOCKLIST = ("influencersclub.", "leadsforge.", "x.x.", "justoneapi.", "village.", "douyin-")
ROUTE_CAP = "0.005"
CREATOR_INFO = "tikhub.x.tiktok-analytics-fetch-creator-info-and-milestones"
CREATOR_INFO_ALIAS = "tikhub.x.tiktok-analytics-fetch-creator-info"


@dataclass(frozen=True)
class Endpoint:
    method: str
    price_micro: int  # Flat estimate or routed starting price in millionths of a USD.


ENDPOINTS = {
    "tikhub.x.tiktok-ads-get-trends-hashtag-list": Endpoint("POST", 1000),
    "tikhub.x.tiktok-web-fetch-trending-searchwords": Endpoint("GET", 1000),
    "anyapi.tiktok.trending_hashtags": Endpoint("POST", 1200),
    "treg.tiktok.search.videos": Endpoint("POST", 1000),
    "treg.x.user.profile": Endpoint("POST", 190),
    "treg.x.user.posts": Endpoint("POST", 450),
    "treg.x.search.posts": Endpoint("POST", 750),
    "treg.instagram.user.profile": Endpoint("POST", 840),
    "treg.instagram.user.posts": Endpoint("POST", 900),
    "treg.instagram.search.reels": Endpoint("POST", 1500),
    "treg.instagram.hashtag.posts": Endpoint("POST", 1880),
    "youtube.youtube.video.detail": Endpoint("GET", 0),
    "youtube.youtube.channel.videos.uploads": Endpoint("GET", 0),
    "treg.youtube.channel.profile": Endpoint("POST", 900),
    "scrapecreators.x.v1-youtube-shorts-trending": Endpoint("GET", 1880),
    "treg.linkedin.user.posts": Endpoint("POST", 900),
    "treg.linkedin.company.profile": Endpoint("POST", 900),
    "tikhub.x.linkedin-web-v2-get-company-posts": Endpoint("GET", 1000),
    "scrapecreators.x.v1-linkedin-search-posts": Endpoint("GET", 1880),
    "harvestapi.linkedin.post.search": Endpoint("GET", 4000),
    "tikhub.x.tiktok-app-v3-fetch-user-follower-list": Endpoint("GET", 1000),
    "tikhub.x.twitter-web-fetch-user-followers": Endpoint("GET", 1000),
    "tikhub.x.instagram-v2-fetch-user-followers": Endpoint("GET", 2000),
    CREATOR_INFO: Endpoint("GET", 1000),
    "tikhub.x.tiktok-creator-get-video-list-analytics": Endpoint("POST", 1000),
}


def _load_treg_cli_auth() -> tuple[str, str]:
    cfg_path = Path.home() / ".treg" / "config.json"
    if not cfg_path.is_file():
        return "", ""
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "", ""
    if not isinstance(cfg, dict):
        return "", ""
    token = str(cfg.get("token") or "").strip()
    org = str(cfg.get("active_org") or "").strip()
    return token, org


def load_api_key() -> str:
    key = os.getenv("TREG_API_KEY", "").strip()
    if not key:
        try:
            result = subprocess.run(
                [str(Path.home() / "bin" / "infisical-secret"), "TREG_API_KEY"],
                capture_output=True, text=True, check=True, timeout=8,
                env={**os.environ, "INFISICAL_SECRET_CACHE_TTL": "0", "INFISICAL_SECRET_REVISION": "0"},
            )
            key = result.stdout.strip()
        except (OSError, ValueError, subprocess.SubprocessError):
            key, _ = _load_treg_cli_auth()
            if not key:
                raise TregAuthError("TREG_API_KEY unavailable from environment, Infisical, or ~/.treg/config.json") from None
    if not key or not all(33 <= ord(char) <= 126 for char in key):
        raise TregAuthError("TREG_API_KEY is empty or invalid")
    return key


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _charged_micro(header: str | None, reported: object = None) -> int | None:
    for amount in (header, reported):
        if (type(amount) is int and amount >= 0) or (isinstance(amount, str) and amount.isascii() and amount.isdigit() and len(amount) < 19):
            return int(amount)
    return None


class TregClient:
    def __init__(self, *, opener=None, warning_usd: float = 0.11):
        self._open = opener or build_opener(_NoRedirect()).open
        self._key: str | None = None
        self._org: str = ""
        self._spend_micro = 0
        self.calls = 0
        self.estimated_calls = 0
        self.warning_usd = warning_usd

    @property
    def spend_usd(self) -> float:
        return self._spend_micro / 1_000_000

    def telemetry(self) -> dict:
        return {
            "treg_calls": self.calls,
            "treg_spend_usd": self.spend_usd,
            "treg_calls_estimated_from_pins": self.estimated_calls,
            "treg_spend_warning_usd": self.warning_usd,
            "treg_spend_warning": self.spend_usd > self.warning_usd,
        }

    def call(self, endpoint_id: str, **params) -> dict | list:
        if endpoint_id.strip().casefold().startswith(BLOCKLIST):
            raise BlockedEndpointError("Treg endpoint is blocklisted")
        if endpoint_id == CREATOR_INFO_ALIAS:
            endpoint_id = CREATOR_INFO
        if endpoint_id not in ENDPOINTS:
            raise TregError("Treg endpoint has no price pin")

        pin = ENDPOINTS[endpoint_id]
        if self._key is None:
            self._key = load_api_key()
            _, self._org = _load_treg_cli_auth()
        url = "https://treg.to/call/" + endpoint_id
        headers = {
            "X-Treg-Token": self._key,
            "X-Treg-Key-Protocol": "1",
            "Accept": "application/json",
            "X-Treg-Route-Max-Cost": ROUTE_CAP,
        }
        if self._org:
            headers["X-Treg-Org"] = self._org
        if endpoint_id.startswith("treg."):
            headers["X-Treg-Route-Exclude"] = "influencersclub,leadsforge,x,justoneapi,village,douyin"

        data = None
        if pin.method == "GET" and params:
            url += "?" + urlencode(params)
        elif pin.method == "POST":
            data = json.dumps(params).encode("utf-8")
            headers["Content-Type"] = "application/json"

        request = Request(url, data=data, headers=headers, method=pin.method)
        charge = None
        self.calls += 1
        try:
            with self._open(request, timeout=20) as response:
                charge = _charged_micro(response.headers.get("X-Treg-Cost-Micro"))
                if response.status == 202:
                    raise TregError(f"{endpoint_id}: provider request pending")
                if response.headers.get("X-Treg-Upstream-Failed"):
                    raise TregError(f"{endpoint_id}: upstream call failed")
                payload = json.load(response)
                if isinstance(payload, dict):
                    route = payload.get("_treg") or {}
                    if isinstance(route, dict):
                        if charge is None:
                            charge = _charged_micro(None, route.get("charged_micro"))
                        if route.get("outcome") == "pending":
                            raise TregError(f"{endpoint_id}: provider request pending")
                    if payload.get("success") is False or (
                        endpoint_id.startswith("tikhub.") and payload.get("code", 200) != 200
                    ):
                        raise TregError(f"{endpoint_id}: upstream call failed")
                elif not isinstance(payload, list):
                    raise TregError(f"{endpoint_id}: unexpected response type")
                return payload
        except HTTPError as exc:
            charge = _charged_micro(exc.headers.get("X-Treg-Cost-Micro") if exc.headers else None)
            if charge is None and exc.code in (401, 402, 403, 422):
                charge = 0
            exc.close()
            if exc.code == 401 and (endpoint_id.startswith("treg.") or self.calls == 1):
                raise TregAuthError("Treg rejected TREG_API_KEY (HTTP 401)") from None
            raise TregError(f"{endpoint_id}: HTTP {exc.code}") from None
        except (OSError, ValueError):
            raise TregError(f"{endpoint_id}: network or JSON response error") from None
        finally:
            if charge is None:
                self.estimated_calls += 1
                charge = pin.price_micro
            self._spend_micro += charge
