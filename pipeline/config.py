"""Portable environment loader, brand.json loader, and secret-safe helpers."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
BRANDS_DIR = REPO_ROOT / "brands"

_ENV_VAR_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_SENSITIVE_KEY_TOKENS = (
    "token",
    "secret",
    "password",
    "api_key",
    "apikey",
    "authorization",
    "uploadurl",
    "private_key",
)


def load_dotenv(env_path: Path | None = None, *, override: bool = False) -> dict[str, str]:
    """Load KEY=VALUE pairs from `.env` without requiring third-party packages."""
    path = env_path or (REPO_ROOT / ".env")
    loaded: dict[str, str] = {}
    if not path.is_file():
        return loaded
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            loaded[key] = value
            if override or key not in os.environ:
                os.environ[key] = value
    return loaded


def expand_env_placeholders(obj: Any) -> Any:
    """Recursively expand `${ENV_VAR}` placeholders inside loaded JSON configs."""
    if isinstance(obj, str):
        return _ENV_VAR_PATTERN.sub(lambda m: os.environ.get(m.group(1), ""), obj)
    if isinstance(obj, list):
        return [expand_env_placeholders(item) for item in obj]
    if isinstance(obj, dict):
        return {k: expand_env_placeholders(v) for k, v in obj.items()}
    return obj


def get_secret(env_var: str, secret_name: str, project: str) -> str:
    """Return an injected secret or read it into process memory from Infisical."""
    if value := os.environ.get(env_var, "").strip():
        return value
    helper = shutil.which("infisical-secret") or (Path.home() / "bin/infisical-secret")
    try:
        result = subprocess.run(
            [str(helper), secret_name, "--project", project],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            timeout=40, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def resolve_path(raw: str | Path, *, base: Path | None = None) -> Path:
    """Expand `~` and environment variables, resolving relative paths against repo root."""
    expanded = os.path.expandvars(str(raw))
    p = Path(expanded).expanduser()
    if not p.is_absolute():
        p = (base or REPO_ROOT) / p
    return p.resolve()


def list_brands() -> list[str]:
    """Return sorted available brand IDs under `brands/`."""
    if not BRANDS_DIR.is_dir():
        return []
    return sorted(
        entry.name
        for entry in BRANDS_DIR.iterdir()
        if entry.is_dir() and (entry / "brand.json").is_file()
    )


def load_brand_config(brand_id: str) -> dict[str, Any]:
    """Load and validate `brands/<brand_id>/brand.json` with `.env` expansion."""
    load_dotenv()
    brand_path = BRANDS_DIR / brand_id / "brand.json"
    if not brand_path.is_file():
        available = ", ".join(list_brands()) or "(none)"
        raise FileNotFoundError(
            f"Brand config not found: {brand_path}. Available brands: {available}"
        )
    raw = json.loads(brand_path.read_text(encoding="utf-8"))
    cfg = expand_env_placeholders(raw)
    publishing = cfg.get("publishing") or {}
    if defaults := publishing.get("account_defaults"):
        accounts = publishing.setdefault("accounts", {})
        for platform, account_id in defaults.items():
            accounts[platform] = accounts.get(platform) or account_id
    cfg["_brand_dir"] = str(brand_path.parent)
    cfg["_brand_file"] = str(brand_path)
    return cfg


def get_state_dir() -> Path:
    """Return the writable runtime state directory (defaults to `<repo>/state`)."""
    load_dotenv()
    raw = os.environ.get("VIDEO_ENGINE_STATE_DIR", "./state")
    path = resolve_path(raw)
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_runs_dir() -> Path:
    """Return the writable runtime runs directory (defaults to `<repo>/runs`)."""
    load_dotenv()
    raw = os.environ.get("VIDEO_ENGINE_RUNS_DIR", "./runs")
    path = resolve_path(raw)
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_json_atomic(path: Path, payload: Any, *, mode: int = 0o644) -> None:
    """Atomically write pretty-formatted JSON to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False, sort_keys=False)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def scrub_secrets(value: Any) -> Any:
    """Recursively strip sensitive keys before logging or saving receipts."""
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for k, v in value.items():
            low = k.lower()
            if any(tok in low for tok in _SENSITIVE_KEY_TOKENS):
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = scrub_secrets(v)
        return cleaned
    if isinstance(value, list):
        return [scrub_secrets(item) for item in value]
    return value
