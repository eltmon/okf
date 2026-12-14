"""okf.diagrams: manifest, observations and embedding finder (PRD OKF-13 WI-4)."""

from __future__ import annotations

from pathlib import Path

from okf.diagrams import (
    STATUSES,
    DiagramEntry,
    assets_dir,
    gallery_page,
    load_live,
    load_manifest,
    manifest_path,
    page_embeddings,
    resolve_href,
)


def _write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_assets_dir_follows_wiki_folder(tmp_path):
    with_wiki = tmp_path / "with_wiki"
    (with_wiki / "wiki").mkdir(parents=True)
    without_wiki = tmp_path / "without_wiki"
    without_wiki.mkdir()

    assert assets_dir(with_wiki) == "wiki/assets"
    assert assets_dir(without_wiki) == "assets"


def test_gallery_page_follows_wiki_folder(tmp_path):
    with_wiki = tmp_path / "with_wiki"
    (with_wiki / "wiki").mkdir(parents=True)
    without_wiki = tmp_path / "without_wiki"
    without_wiki.mkdir()

    assert gallery_page(with_wiki) == "wiki/diagrams.md"
    assert gallery_page(without_wiki) == "diagrams.md"
    assert manifest_path(with_wiki) == "wiki/assets/diagrams.yaml"
    assert manifest_path(without_wiki) == "assets/diagrams.yaml"


def test_load_manifest_absent_is_none(tmp_path):
    (tmp_path / "wiki").mkdir()

    assert load_manifest(tmp_path) == (None, [])


def test_load_manifest_reads_entries_and_coerces_int_version(tmp_path):
    (tmp_path / "wiki").mkdir()
    _write(
        tmp_path,
        "wiki/assets/diagrams.yaml",
        (
            "version: 1\n"
            "diagrams:\n"
            "  - id: demo-01\n"
            "    file: demo/demo-01.svg\n"
            "    status: current\n"
            "    source_slug: demo\n"
            "    source_version: 3\n"
            "    alt: Demo diagram\n"
        ),
    )

    entries, problems = load_manifest(tmp_path)

    assert problems == []
    assert entries == [
        DiagramEntry(
            id="demo-01",
            file="demo/demo-01.svg",
            data=None,
            status="current",
            source_slug="demo",
            source_version="3",
            alt="Demo diagram",
        )
    ]


def test_load_manifest_reports_bad_entries_and_keeps_good_ones(tmp_path):
    (tmp_path / "wiki").mkdir()
    _write(
        tmp_path,
        "wiki/assets/diagrams.yaml",
        (
            "version: 1\n"
            "diagrams:\n"
            "  - id: a\n"
            "    file: a.svg\n"
            "    status: current\n"
            "    source_slug: demo\n"
            "    source_version: 1\n"
            "  - id: a\n"
            "    file: a2.svg\n"
            "    status: current\n"
            "    source_slug: demo\n"
            "    source_version: 1\n"
            "  - id: b\n"
            "    file: b.svg\n"
            "    status: bogus\n"
            "    source_slug: demo\n"
            "    source_version: 1\n"
        ),
    )

    entries, problems = load_manifest(tmp_path)

    assert [entry.id for entry in entries] == ["a"]
    assert len(problems) == 2
    assert any("already used" in problem for problem in problems)
    assert any("status must be one of" in problem for problem in problems)
    assert STATUSES == ("current", "superseded")


def test_load_live_reads_versions(tmp_path):
    _write(
        tmp_path,
        "raw/artifacts/live.yaml",
        "artifacts:\n  demo: {version: v1, updated_at: '2026-01-01', observed_at: '2026-01-01'}\n  other: {version: 2}\n",
    )

    versions, problems = load_live(tmp_path)

    assert problems == []
    assert versions == {"demo": "v1", "other": "2"}


def test_load_live_reports_schema_problem(tmp_path):
    _write(
        tmp_path,
        "raw/artifacts/live.yaml",
        "artifacts:\n  demo: {version: [1, 2]}\n  other: {version: v1}\n",
    )

    versions, problems = load_live(tmp_path)

    assert versions == {"other": "v1"}
    assert len(problems) == 1
    assert "artifacts.demo.version" in problems[0]


def test_resolve_href_rules():
    assert resolve_href("wiki/a.md", "../assets/x.svg") == "assets/x.svg"
    assert resolve_href("wiki/a.md", "/assets/x.svg") is None
    assert resolve_href("wiki/a.md", "https://example.com/x.svg") is None
    assert resolve_href("wiki/a.md", "../../x.svg") is None
    assert resolve_href("wiki/a.md", "a%20b.svg") == "wiki/a b.svg"


def test_image_embedding_with_caption():
    text = "![Alt text](assets/diagrams/demo/demo-01.svg)\n*Figure: Something. Source: [T](https://x), version v3.*\n"

    embeddings = page_embeddings("wiki/a.md", text, "wiki/assets")

    assert len(embeddings) == 1
    embedding = embeddings[0]
    assert embedding.form == "image"
    assert embedding.alt == "Alt text"
    assert embedding.target == "wiki/assets/diagrams/demo/demo-01.svg"
    assert embedding.line == 1
    assert embedding.caption_version == "v3"


def test_image_outside_assets_is_not_an_embedding():
    text = "![Alt](images/photo.png)\n"

    assert page_embeddings("wiki/a.md", text, "wiki/assets") == []


def test_image_in_inline_code_is_not_an_embedding():
    text = "See `![Alt](assets/diagrams/demo/demo-01.svg)` here.\n"

    assert page_embeddings("wiki/a.md", text, "wiki/assets") == []


def test_image_inside_fence_is_not_an_embedding():
    text = "```\n![Alt](assets/diagrams/demo/demo-01.svg)\n```\n"

    assert page_embeddings("wiki/a.md", text, "wiki/assets") == []


def test_marked_mermaid_fence_is_an_embedding_with_caption_after_fence():
    text = (
        "<!-- diagram: demo-01 -->\n"
        "```mermaid\n"
        "graph TD;\n"
        "```\n"
        "*Figure: Something. Source: [T](https://x), version v4.*\n"
    )

    embeddings = page_embeddings("wiki/a.md", text, "wiki/assets")

    assert len(embeddings) == 1
    embedding = embeddings[0]
    assert embedding.form == "fence"
    assert embedding.id == "demo-01"
    assert embedding.line == 1
    assert embedding.caption_version == "v4"


def test_unmarked_mermaid_fence_is_not_an_embedding():
    text = "```mermaid\ngraph TD;\n```\n"

    assert page_embeddings("wiki/a.md", text, "wiki/assets") == []


def test_caption_without_version_is_no_caption():
    text = "![Alt](assets/diagrams/demo/demo-01.svg)\nJust a caption without the pattern.\n"

    embeddings = page_embeddings("wiki/a.md", text, "wiki/assets")

    assert len(embeddings) == 1
    assert embeddings[0].caption_version is None
