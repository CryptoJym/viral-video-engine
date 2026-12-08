"""Mandatory FFmpeg privacy shield and transcript/OCR leak scanner.

Prevents private macOS notifications, application sidebars, browser tab strips,
emails, secrets, or brand-blocklisted terms from ever reaching rendered videos.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from pipeline.config import resolve_path

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_SECRET_RE = re.compile(
    r"(?:"
    r"sk-[A-Za-z0-9_-]{20,}"
    r"|ghp_[A-Za-z0-9]{20,}"
    r"|AIza[0-9A-Za-z_-]{30,}"
    r"|xox[baprs]-[0-9A-Za-z-]{10,}"
    r"|Bearer\s+[A-Za-z0-9._-]{20,}"
    r"|BEGIN\s+(?:RSA|OPENSSH|EC)\s+PRIVATE\s+KEY"
    r")"
)


@dataclass
class RedactionRegion:
    """Normalized `[0..1]` rectangle masked on screen recordings."""

    name: str
    x: float
    y: float
    w: float
    h: float


@dataclass
class LeakFinding:
    """One privacy/blocklist match discovered in transcript, captions, or OCR frames."""

    source: str  # "transcript" | "caption" | "ocr"
    rule: str
    match_excerpt: str
    timestamp_sec: float | None = None


@dataclass
class RedactionAudit:
    """Result of privacy redaction planning and leak scanning."""

    mandatory: bool
    passed: bool
    blocked: bool
    regions_applied: list[dict[str, Any]] = field(default_factory=list)
    ffmpeg_filter: str = ""
    findings: list[dict[str, Any]] = field(default_factory=list)
    child_privacy_checklist: list[str] = field(default_factory=list)
    ocr_engine: str = "not_run"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_blocklist_terms(brand_cfg: dict[str, Any]) -> list[str]:
    """Combine brand.json blocklist terms with an optional private local file from `.env`."""
    pr = brand_cfg.get("privacy_redaction") or {}
    terms = [str(t).strip() for t in (pr.get("blocklist_terms") or []) if str(t).strip()]

    extra_env = str(pr.get("extra_blocklist_env") or "PRIVACY_BLOCKLIST_PATH")
    extra_raw = os.environ.get(extra_env, "").strip()
    if extra_raw:
        extra_path = resolve_path(extra_raw)
        if extra_path.is_file():
            for line in extra_path.read_text(encoding="utf-8").splitlines():
                cleaned = line.strip()
                if cleaned and not cleaned.startswith("#") and cleaned not in terms:
                    terms.append(cleaned)
    return terms


def _hex_to_ffmpeg_color(hex_color: str, opacity: float) -> str:
    color = hex_color.strip().lstrip("#")
    if len(color) != 6:
        color = "11141B"
    alpha = max(0.0, min(1.0, float(opacity)))
    return f"0x{color}@{alpha:.2f}"


def build_redaction_filter(
    brand_cfg: dict[str, Any],
    *,
    width: int = 3840,
    height: int = 2160,
    extra_regions: list[dict[str, Any]] | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Build an FFmpeg `filter_complex` graph blurring and washing every configured region."""
    pr = brand_cfg.get("privacy_redaction") or {}
    raw_regions = list(pr.get("regions_normalized") or []) + list(extra_regions or [])
    if not raw_regions:
        return "", []

    blur_sigma = max(4, int(pr.get("blur_sigma") or 24))
    mask_color = str(pr.get("mask_color") or "#11141B")
    mask_opacity = float(pr.get("mask_opacity", 0.72))
    ff_color = _hex_to_ffmpeg_color(mask_color, mask_opacity)

    pixel_regions: list[dict[str, Any]] = []
    chains: list[str] = []
    current_label = "[0:v]"

    for idx, reg in enumerate(raw_regions):
        rx = max(0, min(width - 2, int(round(float(reg.get("x", 0.0)) * width))))
        ry = max(0, min(height - 2, int(round(float(reg.get("y", 0.0)) * height))))
        rw = max(2, min(width - rx, int(round(float(reg.get("w", 0.0)) * width))))
        rh = max(2, min(height - ry, int(round(float(reg.get("h", 0.0)) * height))))
        # Make dimensions even for yuv420p safety
        rw = max(2, rw - (rw % 2))
        rh = max(2, rh - (rh % 2))
        name = str(reg.get("name") or f"mask_{idx}")
        pixel_regions.append({"name": name, "x": rx, "y": ry, "w": rw, "h": rh})

        base_lbl = f"[base{idx}]"
        crop_lbl = f"[crop{idx}]"
        blur_lbl = f"[blur{idx}]"
        out_lbl = f"[redacted{idx}]"

        chains.append(f"{current_label}split=2{base_lbl}{crop_lbl}")
        wash = f",drawbox=x=0:y=0:w=iw:h=ih:color={ff_color}:t=fill" if mask_opacity > 0 else ""
        chains.append(f"{crop_lbl}crop={rw}:{rh}:{rx}:{ry},gblur=sigma={blur_sigma}{wash}{blur_lbl}")
        chains.append(f"{base_lbl}{blur_lbl}overlay={rx}:{ry}{out_lbl}")
        current_label = out_lbl

    # Alias final stream cleanly as [vout]
    chains[-1] = chains[-1].rsplit("[", 1)[0] + "[vout]"
    return ";".join(chains), pixel_regions


