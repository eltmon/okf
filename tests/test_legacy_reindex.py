"""Characterization tests for scripts/reindex.py (ported from selftest.sh)."""

import subprocess
import sys
from pathlib import Path

HANDWRITTEN = "# Knowledge\n\nHand-written prose stays here.\n\n"


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _reindex(scripts_dir: Path, bundle: Path, *args: str) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        [sys.executable, str(scripts_dir / "reindex.py"), "--bundle", str(bundle), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return proc


def _guide(name: str) -> str:
    return f"---\ntype: Guide\ntitle: {name}\ndescription: {name} desc.\n---\n\n{name} body.\n"


def test_reindex_preserves_prose_and_refreshes_listing(tmp_path: Path, scripts_dir: Path):
    bundle = tmp_path
    _write(
        bundle / "index.md",
        HANDWRITTEN + "<!-- OKF:INDEX:BEGIN -->\nold\n<!-- OKF:INDEX:END -->\n\nFooter stays.\n",
    )
    _write(bundle / "alpha.md", _guide("Alpha"))
    _reindex(scripts_dir, bundle)
    first = (bundle / "index.md").read_text(encoding="utf-8")
    assert first.startswith(HANDWRITTEN)
    assert "Footer stays." in first
    assert "* [Alpha](alpha.md) - Alpha desc." in first

    _write(bundle / "beta.md", _guide("Beta"))
    _reindex(scripts_dir, bundle)
    second = (bundle / "index.md").read_text(encoding="utf-8")
    assert second.startswith(HANDWRITTEN)
    assert "* [Beta](beta.md) - Beta desc." in second

    (bundle / "alpha.md").unlink()
    _reindex(scripts_dir, bundle)
    third = (bundle / "index.md").read_text(encoding="utf-8")
    assert "* [Alpha](alpha.md)" not in third
    assert "* [Beta](beta.md) - Beta desc." in third
    assert "Footer stays." in third


def test_log_entry_creates_dated_heading(tmp_path: Path, scripts_dir: Path):
    bundle = tmp_path
    _write(bundle / "index.md", "# Knowledge\n\n<!-- OKF:INDEX:BEGIN -->\n<!-- OKF:INDEX:END -->\n")
    _write(bundle / "beta.md", _guide("Beta"))
    _reindex(
        scripts_dir,
        bundle,
        "--date",
        "2026-07-07",
        "--log-entry",
        "**Update**: Added [Beta](/beta.md).",
    )
    log_text = (bundle / "log.md").read_text(encoding="utf-8")
    assert log_text.splitlines()[2] == "## 2026-07-07"
    assert "* **Update**: Added [Beta](/beta.md)." in log_text


def test_same_day_log_entries_share_one_heading(tmp_path: Path, scripts_dir: Path):
    bundle = tmp_path
    _write(bundle / "index.md", "# Knowledge\n\n<!-- OKF:INDEX:BEGIN -->\n<!-- OKF:INDEX:END -->\n")
    _reindex(scripts_dir, bundle, "--date", "2026-07-07", "--log-entry", "**Update**: first")
    _reindex(scripts_dir, bundle, "--date", "2026-07-07", "--log-entry", "**Update**: second")
    log_text = (bundle / "log.md").read_text(encoding="utf-8")
    assert log_text.count("## 2026-07-07") == 1
    assert "## 2026-07-07\n* **Update**: second\n* **Update**: first\n" in log_text


def test_shim_reexports_validate_names():
    import reindex

    from okf import reindex as package_reindex

    assert reindex.BEGIN == package_reindex.BEGIN
    assert reindex.END == package_reindex.END
    assert reindex.listing_for_directory is package_reindex.listing_for_directory
