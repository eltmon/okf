"""okf.init: scaffolding a bundle beside or inside a code repository (OKF-4 WI-5 to WI-7).

Every test runs in a temporary git repository with SubprocessRunner(env=git_env), so the
developer's git config never decides the CODEOWNERS owner and the real gh is never run.
"""

from pathlib import Path

import pytest

import okf
from okf.init import DISCOVERY_MARKER, InitError, SubprocessRunner, discovery_line, find_code_repo, init_bundle
from okf.resolve import resolve_bundle
from okf.validate import validate_bundle

REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = REPO_ROOT / "templates" / "repo"
TODAY = "2026-12-14"


def _code_repo(tmp_path: Path, git_run) -> Path:
    code = tmp_path / "code"
    code.mkdir()
    git_run(code)("init", "-q")
    return code


def _init(code: Path, git_env: dict, **kwargs):
    kwargs.setdefault("today", TODAY)
    kwargs.setdefault("runner", SubprocessRunner(env=git_env))
    return init_bundle(code, code, **kwargs)


def _paths(root: Path) -> list[str]:
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*"))


def _template_files() -> list[str]:
    return sorted(
        path.relative_to(TEMPLATE).as_posix()
        for path in TEMPLATE.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    )


def test_peer_default_scaffold(tmp_path: Path, git_run, git_env):
    code = _code_repo(tmp_path, git_run)
    result = _init(code, git_env)
    target = tmp_path / "code-knowledge"
    assert result.bundle == target.resolve()
    for rel in _template_files():
        assert (target / rel).is_file(), rel
    assert (target / ".okf" / "VERSION").read_text(encoding="utf-8") == okf.__version__ + "\n"
    assert (target / ".okf" / "scripts" / "okf.py").is_file()
    assert (target / ".git").is_dir()
    log = (target / "log.md").read_text(encoding="utf-8")
    assert f"## {TODAY}\n* **Init**: Created this knowledge bundle with okf {okf.__version__}.\n" in log
    assert validate_bundle(target) == []
    assert f"ran git init in {target.resolve()}" in result.actions
    assert any(note.startswith("next - git -C ") for note in result.notes)


def test_local_scaffold_skips_root_only_files(tmp_path: Path, git_run, git_env):
    code = _code_repo(tmp_path, git_run)
    result = _init(code, git_env, local_arg="knowledge")
    target = code / "knowledge"
    assert result.bundle == target.resolve()
    assert (target / "schema.md").is_file()
    assert (target / ".okf" / "VERSION").is_file()
    assert not (target / ".github").exists()
    assert not (target / "CODEOWNERS").exists()
    assert not (target / ".git").exists()
    assert (
        'note - local bundle: add "python3 knowledge/.okf/scripts/okf.py validate --bundle knowledge" '
        "to the code repository's CI"
    ) in result.notes
    assert validate_bundle(target) == []


@pytest.mark.parametrize("dir_arg", ["sub", ".", "sub/deeper"])
def test_dir_inside_repo_rejected(tmp_path: Path, git_run, git_env, dir_arg: str):
    code = _code_repo(tmp_path, git_run)
    before = _paths(tmp_path)
    with pytest.raises(InitError) as caught:
        _init(code, git_env, dir_arg=dir_arg)
    assert caught.value.message == "--dir is inside the code repository; use --local <subdir>"
    assert _paths(tmp_path) == before


def test_local_escaping_repo_rejected(tmp_path: Path, git_run, git_env):
    code = _code_repo(tmp_path, git_run)
    before = _paths(tmp_path)
    for local_arg in ("../x", str(tmp_path / "abs"), "."):
        with pytest.raises(InitError):
            _init(code, git_env, local_arg=local_arg)
    assert _paths(tmp_path) == before


def test_owner_rules(tmp_path: Path, git_run, git_env):
    cases = [
        ({"github.user": "octo-cat", "user.name": "Jane Doe"}, "* @octo-cat\n"),
        ({"user.name": "Jane Doe"}, (TEMPLATE / "CODEOWNERS").read_text(encoding="utf-8")),
        ({"user.name": "jdoe"}, "* @jdoe\n"),
        ({}, (TEMPLATE / "CODEOWNERS").read_text(encoding="utf-8")),
    ]
    for number, (config, expected) in enumerate(cases):
        code = tmp_path / f"case{number}" / "code"
        code.mkdir(parents=True)
        run = git_run(code)
        run("init", "-q")
        for key, value in config.items():
            run("config", key, value)
        result = _init(code, git_env)
        assert (result.bundle / "CODEOWNERS").read_text(encoding="utf-8") == expected, config


