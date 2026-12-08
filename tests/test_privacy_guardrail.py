"""Whole-class hidden-inclusive, case-insensitive privacy guardrail tests."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from scripts.privacy_audit import scan_directory

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_repo_passes_hidden_inclusive_privacy_audit():
    for sub in (
        "brands", "docs", "launchd", "pipeline", "scripts", "schedules",
        "tests", ".agents", ".claude", ".githooks", ".github",
    ):
        target = REPO_ROOT / sub
        if target.is_dir():
            res = scan_directory(target, check_external_redlines=False)
            assert res["ok"] is True, f"Privacy audit failed in {sub}: {res['findings']}"


def test_privacy_audit_catches_hidden_hyperframes_appledouble_and_case_insensitive_paths(tmp_path: Path):
    (tmp_path / "render" / ".hyperframes").mkdir(parents=True)
    (tmp_path / "render" / ".hyperframes" / "video-state.json").write_text("{}", encoding="utf-8")
    (tmp_path / "._hidden_file.py").write_bytes(b"\x00\x05\x16\x07")
    leak_body = f'HOST = "{"Stud" + "io0"}"\nPATH = "{"/" + "Users/example/secret"}"\n'
    (tmp_path / "leak.py").write_text(leak_body, encoding="utf-8")

    res = scan_directory(tmp_path, check_external_redlines=False)
    assert res["ok"] is False
    rules = {f["rule"] for f in res["findings"]}
    assert ".hyperframes" in rules
    assert "macos_metadata_or_appledouble" in rules
    assert "internal_fleet_host" in rules
    assert "absolute_macos_user_path" in rules


def test_privacy_audit_fails_closed_when_external_redlines_required_but_missing(tmp_path: Path, monkeypatch):
    (tmp_path / "clean.py").write_text("x = 1\n", encoding="utf-8")
    monkeypatch.delenv("CHANNEL_REDLINES_PATH", raising=False)
    monkeypatch.delenv("REDLINES_PATH", raising=False)
    res = scan_directory(tmp_path, check_external_redlines=True, require_external_redlines=True)
    assert res["ok"] is False
    assert any(f["rule"] == "external_redlines_unavailable" for f in res["findings"])


def _init_temp_git_repo_with_hook(tmp_path: Path) -> tuple[Path, Path]:
    bare = tmp_path / "remote.git"
    work = tmp_path / "work"
    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)
    subprocess.run(["git", "init", "-b", "main", str(work)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(work), "config", "user.name", "Test User"], check=True)
    subprocess.run(["git", "-C", str(work), "remote", "add", "origin", str(bare)], check=True)

    (work / "scripts").mkdir(parents=True)
    (work / ".githooks").mkdir(parents=True)
    shutil.copy2(REPO_ROOT / "scripts" / "privacy_audit.py", work / "scripts" / "privacy_audit.py")
    shutil.copy2(REPO_ROOT / ".githooks" / "pre-push", work / ".githooks" / "pre-push")
    os.chmod(work / ".githooks" / "pre-push", 0o755)
    subprocess.run(["git", "-C", str(work), "config", "--local", "core.hooksPath", ".githooks"], check=True)
    return work, bare


def test_pre_push_hook_blocks_synthetic_leaks_and_passes_clean_push(tmp_path: Path):
    hook = REPO_ROOT / ".githooks" / "pre-push"
    assert hook.is_file() and os.access(hook, os.X_OK)

    work, _bare = _init_temp_git_repo_with_hook(tmp_path)
    fake_home = tmp_path / "fakehome"
    fake_home.mkdir()

    # Create synthetic external redlines module + extra ops pattern file
    ext_redlines = tmp_path / "synthetic_redlines.py"
    ext_redlines.write_text(
        "class _V:\n"
        "    def __init__(self, code): self.code = code\n"
        "class _R:\n"
        "    def __init__(self, ok, violations): self.ok, self.violations = ok, violations\n"
        "def check_public_copy(text, track='utlyze_labs'):\n"
        "    if 'SYNTHETIC_NDA_TOKEN_99' in text:\n"
        "        return _R(False, [_V('NDA_CLIENT_LEAK')])\n"
        "    return _R(True, [])\n",
        encoding="utf-8",
    )
    extra_ops = tmp_path / "extra_ops.txt"
    extra_ops.write_text("synthetic_host=SYNTHETIC_INTERNAL_HOST_42\n", encoding="utf-8")
    env_file = tmp_path / "accounts.env"
    env_file.write_text(
        f'CHANNEL_REDLINES_PATH="{ext_redlines}"\n'
        f'VETTING_EXTRA_INTERNAL_OPS_PATH="{extra_ops}"\n',
        encoding="utf-8",
    )

    clean_env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(fake_home),
        "PRIVACY_AUDIT_PYTHON": sys.executable,
        "PRIVACY_AUDIT_ENV_FILE": str(env_file),
    }

    # 1. Clean commit pushes successfully with external redlines loaded
    (work / "hello.py").write_text("print('clean')\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(work), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(work), "commit", "-m", "chore: initial clean commit"], check=True, capture_output=True)
    ok_push = subprocess.run(
        ["git", "-C", str(work), "push", "-u", "origin", "main"],
        env=clean_env,
        capture_output=True,
        text=True,
    )
    assert ok_push.returncode == 0, ok_push.stderr
    assert "pre-push privacy audit PASSED" in (ok_push.stdout + ok_push.stderr)

    # 2. Synthetic external NDA leak is BLOCKED on git push
    (work / "bad_nda.py").write_text("TOKEN = 'SYNTHETIC_NDA_TOKEN_99'\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(work), "add", "bad_nda.py"], check=True)
    subprocess.run(["git", "-C", str(work), "commit", "-m", "test: synthetic nda"], check=True, capture_output=True)
    bad_push = subprocess.run(
        ["git", "-C", str(work), "push", "origin", "main"],
        env=clean_env,
        capture_output=True,
        text=True,
    )
    assert bad_push.returncode != 0
    assert "external_nda_redline" in bad_push.stderr

    # 3. Synthetic extra-ops leak is BLOCKED on git push
    subprocess.run(["git", "-C", str(work), "reset", "--hard", "HEAD~1"], check=True, capture_output=True)
    (work / "bad_ops.py").write_text("HOST = 'SYNTHETIC_INTERNAL_HOST_42'\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(work), "add", "bad_ops.py"], check=True)
    subprocess.run(["git", "-C", str(work), "commit", "-m", "test: synthetic ops"], check=True, capture_output=True)
    bad_ops_push = subprocess.run(
        ["git", "-C", str(work), "push", "origin", "main"],
        env=clean_env,
        capture_output=True,
        text=True,
    )
    assert bad_ops_push.returncode != 0
    assert "extra:synthetic_host" in bad_ops_push.stderr

    # 4. Broken external redlines path FAILS CLOSED even on a clean commit
    subprocess.run(["git", "-C", str(work), "reset", "--hard", "HEAD~1"], check=True, capture_output=True)
    broken_env_file = tmp_path / "broken.env"
    broken_env_file.write_text('CHANNEL_REDLINES_PATH="/nonexistent/redlines.py"\n', encoding="utf-8")
    broken_env = dict(clean_env, PRIVACY_AUDIT_ENV_FILE=str(broken_env_file))
    (work / "hello.py").write_text("print('clean2')\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(work), "add", "hello.py"], check=True)
    subprocess.run(["git", "-C", str(work), "commit", "-m", "chore: clean2"], check=True, capture_output=True)
    fail_closed = subprocess.run(
        ["git", "-C", str(work), "push", "origin", "main"],
        env=broken_env,
        capture_output=True,
        text=True,
    )
    assert fail_closed.returncode != 0
    assert "external_redlines_unavailable" in fail_closed.stderr
