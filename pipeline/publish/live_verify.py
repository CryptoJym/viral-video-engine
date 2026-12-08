"""Live-URL publication verifier and top-tenth hit-gate scorer for winner-only syndication."""

from __future__ import annotations

import datetime as dt
import json
import sys
import urllib.error
import urllib.request
from typing import Any

USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def verify_live_url(url: str, *, timeout: int = 15) -> dict[str, Any]:
    """Verify that a published post URL resolves live (not just Zernio plan read-back)."""
    target = str(url or "").strip()
    checked_at = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    if not target.startswith(("http://", "https://")):
        return {
            "url": target,
            "live": False,
            "http_status": None,
            "final_url": None,
            "checked_at": checked_at,
            "error": "invalid_url_scheme",
        }

    last_err: str | None = None
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(target, method=method, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = int(getattr(resp, "status", 200))
                final_url = str(resp.geturl() or target)
                if 200 <= status < 400:
                    return {
                        "url": target,
                        "live": True,
                        "http_status": status,
                        "final_url": final_url,
                        "method": method,
                        "checked_at": checked_at,
                        "error": None,
                    }
                last_err = f"http_{status}"
        except urllib.error.HTTPError as exc:
            # Some platforms reject HEAD with 403/405; retry with GET before declaring failure.
            if method == "HEAD" and exc.code in (400, 403, 405, 501):
                continue
            return {
                "url": target,
                "live": False,
                "http_status": int(exc.code),
                "final_url": str(getattr(exc, "url", target)),
                "method": method,
                "checked_at": checked_at,
                "error": f"http_{exc.code}",
            }
        except Exception as exc:  # noqa: BLE001
            last_err = str(exc)
            if method == "HEAD":
                continue

    return {
        "url": target,
        "live": False,
        "http_status": None,
        "final_url": None,
        "checked_at": checked_at,
        "error": last_err or "unreachable",
    }


def evaluate_hit_gate(
    views: int,
    *,
    account_median: float,
    account_views: list[int] | None = None,
    hit_multiplier: float = 10.0,
    top_tenth_percentile: float = 90.0,
) -> dict[str, Any]:
    """Score a video against account median (10x hit) and top-tenth percentile for winner-only syndication."""
    v = max(0, int(views))
    med = max(0.0, float(account_median))
    ratio = round(v / med, 2) if med > 0 else (float("inf") if v > 0 else 0.0)
    is_hit = med > 0 and v >= (med * float(hit_multiplier))

    percentile: float | None = None
    in_top_tenth = False
    if account_views:
        clean = [max(0, int(x)) for x in account_views]
        below = sum(1 for x in clean if x < v)
        percentile = round((below / len(clean)) * 100.0, 1)
        in_top_tenth = percentile >= float(top_tenth_percentile)

    eligible = bool(is_hit or in_top_tenth)
    return {
        "views": v,
        "account_median": med,
        "ratio_to_median": ratio,
        "is_hit": is_hit,
        "percentile": percentile,
        "in_top_tenth": in_top_tenth,
        "eligible_for_syndication": eligible,
    }


def main(argv: list[str] | None = None) -> int:
    urls = list(sys.argv[1:] if argv is None else argv)
    if not urls:
        print("usage: python3 -m pipeline.publish.live_verify URL [URL...]", file=sys.stderr)
        return 2
    results = [verify_live_url(u) for u in urls]
    print(json.dumps(results, indent=2))
    return 0 if all(r["live"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
