"""Pre-ingest & pre-publish content-intent vetting gate (fail-closed).

Prevents non-social recordings (office/server-room IT diagnostics, walking around,
personal/family videos, pitch-black unwatchable footage, silent/ambient clips, or
private 1-on-1 recordings) from ever being rendered or scheduled to public social
channels.

Defense in depth:
  1. Visual + Audio telemetry (6 keyframes -> Apple Vision face count + luminance
     + 3x2 contact sheet + fast 90s Whisper transcript sample & WPM).
  2. Deterministic hard guardrails (internal-ops/diagnostic cues, zero-face phone
     videos, pitch-black footage, near-silent/humming audio).
  3. Local multimodal semantic intent classification via local Ollama
     (`qwen3.8:27b-mlx` vision + text, 100% private/local, $0 cost).
  4. Fail-closed default: any rejection, low confidence (< 0.75), or classifier
     error holds the video safely instead of publishing.
  5. Explicit opt-in fast lane: placing a video in Apple Photos album
     `Approved for TikTok` overrides intent blocking while keeping privacy redaction.
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import os
import re
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageStat

from pipeline.config import REPO_ROOT, resolve_path, write_json_atomic

DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
DEFAULT_OLLAMA_MODEL = "qwen3.8:27b-mlx"
DEFAULT_REJECTED_ALBUM = "Vetting Rejected - Not for Social"
DEFAULT_REVIEW_ALBUM = "Needs Review - Social"
DEFAULT_APPROVED_ALBUM = "Approved for TikTok"
DEFAULT_VETTING_LEDGER = "~/Library/Application Support/UtlyzeVideoPipeline/state/vetting-ledger.json"

ALLOWED_VERDICTS = {
    "APPROVE_SOCIAL",
    "REJECT_INTERNAL_OPS",
    "REJECT_PERSONAL_AMBIENT",
    "REJECT_PRIVATE_OR_CLIENT",
    "REJECT_NO_SPEAKER_ON_CAMERA",
    "REJECT_LOW_SPEECH_AMBIENT",
    "HOLD_FOR_REVIEW",
}

_INTERNAL_OPS_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("server_room", re.compile(r"\bserver\s+room\b", re.I)),
    ("server_racks", re.compile(r"\b(?:there'?s|here'?s)\s+the\s+racks\b", re.I)),
    ("run_diagnostics", re.compile(r"\brun\s+diagnostics\b", re.I)),
    ("model_the_office", re.compile(r"\bmodel\s+the\s+(?:entire\s+)?office\b", re.I)),
    ("more_footage", re.compile(r"\b(?:get|give)\s+you\s+more\s+footage\b", re.I)),
    ("so_you_have_access", re.compile(r"\bso\s+you\s+have\s+access\b", re.I)),
    ("take_screenshots", re.compile(r"\btake\s+screenshots\s+of\s+these\b", re.I)),
    ("comcast_business", re.compile(r"\bcomcast\s+business\b", re.I)),
    ("patch_panel", re.compile(r"\b(?:patch\s+panel|connection\s+hub|ethernet\s+port)\b", re.I)),
    ("whats_connected", re.compile(r"\b(?:which\s+one(?:'s|s|\s+is)\s+connected|see\s+what'?s\s+connected|see\s+where\s+that'?s\s+connected)\b", re.I)),
    ("going_up_stairs", re.compile(r"\bgoing\s+up\s+the\s+stairs\b", re.I)),
    ("rest_of_office", re.compile(r"\b(?:rest\s+of\s+the\s+office|front\s+entrance|main\s+room\s+here)\b", re.I)),
    ("port_numbers", re.compile(r"\b(?:what\s+numbers\s+go\s+to|here'?s\s+numbers\s+that\s+go\s+to|\b[a-z]\d{2}[a-z]\d{2}\b)\b", re.I)),
    ("lot_to_work_with", re.compile(r"\bgives\s+you\s+a\s+lot\s+to\s+work\s+with\b", re.I)),
    ("may_help_may_not", re.compile(r"\bthis\s+may\s+help[,. ]+may\s+not\b", re.I)),
    ("film_everything_in_here", re.compile(r"\bfilm\s+everything\s+in\s+here\b", re.I)),
    ("idea_where_everything_is", re.compile(r"\bidea\s+of\s+where\s+everything'?s\s+at\b", re.I)),
    ("feeds_into_studio", re.compile(r"\bfeeds\s+(?:back\s+)?into\s+the\s+studio\b", re.I)),
    ("disconnected_for_some_reason", re.compile(r"\bdisconnected\s+for\s+some\s+reason\b", re.I)),
)


def _load_extra_internal_ops_patterns() -> list[tuple[str, re.Pattern[str]]]:
    """Optionally load host-specific internal-ops regexes from VETTING_EXTRA_INTERNAL_OPS_PATH."""
    raw_path = os.environ.get("VETTING_EXTRA_INTERNAL_OPS_PATH", "").strip()
    if not raw_path:
        return []
    fpath = Path(raw_path).expanduser()
    if not fpath.is_file():
        return []
    out: list[tuple[str, re.Pattern[str]]] = []
    try:
        for idx, line in enumerate(fpath.read_text(encoding="utf-8").splitlines(), 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if "=" in s:
                name, pat = s.split("=", 1)
                name = name.strip() or f"extra_ops_{idx}"
                pat = pat.strip()
            else:
                name, pat = f"extra_ops_{idx}", s
            if pat:
                try:
                    out.append((name, re.compile(pat, re.I)))
                except re.error:
                    continue
    except OSError:
        return []
    return out

_FILLER_WORDS = frozenset(
    {"hmm", "hm", "uh", "um", "uhh", "umm", "ah", "oh", "ok", "okay", "yeah", "yep", "so", "and", "the", "a", "you", "this", "that", "have", "is", "it"}
)


def vetting_config(brand_cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = dict(((brand_cfg or {}).get("content_vetting")) or {})
    return {
        "enabled": bool(cfg.get("enabled", True)),
        "fail_closed": bool(cfg.get("fail_closed", True)),
        "ollama_url": str(os.environ.get("VETTING_OLLAMA_URL") or cfg.get("ollama_url") or DEFAULT_OLLAMA_URL),
        "ollama_model": str(os.environ.get("VETTING_OLLAMA_MODEL") or cfg.get("ollama_model") or DEFAULT_OLLAMA_MODEL),
        "ollama_timeout_sec": int(cfg.get("ollama_timeout_sec", 60)),
        "min_confidence": float(cfg.get("min_confidence", 0.75)),
        "min_wpm": float(cfg.get("min_wpm", 48.0)),
        "min_words": int(cfg.get("min_words", 30)),
        "min_luma": float(cfg.get("min_luma", 22.0)),
        "min_visible_frame_ratio": float(cfg.get("min_visible_frame_ratio", 0.34)),
        "min_clip_duration_sec": float(cfg.get("min_clip_duration_sec", 15.0)),
        "min_clip_words": int(cfg.get("min_clip_words", 25)),
        "min_batch_craft_score": float(cfg.get("min_batch_craft_score", 6.0)),
        "sample_audio_sec": int(cfg.get("sample_audio_sec", 90)),
        "rejected_album": str(cfg.get("rejected_album") or DEFAULT_REJECTED_ALBUM),
        "review_album": str(cfg.get("review_album") or DEFAULT_REVIEW_ALBUM),
        "approved_album": str(
            ((brand_cfg or {}).get("ingest") or {}).get("apple_photos", {}).get("approved_album")
            or DEFAULT_APPROVED_ALBUM
        ),
    }


class VettingLedger:
    """Persistent ledger of pre-ingest content-vetting decisions."""

    def __init__(self, path: Path | None = None) -> None:
        raw = path or os.environ.get("VETTING_LEDGER_PATH") or DEFAULT_VETTING_LEDGER
        self.path = resolve_path(raw)
        self._data: dict[str, Any] = {"items": {}}
        if self.path.is_file():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and isinstance(loaded.get("items"), dict):
                    self._data = loaded
            except (OSError, json.JSONDecodeError):
                pass

    def _keys(self, *, apple_photos_uuid: str | None = None, sha256: str | None = None) -> list[str]:
        keys: list[str] = []
        if apple_photos_uuid:
            keys.append(f"ap:{apple_photos_uuid.strip().upper()}")
        if sha256 and not sha256.startswith(("apple-photos-uuid:", "explicit:")):
            keys.append(f"sha:{sha256.strip().lower()}")
        return keys

    def get(
        self,
        *,
        apple_photos_uuid: str | None = None,
        sha256: str | None = None,
        brand_id: str | None = None,
    ) -> dict[str, Any] | None:
        items = self._data.get("items") or {}
        for k in self._keys(apple_photos_uuid=apple_photos_uuid, sha256=sha256):
            rec = items.get(k)
            if isinstance(rec, dict):
                if brand_id and rec.get("brand_id") and rec.get("brand_id") != brand_id:
                    continue
                return rec
        return None

    def is_rejected_or_held(
        self,
        *,
        apple_photos_uuid: str | None = None,
        sha256: str | None = None,
        brand_id: str | None = None,
    ) -> dict[str, Any] | None:
        rec = self.get(apple_photos_uuid=apple_photos_uuid, sha256=sha256, brand_id=brand_id)
        if rec and not bool(rec.get("approved")):
            return rec
        return None

    def record(
        self,
        result: dict[str, Any],
        *,
        brand_id: str,
        asset: dict[str, Any],
    ) -> None:
        ap_uuid = str(asset.get("apple_photos_uuid") or "").strip()
        sha = str(asset.get("sha256") or "").strip()
        entry = {
            "recorded_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "brand_id": brand_id,
            "filename": asset.get("original_filename") or asset.get("name") or "",
            "source_origin": asset.get("source_origin") or asset.get("source_kind") or "",
            "apple_photos_uuid": ap_uuid or None,
            "sha256": sha or None,
            "approved": bool(result.get("approved")),
            "verdict": result.get("verdict"),
            "confidence": result.get("confidence"),
            "detected_purpose": result.get("detected_purpose"),
            "reason": result.get("reason"),
            "metrics": result.get("metrics") or {},
            "transcript_excerpt": str(result.get("transcript_excerpt") or "")[:400],
        }
        items = self._data.setdefault("items", {})
        keys = self._keys(apple_photos_uuid=ap_uuid, sha256=sha)
        if not keys:
            keys = [f"name:{entry['filename']}"]
        for k in keys:
            items[k] = entry
        write_json_atomic(self.path, self._data)


def _words_to_text(words: list[dict[str, Any]]) -> str:
    return " ".join(
        str(w.get("text") or w.get("word") or "").strip()
        for w in words
        if str(w.get("text") or w.get("word") or "").strip()
    ).strip()


def _detect_internal_ops_cues(transcript_text: str) -> list[str]:
    hits: list[str] = []
    for label, pat in list(_INTERNAL_OPS_PATTERNS) + _load_extra_internal_ops_patterns():
        if pat.search(transcript_text):
            hits.append(label)
    return hits


def _probe_duration_sec(media_path: Path) -> float:
    try:
        proc = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(media_path),
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        return max(0.0, float((proc.stdout or "").strip() or 0.0))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 0.0


def extract_vetting_signals(
    media_path: Path,
    asset: dict[str, Any],
    brand_cfg: dict[str, Any],
    *,
    work_dir: Path,
    transcript_words: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Extract 6 distributed keyframes, Vision face metrics, brightness, contact sheet, and speech sample."""
    vcfg = vetting_config(brand_cfg)
    work_dir.mkdir(parents=True, exist_ok=True)
    dur = float(asset.get("duration_sec") or 0.0) or _probe_duration_sec(media_path)

    # 1. Sample 6 evenly distributed visual frames across the video
    raw_ts = [1.5, 8.0, 20.0, 40.0, dur * 0.5, dur * 0.8] if dur > 5.0 else [0.5, max(0.5, dur * 0.5)]
    ts_list = sorted({round(min(max(0.2, dur - 0.4), t), 1) for t in raw_ts if 0.1 < t < max(dur, 1.0)})[:6]
    frame_paths: list[Path] = []
    frame_lumas: list[float] = []
    for idx, ts in enumerate(ts_list):
        fp = work_dir / f"vet_f{idx}.jpg"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-ss",
                str(ts),
                "-i",
                str(media_path),
                "-frames:v",
                "1",
                "-vf",
                "scale=540:-2",
                "-q:v",
                "4",
                str(fp),
            ],
            capture_output=True,
            check=False,
            timeout=25,
        )
        if fp.is_file() and fp.stat().st_size > 200:
            frame_paths.append(fp)
            try:
                with Image.open(fp) as im:
                    luma = float(ImageStat.Stat(im.convert("L")).mean[0])
                    frame_lumas.append(round(luma, 1))
            except OSError:
                pass

    # Build 3x2 contact sheet JPEG for local multimodal classifier
    sheet_path: Path | None = None
    if frame_paths:
        tw, th = 240, 426
        cols = 3
        rows = 2 if len(frame_paths) > 3 else 1
        sheet = Image.new("RGB", (tw * cols, th * rows), (10, 12, 16))
        for i, fp in enumerate(frame_paths[:6]):
            try:
                with Image.open(fp) as im:
                    rgb = im.convert("RGB")
                    rgb.thumbnail((tw, th))
                    x = (i % cols) * tw + (tw - rgb.width) // 2
                    y = (i // cols) * th + (th - rgb.height) // 2
                    sheet.paste(rgb, (x, y))
            except OSError:
                continue
        sheet_path = work_dir / "vetting-contact-sheet.jpg"
        sheet.save(sheet_path, quality=80)

    # 2. Apple Vision face count & capture quality via compiled binary
    face_frame_count = 0
    face_qualities: list[float] = []
    gate_bin = REPO_ROOT / "pipeline" / "bin" / "vision-frame-gate"
    if frame_paths and gate_bin.is_file():
        try:
            proc = subprocess.run(
                [str(gate_bin), *[str(p) for p in frame_paths]],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                gdata = json.loads(proc.stdout)
                if isinstance(gdata, list):
                    for item in gdata:
                        fc = int(item.get("faceCount") or item.get("face_count") or 0)
                        if fc > 0:
                            face_frame_count += 1
                            q = item.get("captureQuality")
                            if q is not None:
                                face_qualities.append(round(float(q), 3))
        except (OSError, ValueError, json.JSONDecodeError, subprocess.TimeoutExpired):
            pass

    frame_count = len(frame_paths)
    face_frame_ratio = round(face_frame_count / max(frame_count, 1), 3) if frame_count else 0.0
    mean_luma = round(sum(frame_lumas) / len(frame_lumas), 1) if frame_lumas else 0.0
    visible_frames = sum(1 for lv in frame_lumas if lv >= vcfg["min_luma"])
    visible_frame_ratio = round(visible_frames / max(len(frame_lumas), 1), 3) if frame_lumas else 0.0

    # 3. Fast speech sample (first 90s) if transcript not already provided
    sample_sec = float(vcfg["sample_audio_sec"])
    if transcript_words is not None:
        words = transcript_words
        speech_window = dur if dur > 0 else max(sample_sec, 1.0)
    else:
        from pipeline.transcribe_and_cut import transcribe_media

        audio_src = Path(str(asset.get("mic_audio") or media_path))
        wav_path = work_dir / "vet_audio_sample.wav"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(audio_src),
                "-t",
                str(int(sample_sec)),
                "-map",
                "0:a:0?",
                "-ac",
                "1",
                "-ar",
                "16000",
                str(wav_path),
            ],
            capture_output=True,
            check=False,
            timeout=45,
        )
        words = []
        if wav_path.is_file() and wav_path.stat().st_size > 1000:
            tr = transcribe_media(wav_path, brand_cfg, dry_run=False)
            words = list(tr.get("words") or [])
        speech_window = min(sample_sec, dur) if dur > 0 else sample_sec

    transcript_text = _words_to_text(words)
    sample_word_count = len(words) if words else len(transcript_text.split())
    wpm = round(sample_word_count / max(speech_window / 60.0, 0.1), 1) if speech_window > 0 else 0.0

    return {
        "duration_sec": round(dur, 1),
        "frame_count": frame_count,
        "face_frame_count": face_frame_count,
        "face_frame_ratio": face_frame_ratio,
        "max_face_quality": max(face_qualities) if face_qualities else 0.0,
        "frame_lumas": frame_lumas,
        "mean_luma": mean_luma,
        "visible_frame_ratio": visible_frame_ratio,
        "sample_word_count": sample_word_count,
        "wpm": wpm,
        "transcript_text": transcript_text,
        "contact_sheet_path": str(sheet_path) if sheet_path else None,
        "internal_ops_cues": _detect_internal_ops_cues(transcript_text),
    }


