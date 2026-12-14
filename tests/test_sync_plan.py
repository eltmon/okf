"""okf.py sync --plan: changed code evidence and re-captured Sources (PRD OKF-6 WI-6)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys


def _write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _okf(scripts_dir: Path, bundle: Path, env: dict, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), *args, "--bundle", str(bundle)],
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def _concept(resources: list[str], at: str = "2026-11-01T00:00:00Z", extra: str = "") -> str:
    sources = "".join(f"  - resource: '{resource}'\n" for resource in resources)
    return (
        f"---\ntype: Concept\ndescription: X.\ngenerated: {{by: codex/x, at: '{at}'}}\n{extra}"
        f"sources:\n{sources}---\n# X\n"
    )


SOURCE = (
    "---\ntype: Source\ndescription: S.\nresource: https://example.com/s\n"
    "generated: {by: process:okf-capture, at: '2026-12-01T00:00:00Z'}\ncaptured: {outcome: ok}\n---\nText.\n"
)


def _code_bundle(tmp_path: Path, git_run) -> tuple[Path, Path, str]:
    code = tmp_path / "code"
    code.mkdir()
    git = git_run(code)
    git("init", "-q")
    _write(code, "src/x.py", "print('one')\n")
    git("add", "-A")
    git("commit", "-q", "-m", "one")
    sha = git("rev-parse", "HEAD").stdout.strip()
    bundle = tmp_path / "knowledge"
    _write(bundle, ".okf/config.yml", "code_repo: ../code\n")
    _write(bundle, "billing/x.md", _concept([f"repo:src/x.py@{sha}"]))
    return code, bundle, sha


def test_changed_code_is_a_candidate(tmp_path: Path, git_run, git_env: dict, scripts_dir: Path) -> None:
    code, bundle, sha = _code_bundle(tmp_path, git_run)
    _write(code, "src/x.py", "print('two')\n")
    git_run(code)("commit", "-q", "-am", "two")
    prefix = f"repo:src/x.py@{sha[:7]} changed in 1 commit(s) (latest "

    lint = _okf(scripts_dir, bundle, git_env, "lint")
    assert any(line.startswith(f"LINT L_EVIDENCE_CHANGED billing/x.md: {prefix}") for line in lint.stdout.splitlines())

    result = _okf(scripts_dir, bundle, git_env, "sync", "--plan")
    assert result.returncode == 1, result.stderr
    lines = result.stdout.splitlines()
    assert lines[:2] == ["sync candidates: 1", "billing/x"]
    assert lines[2].startswith(f"  - {prefix}")
    assert lines[3] == "next - rewrite each candidate from all of its sources; see references/ops/sync.md"


def test_recaptured_source_is_a_candidate(tmp_path: Path, git_env: dict, scripts_dir: Path) -> None:
    bundle = tmp_path / "bundle"
    _write(bundle, "references/s.md", SOURCE)
    _write(bundle, "a.md", _concept(["/references/s.md", "https://example.com/other"]))
    _write(bundle, "b.md", _concept(["/references/s.md"], at="2026-12-02T00:00:00Z"))
    _write(bundle, "old.md", _concept(["/references/s.md"], extra="status: deprecated\n"))
    result = _okf(scripts_dir, bundle, git_env, "sync", "--plan")
    assert result.returncode == 1, result.stderr
    assert result.stdout.splitlines() == [
        "sync candidates: 1",
        "a",
        "  - source references/s re-captured at 2026-12-01T00:00:00Z after this concept was generated at "
        "2026-11-01T00:00:00Z",
        "next - rewrite each candidate from all of its sources; see references/ops/sync.md",
    ]


def test_no_candidates(tmp_path: Path, git_run, git_env: dict, scripts_dir: Path) -> None:
    _code, bundle, _sha = _code_bundle(tmp_path, git_run)
    result = _okf(scripts_dir, bundle, git_env, "sync", "--plan")
    assert (result.returncode, result.stdout, result.stderr) == (0, "ok - no sync candidates\n", "")


def test_without_plan(tmp_path: Path, git_env: dict, scripts_dir: Path) -> None:
    result = _okf(scripts_dir, tmp_path, git_env, "sync")
    assert result.returncode == 2
    assert result.stderr == (
        "ERROR E_SYNC_FAILED .: okf.py sync only plans; the /okf sync playbook (references/ops/sync.md) "
        "rewrites the concepts\n"
    )


def test_unreachable_repo_still_lists_source_candidates(tmp_path: Path, git_env: dict, scripts_dir: Path) -> None:
    bundle = tmp_path / "bundle"
    _write(bundle, "references/s.md", SOURCE)
    _write(bundle, "a.md", _concept(["/references/s.md"]))
    _write(bundle, "b.md", _concept(["repo:src/x.py@abcdef1"]))
    result = _okf(scripts_dir, bundle, git_env, "sync", "--plan")
    assert result.returncode == 2
    assert result.stderr == "note - L_EVIDENCE_CHANGED not checked: no code_repo in .okf/config.yml\n"
    assert result.stdout.splitlines()[:2] == ["sync candidates: 1", "a"]


def test_json_shape(tmp_path: Path, git_run, git_env: dict, scripts_dir: Path) -> None:
    code, bundle, _sha = _code_bundle(tmp_path, git_run)
    _write(bundle, "references/s.md", SOURCE)
    _write(bundle, "a.md", _concept(["/references/s.md"]))
    _write(code, "src/x.py", "print('two')\n")
    git_run(code)("commit", "-q", "-am", "two")
    result = _okf(scripts_dir, bundle, git_env, "sync", "--plan", "--json")
    assert result.returncode == 1, result.stderr
    payload = json.loads(result.stdout)
    assert payload["code_repo"] == {"reachable": True, "detail": "reachable"}
    assert [(c["concept"], c["path"], len(c["reasons"])) for c in payload["candidates"]] == [
        ("a", "a.md", 1),
        ("billing/x", "billing/x.md", 1),
    ]
    assert payload["candidates"][1]["reasons"][0].startswith("repo:src/x.py@")


def test_bad_okf_now(tmp_path: Path, git_env: dict, scripts_dir: Path) -> None:
    result = _okf(scripts_dir, tmp_path, {**git_env, "OKF_NOW": "bad"}, "sync", "--plan")
    assert result.returncode == 2
    assert result.stderr == "ERROR E_NOW_INVALID OKF_NOW: bad is not an ISO 8601 instant\n"
