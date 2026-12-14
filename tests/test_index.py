"""okf.index: the search index refreshes incrementally and repairs itself (PRD OKF-3 WI-2, FR-3, FR-4).

Every test builds its bundle in tmp_path (NFR-5).
"""

from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import time

import pytest

import okf.index
from okf.index import SCHEMA_VERSION, index_path, open_index


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _concept(title: str, body: str, **extra: str) -> str:
    lines = ["---", "type: Guide", f"title: {title}", *(f"{key}: {value}" for key, value in extra.items()), "---", "", body, ""]
    return "\n".join(lines)


def _refresh(bundle: Path, **kwargs):
    conn, refresh = open_index(bundle, **kwargs)
    return conn, refresh


def _ids(conn: sqlite3.Connection) -> list[str]:
    return [row["id"] for row in conn.execute("SELECT id FROM concepts ORDER BY id")]


def _match(conn: sqlite3.Connection, word: str) -> list[str]:
    return [row["id"] for row in conn.execute("SELECT id FROM concepts_fts WHERE concepts_fts MATCH ? ORDER BY id", (f'"{word}"',))]


def test_new_concept_is_indexed_without_rebuild(tmp_path: Path):
    _write(tmp_path / "a.md", _concept("A", "alpha"))
    conn, first = _refresh(tmp_path)
    conn.close()
    assert first.rebuilt is True and first.added == 1
    _write(tmp_path / "b.md", _concept("B", "beta"))
    conn, second = _refresh(tmp_path)
    try:
        assert second.rebuilt is False
        assert second.added == 1
        assert _ids(conn) == ["a", "b"]
        assert _match(conn, "beta") == ["b"]
    finally:
        conn.close()


def test_edit_in_same_tick_is_detected(tmp_path: Path):
    path = tmp_path / "a.md"
    _write(path, _concept("A", "oldword"))
    old = path.stat().st_mtime_ns
    conn, _ = _refresh(tmp_path)
    conn.close()
    _write(path, _concept("A", "newword"))
    os.utime(path, ns=(old, old))
    conn, refresh = _refresh(tmp_path)
    try:
        assert refresh.updated == 1
        assert _match(conn, "newword") == ["a"]
        assert _match(conn, "oldword") == []
    finally:
        conn.close()


def test_old_unchanged_file_is_not_rehashed(tmp_path: Path):
    path = tmp_path / "a.md"
    _write(path, _concept("A", "alpha"))
    hour_ago = time.time_ns() - 3600 * 1_000_000_000
    os.utime(path, ns=(hour_ago, hour_ago))
    conn, first = _refresh(tmp_path)
    conn.close()
    assert first.hashed == 1
    conn, second = _refresh(tmp_path)
    conn.close()
    assert (second.hashed, second.added, second.updated, second.removed) == (0, 0, 0, 0)


def test_unchanged_bytes_with_new_mtime_are_not_reparsed(tmp_path: Path):
    path = tmp_path / "a.md"
    _write(path, _concept("A", "alpha"))
    conn, _ = _refresh(tmp_path)
    conn.close()
    later = time.time_ns() + 10 * 1_000_000_000
    os.utime(path, ns=(later, later))
    conn, refresh = _refresh(tmp_path)
    try:
        assert refresh.hashed == 1 and refresh.updated == 0
        assert conn.execute("SELECT mtime_ns FROM files WHERE path = 'a.md'").fetchone()[0] == later
    finally:
        conn.close()


def test_removed_concept_is_deleted(tmp_path: Path):
    _write(tmp_path / "a.md", _concept("A", "alpha"))
    _write(tmp_path / "b.md", _concept("B", "beta"))
    conn, _ = _refresh(tmp_path)
    conn.close()
    (tmp_path / "a.md").unlink()
    conn, refresh = _refresh(tmp_path)
    try:
        assert refresh.removed == 1
        assert _ids(conn) == ["b"]
        assert _match(conn, "alpha") == []
    finally:
        conn.close()


def test_old_schema_db_is_rebuilt(tmp_path: Path):
    _write(tmp_path / "a.md", _concept("A", "alpha"))
    db = index_path(tmp_path)
    db.parent.mkdir()
    legacy = sqlite3.connect(db)
    legacy.execute("CREATE TABLE concepts (id TEXT PRIMARY KEY, tokens INTEGER)")
    legacy.commit()
    legacy.close()
    conn, refresh = _refresh(tmp_path)
    try:
        assert refresh.rebuilt is True
        assert conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()[0] == SCHEMA_VERSION
        assert _ids(conn) == ["a"]
    finally:
        conn.close()


