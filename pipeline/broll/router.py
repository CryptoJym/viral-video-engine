"""Pluggable B-roll generation router with automatic fallback ladder.

Order of providers (configurable per brand in `brands/<brand>/brand.json`):
1. `none` — hard-enforced for authentic life/creator footage (e.g., Camille MomTok).
2. `sunra` — Primary (`seedance-2.5` / `seedance-2.5-flash` / `gemini-omni-1.2-flash` via `sunra` CLI).
3. `gemini-omni-1.2-flash` — Fallback 1: direct Google Gemini Omni 1.2 Flash (`google-genai >= 2.30.1`).
4. `flow-cua` — Fallback 2: open-source Google Flow via CUA Driver browser automation (`FLOW_CUA_COMMAND`).
"""

from __future__ import annotations

import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass
class BrollRequest:
    prompt: str
    duration_sec: int = 5
    aspect_ratio: str = "9:16"
    resolution: str = "1080p"
    model: str | None = None
    reference_image: str | None = None
    output_dir: str = "./runs/broll"


@dataclass
class BrollResult:
    ok: bool
    provider: str
    model: str
    status: str  # "skipped_none" | "planned_dry_run" | "generated" | "failed"
    output_path: str | None = None
    task_id: str | None = None
    prompt: str = ""
    attempts: list[dict[str, Any]] | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _has_google_genai() -> bool:
    try:
        return importlib.util.find_spec("google.genai") is not None
    except ModuleNotFoundError:
        return False


def check_broll_providers() -> dict[str, Any]:
    """Check local availability of Sunra CLI, Gemini SDK/key, and Flow CUA hook."""
    sunra_bin = os.environ.get("SUNRA_CLI_BIN", "sunra")
    sunra_path = shutil.which(sunra_bin)
    has_google_genai = _has_google_genai()
    return {
        "sunra": {
            "cli_found": sunra_path is not None,
            "api_key_set": bool(os.environ.get("SUNRA_API_KEY", "").strip()),
            "ready": sunra_path is not None or bool(os.environ.get("SUNRA_API_KEY", "").strip()),
        },
        "gemini_omni_1_2_flash": {
            "api_key_set": bool(os.environ.get("GEMINI_API_KEY", "").strip()),
            "google_genai_installed": has_google_genai,
            "uv_available": shutil.which("uv") is not None,
            "ready": bool(os.environ.get("GEMINI_API_KEY", "").strip()) and (has_google_genai or shutil.which("uv") is not None),
        },
        "flow_cua": {
            "command_configured": bool(os.environ.get("FLOW_CUA_COMMAND", "").strip()),
            "ready": bool(os.environ.get("FLOW_CUA_COMMAND", "").strip()),
        },
    }