def evaluate_deterministic_vetting(
    signals: dict[str, Any],
    asset: dict[str, Any],
    brand_cfg: dict[str, Any],
) -> dict[str, Any] | None:
    """Apply fast deterministic guardrails before calling the semantic classifier.

    Returns a terminal decision dict if a hard rule triggers, or None to proceed
    to the local multimodal semantic classifier.
    """
    vcfg = vetting_config(brand_cfg)

    if asset.get("in_approved_album"):
        return {
            "approved": True,
            "verdict": "APPROVE_SOCIAL",
            "intended_for_public_social": True,
            "confidence": 1.0,
            "detected_purpose": "Explicitly approved by owner in Photos album",
            "reason": f"Video is explicitly in '{vcfg['approved_album']}' album.",
            "stage": "explicit_owner_album",
            "explicit_human_approval": True,
        }

    source_kind = str(asset.get("source_kind") or "")
    is_screen_recording = source_kind == "cap_bundle"
    cues = list(signals.get("internal_ops_cues") or [])
    face_ratio = float(signals.get("face_frame_ratio") or 0.0)
    frame_count = int(signals.get("frame_count") or 0)
    visible_ratio = float(signals.get("visible_frame_ratio") or 0.0)
    mean_luma = float(signals.get("mean_luma") or 0.0)
    word_count = int(signals.get("sample_word_count") or 0)
    wpm = float(signals.get("wpm") or 0.0)

    # H1: Internal IT / office / server-room / diagnostics walkthrough
    if len(cues) >= 2 or (len(cues) >= 1 and not is_screen_recording and face_ratio == 0.0):
        return {
            "approved": False,
            "verdict": "REJECT_INTERNAL_OPS",
            "intended_for_public_social": False,
            "confidence": 0.97,
            "detected_purpose": "Internal office / server-room / IT diagnostic walkthrough",
            "reason": f"Matched internal diagnostic/walkaround cues ({', '.join(cues[:4])}); not intended for public TikTok/social.",
            "stage": "deterministic_internal_ops",
        }

    # H2: Phone/camera video with ZERO speaker face across sampled frames (walking around / rear camera)
    if not is_screen_recording and frame_count >= 3 and face_ratio == 0.0:
        return {
            "approved": False,
            "verdict": "REJECT_NO_SPEAKER_ON_CAMERA",
            "intended_for_public_social": False,
            "confidence": 0.94,
            "detected_purpose": "Rear-camera / walkaround / non-talking-head footage",
            "reason": f"0/{frame_count} sampled frames show a speaker facing camera (likely walkaround, scenery, or internal room footage).",
            "stage": "deterministic_no_face",
        }

    # H3: Unwatchably dark / pitch-black camera video (e.g. 2am dark car interior)
    if (
        not is_screen_recording
        and frame_count >= 3
        and visible_ratio < float(vcfg["min_visible_frame_ratio"])
        and mean_luma < float(vcfg["min_luma"])
    ):
        return {
            "approved": False,
            "verdict": "HOLD_FOR_REVIEW",
            "intended_for_public_social": False,
            "confidence": 0.90,
            "detected_purpose": "Pitch-black / extremely dark video",
            "reason": f"Video is too dark for social feeds (mean brightness {mean_luma}/255, visible frames {visible_ratio:.0%}). Held for owner review.",
            "stage": "deterministic_too_dark",
        }

    # H4: Near-silent / humming / ambient audio
    if word_count < int(vcfg["min_words"]) or wpm < float(vcfg["min_wpm"]):
        return {
            "approved": False,
            "verdict": "REJECT_LOW_SPEECH_AMBIENT",
            "intended_for_public_social": False,
            "confidence": 0.92,
            "detected_purpose": "Near-silent, humming, or ambient non-speech recording",
            "reason": f"Speech density too low for talking-head social clip ({word_count} words, {wpm} WPM).",
            "stage": "deterministic_low_speech",
        }

    return None


