"""CHANGELOG.md and docs/RELEASING.md match the version and the safe tag step (PRD OKF-9 WI-9, D23)."""

from __future__ import annotations

from pathlib import Path
import re

import pytest

import okf

REPO_ROOT = Path(__file__).resolve().parents[1]
FENCED = re.compile(r"^```[a-z]*\n(.*?)^```$", re.MULTILINE | re.DOTALL)


@pytest.mark.skipif(".dev" in okf.__version__, reason="a development version has no changelog entry yet")
def test_changelog_has_the_current_version() -> None:
    sections = re.split(r"^## ", (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), flags=re.MULTILINE)[1:]
    heading = re.compile(rf"v{re.escape(okf.__version__)} \(\d{{4}}-\d{{2}}-\d{{2}}\)\n")
    current = [section for section in sections if heading.match(section)]
    assert len(current) == 1
    assert "Migrating from v0.1" in current[0]
    assert "okf.py migrate" in current[0]


def test_releasing_never_pushes_all_tags() -> None:
    blocks = FENCED.findall((REPO_ROOT / "docs" / "RELEASING.md").read_text(encoding="utf-8"))
    assert not any("push --tags" in block for block in blocks)
    assert any("git push origin refs/tags/vX.Y.Z" in block for block in blocks)
