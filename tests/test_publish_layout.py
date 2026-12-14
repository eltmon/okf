"""Publish lives in scripts/okf/publish/; scripts/publish.py is a shim."""

import shutil
import subprocess
import sys
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "scripts" / "okf" / "publish" / "assets"


def test_shim_copies_assets_from_the_package(fixture_bundle: Path, scripts_dir: Path, tmp_path: Path):
    bundle = tmp_path / "bundle"
    shutil.copytree(fixture_bundle, bundle)
    out = tmp_path / "site"
    proc = subprocess.run(
        [sys.executable, str(scripts_dir / "publish.py"), "--bundle", str(bundle), "--out", str(out)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    for name in ("search.js", "style.css"):
        assert (out / "assets" / name).read_bytes() == (ASSETS / name).read_bytes()


def test_no_flat_publish_modules_remain(scripts_dir: Path):
    assert sorted(path.name for path in scripts_dir.glob("publish_*")) == []
    assert not (scripts_dir / "publish_assets").exists()
