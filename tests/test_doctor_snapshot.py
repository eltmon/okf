"""Doctor JSON snapshot per fixture bundle (PRD §4.11).

Regenerate with OKF_UPDATE_SNAPSHOTS=1, then check each file by hand.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

import okf

FIXTURES = ["v01_minimal", "v02_full", "broken", "karpathy_demo"]
SNAPSHOTS = Path(__file__).parent / "snapshots"


def _normalize(value: Any, bundle: str, skill: str) -> Any:
    if isinstance(value, dict):
        return {
            key: "<VERSION>" if key == "version" and item == okf.__version__ else _normalize(item, bundle, skill)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_normalize(item, bundle, skill) for item in value]
    if isinstance(value, str):
        return value.replace(bundle, "<BUNDLE>").replace(skill, "<SKILL>")
    return value


def _doctor(scripts_dir: Path, bundle: Path, tmp_path: Path) -> tuple[int, dict[str, Any]]:
    empty_path = tmp_path / "empty-path"
    empty_path.mkdir(exist_ok=True)
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env = dict(os.environ)
    env["PATH"] = str(empty_path)
    env["HOME"] = str(home)
    env.pop("OKF_BUNDLE", None)
    env.pop("OKF_CODE_REPO", None)
    proc = subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "doctor", "--json", "--bundle", str(bundle)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        check=False,
    )
    report = json.loads(proc.stdout)
    return proc.returncode, _normalize(report, str(bundle.resolve()), str(scripts_dir.resolve()))


def _copy(fixtures_dir: Path, name: str, tmp_path: Path) -> Path:
    copy = tmp_path / name
    shutil.copytree(fixtures_dir / name, copy)
    return copy


@pytest.mark.parametrize("name", FIXTURES)
def test_doctor_snapshot(fixtures_dir: Path, scripts_dir: Path, tmp_path: Path, name: str):
    returncode, report = _doctor(scripts_dir, _copy(fixtures_dir, name, tmp_path), tmp_path)
    assert returncode == 0
    snapshot = SNAPSHOTS / f"doctor_{name}.json"
    if os.environ.get("OKF_UPDATE_SNAPSHOTS") == "1":
        snapshot.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    assert report == json.loads(snapshot.read_text(encoding="utf-8"))


def test_snapshot_detects_an_added_concept(fixtures_dir: Path, scripts_dir: Path, tmp_path: Path):
    copy = _copy(fixtures_dir, "broken", tmp_path)
    (copy / "extra.md").write_text("---\ntype: Guide\ndescription: Extra.\n---\n\nExtra.\n", encoding="utf-8")
    _returncode, report = _doctor(scripts_dir, copy, tmp_path)
    expected = json.loads((SNAPSHOTS / "doctor_broken.json").read_text(encoding="utf-8"))
    assert report != expected
    assert report["bundle"]["concepts"] == expected["bundle"]["concepts"] + 1