def test_corrupt_db_is_rebuilt(tmp_path: Path):
    _write(tmp_path / "a.md", _concept("A", "alpha"))
    db = index_path(tmp_path)
    db.parent.mkdir()
    db.write_bytes(b"not a database" * 100)
    conn, refresh = _refresh(tmp_path)
    try:
        assert refresh.rebuilt is True and refresh.path == db
        assert conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()[0] == SCHEMA_VERSION
        assert _match(conn, "alpha") == ["a"]
    finally:
        conn.close()


def test_force_rebuild_recreates_the_db(tmp_path: Path):
    _write(tmp_path / "a.md", _concept("A", "alpha"))
    conn, _ = _refresh(tmp_path)
    conn.close()
    conn, refresh = _refresh(tmp_path, force_rebuild=True)
    try:
        assert refresh.rebuilt is True and refresh.added == 1
    finally:
        conn.close()


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignores directory permissions (H7)")
def test_unwritable_bundle_uses_memory_index(tmp_path: Path):
    bundle = tmp_path / "bundle"
    _write(bundle / "a.md", _concept("A", "alpha"))
    bundle.chmod(0o555)
    try:
        conn, refresh = _refresh(bundle)
        try:
            assert refresh.path is None
            assert _match(conn, "alpha") == ["a"]
        finally:
            conn.close()
        assert not (bundle / ".okf-index").exists()
    finally:
        bundle.chmod(0o755)


def test_source_flag_status_and_trust(tmp_path: Path):
    _write(tmp_path / "references" / "gist.md", "---\ntype: ' Source '\ntitle: Gist\n---\n\nsource text\n")
    _write(
        tmp_path / "draft.md",
        "---\ntype: Guide\nstatus: draft\nverified:\n  by: human:x\n  at: 2026-12-01\n---\n\ndraft text\n",
    )
    _write(tmp_path / "plain.md", _concept("Plain", "plain text"))
    conn, _ = _refresh(tmp_path)
    try:
        rows = {row["id"]: row for row in conn.execute("SELECT id, is_source, status, trust_tier, title FROM concepts")}
        assert rows["references/gist"]["is_source"] == 1
        assert rows["draft"]["is_source"] == 0
        assert (rows["draft"]["status"], rows["draft"]["trust_tier"], rows["draft"]["title"]) == ("draft", "human-reviewed", "Draft")
        assert (rows["plain"]["status"], rows["plain"]["trust_tier"]) == ("stable", "unverified")
    finally:
        conn.close()


def test_parse_errors_are_reported_not_raised(tmp_path: Path):
    _write(tmp_path / "good.md", _concept("Good", "good"))
    _write(tmp_path / "notes" / "raw.md", "Just notes, no frontmatter.\n")
    conn, first = _refresh(tmp_path)
    conn.close()
    assert [(error.code, error.path) for error in first.errors] == [("E_FRONTMATTER_PARSE", "notes/raw.md")]
    conn, second = _refresh(tmp_path)
    try:
        assert [(error.code, error.path) for error in second.errors] == [("E_FRONTMATTER_PARSE", "notes/raw.md")]
        assert _ids(conn) == ["good"]
    finally:
        conn.close()


def test_concept_that_stops_parsing_is_dropped(tmp_path: Path):
    path = tmp_path / "a.md"
    _write(path, _concept("A", "alpha"))
    conn, _ = _refresh(tmp_path)
    conn.close()
    _write(path, "no frontmatter any more\n")
    conn, refresh = _refresh(tmp_path)
    try:
        assert refresh.updated == 1 and [error.path for error in refresh.errors] == ["a.md"]
        assert _ids(conn) == [] and _match(conn, "alpha") == []
    finally:
        conn.close()


def test_locked_db_is_not_deleted(tmp_path: Path, monkeypatch):
    _write(tmp_path / "a.md", _concept("A", "alpha"))
    conn, _ = _refresh(tmp_path)
    conn.close()
    monkeypatch.setattr(okf.index, "BUSY_TIMEOUT_S", 0.0)
    holder = sqlite3.connect(index_path(tmp_path), isolation_level=None)
    holder.execute("BEGIN EXCLUSIVE")
    try:
        conn, refresh = _refresh(tmp_path)
        try:
            assert refresh.path is None
            assert _match(conn, "alpha") == ["a"]
        finally:
            conn.close()
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert index_path(tmp_path).exists()
    conn, refresh = _refresh(tmp_path)
    conn.close()
    assert refresh.path == index_path(tmp_path) and refresh.rebuilt is False
