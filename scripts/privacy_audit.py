#!/usr/bin/env python3
"""Hidden-inclusive, case-insensitive privacy & NDA guardrail scanner.

Scans a repository working tree or extracted release directory for:
  - Hidden build/cache directories (.hyperframes)
  - macOS AppleDouble (._*) and .DS_Store artifacts
  - Hardcoded personal home paths
  - Numbered internal fleet hostnames and internal ops memory paths
  - Optional runtime-loaded external NDA redlines (CHANNEL_REDLINES_PATH) and extra
    internal patterns (VETTING_EXTRA_INTERNAL_OPS_PATH / PRIVACY_EXTRA_PATTERNS_FILE)
    — never hardcoding client NDA names inside the repository.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

TEXT_EXTS = {
    ".py", ".json", ".md", ".txt", ".sh", ".plist", ".yml", ".yaml",
    ".toml", ".js", ".ts", ".html", ".css", ".env", ".example", ".cfg",
}
TEXT_NAMES = {"Makefile", "Dockerfile", "pre-push", "pre-commit"}
SKIP_DIRS = {".git", "node_modules", ".venv", ".pytest_cache", "__pycache__"}
SKIP_FILES = {"package-lock.json", "uv.lock"}

FORBIDDEN_DIR_NAMES = {".hyperframes"}
BUILTIN_REGEXES: list[tuple[str, re.Pattern[str]]] = [
    ("absolute_macos_user_path", re.compile("/" + "users/[a-z0-9._-]+/", re.I)),
    ("internal_fleet_host", re.compile(r"\b" + "stud" + r"io[0-9]\b", re.I)),
    ("internal_memory_path", re.compile("lib" + "rary/mem" + "ory/ops", re.I)),
]


def _load_extra_regexes() -> tuple[list[tuple[str, re.Pattern[str]]], list[dict[str, Any]]]:
    patterns: list[tuple[str, re.Pattern[str]]] = []
    errors: list[dict[str, Any]] = []
    for env_key in ("VETTING_EXTRA_INTERNAL_OPS_PATH", "PRIVACY_EXTRA_PATTERNS_FILE"):
        raw = os.environ.get(env_key, "").strip()
        if not raw:
            continue
        p = Path(raw).expanduser()
        if not p.is_file():
            errors.append({
                "kind": "fail_closed",
                "path": f"<env:{env_key}>",
                "rule": "extra_patterns_file_missing",
            })
            continue
        for idx, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if "=" in s:
                label, expr = s.split("=", 1)
                label, expr = label.strip() or f"{env_key}_{idx}", expr.strip()
            else:
                label, expr = f"{env_key}_{idx}", s
            try:
                patterns.append((f"extra:{label}", re.compile(expr, re.I)))
            except re.error:
                errors.append({
                    "kind": "fail_closed",
                    "path": f"<env:{env_key}:{idx}>",
                    "rule": "extra_patterns_invalid_regex",
                })
    return patterns, errors


def _load_external_redline_checker():
    raw = (os.environ.get("CHANNEL_REDLINES_PATH") or os.environ.get("REDLINES_PATH") or "").strip()
    if not raw:
        return None
    p = Path(raw).expanduser()
    if not p.is_file():
        return None
    spec = importlib.util.spec_from_file_location("external_redlines_audit", p)
    if not spec or not spec.loader:
        return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return getattr(mod, "check_public_copy", None)


def _is_scannable_text_file(fpath: Path, fname: str) -> bool:
    if fpath.suffix.lower() in TEXT_EXTS or fname in TEXT_NAMES:
        return True
    try:
        with fpath.open("rb") as fh:
            head = fh.read(2)
        return head == b"#!"
    except OSError:
        return False


def scan_directory(
    root: Path,
    *,
    check_external_redlines: bool = True,
    require_external_redlines: bool = False,
) -> dict[str, Any]:
    root = Path(root).resolve()
    findings: list[dict[str, Any]] = []
    extra_regexes, extra_errors = _load_extra_regexes()
    findings.extend(extra_errors)
    regexes = list(BUILTIN_REGEXES) + extra_regexes

    ext_checker = None
    if check_external_redlines:
        try:
            ext_checker = _load_external_redline_checker()
        except Exception:
            ext_checker = None
            if require_external_redlines:
                findings.append({
                    "kind": "fail_closed",
                    "path": "<env:CHANNEL_REDLINES_PATH>",
                    "rule": "external_redlines_load_error",
                })
        if require_external_redlines and ext_checker is None:
            if not any(f.get("rule") == "external_redlines_load_error" for f in findings):
                findings.append({
                    "kind": "fail_closed",
                    "path": "<env:CHANNEL_REDLINES_PATH>",
                    "rule": "external_redlines_unavailable",
                })

    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root)
        for d in list(dirnames):
            if d in FORBIDDEN_DIR_NAMES:
                findings.append({
                    "kind": "forbidden_directory",
                    "path": str(rel_dir / d),
                    "rule": d,
                })
                dirnames.remove(d)
            elif d in SKIP_DIRS:
                dirnames.remove(d)

        for fname in filenames:
            rel_file = str(rel_dir / fname) if str(rel_dir) != "." else fname
            if fname.startswith("._") or fname == ".DS_Store":
                findings.append({
                    "kind": "forbidden_artifact",
                    "path": rel_file,
                    "rule": "macos_metadata_or_appledouble",
                })
                continue
            if fname in SKIP_FILES:
                continue
            fpath = Path(dirpath) / fname
            if not _is_scannable_text_file(fpath, fname):
                continue
            if fname in {"privacy_audit.py", "test_privacy_guardrail.py"}:
                continue
            try:
                content = fpath.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue

            for lineno, line in enumerate(content.splitlines(), 1):
                for rule_name, rx in regexes:
                    if rx.search(line):
                        findings.append({
                            "kind": "pattern_match",
                            "path": rel_file,
                            "line": lineno,
                            "rule": rule_name,
                        })
            if ext_checker is not None:
                try:
                    res = ext_checker(content, track="utlyze_labs")
                    if not getattr(res, "ok", True):
                        nda_reasons = [
                            getattr(v, "code", str(v))
                            for v in (getattr(res, "violations", None) or getattr(res, "reasons", None) or [])
                            if any(k in str(getattr(v, "code", v)).lower() for k in ("nda", "client", "person", "confidential"))
                        ]
                        if nda_reasons:
                            findings.append({
                                "kind": "external_redline",
                                "path": rel_file,
                                "rule": "external_nda_redline",
                                "count": len(nda_reasons),
                            })
                except Exception:
                    if require_external_redlines:
                        findings.append({
                            "kind": "fail_closed",
                            "path": rel_file,
                            "rule": "external_redlines_runtime_error",
                        })

    return {
        "ok": len(findings) == 0,
        "root": str(root),
        "finding_count": len(findings),
        "external_redlines_loaded": ext_checker is not None,
        "extra_pattern_count": len(extra_regexes),
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Hidden-inclusive, case-insensitive repo/bundle privacy audit.")
    ap.add_argument("target", nargs="?", default=".", help="Directory to scan (default: repo root).")
    ap.add_argument("--no-external-redlines", action="store_true")
    ap.add_argument(
        "--require-external-redlines",
        action="store_true",
        help="Fail closed if external NDA redlines cannot be loaded or fail at runtime.",
    )
    args = ap.parse_args(argv)
    res = scan_directory(
        Path(args.target),
        check_external_redlines=not args.no_external_redlines,
        require_external_redlines=args.require_external_redlines,
    )
    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
