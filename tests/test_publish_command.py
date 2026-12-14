"""okf.py publish matches scripts/publish.py and uses bundle resolution."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.fixture
def bundle_copy(fixture_bundle: Path, tmp_path: Path) -> Path:
    copy = tmp_path / "bundle"
    shutil.copytree(fixture_bundle, copy)
    return copy


def _run(scripts_dir: Path, script: str, *args: str, env: dict[str, str] | None = None, cwd: Path | None = None):
    return subprocess.run(
        [sys.executable, str(scripts_dir / script), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        cwd=cwd,
        check=False,
    )


def test_check_matches_the_shim(bundle_copy: Path, scripts_dir: Path):
    command = _run(scripts_dir, "okf.py", "publish", "--bundle", str(bundle_copy), "--check")
    shim = _run(scripts_dir, "publish.py", "--bundle", str(bundle_copy), "--check")
    assert (command.returncode, command.stdout) == (shim.returncode, shim.stdout)
    assert command.stdout


def test_check_with_findings_matches_the_shim(bundle_copy: Path, scripts_dir: Path):
    concept = bundle_copy / "rules" / "no-spoilers.md"
    concept.write_text(concept.read_text(encoding="utf-8") + "\nCall 10.0.0.12 for help.\n", encoding="utf-8")
    command = _run(scripts_dir, "okf.py", "publish", "--bundle", str(bundle_copy), "--check")
    shim = _run(scripts_dir, "publish.py", "--bundle", str(bundle_copy), "--check")
    assert command.returncode == shim.returncode == 2
    assert command.stdout == shim.stdout


def test_out_writes_the_site(bundle_copy: Path, scripts_dir: Path, tmp_path: Path):
    out = tmp_path / "site"
    proc = _run(scripts_dir, "okf.py", "publish", "--bundle", str(bundle_copy), "--out", str(out))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (out / "index.html").is_file()
    assert (out / "assets" / "style.css").is_file()


def test_bundle_from_environment(bundle_copy: Path, scripts_dir: Path, tmp_path: Path):
    env = dict(os.environ)
    env["OKF_BUNDLE"] = str(bundle_copy)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    proc = _run(scripts_dir, "okf.py", "publish", "--check", env=env, cwd=elsewhere)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.startswith("ok - publish check passed:")


def test_out_and_check_are_exclusive_and_one_is_required(bundle_copy: Path, scripts_dir: Path, tmp_path: Path):
    assert _run(scripts_dir, "okf.py", "publish", "--bundle", str(bundle_copy)).returncode == 2
    both = _run(scripts_dir, "okf.py", "publish", "--bundle", str(bundle_copy), "--check", "--out", str(tmp_path / "s"))
    assert both.returncode == 2
