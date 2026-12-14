"""scripts/validate.py and scripts/diff_lint.py are deprecated shims over okf.validate and okf.lint (PRD OKF-2 D19)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

LONE = "---\ntype: Note\ndescription: X.\n---\n# X\n\n" + "x" * 17000 + "\n"


def _run(script: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(script), *args], text=True, capture_output=True, check=False)


def test_validate_shim_never_adds_orphan_or_oversized(tmp_path, scripts_dir):
    (tmp_path / "x.md").write_text(LONE, encoding="utf-8")
    result = _run(scripts_dir / "validate.py", "--bundle", str(tmp_path), "--strict")
    assert result.returncode == 0, result.stdout
    assert result.stdout == "ok - bundle is conformant\n"
    assert result.stderr == "note - validate.py is deprecated; use okf.py validate and okf.py lint (removed in v0.3)\n"


def test_validate_shim_keeps_line_format(tmp_path, scripts_dir):
    (tmp_path / "x.md").write_text("---\ntype: Note\n---\n[m](/missing.md)\n", encoding="utf-8")
    result = _run(scripts_dir / "validate.py", "--bundle", str(tmp_path))
    assert result.returncode == 1
    assert result.stdout.splitlines() == [
        "LINT L_DESCRIPTION_MISSING x.md: missing recommended description",
        "LINT L_LINK_TARGET_MISSING x.md: link target missing.md does not exist; write the concept or fix the link",
    ]


def test_diff_lint_shim_prints_note(tmp_path, scripts_dir):
    for name in ("base", "head"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "x.md").write_text("---\ntype: Note\n---\n# X\n", encoding="utf-8")
    (tmp_path / "head" / "y.md").write_text("---\ntitle: Y\n---\n", encoding="utf-8")
    result = _run(scripts_dir / "diff_lint.py", "--base", str(tmp_path / "base"), "--head", str(tmp_path / "head"))
    assert result.returncode == 2
    assert "NEW ERROR E_TYPE_MISSING y.md: missing required type frontmatter field" in result.stdout.splitlines()
    assert "note - diff_lint.py is deprecated; use okf.py lint --base <ref> (removed in v0.3)" in result.stderr.splitlines()
