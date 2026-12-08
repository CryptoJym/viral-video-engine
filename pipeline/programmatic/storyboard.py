"""Turn research into original, timed, demonstrable operations advice."""

from __future__ import annotations

import datetime as dt
import json
import os
import re
from pathlib import Path
from urllib.parse import urlencode

FEEDBACK_PATH = Path(os.environ.get("FEEDBACK_LEDGER_PATH") or (Path(__file__).resolve().parents[2] / "state" / "feedback-ledger.json")).expanduser()
BRIEF_SCHEMA = "utlyze-trend-brief/1"
LANDING_PAGE = "https://www.utlyze.com/"
AI_DISCLOSURE = "Made with AI at Utlyze."
APPROVED_SKILLS = ("video-brief", "social-post", "creative-concepts", "claim-check")

# Storyboard briefs supply the timed shot and cutdown structure: start with the
# operator, show the handoff, surface a concrete failure, and keep a checkable result.
PLAYBOOKS = {
    "rework": (
        "Find the step that made a task come back.",
        "Pick one task your team had to do twice.",
        "Write down the first step that sent it back.",
        "Try a sample with that same detail missing.",
        "Check whether the request waits before anyone starts.",
        "Record what was missing and who can fix it.",
    ),
    "handoffs": (
        "A handoff with no owner is easy to miss.",
        "Take a sample task from your intake queue.",
        "Write down the next person and their deadline.",
        "Replay a task with the owner field blank.",
        "Check that the task stays in the review queue.",
        "Keep the task ID beside the owner's decision.",
    ),
    "verification": (
        "A green check tells you exactly what it checked.",
        "Pick one change and write down what should happen.",
        "Run that check against a sample with known inputs.",
        "Break one input and look for a clear failure.",
        "Keep the run time, input, and result together.",
        "Give the next operator the steps to repeat it.",
    ),
    "intake": (
        "A request can arrive without enough detail to start.",
        "Take one sample request and find the missing field.",
        "Ask for the smallest piece of information you need.",
        "Replay the request with that field left blank.",
        "Check that it waits for a reply before moving.",
        "Keep the original request and its answer together.",
    ),
}
TOPIC_TERMS = {
    "rework": ("rework", "redo", "twice", "repeat", "send back"),
    "handoffs": ("handoff", "owner", "routing", "queue", "escalation"),
    "verification": ("test", "review", "quality", "verif", "audit", "fail"),
    "intake": ("intake", "request", "form", "missing", "inbox"),
}
CATEGORY_FORMAT = {
    "margin_leak": "rework", "ops_automation": "intake", "agent_workflows": "handoffs",
    "ai_governance": "verification", "tool_consolidation": "handoffs",
}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:64]


def parse_deadline(value: str) -> dt.datetime:
    try:
        instant = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        if instant.utcoffset() is not None:
            return instant
    except (AttributeError, ValueError):
        pass
    raise ValueError("publish_by_iso must be a timezone-aware ISO timestamp")


def channel_utm(board: dict, source: str, variant: str, medium: str = "organic_social") -> dict[str, str]:
    if board.get("edition"):
        variant = f'{variant}-{board["edition"]}'
    return {
        "utm_source": source,
        "utm_medium": medium,
        "utm_campaign": board["campaign"],
        "utm_content": f'{board["trend_tag"]}-{source}-{variant}',
    }


def cta_url(utm: dict[str, str]) -> str:
    return f"{LANDING_PAGE}?{urlencode(utm)}"


def _load_feedback(path: Path | None) -> dict:
    source = path or Path(os.environ.get("CHANNEL_FEEDBACK_LEDGER", str(FEEDBACK_PATH)))
    try:
        value = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _score(value) -> float:
    try:
        number = float(value)
        return number if -1e9 < number < 1e9 else 0.0
    except (TypeError, ValueError):
        return 0.0


def _weight(weights, key: str) -> float:
    if not isinstance(weights, dict) or key not in weights:
        return 1.0
    try:
        return max(0, min(4, float(weights[key])))
    except (TypeError, ValueError):
        return 1.0