def apply_video_redaction(
    input_video: Path,
    output_video: Path,
    brand_cfg: dict[str, Any],
    *,
    width: int = 3840,
    height: int = 2160,
    extra_regions: list[dict[str, Any]] | None = None,
    is_camera_only: bool = False,
) -> dict[str, Any]:
    """Render a privacy-masked video file via FFmpeg using brand redaction zones."""
    output_video.parent.mkdir(parents=True, exist_ok=True)
    if is_camera_only:
        shutil.copy2(input_video, output_video)
        return {"applied": False, "skipped_reason": "camera_only_no_desktop_regions", "regions": [], "output": str(output_video)}
    filter_graph, pixel_regions = build_redaction_filter(
        brand_cfg, width=width, height=height, extra_regions=extra_regions
    )
    if not filter_graph:
        shutil.copy2(input_video, output_video)
        return {"applied": False, "regions": [], "output": str(output_video)}

    base_cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(input_video),
        "-filter_complex",
        filter_graph,
        "-map",
        "[vout]",
        "-map",
        "0:a:0?",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
    ]
    tail_cmd = ["-movflags", "+faststart", str(output_video)]
    cmd = [*base_cmd, "-c:a", "copy", *tail_cmd]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=900)
    if res.returncode != 0:
        # Fallback: re-encode primary audio to AAC when MOV contains non-MP4 audio codec (e.g. apple_apac / pcm)
        aac_cmd = [*base_cmd, "-c:a", "aac", "-b:a", "192k", *tail_cmd]
        subprocess.run(aac_cmd, capture_output=True, text=True, check=True, timeout=900)
    return {"applied": True, "regions": pixel_regions, "output": str(output_video), "filter": filter_graph}