def _generate_via_sunra(req: BrollRequest, model: str, out_dir: Path) -> tuple[bool, dict[str, Any]]:
    sunra_bin = shutil.which(os.environ.get("SUNRA_CLI_BIN", "sunra"))
    if not sunra_bin:
        return False, {"provider": "sunra", "error": "sunra CLI not found on PATH"}

    out_dir.mkdir(parents=True, exist_ok=True)
    # 1. Create project
    proj_proc = subprocess.run(
        [sunra_bin, "call", "create_project", json.dumps({"name": f"vve-{int(time.time())}"}), "--json"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if proj_proc.returncode != 0:
        return False, {"provider": "sunra", "error": proj_proc.stderr.strip()[:240] or "create_project failed"}

    try:
        proj_data = json.loads(proj_proc.stdout)
        project_id = proj_data.get("project_id") or proj_data.get("id") or (proj_data.get("project") or {}).get("id")
    except json.JSONDecodeError:
        project_id = None
    if not project_id:
        return False, {"provider": "sunra", "error": "sunra create_project returned no project_id"}

    payload: dict[str, Any] = {
        "project_id": project_id,
        "model": model,
        "prompt": req.prompt,
        "aspect_ratio": req.aspect_ratio,
        "resolution": req.resolution,
        "duration": max(4, min(15, int(req.duration_sec))),
        "auto_confirm": True,
    }
    create_proc = subprocess.run(
        [sunra_bin, "call", "create_video", json.dumps(payload), "--yes", "--json"],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if create_proc.returncode != 0:
        return False, {"provider": "sunra", "error": create_proc.stderr.strip()[:240] or "create_video failed"}

    try:
        job_data = json.loads(create_proc.stdout)
        task_id = job_data.get("task_id") or job_data.get("id")
    except json.JSONDecodeError:
        task_id = None
    if not task_id:
        return False, {"provider": "sunra", "error": "sunra create_video returned no task_id"}

    # 3. Poll job up to 6 minutes
    deadline = time.time() + 360
    while time.time() < deadline:
        poll_proc = subprocess.run(
            [sunra_bin, "call", "get_job", json.dumps({"task_id": task_id}), "--json"],
            cwd=str(out_dir),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if poll_proc.returncode == 0 and poll_proc.stdout.strip():
            try:
                status_obj = json.loads(poll_proc.stdout)
            except json.JSONDecodeError:
                status_obj = {}
            state = str(status_obj.get("status") or "").lower()
            if state in ("completed", "succeeded", "done"):
                out_file = status_obj.get("local_path") or status_obj.get("output_path")
                if not out_file:
                    mp4s = sorted(out_dir.rglob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
                    out_file = str(mp4s[0]) if mp4s else None
                return True, {"provider": "sunra", "model": model, "task_id": task_id, "output_path": out_file}
            if state in ("failed", "error", "cancelled"):
                return False, {"provider": "sunra", "task_id": task_id, "error": str(status_obj.get("error") or state)}
        time.sleep(8)
    return False, {"provider": "sunra", "task_id": task_id, "error": "timed_out_waiting_for_sunra_job"}


def _generate_via_gemini_omni(req: BrollRequest, out_dir: Path) -> tuple[bool, dict[str, Any]]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return False, {"provider": "gemini-omni-1.2-flash", "error": "GEMINI_API_KEY not set"}

    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"gemini-omni-{int(time.time())}.mp4"
    script = (
        "import os, sys, time, base64, urllib.request\n"
        "from google import genai\n"
        "client = genai.Client(api_key=os.environ['GEMINI_API_KEY'])\n"
        "prompt, aspect, dur, out_path = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]\n"
        "interaction = client.interactions.create(\n"
        "    model='gemini-omni-1.2-flash',\n"
        "    input=prompt,\n"
        "    generation_config={'aspect_ratio': aspect, 'duration_seconds': dur},\n"
        ")\n"
        "while getattr(interaction, 'status', '') in ('in_progress', 'queued', 'running'):\n"
        "    time.sleep(5)\n"
        "    interaction = client.interactions.get(interaction.id)\n"
        "for out in getattr(interaction, 'outputs', []) or []:\n"
        "    data = getattr(out, 'data', None)\n"
        "    if data:\n"
        "        open(out_path, 'wb').write(base64.b64decode(data) if isinstance(data, str) else data)\n"
        "        print(out_path)\n"
        "        sys.exit(0)\n"
        "sys.exit('no video output returned by gemini-omni-1.2-flash')\n"
    )
    has_sdk = _has_google_genai()
    if has_sdk:
        cmd = ["python3", "-c", script, req.prompt, req.aspect_ratio, str(req.duration_sec), str(out_file)]
    elif shutil.which("uv"):
        cmd = [
            "uv",
            "run",
            "--with",
            "google-genai>=2.30.1",
            "python3",
            "-c",
            script,
            req.prompt,
            req.aspect_ratio,
            str(req.duration_sec),
            str(out_file),
        ]
    else:
        return False, {
            "provider": "gemini-omni-1.2-flash",
            "error": "Neither `google-genai` nor `uv` is installed.",
        }

    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=360, check=False)
    if proc.returncode == 0 and out_file.is_file():
        return True, {
            "provider": "gemini-omni-1.2-flash",
            "model": "gemini-omni-1.2-flash",
            "output_path": str(out_file),
        }
    return False, {
        "provider": "gemini-omni-1.2-flash",
        "error": (proc.stderr or proc.stdout).strip()[:240] or f"exit_{proc.returncode}",
    }


def _generate_via_flow_cua(req: BrollRequest, out_dir: Path) -> tuple[bool, dict[str, Any]]:
    flow_cmd_raw = os.environ.get("FLOW_CUA_COMMAND", "").strip()
    if not flow_cmd_raw:
        return False, {
            "provider": "flow-cua",
            "error": "FLOW_CUA_COMMAND not configured in .env (open-source CUA Driver browser runner).",
        }
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"flow-cua-{int(time.time())}.mp4"
    scope = os.environ.get("FLOW_CUA_SCOPE", "company").strip()
    cmd = [
        *shlex.split(flow_cmd_raw),
        "--prompt",
        req.prompt,
        "--aspect-ratio",
        req.aspect_ratio,
        "--scope",
        scope,
        "--out",
        str(out_file),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=420, check=False)
    if proc.returncode == 0 and out_file.is_file():
        return True, {"provider": "flow-cua", "model": "veo-flow-cua", "output_path": str(out_file)}
    return False, {
        "provider": "flow-cua",
        "error": (proc.stderr or proc.stdout).strip()[:240] or f"exit_{proc.returncode}",
    }


def route_broll(
    brand_cfg: dict[str, Any],
    concept_prompt: str,
    *,
    duration_sec: int = 4,
    aspect_ratio: str = "9:16",
    output_dir: Path | None = None,
    dry_run: bool = False,
) -> BrollResult:
    """Route a B-roll concept through the brand's allowed provider ladder."""
    broll_cfg = brand_cfg.get("broll") or {}
    mode = str(broll_cfg.get("mode") or "none").strip().lower()

    # Hard ban check (e.g., authentic creator footage like Camille MomTok)
    if mode == "none" or bool(broll_cfg.get("hard_ban_synthetic_life_broll", False)):
        return BrollResult(
            ok=True,
            provider="none",
            model="none",
            status="skipped_none",
            prompt="",
            attempts=[
                {
                    "provider": "none",
                    "reason": str(broll_cfg.get("reason") or "Brand enforces authentic footage only (mode=none)."),
                }
            ],
        )

    style_prefix = str(broll_cfg.get("style_prompt") or "").strip()
    full_prompt = f"{concept_prompt.strip()}. {style_prefix}".strip(" .")
    primary_model = str(broll_cfg.get("primary_model") or "seedance-2.5")
    order = [str(p).strip().lower() for p in (broll_cfg.get("fallback_order") or ["sunra", "gemini-omni-1.2-flash", "flow-cua"])]
    out_dir = output_dir or Path("./runs/broll")

    if dry_run:
        return BrollResult(
            ok=True,
            provider=order[0] if order else "sunra",
            model=primary_model,
            status="planned_dry_run",
            prompt=full_prompt,
            attempts=[{"provider": p, "status": "dry_run_ready"} for p in order],
        )

    req = BrollRequest(
        prompt=full_prompt,
        duration_sec=duration_sec,
        aspect_ratio=aspect_ratio,
        model=primary_model,
        output_dir=str(out_dir),
    )

    attempts: list[dict[str, Any]] = []
    for provider in order:
        if provider == "none":
            return BrollResult(ok=True, provider="none", model="none", status="skipped_none", attempts=attempts)
        if provider == "sunra":
            ok, info = _generate_via_sunra(req, primary_model, out_dir)
        elif provider in ("gemini-omni-1.2-flash", "gemini-omni", "gemini"):
            ok, info = _generate_via_gemini_omni(req, out_dir)
        elif provider in ("flow-cua", "flow", "google-flow"):
            ok, info = _generate_via_flow_cua(req, out_dir)
        else:
            ok, info = False, {"provider": provider, "error": f"unknown_provider:{provider}"}
        attempts.append(info)
        if ok:
            return BrollResult(
                ok=True,
                provider=str(info.get("provider") or provider),
                model=str(info.get("model") or primary_model),
                status="generated",
                output_path=info.get("output_path"),
                task_id=info.get("task_id"),
                prompt=full_prompt,
                attempts=attempts,
            )

    return BrollResult(
        ok=False,
        provider=order[-1] if order else "unknown",
        model=primary_model,
        status="failed",
        prompt=full_prompt,
        attempts=attempts,
        error="All B-roll providers failed; inspect attempts.",
    )