def test_existing_files_never_overwritten(tmp_path: Path, git_run, git_env):
    code = _code_repo(tmp_path, git_run)
    target = tmp_path / "code-knowledge"
    (target / "notes").mkdir(parents=True)
    (target / "README.md").write_text("custom\n", encoding="utf-8")
    (target / "notes" / "a.md").write_text("---\ntype: Note\ndescription: A note.\n---\n\n# A\n", encoding="utf-8")
    result = _init(code, git_env)
    assert (target / "README.md").read_bytes() == b"custom\n"
    assert "created README.md" not in result.actions
    assert "(notes/)" in (target / "index.md").read_text(encoding="utf-8")


def test_existing_version_left_alone(tmp_path: Path, git_run, git_env):
    code = _code_repo(tmp_path, git_run)
    target = tmp_path / "code-knowledge"
    (target / ".okf").mkdir(parents=True)
    (target / ".okf" / "VERSION").write_text("0.1.0\n", encoding="utf-8")
    result = _init(code, git_env)
    assert not (target / ".okf" / "scripts").exists()
    assert (target / ".okf" / "VERSION").read_text(encoding="utf-8") == "0.1.0\n"
    assert "note - .okf/scripts is okf 0.1.0; run okf.py upgrade-bundle to refresh it" in result.notes


def test_missing_templates_rejected(tmp_path: Path, git_run, git_env):
    code = _code_repo(tmp_path, git_run)
    with pytest.raises(InitError) as caught:
        _init(code, git_env, template_dir=tmp_path / "none")
    assert "templates/repo not found" in caught.value.message
    assert not (tmp_path / "code-knowledge").exists()


def test_target_that_is_a_file_rejected(tmp_path: Path, git_run, git_env):
    code = _code_repo(tmp_path, git_run)
    (tmp_path / "code-knowledge").write_text("x\n", encoding="utf-8")
    with pytest.raises(InitError) as caught:
        _init(code, git_env)
    assert caught.value.message == "the bundle path exists and is not a directory"


def test_find_code_repo_stops_at_ceiling(tmp_path: Path, git_run):
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)
    assert find_code_repo(nested, ceiling=tmp_path) is None
    code = _code_repo(tmp_path, git_run)
    (code / "src" / "deep").mkdir(parents=True)
    assert find_code_repo(code / "src" / "deep", ceiling=tmp_path) == code.resolve()


def _snapshot(*roots: Path) -> dict[str, bytes]:
    snapshot: dict[str, bytes] = {}
    for root in roots:
        for path in sorted(root.rglob("*")):
            rel = path.relative_to(root)
            if not path.is_file() or ".git" in rel.parts or "__pycache__" in rel.parts or path.suffix == ".pyc":
                continue
            snapshot[f"{root.name}/{rel.as_posix()}"] = path.read_bytes()
    return snapshot


def _marker_count(code: Path) -> int:
    return sum(
        (code / name).read_text(encoding="utf-8").count(DISCOVERY_MARKER)
        for name in ("AGENTS.md", "CLAUDE.md")
        if (code / name).exists()
    )


def test_pointer_written_and_resolves(tmp_path: Path, git_run, git_env):
    code = _code_repo(tmp_path, git_run)
    result = _init(code, git_env)
    assert (code / ".okf.yml").read_text(encoding="utf-8") == "bundle: ../code-knowledge\n"
    assert "created .okf.yml" in result.actions
    resolution = resolve_bundle(None, cwd=code, environ={})
    assert resolution.bundle == (tmp_path / "code-knowledge").resolve()
    assert resolution.source == "okf.yml"


def test_local_pointer_value(tmp_path: Path, git_run, git_env):
    code = _code_repo(tmp_path, git_run)
    _init(code, git_env, local_arg="docs/knowledge")
    assert (code / ".okf.yml").read_text(encoding="utf-8") == "bundle: docs/knowledge\n"
    assert resolve_bundle(None, cwd=code, environ={}).bundle == (code / "docs" / "knowledge").resolve()


def test_pointer_conflict_rejected(tmp_path: Path, git_run, git_env):
    code = _code_repo(tmp_path, git_run)
    (code / ".okf.yml").write_text("bundle: ../other\n", encoding="utf-8")
    with pytest.raises(InitError) as caught:
        _init(code, git_env)
    assert "../other" in caught.value.message
    assert not (tmp_path / "code-knowledge").exists()
    assert not (code / "AGENTS.md").exists()


