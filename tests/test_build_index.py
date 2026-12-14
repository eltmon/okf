"""Regression for the index-build crash on a file without frontmatter (reproduced 2026-09-29)."""

import json
import sqlite3
import subprocess
import sys
from pathlib import Path

GOOD = "---\ntype: Guide\ntitle: Good\ndescription: Good concept.\n---\n\nzephyr quartz harbor\n"


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _run(scripts_dir: Path, script: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / script), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def _concept_ids(bundle: Path) -> list[str]:
    conn = sqlite3.connect(bundle / ".okf-index" / "okf.db")
    try:
        return [row[0] for row in conn.execute("SELECT id FROM concepts ORDER BY id")]
    finally:
        conn.close()


def _broken_bundle(bundle: Path) -> None:
    _write(bundle / "good.md", GOOD)
    _write(bundle / "notes" / "raw.md", "Just notes, no frontmatter.\n")
    _write(bundle / ".github" / "x.md", "---\ntype: Guide\ntitle: Hidden\n---\n\nzephyr\n")


def test_build_index_skips_unparseable_file(tmp_path: Path, scripts_dir: Path):
    _broken_bundle(tmp_path)
    proc = _run(scripts_dir, "build_index.py", "--bundle", str(tmp_path), "--rebuild")
    assert proc.returncode == 0, proc.stderr
    assert "notes/raw.md" in proc.stderr
    assert proc.stderr.startswith("ERROR E_FRONTMATTER_PARSE notes/raw.md:")
    assert _concept_ids(tmp_path) == ["good"]


def test_search_returns_the_good_concept(tmp_path: Path, scripts_dir: Path):
    _broken_bundle(tmp_path)
    proc = _run(scripts_dir, "search.py", "zephyr", "--bundle", str(tmp_path), "--backend", "builtin", "--format", "json")
    assert proc.returncode == 0, proc.stderr
    assert [item["id"] for item in json.loads(proc.stdout)["results"]] == ["good"]


def test_dot_directories_are_not_indexed(tmp_path: Path, scripts_dir: Path):
    _broken_bundle(tmp_path)
    assert _run(scripts_dir, "build_index.py", "--bundle", str(tmp_path)).returncode == 0
    assert not any(concept_id.startswith(".github") for concept_id in _concept_ids(tmp_path))


def test_rebuild_index_with_errors_returns_errors(tmp_path: Path):
    import build_index

    _broken_bundle(tmp_path)
    path, errors = build_index.rebuild_index_with_errors(tmp_path)
    assert path == tmp_path / ".okf-index" / "okf.db"
    assert [(error.code, error.path) for error in errors] == [("E_FRONTMATTER_PARSE", "notes/raw.md")]
    assert build_index.rebuild_index(tmp_path) == path
