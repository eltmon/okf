"""okf.commit.commit_op and okf.py commit: one commit per write op by write_mode (PRD OKF-6 WI-10).

Every repository lives under tmp_path. git runs with the isolated test config and a
repo-local identity; gh is always the fake below, never the real binary.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys

import pytest

from okf.commit import CommitError, commit_op
from okf.init import SubprocessRunner

NOW = datetime(2027, 4, 1, 12, 0, tzinfo=timezone.utc)
A = "---\ntype: Note\ndescription: A.\n---\n# A\n\nSee [B](/b.md).\n"
B = "---\ntype: Note\ndescription: B.\n---\n# B\n\nSee [A](/a.md).\n"
PR_URL = "https://github.com/o/r/pull/7"


class FakeGh:
    """Serves as Runner and Probes: gh calls are answered from `answers`, everything else runs for real."""

    def __init__(self, git_env: dict, answers: dict[tuple[str, ...], tuple[int, str]] | None = None, gh: bool = True):
        self.inner = SubprocessRunner(env=git_env)
        self.answers = answers or {}
        self.gh = gh
        self.gh_calls: list[list[str]] = []

    def which(self, name: str) -> str | None:
        if name == "gh":
            return "/fake/bin/gh" if self.gh else None
        return self.inner.which(name)

    def run(self, argv: list[str], cwd: Path | None = None, timeout: float | None = None) -> tuple[int, str]:
        if argv[0] != "gh":
            return self.inner.run(argv, cwd or Path.cwd(), timeout or 30.0)
        assert self.gh, f"gh called although it is not on PATH: {argv}"
        self.gh_calls.append(list(argv))
        for size in range(len(argv), 0, -1):
            if tuple(argv[:size]) in self.answers:
                return self.answers[tuple(argv[:size])]
        pytest.fail(f"unexpected gh call: {argv}")


def _write(root: Path, files: dict[str, str]) -> None:
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _repo(tmp_path: Path, git_run, *, mode: str | None = None, kb: str = "", commit: bool = True):
    """A repo at tmp_path/repo whose bundle is repo/<kb>; returns (repo, bundle, git)."""
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    git = git_run(repo)
    git("init", "-q")
    for key, value in (("user.name", "okf-test"), ("user.email", "okf-test@example.invalid"), ("commit.gpgsign", "false")):
        git("config", key, value)
    bundle = repo / kb if kb else repo
    files = {"a.md": A, "b.md": B}
    if mode is not None:
        files[".okf/config.yml"] = f"write_mode: {mode}\n"
    _write(bundle, files)
    if commit:
        git("add", "-A")
        git("commit", "-q", "-m", "one")
    return repo, bundle, git


def _change(bundle: Path, text: str = "More.\n") -> None:
    with (bundle / "a.md").open("a", encoding="utf-8") as handle:
        handle.write(text)


def _count(git) -> int:
    return int(git("rev-list", "--count", "HEAD").stdout.strip())


def _branch(git) -> str:
    return git("symbolic-ref", "--short", "HEAD").stdout.strip()


def _commit(bundle: Path, fake: FakeGh, op: str = "ingest", summary: str = "two sources"):
    return commit_op(bundle, op, summary, runner=fake, probes=fake, now=NOW)


def _bare_origin(tmp_path: Path, git_run, git) -> Path:
    origin = tmp_path / "origin.git"
    git_run(tmp_path)("init", "-q", "--bare", str(origin))
    git("remote", "add", "origin", str(origin))
    git("push", "-q", "-u", "origin", "main")
    return origin


def test_direct_makes_one_commit_with_the_trailer(tmp_path: Path, git_run, git_env: dict) -> None:
    repo, bundle, git = _repo(tmp_path, git_run)
    origin = _bare_origin(tmp_path, git_run, git)
    pushed = git("rev-parse", "origin/main").stdout.strip()
    _change(bundle)
    before = _count(git)
    result = _commit(bundle, FakeGh(git_env))
    assert (result.mode, result.status, result.branch) == ("direct", "committed", "main")
    assert result.lines == (f"ok - committed {result.sha} on main (write_mode direct); push when ready",)
    assert _count(git) == before + 1
    assert git("log", "-1", "--format=%(trailers:key=Okf-Op,valueonly)").stdout.strip() == "ingest"
    assert git("log", "-1", "--format=%s").stdout.strip() == "okf ingest: two sources"
    assert git_run(origin)("rev-parse", "main").stdout.strip() == pushed
    assert _branch(git) == "main"


def test_pr_mode_pushes_a_branch_and_opens_a_pr(tmp_path: Path, git_run, git_env: dict) -> None:
    repo, bundle, git = _repo(tmp_path, git_run, mode="pr")
    _bare_origin(tmp_path, git_run, git)
    _change(bundle)
    main_before = git("rev-parse", "main").stdout.strip()
    fake = FakeGh(git_env, {("gh", "auth", "status"): (0, "Logged in\n"), ("gh", "pr", "create"): (0, PR_URL + "\n")})
    result = _commit(bundle, fake)
    name = "okf/ingest-2027-04-01"
    assert (result.branch, result.pr_url, result.lines) == (name, PR_URL, (f"ok - opened {PR_URL}",))
    assert git("ls-remote", "origin", name).stdout.strip()
    assert git("log", "-1", "--format=%(trailers:key=Okf-Op,valueonly)", name).stdout.strip() == "ingest"
    body = "Okf-Op: ingest\n\ntwo sources\n\nCreated by okf.py commit (write_mode pr)."
    assert [
        "gh", "pr", "create", "--base", "main", "--head", name, "--title", "okf ingest: two sources", "--body", body,
    ] in fake.gh_calls
    assert _branch(git) == "main"
    assert git("rev-parse", "main").stdout.strip() == main_before


def test_branch_mode_twice_on_one_day(tmp_path: Path, git_run, git_env: dict) -> None:
    repo, bundle, git = _repo(tmp_path, git_run, mode="branch")
    _change(bundle)
    first = _commit(bundle, FakeGh(git_env))
    assert first.branch == "okf/ingest-2027-04-01"
    assert first.lines == (
        f"ok - committed {first.sha} on okf/ingest-2027-04-01; back on main; "
        "merge okf/ingest-2027-04-01 when it has been reviewed",
    )
    assert _branch(git) == "main"
    _change(bundle, "Again.\n")
    second = _commit(bundle, FakeGh(git_env))
    assert second.branch == "okf/ingest-2027-04-01-2"
    assert _branch(git) == "main"
    assert _count(git) == 1


def _github_origin(git) -> None:
    git("remote", "add", "origin", "git@github.com:o/r.git")


def _protection_answers(protected: str) -> dict[tuple[str, ...], tuple[int, str]]:
    return {
        ("gh", "repo", "view"): (0, "main\n"),
        ("gh", "api", "repos/o/r/branches/main"): (0, f"{protected}\n"),
        ("gh", "api", "repos/o/r/rules/branches/main"): (0, "\n"),
    }


def test_direct_on_a_protected_default_branch_is_refused(tmp_path: Path, git_run, git_env: dict) -> None:
    repo, bundle, git = _repo(tmp_path, git_run)
    _github_origin(git)
    _change(bundle)
    with pytest.raises(CommitError) as raised:
        _commit(bundle, FakeGh(git_env, _protection_answers("true")))
    assert raised.value.message == (
        "main is protected on GitHub, so a direct push would be rejected; set write_mode: branch or pr in .okf/config.yml"
    )
    assert _count(git) == 1


def test_direct_on_an_unprotected_branch_commits(tmp_path: Path, git_run, git_env: dict) -> None:
    repo, bundle, git = _repo(tmp_path, git_run)
    _github_origin(git)
    _change(bundle)
    assert _commit(bundle, FakeGh(git_env, _protection_answers("false"))).status == "committed"
    assert _count(git) == 2


def test_only_the_bundle_is_committed(tmp_path: Path, git_run, git_env: dict) -> None:
    repo, bundle, git = _repo(tmp_path, git_run, kb="kb")
    _write(repo, {"src.py": "print(1)\n", "staged.py": "x = 1\n"})
    git("add", "src.py")
    git("commit", "-q", "-m", "code")
    _write(repo, {"src.py": "print(2)\n"})
    git("add", "staged.py")
    _change(bundle)
    _commit(bundle, FakeGh(git_env))
    assert git("show", "--name-only", "--format=", "HEAD").stdout.split() == ["kb/a.md"]
    status = git("status", "--porcelain").stdout.splitlines()
    assert " M src.py" in status and "A  staged.py" in status


def test_nothing_to_commit(tmp_path: Path, git_run, git_env: dict) -> None:
    repo, bundle, git = _repo(tmp_path, git_run, mode="branch")
    result = _commit(bundle, FakeGh(git_env))
    assert (result.status, result.lines) == ("nothing", ("ok - nothing to commit",))
    assert git("branch", "--list", "okf/*").stdout.strip() == ""


def test_not_a_git_work_tree(tmp_path: Path, git_env: dict) -> None:
    _write(tmp_path / "kb", {"a.md": A, "b.md": B})
    with pytest.raises(CommitError) as raised:
        _commit(tmp_path / "kb", FakeGh(git_env))
    assert raised.value.message == "the bundle is not inside a git work tree"


def test_detached_head(tmp_path: Path, git_run, git_env: dict) -> None:
    repo, bundle, git = _repo(tmp_path, git_run)
    git("switch", "-q", "--detach")
    _change(bundle)
    with pytest.raises(CommitError) as raised:
        _commit(bundle, FakeGh(git_env))
    assert raised.value.message == "HEAD is detached; switch to a branch first"


def test_unborn_repo(tmp_path: Path, git_run, git_env: dict) -> None:
    repo, bundle, git = _repo(tmp_path / "direct", git_run, commit=False)
    assert _commit(bundle, FakeGh(git_env)).status == "committed"
    assert _count(git) == 1

    repo, bundle, git = _repo(tmp_path / "branch", git_run, mode="branch", commit=False)
    with pytest.raises(CommitError) as raised:
        _commit(bundle, FakeGh(git_env))
    assert "the bundle repository has no commits yet" in raised.value.message
    assert git("branch", "--list").stdout.strip() == ""


def test_validate_errors_block_the_commit(tmp_path: Path, git_run, git_env: dict) -> None:
    repo, bundle, git = _repo(tmp_path, git_run)
    _write(bundle, {"c.md": "---\ndescription: No type.\n---\n# C\n"})
    with pytest.raises(CommitError) as raised:
        _commit(bundle, FakeGh(git_env))
    assert raised.value.path == "c.md"
    assert raised.value.message.startswith("okf.py validate reports 1 error(s), first ")
    assert _count(git) == 1


def test_pr_without_gh(tmp_path: Path, git_run, git_env: dict) -> None:
    repo, bundle, git = _repo(tmp_path, git_run, mode="pr")
    _change(bundle)
    with pytest.raises(CommitError) as raised:
        _commit(bundle, FakeGh(git_env, gh=False))
    assert raised.value.message == "gh is not on PATH; write_mode pr needs the GitHub CLI"
    assert git("branch", "--list", "okf/*").stdout.strip() == ""


def test_failed_pr_create_switches_back(tmp_path: Path, git_run, git_env: dict) -> None:
    repo, bundle, git = _repo(tmp_path, git_run, mode="pr")
    _bare_origin(tmp_path, git_run, git)
    _change(bundle)
    fake = FakeGh(git_env, {("gh", "auth", "status"): (0, ""), ("gh", "pr", "create"): (1, "GraphQL: denied\n")})
    with pytest.raises(CommitError) as raised:
        _commit(bundle, fake)
    assert raised.value.message == (
        "branch okf/ingest-2027-04-01 is pushed but gh pr create failed: GraphQL: denied; open the PR by hand"
    )
    assert _branch(git) == "main"


@pytest.mark.parametrize(
    ("op", "summary", "message"),
    [
        ("Ingest!", "x", "op Ingest! must be 1 to 40 lowercase letters, digits or hyphens, starting with a letter"),
        ("ingest", "  ", "summary must be one non-empty line"),
        ("ingest", "a\nb", "summary must be one non-empty line"),
        ("ingest", "x" * 201, "summary is 201 characters; the limit is 200"),
    ],
)
def test_bad_op_or_summary(tmp_path: Path, git_run, git_env: dict, op: str, summary: str, message: str) -> None:
    repo, bundle, git = _repo(tmp_path, git_run)
    _change(bundle)
    with pytest.raises(CommitError) as raised:
        _commit(bundle, FakeGh(git_env), op=op, summary=summary)
    assert raised.value.message == message


def _cli(scripts_dir: Path, bundle: Path, git_env: dict, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "commit", *args, "--bundle", str(bundle)],
        cwd=bundle,
        env=git_env,
        text=True,
        capture_output=True,
        check=False,
    )


def test_cli_direct_and_nothing(tmp_path: Path, git_run, git_env: dict, scripts_dir: Path) -> None:
    repo, bundle, git = _repo(tmp_path, git_run)
    _change(bundle)
    result = _cli(scripts_dir, bundle, git_env, "ingest", "x")
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("ok - committed ")
    again = _cli(scripts_dir, bundle, git_env, "ingest", "x")
    assert (again.returncode, again.stdout) == (0, "ok - nothing to commit\n")
    assert _count(git) == 2


def test_cli_branch_mode_on_an_unborn_repo(tmp_path: Path, git_run, git_env: dict, scripts_dir: Path) -> None:
    repo, bundle, git = _repo(tmp_path, git_run, mode="branch", commit=False)
    result = _cli(scripts_dir, bundle, git_env, "ingest", "x")
    assert result.returncode == 2
    assert result.stderr == (
        "ERROR E_COMMIT_FAILED .: the bundle repository has no commits yet; "
        "make the first commit with write_mode direct or by hand\n"
    )


def test_cli_invalid_write_mode(tmp_path: Path, git_run, git_env: dict, scripts_dir: Path) -> None:
    repo, bundle, git = _repo(tmp_path, git_run, mode="merge")
    result = _cli(scripts_dir, bundle, git_env, "ingest", "x")
    assert (result.returncode, result.stderr) == (
        2,
        "ERROR E_CONFIG_INVALID .okf/config.yml: write_mode must be one of direct, branch, pr\n",
    )
