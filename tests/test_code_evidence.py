"""okf.code_evidence: repo: citations, offline code repo resolution, changed evidence (PRD OKF-6 WI-4)."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess

import pytest

from okf.code_evidence import (
    CodeRepo,
    changed_evidence,
    normalize_remote,
    repo_citations,
    resolve_code_repo,
)
from okf.config import load_config
from okf.walk import walk_bundle


class GitProbes:
    """Real git with the isolated test config; records every argv it runs."""

    def __init__(self, env: dict, git: str | None = "git") -> None:
        self.env = env
        self.git = git
        self.calls: list[list[str]] = []

    def which(self, name: str) -> str | None:
        return shutil.which(name) if name != "git" or self.git else None

    def run(self, argv: list[str], cwd: Path | None = None) -> tuple[int, str] | None:
        self.calls.append(argv)
        proc = subprocess.run(argv, cwd=cwd, env=self.env, capture_output=True, text=True, check=False)
        return proc.returncode, proc.stdout


@pytest.fixture
def probes(git_env: dict) -> GitProbes:
    return GitProbes(git_env)


def _write(root: Path, relative: str, text: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _code_repo(root: Path, git_run) -> tuple[Path, str]:
    """A code repo with src/x.py and main.txt in one commit; returns (path, sha)."""
    root.mkdir(parents=True, exist_ok=True)
    git = git_run(root)
    git("init", "-q")
    _write(root, "src/x.py", "print('one')\n")
    _write(root, "main.txt", "one\n")
    git("add", "-A")
    git("commit", "-q", "-m", "one")
    return root, git("rev-parse", "HEAD").stdout.strip()


def _concept(bundle: Path, relative: str, resources: list[str], extra: str = "") -> None:
    sources = "".join(f"  - resource: {resource}\n" for resource in resources)
    _write(bundle, relative, f"---\ntype: Concept\ndescription: X.\n{extra}sources:\n{sources}---\n# X\n")


def _reachable(path: Path) -> CodeRepo:
    return CodeRepo(configured=True, value=str(path), path=path, reachable=True, detail="reachable")


def test_repo_citations(tmp_path: Path) -> None:
    bundle = tmp_path / "bundle"
    _concept(bundle, "a.md", ["repo:/src/x.py@abcdef1", "repo:src/y.py", "https://example.com", "repo:src/x.py@abcdef1"])
    _concept(bundle, "old.md", ["repo:src/x.py@abcdef1"], "status: deprecated\n")
    _write(
        bundle,
        "references/s.md",
        "---\ntype: Source\ndescription: S.\nresource: repo:src/x.py@abcdef1\nsources: [repo:src/x.py@abcdef1]\n---\nT\n",
    )
    _write(
        bundle,
        "legacy.md",
        "---\ntype: Concept\ndescription: L.\n---\n# L\n\n# Citations\n\n[1] repo:lib/z.py@1234567890\n",
    )
    citations = repo_citations(walk_bundle(bundle))
    assert [(c.concept_id, c.concept_path, c.path, c.sha) for c in citations] == [
        ("a", "a.md", "src/x.py", "abcdef1"),
        ("legacy", "legacy.md", "lib/z.py", "1234567890"),
    ]


def test_normalize_remote_forms_compare_equal() -> None:
    forms = [
        "https://github.com/Owner/Repo.git",
        "https://GitHub.com/Owner/Repo/",
        "http://github.com/Owner/Repo",
        "git@github.com:Owner/Repo.git",
        "ssh://git@github.com/Owner/Repo.git",
    ]
    assert {normalize_remote(form) for form in forms} == {"github.com/Owner/Repo"}
    assert normalize_remote("git@gitlab.com:Owner/Repo.git") != normalize_remote(forms[0])


def _resolve(bundle: Path, probes, *, environ=None, pointer=None, cwd=None) -> CodeRepo:
    return resolve_code_repo(
        bundle,
        load_config(bundle),
        environ=environ or {},
        pointer=pointer,
        cwd=cwd or bundle,
        probes=probes,
    )


def _config(bundle: Path, text: str) -> None:
    _write(bundle, ".okf/config.yml", text)


def test_missing_key(tmp_path: Path, probes: GitProbes) -> None:
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    assert _resolve(bundle, probes) == CodeRepo(
        configured=False, value=None, path=None, reachable=False, detail="no code_repo in .okf/config.yml"
    )


def test_relative_path_resolves(tmp_path: Path, probes: GitProbes, git_run) -> None:
    code, _sha = _code_repo(tmp_path / "code", git_run)
    bundle = tmp_path / "bundle"
    _config(bundle, "code_repo: ../code\n")
    repo = _resolve(bundle, probes)
    assert (repo.configured, repo.value, repo.reachable, repo.detail) == (True, "../code", True, "reachable")
    assert repo.path == code.resolve()


def test_okf_code_repo_wins(tmp_path: Path, probes: GitProbes, git_run) -> None:
    code, _sha = _code_repo(tmp_path / "elsewhere", git_run)
    bundle = tmp_path / "bundle"
    _config(bundle, "code_repo: ../missing\n")
    repo = _resolve(bundle, probes, environ={"OKF_CODE_REPO": "elsewhere"}, cwd=tmp_path)
    assert repo.reachable and repo.path == code.resolve()
    assert repo.value == "elsewhere"


def test_not_a_work_tree(tmp_path: Path, probes: GitProbes) -> None:
    (tmp_path / "plain").mkdir()
    bundle = tmp_path / "bundle"
    _config(bundle, "code_repo: ../plain\n")
    repo = _resolve(bundle, probes)
    assert (repo.reachable, repo.detail) == (False, "../plain is not a git work tree")


def test_shallow_clone(tmp_path: Path, probes: GitProbes, git_run, git_env: dict) -> None:
    code, _sha = _code_repo(tmp_path / "code", git_run)
    git_run(code)("commit", "-q", "--allow-empty", "-m", "two")
    subprocess.run(
        ["git", "clone", "-q", "--depth", "1", f"file://{code}", str(tmp_path / "shallow")],
        env=git_env,
        check=True,
        capture_output=True,
    )
    bundle = tmp_path / "bundle"
    _config(bundle, "code_repo: ../shallow\n")
    repo = _resolve(bundle, probes)
    assert repo.reachable is False
    assert "is a shallow clone" in repo.detail


def test_git_not_on_path(tmp_path: Path, git_env: dict) -> None:
    bundle = tmp_path / "bundle"
    _config(bundle, "code_repo: ../code\n")
    repo = _resolve(bundle, GitProbes(git_env, git=None))
    assert (repo.reachable, repo.detail) == (False, "git is not on PATH")


URL = "https://github.com/example/code.git"


def test_url_mode_uses_the_pointer_directory(tmp_path: Path, probes: GitProbes, git_run) -> None:
    code, _sha = _code_repo(tmp_path / "code", git_run)
    git_run(code)("remote", "add", "origin", "git@github.com:example/code.git")
    bundle = tmp_path / "knowledge"
    _config(bundle, f"code_repo: {URL}\n")
    pointer = _write(code, ".okf.yml", "bundle: ../knowledge\n")
    repo = _resolve(bundle, probes, pointer=pointer, cwd=tmp_path)
    assert repo.reachable and repo.path == code.resolve()
    assert not any(arg in ("clone", "fetch", "pull") for call in probes.calls for arg in call)


def test_url_mode_uses_the_cwd_toplevel(tmp_path: Path, probes: GitProbes, git_run) -> None:
    code, _sha = _code_repo(tmp_path / "code", git_run)
    git_run(code)("remote", "add", "origin", URL)
    bundle = tmp_path / "knowledge"
    _config(bundle, f"code_repo: {URL}\n")
    repo = _resolve(bundle, probes, cwd=code / "src")
    assert repo.reachable and repo.path == code.resolve()


def test_url_mode_without_a_checkout(tmp_path: Path, probes: GitProbes, git_run) -> None:
    code, _sha = _code_repo(tmp_path / "code", git_run)
    git_run(code)("remote", "add", "origin", "https://github.com/example/other.git")
    bundle = tmp_path / "knowledge"
    _config(bundle, f"code_repo: {URL}\n")
    repo = _resolve(bundle, probes, pointer=code / ".okf.yml", cwd=tmp_path)
    assert (repo.reachable, repo.detail) == (
        False,
        f"code_repo {URL} has no local checkout here; run from a checkout or set OKF_CODE_REPO",
    )


def _evidence(bundle: Path, code: Path, probes: GitProbes):
    return changed_evidence(walk_bundle(bundle), _reachable(code.resolve()), probes)


def test_changed_file(tmp_path: Path, probes: GitProbes, git_run) -> None:
    code, sha = _code_repo(tmp_path / "code", git_run)
    bundle = tmp_path / "bundle"
    _concept(bundle, "a.md", [f"repo:src/x.py@{sha}"])
    _write(code, "src/x.py", "print('two')\n")
    git_run(code)("commit", "-q", "-am", "two")
    latest = git_run(code)("log", "-1", "--format=%h%x09%cs").stdout.strip().split("\t")
    result = _evidence(bundle, code, probes)
    assert (result.cited, result.note) == (1, None)
    assert [(f.code, f.path, f.message) for f in result.findings] == [
        (
            "L_EVIDENCE_CHANGED",
            "a.md",
            f"repo:src/x.py@{sha[:7]} changed in 1 commit(s) (latest {latest[0]} on {latest[1]}); "
            "rewrite this concept from its sources (okf.py sync --plan)",
        )
    ]


def test_unchanged_file(tmp_path: Path, probes: GitProbes, git_run) -> None:
    code, sha = _code_repo(tmp_path / "code", git_run)
    _write(code, "main.txt", "two\n")
    git_run(code)("commit", "-q", "-am", "other file")
    bundle = tmp_path / "bundle"
    _concept(bundle, "a.md", [f"repo:src/x.py@{sha}"])
    assert _evidence(bundle, code, probes).findings == ()


def test_deleted_file_counts_as_changed(tmp_path: Path, probes: GitProbes, git_run) -> None:
    code, sha = _code_repo(tmp_path / "code", git_run)
    git_run(code)("rm", "-q", "src/x.py")
    git_run(code)("commit", "-q", "-m", "delete")
    bundle = tmp_path / "bundle"
    _concept(bundle, "a.md", [f"repo:src/x.py@{sha}"])
    [finding] = _evidence(bundle, code, probes).findings
    assert finding.message.startswith(f"repo:src/x.py@{sha[:7]} changed in 1 commit(s)")


def test_unknown_sha(tmp_path: Path, probes: GitProbes, git_run) -> None:
    code, _sha = _code_repo(tmp_path / "code", git_run)
    bundle = tmp_path / "bundle"
    _concept(bundle, "a.md", ["repo:src/x.py@deadbeef00"])
    [finding] = _evidence(bundle, code, probes).findings
    assert finding.message == (
        "cites repo:src/x.py@deadbeef00, but commit deadbeef00 is not in the code repo; "
        "cite the evidence at a current commit"
    )


def test_path_missing_at_sha(tmp_path: Path, probes: GitProbes, git_run) -> None:
    code, sha = _code_repo(tmp_path / "code", git_run)
    bundle = tmp_path / "bundle"
    _concept(bundle, "a.md", [f"repo:src/nope.py@{sha}"])
    [finding] = _evidence(bundle, code, probes).findings
    assert finding.message == f"repo:src/nope.py does not exist at {sha[:7]}; fix the citation"


def test_same_citation_is_checked_once(tmp_path: Path, probes: GitProbes, git_run) -> None:
    code, sha = _code_repo(tmp_path / "code", git_run)
    _write(code, "src/x.py", "print('two')\n")
    git_run(code)("commit", "-q", "-am", "two")
    bundle = tmp_path / "bundle"
    _concept(bundle, "a.md", [f"repo:src/x.py@{sha}"])
    _concept(bundle, "b.md", [f"repo:src/x.py@{sha}"])
    result = _evidence(bundle, code, probes)
    assert [f.path for f in result.findings] == ["a.md", "b.md"]
    assert result.cited == 2
    assert len([call for call in probes.calls if "log" in call]) == 1


def test_unreachable_repo_gives_a_note(tmp_path: Path, probes: GitProbes) -> None:
    bundle = tmp_path / "bundle"
    _concept(bundle, "a.md", ["repo:main.txt@abcdef1"])
    result = changed_evidence(walk_bundle(bundle), _resolve(bundle, probes), probes)
    assert (result.findings, result.cited) == ((), 1)
    assert result.note == "note - L_EVIDENCE_CHANGED not checked: no code_repo in .okf/config.yml"


def test_no_citations_gives_no_note(tmp_path: Path, probes: GitProbes) -> None:
    bundle = tmp_path / "bundle"
    _concept(bundle, "a.md", ["https://example.com"])
    result = changed_evidence(walk_bundle(bundle), _resolve(bundle, probes), probes)
    assert (result.findings, result.cited, result.note) == ((), 0, None)