def scan_text_for_leaks(
    text: str,
    brand_cfg: dict[str, Any],
    *,
    source: str = "transcript",
    timestamp_sec: float | None = None,
) -> list[LeakFinding]:
    """Scan text (transcript, captions, or OCR output) against blocklist, emails, and secrets."""
    pr = brand_cfg.get("privacy_redaction") or {}
    findings: list[LeakFinding] = []
    if not text:
        return findings

    low = text.lower()
    for term in load_blocklist_terms(brand_cfg):
        if term.lower() in low:
            findings.append(
                LeakFinding(
                    source=source,
                    rule=f"blocklist:{term}",
                    match_excerpt=term,
                    timestamp_sec=timestamp_sec,
                )
            )

    if pr.get("block_email_addresses", True):
        for match in _EMAIL_RE.finditer(text):
            # Mask local-part when reporting so the audit log itself doesn't echo raw PII
            email = match.group(0)
            domain = email.split("@", 1)[-1]
            findings.append(
                LeakFinding(
                    source=source,
                    rule="email_address",
                    match_excerpt=f"***@{domain}",
                    timestamp_sec=timestamp_sec,
                )
            )

    if pr.get("block_secret_tokens", True):
        for match in _SECRET_RE.finditer(text):
            findings.append(
                LeakFinding(
                    source=source,
                    rule="secret_token",
                    match_excerpt=match.group(0)[:8] + "...[REDACTED]",
                    timestamp_sec=timestamp_sec,
                )
            )

    return findings


def scan_video_frames_ocr(
    video_path: Path,
    brand_cfg: dict[str, Any],
    *,
    sample_interval_sec: float = 15.0,
    max_frames: int = 8,
) -> tuple[list[LeakFinding], str]:
    """Sample frames with FFmpeg and run Tesseract OCR (if installed) to catch on-screen leaks."""
    tesseract_bin = shutil.which("tesseract")
    ffmpeg_bin = shutil.which("ffmpeg")
    if not tesseract_bin:
        return [], "tesseract_not_installed"
    if not ffmpeg_bin or not video_path.is_file():
        return [], "skipped_no_video_or_ffmpeg"

    findings: list[LeakFinding] = []
    with tempfile.TemporaryDirectory(prefix="vve-ocr-") as tmp_dir:
        out_pat = Path(tmp_dir) / "frame_%03d.png"
        fps_expr = f"fps=1/{max(1.0, sample_interval_sec):.2f}"
        subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-i",
                str(video_path),
                "-vf",
                fps_expr,
                "-frames:v",
                str(max_frames),
                str(out_pat),
            ],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        for idx, img in enumerate(sorted(Path(tmp_dir).glob("frame_*.png"))):
            proc = subprocess.run(
                [tesseract_bin, str(img), "stdout", "--psm", "6"],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                ts = round(idx * sample_interval_sec, 2)
                findings.extend(
                    scan_text_for_leaks(proc.stdout, brand_cfg, source="ocr", timestamp_sec=ts)
                )
    return findings, "tesseract"


def audit_privacy(
    brand_cfg: dict[str, Any],
    *,
    transcript_text: str = "",
    captions: list[str] | None = None,
    video_path: Path | None = None,
    width: int = 3840,
    height: int = 2160,
    run_ocr: bool = False,
    is_camera_only: bool = False,
) -> RedactionAudit:
    """Run complete privacy shield planning + transcript/caption/OCR leak audit."""
    pr = brand_cfg.get("privacy_redaction") or {}
    mandatory = bool(pr.get("mandatory", False))
    block_on_match = bool(pr.get("block_on_leak_match", True))

    if is_camera_only:
        ff_filter, regions = "", []
    else:
        ff_filter, regions = build_redaction_filter(brand_cfg, width=width, height=height)
    findings: list[LeakFinding] = []
    findings.extend(scan_text_for_leaks(transcript_text, brand_cfg, source="transcript"))
    for cap in captions or []:
        findings.extend(scan_text_for_leaks(cap, brand_cfg, source="caption"))

    ocr_engine = "not_run"
    if run_ocr and video_path is not None:
        ocr_findings, ocr_engine = scan_video_frames_ocr(video_path, brand_cfg)
        findings.extend(ocr_findings)

    blocked = bool(findings) and block_on_match
    return RedactionAudit(
        mandatory=mandatory,
        passed=not blocked,
        blocked=blocked,
        regions_applied=regions,
        ffmpeg_filter=ff_filter,
        findings=[asdict(f) for f in findings],
        child_privacy_checklist=list(pr.get("visual_qa_checklist") or []),
        ocr_engine=ocr_engine,
    )
