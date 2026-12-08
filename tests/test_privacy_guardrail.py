"""Whole-class hidden-inclusive, case-insensitive privacy guardrail tests."""

from __future__ import annotations

from pathlib import Path

from scripts.privacy_audit import scan_directory


def test_repo_passes_hidden_inclusive_privacy_audit():
    repo_root = Path(__file__).resolve().parent.parent
    for sub in ("brands", "docs", "launchd", "pipeline", "scripts", "schedules", "tests", ".agents", ".claude"):
        target = repo_root / sub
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
