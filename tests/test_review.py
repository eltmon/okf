"""okf.py review: drafts, contested, stale, failed sources, changed evidence (PRD OKF-6 WI-11).

Regenerate the snapshots with OKF_UPDATE_SNAPSHOTS=1, then check each file by hand;
review_v02_full.txt must stay equal to the D19 example.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

SNAPSHOTS = Path(__file__).parent / "snapshots"
NOW = "2027-04-01T00:00:00Z"
A = "---\ntype: Note\ndescription: A.\n---\n# A\n\nSee [B](/b.md).\n"
B = "---\ntype: Note\ndescription: B.\n---\n# B\n\nSee [A](/a.md).\n"


def _review(scripts_dir: Path, bundle: Path, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "review", *args, "--bundle", str(bundle)],
        env={**(env or os.environ), "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "OKF_NOW": NOW},
        text=True,
        capture_output=True,
        check=False,
    )


def _write(root: Path, files: dict[str, str]) -> Path:
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def _check_snapshot(name: str, actual: str) -> None:
    path = SNAPSHOTS / name
    if os.environ.get("OKF_UPDATE_SNAPSHOTS") == "1":
        path.write_text(actual, encoding="utf-8")
    assert actual == path.read_text(encoding="utf-8")


def _v02(fixtures_dir: Path, tmp_path: Path) -> Path:
    bundle = tmp_path / "v02_full"
    shutil.copytree(fixtures_dir / "v02_full", bundle)
    return bundle


def test_v02_full_text_snapshot(scripts_dir: Path, fixtures_dir: Path, tmp_path: Path) -> None:
    bundle = _v02(fixtures_dir, tmp_path)
    result = _review(scripts_dir, bundle)
    assert result.returncode == 1, result.stderr
    _check_snapshot("review_v02_full.txt", result.stdout.replace(str(bundle), "<BUNDLE>"))


def test_v02_full_json_snapshot(scripts_dir: Path, fixtures_dir: Path, tmp_path: Path) -> None:
    bundle = _v02(fixtures_dir, tmp_path)
    result = _review(scripts_dir, bundle, "--json")
    assert result.returncode == 1, result.stderr
    pretty = json.dumps(json.loads(result.stdout.replace(str(bundle), "<BUNDLE>")), indent=2, sort_keys=True) + "\n"
    _check_snapshot("review_v02_full.json", pretty)


def _source(outcome: str | None, reason: str | None = None, resource: str | None = "https://example.com/gone.html") -> str:
    resource_line = f"resource: {resource}\n" if resource else ""
    if outcome is None:
        captured = ""
    else:
        reason_line = f"  reason: {reason}\n" if reason else ""
        captured = f"captured:\n  sha256: {'0' * 64}\n  outcome: {outcome}\n{reason_line}"
    return f"---\ntype: Source\ndescription: S.\n{resource_line}{captured}---\n\n"


def test_failed_sources_are_listed(scripts_dir: Path, tmp_path: Path) -> None:
    bundle = _write(
        tmp_path / "b",
        {
            "a.md": A,
            "b.md": B,
            "references/gone.md": _source("unreadable", "HTTP 404 Not Found"),
            "references/nocapture.md": _source(None),
            "references/quiet.md": _source("silent", resource=None),
        },
    )
    result = _review(scripts_dir, bundle)
    assert result.returncode == 1
    lines = result.stdout.splitlines()
    start = lines.index("## Failed sources (3)")
    assert lines[start + 1 : start + 4] == [
        "* references/gone - unreadable: HTTP 404 Not Found (https://example.com/gone.html)",
        "* references/nocapture - missing (https://example.com/gone.html)",
        "* references/quiet - silent (-)",
    ]


def test_changed_evidence_is_grouped_by_concept(scripts_dir: Path, tmp_path: Path, git_run) -> None:
    code = tmp_path / "code"
    code.mkdir()
    git = git_run(code)
    git("init", "-q")
    _write(code, {"x.py": "one\n", "y.py": "one\n"})
    git("add", "-A")
    git("commit", "-q", "-m", "one")
    sha = git("rev-parse", "HEAD").stdout.strip()
    _write(code, {"x.py": "two\n", "y.py": "two\n"})
    git("commit", "-q", "-am", "two")
    cited = A.replace(
        "description: A.\n", f"description: A.\nsources: ['repo:x.py@{sha}', 'repo:y.py@{sha}']\n"
    )
    bundle = _write(tmp_path / "kb", {"a.md": cited, "b.md": B, ".okf/config.yml": "code_repo: ../code\n"})
    result = _review(scripts_dir, bundle)
    lines = result.stdout.splitlines()
    start = lines.index("## Changed evidence (1)")
    assert lines[start + 1] == "* a"
    assert lines[start + 2].startswith(f"  - repo:x.py@{sha[:7]} changed in 1 commit(s)")
    assert lines[start + 3].startswith(f"  - repo:y.py@{sha[:7]} changed in 1 commit(s)")
    payload = json.loads(_review(scripts_dir, bundle, "--json").stdout)
    assert payload["changed_evidence"]["checked"] is True
    assert [(i["concept"], len(i["messages"])) for i in payload["changed_evidence"]["items"]] == [("a", 2)]


def test_unreachable_code_repo_is_not_checked(scripts_dir: Path, tmp_path: Path) -> None:
    cited = A.replace("description: A.\n", "description: A.\nsources: ['repo:x.py@abcdef1']\n")
    bundle = _write(tmp_path / "kb", {"a.md": cited, "b.md": B})
    result = _review(scripts_dir, bundle)
    lines = result.stdout.splitlines()
    start = lines.index("## Changed evidence (0)")
    assert lines[start + 1] == "  not checked: no code_repo in .okf/config.yml"
    payload = json.loads(_review(scripts_dir, bundle, "--json").stdout)
    assert payload["changed_evidence"] == {"checked": False, "detail": "no code_repo in .okf/config.yml", "items": []}


def test_nothing_to_review(scripts_dir: Path, tmp_path: Path) -> None:
    bundle = _write(tmp_path / "b", {"a.md": A, "b.md": B})
    result = _review(scripts_dir, bundle)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == "ok - nothing to review"


def test_draft_and_stale_forms(scripts_dir: Path, tmp_path: Path) -> None:
    files = {
        "a.md": A.replace("description: A.\n", "description: A.\nstatus: draft\n"),
        "b.md": B.replace(
            "description: B.\n", "description: B.\ngenerated: {by: codex/x, at: '2027-03-01T00:00:00Z'}\n"
        ),
        "c.md": "---\ntype: Note\ndescription: C.\ncontested:\n  - claim: One.\n    sides: [{source: a}, {source: b}]\n"
        "  - claim: Two.\n    sides: [{source: a}, {source: b}]\n---\n# C\n\n[A](/a.md)\n",
        ".okf/config.yml": "trust:\n  stale_after_days: {default: 10}\n",
    }
    result = _review(scripts_dir, _write(tmp_path / "b", files))
    lines = result.stdout.splitlines()
    assert "* a - generated by - at -, age unknown; unverified" in lines
    assert "* b - stale since 2027-03-11T00:00:00Z (trust.stale_after_days, 10 days after 2027-03-01T00:00:00Z)" in lines
    assert "* c - 2 claims: One.; Two." in lines


def test_bad_okf_now(scripts_dir: Path, tmp_path: Path) -> None:
    bundle = _write(tmp_path / "b", {"a.md": A, "b.md": B})
    result = subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "review", "--bundle", str(bundle)],
        env={**os.environ, "OKF_NOW": "bad"},
        text=True,
        capture_output=True,
        check=False,
    )
    assert (result.returncode, result.stderr) == (2, "ERROR E_NOW_INVALID OKF_NOW: bad is not an ISO 8601 instant\n")