def test_pointer_matching_is_kept(tmp_path: Path, git_run, git_env):
    code = _code_repo(tmp_path, git_run)
    (code / ".okf.yml").write_text("# my pointer\nbundle: ../code-knowledge\n", encoding="utf-8")
    result = _init(code, git_env)
    assert (code / ".okf.yml").read_text(encoding="utf-8") == "# my pointer\nbundle: ../code-knowledge\n"
    assert not any(".okf.yml" in action for action in result.actions)


def test_unparseable_pointer_rejected(tmp_path: Path, git_run, git_env):
    code = _code_repo(tmp_path, git_run)
    (code / ".okf.yml").write_text("- a list\n", encoding="utf-8")
    with pytest.raises(InitError):
        _init(code, git_env)
    assert not (tmp_path / "code-knowledge").exists()


@pytest.mark.parametrize(
    ("files", "expected_file"),
    [
        ({}, "AGENTS.md"),
        ({"CLAUDE.md": "# Claude\n\nRules.\n"}, "CLAUDE.md"),
        ({"AGENTS.md": "# Agents\nRules.", "CLAUDE.md": "# Claude\n"}, "AGENTS.md"),
        (
            {
                "AGENTS.md": "# Agents\n",
                "CLAUDE.md": "# Claude\n- Project knowledge: old text <!-- okf:discovery -->\nMore.\n",
            },
            "CLAUDE.md",
        ),
    ],
    ids=["no-file", "claude-only", "both-files", "marker-in-claude"],
)
def test_discovery_line_cases(tmp_path: Path, git_run, git_env, files: dict, expected_file: str):
    code = _code_repo(tmp_path, git_run)
    for name, text in files.items():
        (code / name).write_text(text, encoding="utf-8")
    _init(code, git_env)
    _init(code, git_env)
    line = discovery_line("../code-knowledge")
    assert _marker_count(code) == 1
    assert line in (code / expected_file).read_text(encoding="utf-8").splitlines()
    for name, text in files.items():
        if name != expected_file:
            assert (code / name).read_text(encoding="utf-8") == text
    if not files:
        assert (code / "AGENTS.md").read_text(encoding="utf-8") == f"# Agent instructions\n\n{line}\n"
    if expected_file == "CLAUDE.md" and "okf:discovery" in files["CLAUDE.md"]:
        assert (code / "CLAUDE.md").read_text(encoding="utf-8") == f"# Claude\n{line}\nMore.\n"
    if files.get("AGENTS.md") == "# Agents\nRules.":
        assert (code / "AGENTS.md").read_text(encoding="utf-8") == f"# Agents\nRules.\n\n{line}\n"


def test_second_init_is_noop(tmp_path: Path, git_run, git_env):
    code = _code_repo(tmp_path, git_run)
    first = _init(code, git_env)
    before = _snapshot(code, first.bundle)
    second = _init(code, git_env, today="2027-01-02")
    assert second.actions == ()
    assert _snapshot(code, first.bundle) == before


REMOTE_URL = "https://github.com/example/code-knowledge.git"


class FakeGhRunner:
    """Answers every gh call itself and fails the test on an unexpected one; git goes to a real SubprocessRunner."""

    def __init__(self, git_env: dict, *, gh_present: bool = True, auth_code: int = 0) -> None:
        self.inner = SubprocessRunner(env=git_env)
        self.gh_present = gh_present
        self.auth_code = auth_code
        self.gh_calls: list[list[str]] = []

    def which(self, name: str):
        if name == "gh":
            return "/fake/bin/gh" if self.gh_present else None
        return self.inner.which(name)

    def run(self, argv: list[str], cwd: Path, timeout: float) -> tuple[int, str]:
        if argv[0] != "gh":
            return self.inner.run(argv, cwd, timeout)
        assert self.gh_present, f"gh called although it is not on PATH: {argv}"
        self.gh_calls.append(list(argv))
        if argv[1:] == ["auth", "status"]:
            return self.auth_code, "Logged in\n" if self.auth_code == 0 else "not logged in\n"
        if argv[1:3] == ["repo", "create"]:
            source = Path(argv[argv.index("--source") + 1])
            code, output = self.inner.run(["git", "remote", "add", "origin", REMOTE_URL], source, 30)
            assert code == 0, output
            return 0, REMOTE_URL.removesuffix(".git") + "\n"
        pytest.fail(f"unexpected gh call: {argv}")


