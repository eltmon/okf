from pathlib import Path

import pytest

from okf.resolve import resolve_bundle


def _mkdir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def test_flag_beats_env(tmp_path: Path):
    flag = _mkdir(tmp_path / "flag")
    env = _mkdir(tmp_path / "env")
    result = resolve_bundle(str(flag), cwd=tmp_path, environ={"OKF_BUNDLE": str(env)})
    assert (result.source, result.bundle, result.exists) == ("flag", flag.resolve(), True)


def test_env_beats_pointer(tmp_path: Path):
    env = _mkdir(tmp_path / "env")
    (tmp_path / ".okf.yml").write_text("bundle: ./other\n", encoding="utf-8")
    result = resolve_bundle(None, cwd=tmp_path, environ={"OKF_BUNDLE": str(env)})
    assert (result.source, result.bundle) == ("env", env.resolve())


def test_empty_flag_and_env_are_skipped(tmp_path: Path):
    result = resolve_bundle("", cwd=tmp_path, environ={"OKF_BUNDLE": ""})
    assert (result.source, result.bundle) == ("cwd", tmp_path.resolve())


def test_relative_flag_and_env_resolve_against_cwd(tmp_path: Path):
    _mkdir(tmp_path / "kb")
    assert resolve_bundle("kb", cwd=tmp_path, environ={}).bundle == (tmp_path / "kb").resolve()
    assert resolve_bundle(None, cwd=tmp_path, environ={"OKF_BUNDLE": "kb"}).bundle == (tmp_path / "kb").resolve()


def test_pointer_in_ancestor_inside_git_root(tmp_path: Path):
    repo = _mkdir(tmp_path / "repo")
    _mkdir(repo / ".git")
    (repo / ".okf.yml").write_text("bundle: ../repo-knowledge\n", encoding="utf-8")
    knowledge = _mkdir(tmp_path / "repo-knowledge")
    cwd = _mkdir(repo / "src" / "pkg")
    result = resolve_bundle(None, cwd=cwd, environ={})
    assert result.source == "okf.yml"
    assert result.bundle == knowledge.resolve()
    assert result.pointer == (repo / ".okf.yml").resolve()
    assert result.exists is True
    assert result.errors == ()


def test_git_file_marks_the_root(tmp_path: Path):
    repo = _mkdir(tmp_path / "worktree")
    (repo / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
    (repo / ".okf.yml").write_text("bundle: ./knowledge\n", encoding="utf-8")
    result = resolve_bundle(None, cwd=_mkdir(repo / "a"), environ={})
    assert (result.source, result.bundle) == ("okf.yml", (repo / "knowledge").resolve())


def test_pointer_above_git_root_is_ignored(tmp_path: Path):
    (tmp_path / ".okf.yml").write_text("bundle: ./outer\n", encoding="utf-8")
    repo = _mkdir(tmp_path / "repo")
    _mkdir(repo / ".git")
    cwd = _mkdir(repo / "src")
    result = resolve_bundle(None, cwd=cwd, environ={})
    assert (result.source, result.bundle) == ("cwd", cwd.resolve())


def test_without_git_root_only_cwd_is_checked(tmp_path: Path):
    if any((ancestor / ".git").exists() for ancestor in tmp_path.parents):
        pytest.skip("an ancestor of the temp directory is a git root on this machine")
    (tmp_path / ".okf.yml").write_text("bundle: ./outer\n", encoding="utf-8")
    cwd = _mkdir(tmp_path / "a" / "b")
    assert resolve_bundle(None, cwd=cwd, environ={}).source == "cwd"
    (cwd / ".okf.yml").write_text("bundle: ../kb\n", encoding="utf-8")
    result = resolve_bundle(None, cwd=cwd, environ={})
    assert (result.source, result.bundle, result.exists) == ("okf.yml", (tmp_path / "a" / "kb").resolve(), False)


def test_invalid_pointer_records_error_and_falls_back(tmp_path: Path):
    for text in ("bundle: [unclosed\n", "- a\n", "bundle: 3\n", "other: x\n"):
        (tmp_path / ".okf.yml").write_text(text, encoding="utf-8")
        result = resolve_bundle(None, cwd=tmp_path, environ={})
        assert result.source == "cwd", text
        assert result.bundle == tmp_path.resolve()
        assert len(result.errors) == 1, text
        assert result.errors[0].startswith(f".okf.yml at {tmp_path.resolve() / '.okf.yml'}: ")


def test_missing_bundle_path_does_not_exist(tmp_path: Path):
    result = resolve_bundle("nope", cwd=tmp_path, environ={})
    assert (result.source, result.exists) == ("flag", False)


def test_defaults_use_process_cwd_and_environment(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OKF_BUNDLE", "from-env")
    result = resolve_bundle(None)
    assert (result.source, result.bundle) == ("env", (tmp_path / "from-env").resolve())
