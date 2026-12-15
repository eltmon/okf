"""Tests for scripts/okf/snapshot.py: disposable bundle copy for the ok viewer (OKF-8 D8)."""

from __future__ import annotations

import os
from pathlib import Path
import shutil

import pytest

import okf.snapshot as snapshot_module
from okf.snapshot import make_snapshot, remove_snapshot

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "v02_full"


def _bundle(tmp_path: Path) -> Path:
    bundle = tmp_path / "b"
    shutil.copytree(FIXTURE, bundle)
    return bundle


def _sorted_files(root: Path) -> list[str]:
    return sorted(str(path.relative_to(root)) for path in root.rglob("*"))


def test_snapshot_excludes_git_ok_and_index(tmp_path: Path):
    bundle = _bundle(tmp_path)
    (bundle / ".git").mkdir()
    (bundle / ".git" / "MARKER").write_text("x", encoding="utf-8")
    (bundle / ".ok").mkdir()
    (bundle / ".ok" / "x").write_text("x", encoding="utf-8")
    (bundle / ".okf-index").mkdir()
    (bundle / ".okf-index" / "i").write_text("x", encoding="utf-8")
    (bundle / "llm" / ".git").mkdir()
    (bundle / "llm" / ".git" / "MARKER").write_text("x", encoding="utf-8")

    snapshot = make_snapshot(bundle, git=None)
    try:
        assert (snapshot / "llm" / "lifecycle.md").is_file()
        assert (snapshot / ".okf" / "VERSION").is_file()
        assert (snapshot / ".github" / "notes.md").is_file()

        assert not (snapshot / ".git").exists()
        assert not (snapshot / ".ok").exists()
        assert not (snapshot / ".okf-index").exists()
        assert not (snapshot / "llm" / ".git").exists()
    finally:
        remove_snapshot(snapshot)


def test_snapshot_leaves_bundle_untouched(tmp_path: Path):
    bundle = _bundle(tmp_path)
    before_mtime = os.stat(bundle).st_mtime_ns
    before_files = _sorted_files(bundle)

    snapshot = make_snapshot(bundle, git=None)
    remove_snapshot(snapshot)

    assert os.stat(bundle).st_mtime_ns == before_mtime
    assert _sorted_files(bundle) == before_files


def test_snapshot_git_init(tmp_path: Path):
    git = shutil.which("git")
    if git is None:
        pytest.skip("git not on PATH")
    bundle = _bundle(tmp_path)

    snapshot = make_snapshot(bundle, git=git)
    try:
        assert (snapshot / ".git").is_dir()
        assert not (snapshot / ".git" / "MARKER").exists()
    finally:
        remove_snapshot(snapshot)


def test_snapshot_cleans_up_on_copy_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    bundle = _bundle(tmp_path)
    (bundle / "dangling.md").symlink_to(bundle / "does-not-exist.md")

    fake_root = tmp_path / "okf-open-fake"

    def fake_mkdtemp(prefix: str = "") -> str:
        fake_root.mkdir()
        return str(fake_root)

    monkeypatch.setattr(snapshot_module.tempfile, "mkdtemp", fake_mkdtemp)

    with pytest.raises(shutil.Error):
        make_snapshot(bundle, git=None)

    assert not fake_root.exists()


def test_remove_snapshot(tmp_path: Path):
    bundle = _bundle(tmp_path)
    snapshot = make_snapshot(bundle, git=None)

    remove_snapshot(snapshot)

    assert not snapshot.parent.exists()
