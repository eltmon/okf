"""okf.init: scaffolding a bundle beside or inside a code repository (OKF-4 WI-5 to WI-7).

Every test runs in a temporary git repository with SubprocessRunner(env=git_env), so the
developer's git config never decides the CODEOWNERS owner and the real gh is never run.
"""

from pathlib import Path

import pytest

import okf
from okf.init import InitError, SubprocessRunner, find_code_repo, init_bundle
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
