"""okf.py verify: all-or-nothing write, one log line, no commit (PRD OKF-6 WI-8)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import yaml

from okf.frontmatter import split_frontmatter

NOW = "2027-04-01T00:00:00Z"
AT = datetime(2027, 4, 1, tzinfo=timezone.utc)


def _okf(scripts_dir: Path, bundle: Path, *args: str, now: str = NOW) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "verify", *args, "--bundle", str(bundle)],
        env={**os.environ, "OKF_NOW": now},
        text=True,
        capture_output=True,
        check=False,
    )


def _bundle(fixtures_dir: Path, tmp_path: Path) -> Path:
    bundle = tmp_path / "v02_full"
    shutil.copytree(fixtures_dir / "v02_full", bundle)
    return bundle


def _snapshot(bundle: Path) -> dict[str, bytes]:
    return {path.relative_to(bundle).as_posix(): path.read_bytes() for path in sorted(bundle.rglob("*")) if path.is_file()}


def _verified(path: Path) -> list[dict]:
    return split_frontmatter(path.read_text(encoding="utf-8"))[0]["verified"]


def test_two_concepts_verified_together(scripts_dir: Path, fixtures_dir: Path, tmp_path: Path) -> None:
    bundle = _bundle(fixtures_dir, tmp_path)
    log_before = (bundle / "log.md").read_text(encoding="utf-8").splitlines()
    result = _okf(scripts_dir, bundle, "llm/schema-layer", "/llm/lifecycle.md", "--by", "human:x")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "ok - verified llm/schema-layer by human:x (status: stable)",
        "ok - verified llm/lifecycle by human:x (status: stable)",
        'next - commit with okf.py commit verify "<summary>"',
    ]
    for relative in ("llm/schema-layer.md", "llm/lifecycle.md"):
        assert _verified(bundle / relative)[-1] == {"by": "human:x", "at": AT}
    added = [line for line in (bundle / "log.md").read_text(encoding="utf-8").splitlines() if line not in log_before]
    assert added[-1] == (
        "* **Verify**: [Schema layer](/llm/schema-layer.md), [Lifecycle](/llm/lifecycle.md) by human:x"
    )
    assert len([line for line in added if line.startswith("* **Verify**:")]) == 1


def test_same_concept_twice_is_verified_once(scripts_dir: Path, fixtures_dir: Path, tmp_path: Path) -> None:
    bundle = _bundle(fixtures_dir, tmp_path)
    result = _okf(scripts_dir, bundle, "llm/lifecycle", "llm/lifecycle.md", "--by", "process:ci", "--json")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [
        {"concept": "llm/lifecycle", "path": "llm/lifecycle.md", "status": "stable", "verified_count": 2}
    ]


def test_unknown_id_writes_nothing(scripts_dir: Path, fixtures_dir: Path, tmp_path: Path) -> None:
    bundle = _bundle(fixtures_dir, tmp_path)
    before = _snapshot(bundle)
    result = _okf(scripts_dir, bundle, "llm/lifecycle", "llm/nope", "--by", "human:x")
    assert result.returncode == 2
    assert result.stderr == "ERROR E_VERIFY_FAILED llm/nope: llm/nope is not a concept in this bundle\n"
    assert _snapshot(bundle) == before


def test_source_is_refused(scripts_dir: Path, fixtures_dir: Path, tmp_path: Path) -> None:
    bundle = _bundle(fixtures_dir, tmp_path)
    before = _snapshot(bundle)
    result = _okf(scripts_dir, bundle, "references/karpathy-gist", "--by", "human:x")
    assert result.returncode == 2
    assert result.stderr == (
        "ERROR E_VERIFY_FAILED references/karpathy-gist: references/karpathy-gist is a Source; "
        "a Source is checked by its captured.sha256, not verified\n"
    )
    assert _snapshot(bundle) == before


def test_outside_and_reserved_are_refused(scripts_dir: Path, fixtures_dir: Path, tmp_path: Path) -> None:
    bundle = _bundle(fixtures_dir, tmp_path)
    (tmp_path / "x.md").write_text("---\ntype: Concept\n---\n", encoding="utf-8")
    before = _snapshot(bundle)
    outside = _okf(scripts_dir, bundle, "../x", "--by", "human:x")
    assert (outside.returncode, outside.stderr) == (2, "ERROR E_VERIFY_FAILED ../x: ../x is outside the bundle\n")
    reserved = _okf(scripts_dir, bundle, "llm/index", "--by", "human:x")
    assert (reserved.returncode, reserved.stderr) == (
        2,
        "ERROR E_VERIFY_FAILED llm/index: llm/index is a reserved file\n",
    )
    assert _snapshot(bundle) == before


def test_invalid_actor(scripts_dir: Path, fixtures_dir: Path, tmp_path: Path) -> None:
    bundle = _bundle(fixtures_dir, tmp_path)
    result = _okf(scripts_dir, bundle, "llm/lifecycle", "--by", "alice")
    assert result.returncode == 2
    assert result.stderr == (
        "ERROR E_VERIFY_FAILED --by: alice is not an actor (human:<id>, process:<id> or <producer>/<version>)\n"
    )


def test_bad_okf_now(scripts_dir: Path, fixtures_dir: Path, tmp_path: Path) -> None:
    bundle = _bundle(fixtures_dir, tmp_path)
    result = _okf(scripts_dir, bundle, "llm/lifecycle", "--by", "human:x", now="bad")
    assert (result.returncode, result.stderr) == (2, "ERROR E_NOW_INVALID OKF_NOW: bad is not an ISO 8601 instant\n")


def test_deprecated_status_is_reported_as_kept(scripts_dir: Path, fixtures_dir: Path, tmp_path: Path) -> None:
    bundle = _bundle(fixtures_dir, tmp_path)
    result = _okf(scripts_dir, bundle, "llm/old-pattern", "--by", "human:x")
    assert result.stdout.splitlines()[0] == "ok - verified llm/old-pattern by human:x (status: deprecated, kept)"
    assert yaml.safe_load((bundle / "llm/old-pattern.md").read_text(encoding="utf-8").split("---")[1])["status"] == (
        "deprecated"
    )


def test_never_commits(scripts_dir: Path, fixtures_dir: Path, tmp_path: Path, git_run) -> None:
    bundle = _bundle(fixtures_dir, tmp_path)
    git = git_run(bundle)
    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "-m", "one")
    count = git("rev-list", "--count", "HEAD").stdout.strip()
    result = _okf(scripts_dir, bundle, "llm/schema-layer", "llm/lifecycle", "--by", "human:x")
    assert result.returncode == 0, result.stderr
    assert git("rev-list", "--count", "HEAD").stdout.strip() == count
    changed = sorted(line[3:] for line in git("status", "--porcelain").stdout.splitlines())
    assert changed == ["llm/lifecycle.md", "llm/schema-layer.md", "log.md"]