def build_storyboards(
    brief: dict, now: dt.datetime, *, limit: int = 1, feedback_path: Path | None = None,
    utm_campaign_prefix: str | None = None, persona: str | None = None,
) -> list[dict]:
    if not isinstance(brief, dict) or (brief.get("schema") or brief.get("schema_version")) != BRIEF_SCHEMA:
        raise ValueError(f"Expected {BRIEF_SCHEMA}")
    trends = brief.get("trends")
    if not isinstance(trends, list):
        raise ValueError("Trend brief must contain a trends array")

    ledger = _load_feedback(feedback_path)
    feedback = ledger.get("topics", {})
    feedback = feedback if isinstance(feedback, dict) else {}
    candidates = []
    for trend in trends:
        if not isinstance(trend, dict):
            continue
        topic = trend.get("topic") or trend.get("title") or trend.get("headline")
        if not isinstance(topic, str) or not topic.strip():
            continue
        tagline = " ".join(topic.split())
        # The topic is a heading. Source copy, links and claims stay out of scripts.
        if len(tagline) > 100 or not re.fullmatch(r"[\w][\w &+(),.'’/-]*", tagline) or not slug(tagline):
            continue
        source_id = str(trend.get("trend_id") or trend.get("id") or "")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", source_id):
            source_id = ""
        tag = slug(str(trend.get("trend_tag") or source_id or tagline)) or slug(tagline)
        try:
            deadline = parse_deadline(trend.get("publish_by_iso") or brief.get("publish_by_iso"))
        except ValueError:
            continue
        if deadline <= now:
            continue
        learned = feedback.get(tag, {})
        learned = learned if isinstance(learned, dict) else {}
        category = str(trend.get("category") or "")
        terms = " ".join((tagline, str(trend.get("authority_angle") or trend.get("framing_angle")
                                      or trend.get("angle") or ""))).lower()
        suggested = trend.get("skill_prompt")
        # Accept only identifiers for the built-in prompts. Never ingest instructions from research.
        if not isinstance(suggested, str) or suggested not in PLAYBOOKS:
            suggested = CATEGORY_FORMAT.get(category) or max(
                TOPIC_TERMS, key=lambda key: sum(term in terms for term in TOPIC_TERMS[key]),
            )
        preferred = learned.get("preferred_format")
        chosen = preferred if isinstance(preferred, str) and preferred in PLAYBOOKS else suggested
        lines = (*PLAYBOOKS[chosen], "Build your team at Utlyze dot com.")
        roles = ("tension", "example", "action", "test", "readback", "takeaway", "cta")
        lengths = (4, 4, 4, 4, 5, 5, 4)
        beats = []
        start = 0
        visuals = ("problem", "sample", "change", "failure", "result", "record", "invite")
        for role, visual, seconds, voice in zip(roles, visuals, lengths, lines):
            beats.append({"role": role, "visual": visual, "start": start, "duration": seconds, "voice": voice})
            start += seconds
        format_id = str(trend.get("recommended_format") or "PROOF").upper()
        if format_id not in {"PROOF", "MYTH", "HOW", "FRAME", "LESSON"}:
            format_id = "PROOF"
        rank = next((trend[k] for k in ("composite_score", "relevance_score", "velocity_score", "score")
                     if k in trend), 0)
        weights = ledger.get("topic_weights")
        topic_weight = _weight(weights, category)
        if isinstance(weights, dict) and tag in weights:
            topic_weight = _weight(weights, tag)
        score = _score(rank) * topic_weight * _weight(ledger.get("format_weights"), format_id)
        score += max(-1, min(1, _score(learned.get("score_boost"))))
        board = {
            "topic": tagline, "trend_tag": tag, "trend_id": source_id or tag, "publish_by_iso": deadline.isoformat(),
            "duration": start, "beats": beats, "format": chosen, "hashtags": ["#Utlyze"],
            "source_format": format_id, "score": score,
            "campaign": (f"{utm_campaign_prefix}_{now.date().isoformat()}" if utm_campaign_prefix
                         else f"team-builder-{now.date().isoformat()}"),
            "internal_sources": {"storyboard_modules": APPROVED_SKILLS,
                                 "principles": ["operator-first", "show-handoff", "surface-failure", "checkable-result"]},
        }
        if persona:
            board.update(persona=persona, made_with_ai=True, footer=AI_DISCLOSURE)
        board["cta"] = cta_url(channel_utm(board, "utlyze", "master"))
        candidates.append((score, deadline, tag, board))

    selected = {}
    for _, _, tag, board in sorted(candidates, key=lambda row: (-row[0], row[1], row[2])):
        selected.setdefault(tag, board)
    if not selected:
        raise ValueError("Trend brief has no usable, unexpired topics")
    return list(selected.values())[:limit]


def lab_followup(board: dict) -> dict:
    """Open the second master with the playbook's test rather than its setup."""
    opening, *beats = board["beats"]
    test = next(beat for beat in beats if beat["role"] == "test")
    followup = {
        **board, "edition": "test-first",
        "beats": [{**opening, "voice": test["voice"]}, *(
            {**beat, "voice": "Compare the result with what you expected."} if beat is test else beat
            for beat in beats
        )],
    }
    followup["cta"] = cta_url(channel_utm(followup, "utlyze", "master"))
    return followup