def classify_intent_with_ollama(
    signals: dict[str, Any],
    asset: dict[str, Any],
    brand_cfg: dict[str, Any],
    *,
    http_post: Callable[[str, dict[str, Any], int], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run local multimodal semantic intent classification via local Ollama (`qwen3.8:27b-mlx`)."""
    vcfg = vetting_config(brand_cfg)
    brand_name = str(brand_cfg.get("display_name") or brand_cfg.get("brand_id") or "this creator").strip()
    brand_handle = str(brand_cfg.get("founder_handle") or brand_cfg.get("handle") or "").strip()
    persona_label = f"{brand_name} ({brand_handle})" if brand_handle else brand_name
    system_prompt = (
        f"You are a strict pre-publish content-intent gatekeeper for {persona_label}.\n"
        "Your job is to inspect BOTH the video contact sheet frames AND the transcript excerpt to determine whether this recording was "
        "INTENDED for public social media posting (TikTok/YouTube/LinkedIn) or was recorded for some other purpose.\n\n"
        "Classify into EXACTLY ONE verdict:\n"
        "- APPROVE_SOCIAL: Speaker is deliberately addressing a public social-media audience (talking-head commentary, founder/AI/business insights, "
        "build-in-public car vlog, tutorial, or public screen demo) AND visuals are clearly watchable and safe (no server racks/QR codes/private client info/children).\n"
        "- REJECT_INTERNAL_OPS: Walking around an office, server room, cables, patch panels, studio hardware, bug report, or talking to an AI agent/teammate for IT/ops diagnostics.\n"
        "- REJECT_PERSONAL_AMBIENT: Walking around casually, personal/family/home/errands footage, silent/humming B-roll, or accidental pocket recording.\n"
        "- REJECT_PRIVATE_OR_CLIENT: Private 1-on-1 message to a specific person, confidential client call/workspace, visible credentials/ISP stickers/QR codes, or sensitive private content.\n"
        "- HOLD_FOR_REVIEW: Ambiguous intent, pitch-black/unwatchable visuals, or uncertain.\n\n"
        "When in doubt, NEVER guess APPROVE_SOCIAL — return HOLD_FOR_REVIEW.\n"
        "Return ONLY valid JSON with keys: verdict, intended_for_public_social (boolean), confidence (0.0-1.0), detected_purpose (string), reason (string), red_flags (array of strings)."
    )

    user_text = (
        f"Source: {asset.get('source_origin') or asset.get('source_kind')}\n"
        f"Filename: {asset.get('original_filename') or asset.get('name')}\n"
        f"Duration: {signals.get('duration_sec')}s | WPM: {signals.get('wpm')} | Sample words: {signals.get('sample_word_count')}\n"
        f"Face frames: {signals.get('face_frame_count')}/{signals.get('frame_count')} ({signals.get('face_frame_ratio')}) | Mean brightness: {signals.get('mean_luma')}/255\n"
        f"Transcript excerpt:\n{str(signals.get('transcript_text') or '')[:2200]}"
    )

    user_msg: dict[str, Any] = {"role": "user", "content": user_text}
    sheet_raw = signals.get("contact_sheet_path")
    if sheet_raw and Path(str(sheet_raw)).is_file():
        img_b64 = base64.b64encode(Path(str(sheet_raw)).read_bytes()).decode("ascii")
        user_msg["images"] = [img_b64]

    payload = {
        "model": vcfg["ollama_model"],
        "stream": False,
        "think": False,
        "format": "json",
        "options": {"temperature": 0.1, "num_predict": 350},
        "messages": [
            {"role": "system", "content": system_prompt},
            user_msg,
        ],
    }

    def _default_post(url: str, body: dict[str, Any], timeout: int) -> dict[str, Any]:
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))

    poster = http_post or _default_post
    try:
        raw_resp = poster(vcfg["ollama_url"], payload, int(vcfg["ollama_timeout_sec"]))
        content = str((raw_resp.get("message") or {}).get("content") or "").strip()
        parsed = json.loads(content)
        verdict = str(parsed.get("verdict") or "HOLD_FOR_REVIEW").strip().upper()
        if verdict not in ALLOWED_VERDICTS:
            verdict = "HOLD_FOR_REVIEW"
        intended = bool(parsed.get("intended_for_public_social", False))
        confidence = max(0.0, min(1.0, float(parsed.get("confidence", 0.0))))
        approved = (
            verdict == "APPROVE_SOCIAL"
            and intended
            and confidence >= float(vcfg["min_confidence"])
        )
        if not approved and verdict == "APPROVE_SOCIAL":
            verdict = "HOLD_FOR_REVIEW"
        return {
            "approved": approved,
            "verdict": verdict,
            "intended_for_public_social": intended,
            "confidence": round(confidence, 3),
            "detected_purpose": str(parsed.get("detected_purpose") or "").strip(),
            "reason": str(parsed.get("reason") or "").strip(),
            "red_flags": list(parsed.get("red_flags") or []),
            "stage": f"ollama_multimodal:{vcfg['ollama_model']}",
        }
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
        if vcfg["fail_closed"]:
            return {
                "approved": False,
                "verdict": "HOLD_FOR_REVIEW",
                "intended_for_public_social": False,
                "confidence": 0.0,
                "detected_purpose": "Semantic intent classifier unavailable",
                "reason": f"Fail-closed hold: local multimodal vetter unreachable ({exc}).",
                "stage": "ollama_error_fail_closed",
            }
        return {
            "approved": True,
            "verdict": "APPROVE_SOCIAL",
            "intended_for_public_social": True,
            "confidence": 0.5,
            "detected_purpose": "Passed deterministic checks (fail-open override)",
            "reason": f"Ollama unavailable ({exc}); allowed due to fail_closed=false.",
            "stage": "ollama_error_fail_open",
        }


def vet_video_intent(
    media_path: Path,
    asset: dict[str, Any],
    brand_cfg: dict[str, Any],
    *,
    work_dir: Path | None = None,
    transcript_words: list[dict[str, Any]] | None = None,
    dry_run: bool = False,
    http_post: Callable[[str, dict[str, Any], int], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run full pre-ingest content-intent vetting on a candidate video."""
    vcfg = vetting_config(brand_cfg)
    if not vcfg["enabled"]:
        return {
            "approved": True,
            "verdict": "APPROVE_SOCIAL",
            "intended_for_public_social": True,
            "confidence": 1.0,
            "detected_purpose": "Content vetting disabled in brand config",
            "reason": "content_vetting.enabled is false",
            "stage": "disabled",
            "metrics": {},
        }

    if dry_run or not media_path.is_file():
        return {
            "approved": True,
            "verdict": "APPROVE_SOCIAL",
            "intended_for_public_social": True,
            "confidence": 1.0,
            "detected_purpose": "Dry-run placeholder",
            "reason": "Dry-run skips live media vetting.",
            "stage": "dry_run",
            "metrics": {},
        }

    tmp_ctx = tempfile.TemporaryDirectory(prefix="vve-vet-") if work_dir is None else None
    actual_dir = work_dir if work_dir is not None else Path(tmp_ctx.name)
    try:
        signals = extract_vetting_signals(
            media_path,
            asset,
            brand_cfg,
            work_dir=actual_dir,
            transcript_words=transcript_words,
        )
        metrics = {
            "duration_sec": signals["duration_sec"],
            "frame_count": signals["frame_count"],
            "face_frame_count": signals["face_frame_count"],
            "face_frame_ratio": signals["face_frame_ratio"],
            "max_face_quality": signals["max_face_quality"],
            "mean_luma": signals["mean_luma"],
            "visible_frame_ratio": signals["visible_frame_ratio"],
            "sample_word_count": signals["sample_word_count"],
            "wpm": signals["wpm"],
            "internal_ops_cues": signals["internal_ops_cues"],
        }

        det = evaluate_deterministic_vetting(signals, asset, brand_cfg)
        if det is not None:
            return {
                **det,
                "metrics": metrics,
                "transcript_excerpt": signals["transcript_text"][:500],
            }

        llm = classify_intent_with_ollama(signals, asset, brand_cfg, http_post=http_post)
        return {
            **llm,
            "metrics": metrics,
            "transcript_excerpt": signals["transcript_text"][:500],
        }
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


def is_filler_headline(headline: str) -> bool:
    tokens = [re.sub(r"[^a-z0-9']+", "", t.lower()) for t in str(headline or "").split()]
    tokens = [t for t in tokens if t]
    if not tokens:
        return True
    meaningful = [t for t in tokens if t not in _FILLER_WORDS and len(t) >= 3]
    if len(meaningful) < 2:
        return True
    hmm_count = sum(1 for t in tokens if t in {"hmm", "hm", "uh", "um", "uhh", "umm"})
    return hmm_count >= 2


def validate_rendered_clip_for_publish(
    clip: dict[str, Any],
    rendered_info: dict[str, Any],
    brand_cfg: dict[str, Any],
) -> tuple[bool, list[str]]:
    """Final safety floor before uploading or scheduling a rendered clip."""
    vcfg = vetting_config(brand_cfg)
    issues: list[str] = []
    out_path = Path(str(rendered_info.get("output") or ""))
    actual_dur = float(rendered_info.get("actual_duration_sec") or 0.0)
    if actual_dur <= 0.0 and out_path.is_file():
        actual_dur = _probe_duration_sec(out_path)
    min_dur = float(vcfg["min_clip_duration_sec"])
    if actual_dur > 0.0 and actual_dur < min_dur:
        issues.append(f"rendered_duration_too_short:{actual_dur:.1f}s<{min_dur:.1f}s")

    excerpt = str(clip.get("transcript_excerpt") or "").strip()
    word_count = len([w for w in excerpt.split() if w.strip()])
    if word_count < int(vcfg["min_clip_words"]):
        issues.append(f"clip_words_too_few:{word_count}<{vcfg['min_clip_words']}")

    headline = str((clip.get("hook") or {}).get("onscreen_headline") or "").strip()
    if is_filler_headline(headline):
        issues.append(f"filler_headline:{headline!r}")

    return (len(issues) == 0, issues)
