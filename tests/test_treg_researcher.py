from contextlib import redirect_stderr
from dataclasses import replace
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from subprocess import CompletedProcess, run
import os
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from pipeline.trends.cli import FixtureClient, ROOT, main, write_brief
from pipeline.trends.researcher import DENVER, SIGNALS, Sweep, load_feedback, make_brief, score_item
from pipeline.trends.treg_client import (
    BlockedEndpointError, CREATOR_INFO, CREATOR_INFO_ALIAS, ENDPOINTS, TregClient, TregError, load_api_key,
)


PROFILE = json.loads((ROOT / "brands/utlyze-receipts/trend-profile.json").read_text())
NOW = datetime(2026, 12, 4, 19, tzinfo=timezone.utc)
TOKEN = "synthetic-test-key"


class Response(io.BytesIO):
    status = 200

    def __init__(self, payload, headers=None):
        super().__init__(json.dumps(payload).encode())
        self.headers = headers or {}


class TrendResearcherTest(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"TREG_API_KEY": TOKEN})
        env.start()
        self.addCleanup(env.stop)

    def test_six_blocked_prefixes_and_unpriced_route_stop_before_any_io(self):
        transport = Mock()
        client = TregClient(opener=transport)
        with patch("pipeline.trends.treg_client.load_api_key") as load:
            for prefix in ("influencersclub.", "leadsforge.", "x.x.", "justoneapi.", "village.", "douyin-"):
                with self.subTest(prefix=prefix), self.assertRaises(BlockedEndpointError):
                    client.call(prefix + "example")
            with self.assertRaises(TregError):
                client.call("unpriced.example")
            load.assert_not_called()
        transport.assert_not_called()
        self.assertEqual(client.spend_usd, 0)

    def test_routed_cap_auth_and_soft_spend_warning(self):
        transport = Mock(side_effect=lambda *_args, **_kw: Response(
            {"output": {"posts": []}, "_treg": {"charged_micro": 5000}}, {"X-Treg-Cost-Micro": "3000"}
        ))
        client = TregClient(opener=transport, warning_usd=0.002)
        for _ in range(2):
            client.call("treg.x.search.posts", q="CRM automation")
        request = transport.call_args.args[0]
        self.assertEqual(request.full_url, "https://treg.to/call/treg.x.search.posts")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("X-treg-route-max-cost"), "0.005")
        self.assertIn("justoneapi", request.get_header("X-treg-route-exclude"))
        self.assertEqual(request.get_header("X-treg-token"), TOKEN)
        self.assertIsNone(request.get_header("Authorization"))
        self.assertEqual(json.loads(request.data), {"q": "CRM automation"})
        self.assertEqual(client.spend_usd, 0.006)
        self.assertTrue(client.telemetry()["treg_spend_warning"])
        self.assertEqual(transport.call_count, 2)
        self.assertNotIn(TOKEN, json.dumps(client.telemetry()))

    def test_fallback_key_stays_in_memory_with_helper_cache_disabled(self):
        with patch.dict(os.environ, {"TREG_API_KEY": ""}), patch(
            "pipeline.trends.treg_client.subprocess.run",
            return_value=CompletedProcess([], 0, TOKEN + "\n"),
        ) as helper:
            self.assertEqual(load_api_key(), TOKEN)
        args, kwargs = helper.call_args
        self.assertEqual(args[0], [str(Path.home() / "bin" / "infisical-secret"), "TREG_API_KEY"])
        self.assertEqual(kwargs["env"]["INFISICAL_SECRET_CACHE_TTL"], "0")
        self.assertTrue(kwargs["capture_output"])

    def test_error_uses_rate_pin_and_redacts_private_provider_body(self):
        error = HTTPError("https://treg.to/", 500, "server error", {}, io.BytesIO(TOKEN.encode()))
        client = TregClient(opener=Mock(side_effect=error))
        with self.assertRaisesRegex(TregError, "HTTP 500") as exc:
            client.call("anyapi.tiktok.trending_hashtags")
        self.assertNotIn(TOKEN, str(exc.exception))
        self.assertEqual(client.spend_usd, 0.0012)
        self.assertEqual(client.telemetry()["treg_calls_estimated_from_pins"], 1)

    def test_all_seven_collectors_through_http_shapes(self):
        fixture = FixtureClient(NOW, PROFILE)
        checked = set()
        calls = {}

        def http(request, *, timeout):
            parts = urlsplit(request.full_url)
            endpoint = parts.path.removeprefix("/call/")
            params = (json.loads(request.data) if request.data else
                      {key: values[0] for key, values in parse_qs(parts.query).items()})
            checked.add(endpoint)
            calls[endpoint] = params
            self.assertEqual(request.get_method(), ENDPOINTS[endpoint].method)
            if endpoint == "treg.x.search.posts":
                return Response({"output": {"posts": [
                    {"id": "10001", "authorUsername": "fixture-creator", "createdUtc": int(NOW.timestamp()) - 3600,
                     "text": "CRM automation cuts handoff time", "viewCount": 123, "replyCount": 2}
                ]}})
            if endpoint == "harvestapi.linkedin.post.search":
                return Response({"elements": [{
                    "linkedinUrl": "https://www.linkedin.com/posts/fixture-harvest?tracking=drop",
                    "content": "Human approval is an audit trail control for SMB",
                    "postedAt": {"timestamp": int(NOW.timestamp() - 3600) * 1000},
                    "engagement": {"likes": 12, "comments": 3}, "author": {"name": "Fixture Owner"}
                }]})
            return Response(fixture.call(CREATOR_INFO_ALIAS if endpoint == CREATOR_INFO else endpoint, **params))

        client = TregClient(opener=http)
        sweep = Sweep(client, PROFILE)
        items = sweep.collect(NOW, "synthetic-cookie")
        self.assertEqual(checked, set(ENDPOINTS))
        self.assertEqual(sweep.errors, {})
        self.assertEqual(sweep.skips, {})
        self.assertEqual(set(sweep.counts), set(SIGNALS))
        self.assertTrue(all(sweep.counts.values()))
        harvest = next(row for row in items if row.creator == "Fixture Owner")
        self.assertEqual((harvest.likes, harvest.engagement, harvest.posted_at),
                         (12, 15, NOW - timedelta(hours=1)))
        self.assertEqual(harvest.url, "https://www.linkedin.com/posts/fixture-harvest")
        self.assertTrue(any(it.platform == "x" and it.views == 123 and it.posted_at for it in items))
        self.assertTrue(any(it.platform == "youtube" and it.views == 18000 for it in items))
        self.assertTrue(any(it.platform == "tiktok" and it.followers == 1200 for it in items))
        self.assertTrue(any(it.views == 500 and it.video_id == "9001" for it in items))
        self.assertEqual(calls["youtube.youtube.video.detail"]["id"], "A0B1C2D3E4F")
        self.assertEqual(calls["youtube.youtube.channel.videos.uploads"]["part"], "snippet")
        self.assertEqual(calls[CREATOR_INFO]["user_id"], "1234")

    def test_feedback_changes_ranking_and_defaults_to_neutral(self):
        items = Sweep(FixtureClient(NOW, PROFILE), PROFILE).collect(NOW)
        with TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "feedback-ledger.json"
            neutral = load_feedback(ledger)
            before = make_brief(items, PROFILE, neutral, NOW, 0)
            promote = before["trends"][-1]["category"]
            ledger.write_text(json.dumps({
                "version": "test-23", "topic_weights": {promote: 1.6},
                "hook_weights": {"proof": {"multiplier": 1.2}},
            }))
            feedback = load_feedback(ledger)
        after = make_brief(items, PROFILE, feedback, NOW, 0)
        self.assertEqual(neutral.version, "absent")
        self.assertEqual(after["feedback_ledger_version"], "test-23")
        self.assertEqual(after["trends"][0]["category"], promote)
        topic = next(topic for topic in PROFILE["topics"] if topic["category"] == promote)
        proof = next(it for it in items if "took 6 hours" in it.excerpt)
        self.assertEqual(score_item(proof, topic, PROFILE, neutral, NOW).feedback_multiplier, 1.0)
        self.assertAlmostEqual(score_item(proof, topic, PROFILE, feedback, NOW).feedback_multiplier, 1.92)

    def test_deadline_expires_and_consumer_hype_loses_relevance(self):
        items = Sweep(FixtureClient(NOW, PROFILE), PROFILE).collect(NOW)
        base = next(it for it in items if it.platform == "x" and it.kind == "post")
        with TemporaryDirectory() as tmp:
            feedback = load_feedback(Path(tmp) / "absent")
        topic = PROFILE["topics"][0]
        gadget = replace(base, excerpt=base.excerpt + " iPhone gadgets gaming")
        self.assertGreater(score_item(base, topic, PROFILE, feedback, NOW).smb_ops_relevance,
                           score_item(gadget, topic, PROFILE, feedback, NOW).smb_ops_relevance)
        late = make_brief(items, PROFILE, feedback, NOW + timedelta(hours=70), 0)
        self.assertEqual(late["trends"], [])

    def test_slow_sweep_cannot_replace_newer_latest(self):
        items = Sweep(FixtureClient(NOW, PROFILE), PROFILE).collect(NOW)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "latest-trend-brief.json"
            feedback = load_feedback(path)
            newer = make_brief(items, PROFILE, feedback, NOW, 0)
            older = make_brief(items, PROFILE, feedback, NOW - timedelta(minutes=10), 0)
            write_brief(newer, path)
            archive = write_brief(older, path)
            self.assertEqual(json.loads(path.read_text()), newer)
            self.assertEqual(json.loads(archive.read_text()), older)

    def test_mock_live_writes_canonical_default_and_keeps_it_after_total_failure(self):
        with TemporaryDirectory() as tmp, redirect_stderr(io.StringIO()), patch.dict(
            os.environ, {"TREG_TIKTOK_CREATOR_COOKIE": "synthetic-cookie"},
        ):
            before = Path.cwd()
            os.chdir(tmp)
            try:
                fake = FixtureClient(datetime.now(timezone.utc), PROFILE)
                with patch("pipeline.trends.cli.TregClient", return_value=fake):
                    self.assertEqual(main(["--live"]), 0)
                target = Path("state/trends/latest-trend-brief.json")
                latest = target.read_bytes()
                archives = list(target.parent.glob("trend-brief-*.json"))
                self.assertEqual(len(archives), 1)
                self.assertEqual(latest, archives[0].read_bytes())
                fake.call = Mock(side_effect=TregError("mock upstream failed"))
                with patch("pipeline.trends.cli.TregClient", return_value=fake):
                    self.assertEqual(main(["--live"]), 1)
                self.assertEqual(target.read_bytes(), latest)
            finally:
                os.chdir(before)

    def test_dry_run_cli_writes_exact_schema_and_archive(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "latest-trend-brief.json"
            process = run(
                [sys.executable, "-B", "-m", "pipeline.trends.cli", "--brand", "utlyze-receipts", "--dry-run",
                 "--feedback-ledger", str(Path(tmp) / "absent"), "--out", str(path)],
                cwd=ROOT, capture_output=True, text=True, check=True,
            )
            telemetry = json.loads(process.stderr)
            brief = json.loads(path.read_text())
            archive = Path(telemetry["archive"])
            self.assertEqual(archive.read_bytes(), path.read_bytes())
            generated = datetime.fromisoformat(brief["generated_at_iso"])
            self.assertEqual(archive.name, generated.astimezone(DENVER).strftime("trend-brief-%Y%m%d-%H%M.json"))
        self.assertEqual(telemetry["treg_calls"], 0)
        self.assertEqual(telemetry["status"], "ok")
        self.assertEqual(set(brief), {"schema_version", "generated_at_iso", "brand_id", "target_icp",
                                      "feedback_ledger_version", "treg_spend_usd", "trends"})
        self.assertEqual(brief["schema_version"], "utlyze-trend-brief/1")
        self.assertEqual(brief["brand_id"], "utlyze-receipts")
        self.assertEqual(brief["target_icp"],
                         "$5M-$50M SMB business owners evaluating AI operations & Managed Intelligence ($5k-$15k+/mo)")
        self.assertEqual(brief["treg_spend_usd"], 0.0)
        self.assertEqual(len(brief["trends"]), 5)
        self.assertEqual(len({row["trend_id"] for row in brief["trends"]}), 5)
        for trend in brief["trends"]:
            self.assertEqual(set(trend), {
                "trend_id", "topic", "category", "composite_score", "viral_window_hours", "publish_by_iso",
                "source_platforms", "evidence_items", "smb_owner_hook", "authority_angle", "recommended_format",
                "funnel_cta_url", "branded_hashtag", "topic_hashtags", "creator_graph_notes",
            })
            self.assertIn(trend["category"], {"ops_automation", "ai_governance", "margin_leak",
                                              "agent_workflows", "tool_consolidation"})
            self.assertIn(trend["recommended_format"], {"MYTH", "HOW", "PROOF", "FRAME", "LESSON"})
            self.assertLess(len(trend["smb_owner_hook"].split()), 7)
            self.assertIsInstance(trend["composite_score"], float)
            self.assertTrue(0 <= trend["composite_score"] <= 100)
            self.assertIsInstance(trend["viral_window_hours"], int)
            self.assertGreater(datetime.fromisoformat(trend["publish_by_iso"]), generated)
            self.assertEqual(trend["branded_hashtag"], "#Utlyze")
            self.assertEqual(trend["funnel_cta_url"], "https://www.utlyze.com/?utm_source={platform}&"
                             "utm_medium={medium}&utm_campaign={trend_id}&utm_content={post_id}")
            self.assertEqual(set(trend["source_platforms"]), {row["platform"] for row in trend["evidence_items"]})
            for item in trend["evidence_items"]:
                self.assertEqual(set(item), {"platform", "url", "creator", "views", "likes", "excerpt"})
                self.assertIsInstance(item["views"], int)
                self.assertIsInstance(item["likes"], int)


if __name__ == "__main__":
    unittest.main()
