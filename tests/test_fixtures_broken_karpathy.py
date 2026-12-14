"""Fixture bundles broken (one file per walk-error mode) and karpathy_demo."""

import re
import shutil
import subprocess
import sys
from pathlib import Path

from okf.frontmatter import split_frontmatter
from okf.model import concept_from_document
from okf.walk import WalkError, walk_bundle


def _okf_reindex(scripts_dir: Path, bundle: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "reindex", "--bundle", str(bundle)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def test_broken_walk_errors(fixtures_dir: Path):
    walk = walk_bundle(fixtures_dir / "broken")
    assert [concept.concept_id for concept in walk.concepts] == ["good"]
    assert (len(walk.index_files), len(walk.log_files)) == (1, 0)
    assert [(error.code, error.path) for error in walk.errors] == [
        ("E_FRONTMATTER_PARSE", "bad-yaml.md"),
        ("E_FRONTMATTER_PARSE", "list-frontmatter.md"),
        ("E_FRONTMATTER_PARSE", "notes/raw.md"),
        ("E_FRONTMATTER_PARSE", "unclosed.md"),
    ]
    by_path = {error.path: error for error in walk.errors}
    assert by_path["bad-yaml.md"].message.startswith("frontmatter does not parse:")
    assert by_path["list-frontmatter.md"] == WalkError(
        "E_FRONTMATTER_PARSE", "list-frontmatter.md", "concept frontmatter must be a mapping"
    )
    assert by_path["notes/raw.md"] == WalkError(
        "E_FRONTMATTER_PARSE", "notes/raw.md", "concept is missing YAML frontmatter"
    )
    assert by_path["unclosed.md"] == WalkError(
        "E_FRONTMATTER_PARSE", "unclosed.md", "concept frontmatter is missing closing delimiter"
    )


def test_broken_reindex_reports_four_errors(fixtures_dir: Path, tmp_path: Path, scripts_dir: Path):
    copy = tmp_path / "broken"
    shutil.copytree(fixtures_dir / "broken", copy)
    proc = _okf_reindex(scripts_dir, copy)
    assert proc.returncode == 0
    assert len([line for line in proc.stderr.splitlines() if line.startswith("ERROR ")]) == 4
    assert proc.stdout == "ok - reindexed 0 index file(s)\nwarning - skipped 4 file(s) that do not parse\n"


def test_karpathy_footnote_quotes_the_source(fixtures_dir: Path):
    bundle = fixtures_dir / "karpathy_demo"
    _frontmatter, lifecycle_body = split_frontmatter((bundle / "llm" / "lifecycle.md").read_text(encoding="utf-8"))
    match = re.search(r'^\[\^karpathy-gist\]: "(.+)"$', lifecycle_body, re.MULTILINE)
    assert match is not None
    _frontmatter, source_body = split_frontmatter(
        (bundle / "references" / "karpathy-llm-wiki-gist.md").read_text(encoding="utf-8")
    )
    assert match.group(1) == "Good answers can be filed back into the wiki as new pages."
    assert match.group(1) in source_body


def test_karpathy_concepts(fixtures_dir: Path):
    bundle = fixtures_dir / "karpathy_demo"
    walk = walk_bundle(bundle)
    assert (len(walk.concepts), len(walk.index_files), len(walk.log_files), len(walk.errors)) == (5, 3, 1, 0)
    concepts = {document.concept_id: concept_from_document(document, bundle) for document in walk.concepts}
    for concept_id in ("llm/lifecycle", "llm/schema-layer", "llm/index-first-reading"):
        concept = concepts[concept_id]
        assert (concept.type, concept.status) == ("Concept", "draft")
        assert len(concept.sources) == 1
        assert concept.sources[0].resource == "/references/karpathy-llm-wiki-gist.md"
    assert concepts["references/karpathy-llm-wiki-gist"].type == "Source"
    assert concepts["schema"].type == "Policy"


def test_karpathy_is_reindex_clean(fixtures_dir: Path, tmp_path: Path, scripts_dir: Path):
    copy = tmp_path / "karpathy_demo"
    shutil.copytree(fixtures_dir / "karpathy_demo", copy)
    proc = _okf_reindex(scripts_dir, copy)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == "ok - reindexed 0 index file(s)\n"
