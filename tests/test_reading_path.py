"""okf.reading_path: grammar, order file and renderer (PRD OKF-13 WI-1, WI-2)."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

from okf.model import ConceptDocument
from okf.reading_path import (
    CANDIDATES,
    ORDER_FILE,
    PATH_BEGIN,
    PATH_END,
    PathPart,
    load_order,
    parse_reading_path,
    reading_path_file,
    render_section,
    required_ids,
    target_file,
)
from okf.walk import walk_bundle

FRONTMATTER = "---\ntype: Note\ndescription: X.\n---\n# X\n"
SOURCE_FRONTMATTER = "---\ntype: Source\ntitle: S\ndescription: S.\nresource: https://example.com/s\n---\n# S\n"


def _write(root: Path, relative: str, text: str = FRONTMATTER) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_parse_reads_entries_across_parts():
    text = "\n".join(
        [
            "## Part One",
            "",
            "Intro text.",
            "",
            "1. [A](a.md) — First.",
            "2. [B](b.md)",
            "",
            "## Part Two",
            "",
            "3. [C](c.md) — Third.",
        ]
    ) + "\n"

    entries = parse_reading_path(text)

    assert [(e.number, e.title, e.href, e.line) for e in entries] == [
        (1, "A", "a.md", 5),
        (2, "B", "b.md", 6),
        (3, "C", "c.md", 10),
    ]


def test_parse_skips_fenced_entries():
    text = "\n".join(
        [
            "## Part",
            "",
            "```",
            "1. [Fake](fake.md)",
            "```",
            "",
            "1. [Real](real.md)",
        ]
    ) + "\n"

    entries = parse_reading_path(text)

    assert [(e.number, e.title, e.href, e.line) for e in entries] == [(1, "Real", "real.md", 7)]


def test_load_order_absent_returns_none(tmp_path):
    assert load_order(tmp_path) == (None, [])


def test_load_order_normalizes_ids(tmp_path):
    _write(
        tmp_path,
        ORDER_FILE,
        "parts:\n  - title: P\n    concepts:\n      - /wiki/a.md\n      - wiki/b\n",
    )

    parts, problems = load_order(tmp_path)

    assert problems == []
    assert parts == [PathPart(title="P", intro="", concepts=("wiki/a", "wiki/b"))]


def test_load_order_reports_every_problem(tmp_path):
    _write(
        tmp_path,
        ORDER_FILE,
        "badkey: 1\nparts:\n  - title: 123\n    concepts: []\n",
    )

    parts, problems = load_order(tmp_path)

    assert parts is None
    assert len(problems) == 3
    assert "unknown key badkey at top level" in problems
    assert "parts[0].title must be a non-empty string" in problems
    assert "parts[0].concepts must be a non-empty list of concept IDs" in problems


def test_load_order_reports_yaml_error(tmp_path):
    _write(tmp_path, ORDER_FILE, "parts: [this is: not, valid\n")

    parts, problems = load_order(tmp_path)

    assert parts is None
    assert len(problems) == 1
    assert problems[0].startswith("does not parse:")


def test_render_section_exact_text():
    concepts = {
        "wiki/a": ConceptDocument(path=Path("wiki/a.md"), concept_id="wiki/a", frontmatter={"title": "A"}, body=""),
        "references/x": ConceptDocument(
            path=Path("references/x.md"),
            concept_id="references/x",
            frontmatter={"title": "X", "description": "X  thing.\n"},
            body="",
        ),
    }
    parts = [
        PathPart(title="Why this exists", intro="The problem this project solves,\n  and for whom.", concepts=("wiki/a",)),
        PathPart(title="Reference", intro="", concepts=("references/x",)),
    ]

    section, warnings = render_section("wiki/toc.md", parts, concepts)

    assert warnings == []
    assert section == (
        "## Why this exists\n\n"
        "The problem this project solves, and for whom.\n\n"
        "1. [A](a.md)\n\n"
        "## Reference\n\n"
        "2. [X](../references/x.md) — X thing.\n"
    )


def test_render_section_warns_for_unknown_id():
    parts = [PathPart(title="P", intro="", concepts=("missing",))]

    section, warnings = render_section("wiki/toc.md", parts, {})

    assert warnings == [f"{ORDER_FILE} lists missing, which is not a concept"]
    assert "1. [missing](../missing.md)" in section


def test_reading_path_file_prefers_wiki_toc(tmp_path):
    _write(tmp_path, "wiki/toc.md")
    _write(tmp_path, "toc.md")

    assert reading_path_file(tmp_path) == "wiki/toc.md"
    assert CANDIDATES[0] == "wiki/toc.md"


def test_target_file_without_any_toc(tmp_path):
    with_wiki = tmp_path / "with_wiki"
    (with_wiki / "wiki").mkdir(parents=True)
    without_wiki = tmp_path / "without_wiki"
    without_wiki.mkdir()

    assert target_file(with_wiki) == "wiki/toc.md"
    assert target_file(without_wiki) == "toc.md"


def test_required_ids_scope(tmp_path):
    wiki_bundle = tmp_path / "wiki_bundle"
    for relative in ("wiki/toc.md", "wiki/a.md", "wiki/sub/b.md", "README.md", "other.md"):
        _write(wiki_bundle, relative)
    _write(wiki_bundle, "references/s.md", SOURCE_FRONTMATTER)

    walk = walk_bundle(wiki_bundle)
    assert walk.errors == ()
    assert required_ids(walk, "wiki/toc.md") == ["wiki/a", "wiki/sub/b"]

    root_bundle = tmp_path / "root_bundle"
    for relative in ("toc.md", "wiki/a.md", "wiki/sub/b.md", "README.md", "other.md"):
        _write(root_bundle, relative)
    _write(root_bundle, "references/s.md", SOURCE_FRONTMATTER)

    walk = walk_bundle(root_bundle)
    assert walk.errors == ()
    assert required_ids(walk, "toc.md") == ["other", "wiki/a", "wiki/sub/b"]


def test_parse_matches_overdeck_grammar_on_rendered_text():
    concepts = {
        "a": ConceptDocument(path=Path("a.md"), concept_id="a", frontmatter={"title": "A"}, body=""),
        "b": ConceptDocument(path=Path("b.md"), concept_id="b", frontmatter={"title": "B"}, body=""),
        "c": ConceptDocument(path=Path("c.md"), concept_id="c", frontmatter={"title": "C"}, body=""),
    }
    parts = [
        PathPart(title="P1", intro="", concepts=("a", "b")),
        PathPart(title="P2", intro="", concepts=("c",)),
    ]

    section, warnings = render_section("toc.md", parts, concepts)
    assert warnings == []

    entries = parse_reading_path(PATH_BEGIN + "\n" + section + PATH_END + "\n")

    assert [entry.number for entry in entries] == [1, 2, 3]
    assert [entry.href for entry in entries] == ["a.md", "b.md", "c.md"]


# --- WI-2: okf.py reindex writes the reading path -------------------------


def _concept(title: str, description: str) -> str:
    return f"---\ntype: Note\ntitle: {title}\ndescription: {description}\n---\n# {title}\n"


def _run_reindex(scripts_dir: Path, bundle: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "reindex", "--bundle", str(bundle)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def test_reindex_without_order_file_is_unchanged(tmp_path, scripts_dir, fixtures_dir):
    bundle = tmp_path / "bundle"
    shutil.copytree(fixtures_dir / "v02_full", bundle)

    _run_reindex(scripts_dir, bundle)
    second = _run_reindex(scripts_dir, bundle)

    assert second.returncode == 0
    assert "ok - reindexed 0 index file(s)" in second.stdout
    assert "wrote reading path" not in second.stdout
    assert not (bundle / "toc.md").exists()
    assert not (bundle / "wiki" / "toc.md").exists()


def test_reindex_creates_reading_path(tmp_path, scripts_dir):
    bundle = tmp_path
    _write(bundle, "wiki/a.md", _concept("A", "A desc."))
    _write(bundle, "wiki/b.md", _concept("B", "B desc."))
    _write(bundle, ORDER_FILE, "parts:\n  - title: Guide\n    concepts:\n      - wiki/a\n      - wiki/b\n")

    proc = _run_reindex(scripts_dir, bundle)

    assert proc.returncode == 0
    assert "ok - wrote reading path wiki/toc.md" in proc.stdout
    toc_text = (bundle / "wiki" / "toc.md").read_text(encoding="utf-8")
    assert toc_text == (
        "---\ntype: Guide\ntitle: Reading path\ndescription: The order to read this bundle in.\n---\n\n"
        "# Reading path\n\n"
        "Every page is listed once, in reading order. Edit .okf/reading-path.yml and run okf.py reindex "
        "to change it.\n\n"
        "<!-- OKF:PATH:BEGIN -->\n"
        "## Guide\n\n"
        "1. [A](a.md) — A desc.\n"
        "2. [B](b.md) — B desc.\n"
        "<!-- OKF:PATH:END -->\n"
    )
    wiki_index = (bundle / "wiki" / "index.md").read_text(encoding="utf-8")
    assert "[Reading path](toc.md)" in wiki_index


def test_reindex_refreshes_between_markers_only(tmp_path, scripts_dir):
    bundle = tmp_path
    _write(bundle, "wiki/a.md", _concept("A", "A desc."))
    _write(bundle, "wiki/b.md", _concept("B", "B desc."))
    _write(bundle, ORDER_FILE, "parts:\n  - title: Guide\n    concepts:\n      - wiki/a\n      - wiki/b\n")
    _write(
        bundle,
        "wiki/toc.md",
        (
            "---\ntype: Guide\ntitle: Reading path\ndescription: The order to read this bundle in.\n---\n\n"
            "# Reading path\n\nProse above.\n\n"
            "<!-- OKF:PATH:BEGIN -->\n## Old\n\n1. [Old](old.md)\n<!-- OKF:PATH:END -->\n\n"
            "Prose below.\n"
        ),
    )

    proc = _run_reindex(scripts_dir, bundle)

    assert proc.returncode == 0
    toc_text = (bundle / "wiki" / "toc.md").read_text(encoding="utf-8")
    assert "Prose above." in toc_text
    assert "Prose below." in toc_text
    assert "[Old](old.md)" not in toc_text
    assert "1. [A](a.md) — A desc." in toc_text
    assert "2. [B](b.md) — B desc." in toc_text


def test_reindex_is_idempotent(tmp_path, scripts_dir):
    bundle = tmp_path
    _write(bundle, "wiki/a.md", _concept("A", "A desc."))
    _write(bundle, "wiki/b.md", _concept("B", "B desc."))
    _write(bundle, ORDER_FILE, "parts:\n  - title: Guide\n    concepts:\n      - wiki/a\n      - wiki/b\n")

    _run_reindex(scripts_dir, bundle)
    before = (bundle / "wiki" / "toc.md").read_bytes()

    second = _run_reindex(scripts_dir, bundle)

    assert second.returncode == 0
    assert "wrote reading path" not in second.stdout
    assert (bundle / "wiki" / "toc.md").read_bytes() == before


def test_reindex_leaves_unmarked_toc_alone(tmp_path, scripts_dir):
    bundle = tmp_path
    _write(bundle, "wiki/a.md", _concept("A", "A desc."))
    _write(bundle, ORDER_FILE, "parts:\n  - title: Guide\n    concepts:\n      - wiki/a\n")
    unmarked = (
        "---\ntype: Guide\ntitle: Reading path\ndescription: The order to read this bundle in.\n---\n\n"
        "# Reading path\n\nHand-written, no markers.\n"
    )
    _write(bundle, "wiki/toc.md", unmarked)

    proc = _run_reindex(scripts_dir, bundle)

    assert proc.returncode == 0
    assert (bundle / "wiki" / "toc.md").read_text(encoding="utf-8") == unmarked
    assert "has no OKF:PATH markers" in proc.stderr


def test_reindex_invalid_order_warns_and_exits_0(tmp_path, scripts_dir):
    bundle = tmp_path
    _write(bundle, "wiki/a.md", _concept("A", "A desc."))
    _write(bundle, ORDER_FILE, "parts: []\n")

    proc = _run_reindex(scripts_dir, bundle)

    assert proc.returncode == 0
    assert f"warning - reading path not written: {ORDER_FILE}" in proc.stderr
    assert "ok - reindexed" in proc.stdout
    assert not (bundle / "wiki" / "toc.md").exists()


def test_reindex_keeps_start_here_line(tmp_path, scripts_dir):
    bundle = tmp_path
    _write(bundle, "wiki/a.md", _concept("A", "A desc."))
    _write(
        bundle,
        "index.md",
        "# Index\n\n**Start here:** [the reading path](wiki/toc.md).\n\n"
        "<!-- OKF:INDEX:BEGIN -->\n<!-- OKF:INDEX:END -->\n",
    )

    _run_reindex(scripts_dir, bundle)

    content = (bundle / "index.md").read_text(encoding="utf-8")
    first_link = re.search(r"\[[^\]]*\]\(([^)]+)\)", content)
    assert first_link is not None
    assert first_link.group(1) == "wiki/toc.md"
