"""okf.py lint --base <ref>: report only findings that are new since the merge base (PRD OKF-2 WI-8)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

A = "---\ntype: Note\ndescription: A.\n---\n# A\n\nSee [B](/b.md) and [C](/c.md).\n"
B = "---\ntype: Note\ndescription: B.\n---\n# B\n\nSee [A](/a.md) and [C](/c.md).\n"
C = "---\ntype: Note\n---\n# C\n"
NEW_LINE = "LINT L_LINK_TARGET_MISSING a.md: link target missing.md does not exist; write the concept or fix the link\n"


def _okf(scripts_dir: Path, bundle: Path, env: dict, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), *args, "--bundle", str(bundle)],
        cwd=bundle,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def _write(bundle: Path, files: dict[str, str]) -> None:
    for relative, content in files.items():
        path = bundle / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def _two_commits(repo: Path, bundle: Path, git_run, scripts_dir: Path, git_env: dict) -> None:
    """Commit 1: a, b, c (c has no description) and a reindexed index.md. Commit 2: a links to /missing.md."""
    run = git_run(repo)
    run("init", "-q")
    _write(bundle, {"a.md": A, "b.md": B, "c.md": C})
    assert _okf(scripts_dir, bundle, git_env, "reindex").returncode == 0
    run("add", "-A")
    run("commit", "-q", "-m", "one")
    _write(bundle, {"a.md": A + "\nAlso [gone](/missing.md).\n"})
    run("commit", "-q", "-am", "two")


def test_base_reports_only_new_findings(tmp_path, git_run, git_env, scripts_dir):
    _two_commits(tmp_path, tmp_path, git_run, scripts_dir, git_env)
    result = _okf(scripts_dir, tmp_path, git_env, "lint", "--base", "HEAD~1")
    assert result.returncode == 1, result.stderr
    assert result.stdout == NEW_LINE
    full = _okf(scripts_dir, tmp_path, git_env, "lint")
    assert "LINT L_DESCRIPTION_MISSING c.md: missing recommended description" in full.stdout.splitlines()
    assert NEW_LINE in full.stdout


def test_base_with_no_new_findings(tmp_path, git_run, git_env, scripts_dir):
    _two_commits(tmp_path, tmp_path, git_run, scripts_dir, git_env)
    result = _okf(scripts_dir, tmp_path, git_env, "lint", "--base", "HEAD")
    assert result.returncode == 0
    assert result.stdout == "ok - no new lint findings since HEAD\n"


def test_gate_with_base_ignores_ungated_new_findings(tmp_path, git_run, git_env, scripts_dir):
    _two_commits(tmp_path, tmp_path, git_run, scripts_dir, git_env)
    result = _okf(scripts_dir, tmp_path, git_env, "lint", "--gate", "--base", "HEAD~1")
    assert result.returncode == 0, result.stdout
    assert result.stdout == NEW_LINE + "ok - 1 advisory finding(s); none has a gated code\n"


def test_bundle_in_subdirectory(tmp_path, git_run, git_env, scripts_dir):
    bundle = tmp_path / "kb"
    (tmp_path / "README.md").write_text("# Repo\n", encoding="utf-8")
    _two_commits(tmp_path, bundle, git_run, scripts_dir, git_env)
    result = _okf(scripts_dir, bundle, git_env, "lint", "--base", "HEAD~1")
    assert result.returncode == 1, result.stderr
    assert result.stdout == NEW_LINE


def test_bundle_absent_at_base_reports_every_finding(tmp_path, git_run, git_env, scripts_dir):
    run = git_run(tmp_path)
    run("init", "-q")
    (tmp_path / "README.md").write_text("# Repo\n", encoding="utf-8")
    run("add", "-A")
    run("commit", "-q", "-m", "one")
    bundle = tmp_path / "kb"
    _write(bundle, {"a.md": A + "\n[gone](/missing.md)\n", "b.md": B, "c.md": C})
    run("add", "-A")
    run("commit", "-q", "-m", "two")
    base = _okf(scripts_dir, bundle, git_env, "lint", "--base", "HEAD~1")
    full = _okf(scripts_dir, bundle, git_env, "lint")
    assert base.returncode == 1
    assert base.stdout == full.stdout
    assert "L_DESCRIPTION_MISSING c.md" in base.stdout


def test_base_that_is_not_a_commit(tmp_path, git_run, git_env, scripts_dir):
    _two_commits(tmp_path, tmp_path, git_run, scripts_dir, git_env)
    result = _okf(scripts_dir, tmp_path, git_env, "lint", "--base", "nope")
    assert result.returncode == 2
    assert result.stderr == "ERROR E_BASE_REF nope: is not a commit\n"
    assert result.stdout == ""


def test_directory_outside_git(tmp_path, git_env, scripts_dir):
    bundle = tmp_path / "bundle"
    _write(bundle, {"a.md": A, "b.md": B, "c.md": C})
    env = {**git_env, "GIT_CEILING_DIRECTORIES": str(tmp_path)}
    result = _okf(scripts_dir, bundle, env, "lint", "--base", "main")
    assert result.returncode == 2
    assert result.stderr.startswith("ERROR E_BASE_REF ")
    assert result.stderr.endswith(": is not inside a git repository\n")


def test_no_merge_base_prints_note(tmp_path, git_run, git_env, scripts_dir):
    _two_commits(tmp_path, tmp_path, git_run, scripts_dir, git_env)
    run = git_run(tmp_path)
    empty_tree = run("mktree", input="").stdout.strip()
    unrelated = run("commit-tree", empty_tree, "-m", "unrelated").stdout.strip()
    run("branch", "other", unrelated)
    result = _okf(scripts_dir, tmp_path, git_env, "lint", "--base", "other")
    assert "note - no merge base between other and HEAD; comparing with other itself" in result.stderr.splitlines()
    assert result.returncode == 1
    assert "L_DESCRIPTION_MISSING c.md" in result.stdout


def test_base_uses_the_head_code_repo(tmp_path, git_run, git_env, scripts_dir):
    """D17: the base tree is a temp extract, so its relative code_repo is resolved from the real bundle."""
    code = tmp_path / "code"
    code.mkdir()
    code_git = git_run(code)
    code_git("init", "-q")
    _write(code, {"main.txt": "one\n"})
    code_git("add", "-A")
    code_git("commit", "-q", "-m", "one")
    sha = code_git("rev-parse", "HEAD").stdout.strip()
    _write(code, {"main.txt": "two\n"})
    code_git("commit", "-q", "-am", "two")

    bundle = tmp_path / "knowledge"
    bundle.mkdir()
    run = git_run(bundle)
    run("init", "-q")
    cited = A.replace("description: A.\n", f"description: A.\nsources: ['repo:main.txt@{sha}']\n")
    _write(bundle, {"a.md": cited, "b.md": B, "c.md": C, ".okf/config.yml": "code_repo: ../code\n"})
    run("add", "-A")
    run("commit", "-q", "-m", "one")
    _write(bundle, {"b.md": B + "\nMore.\n"})
    run("commit", "-q", "-am", "two")

    full = _okf(scripts_dir, bundle, git_env, "lint")
    assert any(line.startswith("LINT L_EVIDENCE_CHANGED a.md: ") for line in full.stdout.splitlines()), full.stdout
    result = _okf(scripts_dir, bundle, git_env, "lint", "--base", "HEAD~1")
    assert not any(line.startswith("LINT L_EVIDENCE_CHANGED") for line in result.stdout.splitlines()), result.stdout
    assert "not checked" not in result.stderr