def test_remote_created_and_recorded(tmp_path: Path, git_run, git_env):
    code = _code_repo(tmp_path, git_run)
    runner = FakeGhRunner(git_env)
    result = _init(code, git_env, remote=True, runner=runner)
    target = (tmp_path / "code-knowledge").resolve()
    creates = [call for call in runner.gh_calls if call[1:3] == ["repo", "create"]]
    assert creates == [["gh", "repo", "create", "code-knowledge", "--private", "--source", str(target), "--remote", "origin"]]
    assert (code / ".okf.yml").read_text(encoding="utf-8") == f"bundle: ../code-knowledge\nremote: {REMOTE_URL}\n"
    assert f"created GitHub repo {REMOTE_URL}" in result.actions
    again = FakeGhRunner(git_env)
    assert _init(code, git_env, remote=True, runner=again).actions == ()
    assert not any(call[1:3] == ["repo", "create"] for call in again.gh_calls)


def test_remote_requires_auth(tmp_path: Path, git_run, git_env):
    code = _code_repo(tmp_path, git_run)
    with pytest.raises(InitError) as caught:
        _init(code, git_env, remote=True, runner=FakeGhRunner(git_env, auth_code=1))
    assert "--remote needs an authenticated gh" in caught.value.message
    assert not (tmp_path / "code-knowledge").exists()


def test_remote_missing_gh(tmp_path: Path, git_run, git_env):
    code = _code_repo(tmp_path, git_run)
    with pytest.raises(InitError) as caught:
        _init(code, git_env, remote=True, runner=FakeGhRunner(git_env, gh_present=False))
    assert "--remote needs an authenticated gh" in caught.value.message
    assert not (tmp_path / "code-knowledge").exists()


def test_remote_with_local_rejected(tmp_path: Path, git_run, git_env):
    code = _code_repo(tmp_path, git_run)
    runner = FakeGhRunner(git_env)
    before = _paths(tmp_path)
    with pytest.raises(InitError):
        _init(code, git_env, local_arg="knowledge", remote=True, runner=runner)
    assert _paths(tmp_path) == before
    assert runner.gh_calls == []


def test_existing_origin_reused(tmp_path: Path, git_run, git_env):
    code = _code_repo(tmp_path, git_run)
    target = tmp_path / "code-knowledge"
    target.mkdir()
    run = git_run(target)
    run("init", "-q")
    run("remote", "add", "origin", "git@example.com:team/knowledge.git")
    runner = FakeGhRunner(git_env)
    _init(code, git_env, remote=True, runner=runner)
    assert not any(call[1:3] == ["repo", "create"] for call in runner.gh_calls)
    assert (code / ".okf.yml").read_text(encoding="utf-8") == (
        "bundle: ../code-knowledge\nremote: git@example.com:team/knowledge.git\n"
    )


def test_existing_origin_recorded_without_remote_flag(tmp_path: Path, git_run, git_env):
    code = _code_repo(tmp_path, git_run)
    (code / ".okf.yml").write_text("bundle: ../code-knowledge\n", encoding="utf-8")
    target = tmp_path / "code-knowledge"
    target.mkdir()
    run = git_run(target)
    run("init", "-q")
    run("remote", "add", "origin", REMOTE_URL)
    result = _init(code, git_env)
    assert "updated .okf.yml" in result.actions
    assert (code / ".okf.yml").read_text(encoding="utf-8") == f"bundle: ../code-knowledge\nremote: {REMOTE_URL}\n"


def test_gh_repo_create_failure(tmp_path: Path, git_run, git_env):
    code = _code_repo(tmp_path, git_run)

    class FailingCreate(FakeGhRunner):
        def run(self, argv, cwd, timeout):
            if argv[:3] == ["gh", "repo", "create"]:
                self.gh_calls.append(list(argv))
                return 1, "GraphQL: Name already exists on this account\n"
            return super().run(argv, cwd, timeout)

    with pytest.raises(InitError) as caught:
        _init(code, git_env, remote=True, runner=FailingCreate(git_env))
    assert caught.value.message == "gh repo create failed: GraphQL: Name already exists on this account"
    assert not (code / ".okf.yml").exists()


def test_subprocess_runner_reports_missing_program(tmp_path: Path, git_env):
    code, output = SubprocessRunner(env=git_env).run(["okf-no-such-program-xyz"], tmp_path, 5)
    assert code == 127
    assert output
