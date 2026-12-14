"""Fixture bundles v01_minimal (OKF v0.1 only) and v02_full (every v0.2 field)."""

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from okf.frontmatter import split_frontmatter
from okf.model import SourceRef, Stamp, concept_from_document
from okf.walk import walk_bundle


def _copy(fixtures_dir: Path, name: str, tmp_path: Path) -> Path:
    copy = tmp_path / name
    shutil.copytree(fixtures_dir / name, copy)
    return copy


def _concept(bundle: Path, concept_id: str):
    walk = walk_bundle(bundle)
    document = next(concept for concept in walk.concepts if concept.concept_id == concept_id)
    return concept_from_document(document, bundle)


@pytest.mark.parametrize("name", ["v01_minimal", "v02_full"])
def test_fixture_is_reindex_clean(fixtures_dir: Path, tmp_path: Path, scripts_dir: Path, name: str):
    copy = _copy(fixtures_dir, name, tmp_path)
    proc = subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "reindex", "--bundle", str(copy)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == "ok - reindexed 0 index file(s)\n"
    assert proc.stderr == ""


@pytest.mark.parametrize(("name", "counts"), [("v01_minimal", (2, 3, 1, 0)), ("v02_full", (5, 3, 1, 0))])
def test_walk_counts(fixtures_dir: Path, name: str, counts: tuple[int, int, int, int]):
    walk = walk_bundle(fixtures_dir / name)
    assert (len(walk.concepts), len(walk.index_files), len(walk.log_files), len(walk.errors)) == counts


def test_v01_payroll_reads_v01_fields(fixtures_dir: Path):
    payroll = _concept(fixtures_dir / "v01_minimal", "systems/payroll")
    assert payroll.generated == Stamp(None, "2026-07-07T00:00:00Z")
    assert payroll.sources == (
        SourceRef("https://example.com/payroll", "c1", "Payroll README", None, True),
        SourceRef("src/payroll/calc.py", "c2", None, None, True),
    )
    assert payroll.trust_tier == "unverified"
    assert payroll.status == "stable"


def test_v02_lifecycle_reads_v02_fields(fixtures_dir: Path):
    lifecycle = _concept(fixtures_dir / "v02_full", "llm/lifecycle")
    assert lifecycle.verified == (Stamp("human:eltmon", "2026-10-01T09:00:00Z"),)
    assert lifecycle.trust_tier == "human-reviewed"
    assert lifecycle.stale_after == "2027-03-29T00:00:00Z"
    assert lifecycle.generated == Stamp("claude-code/claude-opus-5-5", "2026-09-29T14:05:00Z")
    assert [source.id for source in lifecycle.sources] == ["karpathy-gist", "c2"]
    assert lifecycle.sources[0].resource == "/references/karpathy-gist.md"


def test_v02_other_concepts(fixtures_dir: Path):
    bundle = fixtures_dir / "v02_full"
    schema_layer = _concept(bundle, "llm/schema-layer")
    assert (schema_layer.status, schema_layer.trust_tier) == ("draft", "machine-confirmed")
    assert schema_layer.generated.by == "codex/gpt-5"
    old_pattern = _concept(bundle, "llm/old-pattern")
    assert old_pattern.status == "deprecated"
    assert len(old_pattern.contested) == 1
    assert [side["source"] for side in old_pattern.contested[0]["sides"]] == ["karpathy-gist", "c2"]


def test_v02_source_capture_hash_matches_body(fixtures_dir: Path):
    text = (fixtures_dir / "v02_full" / "references" / "karpathy-gist.md").read_text(encoding="utf-8")
    frontmatter, body = split_frontmatter(text)
    assert frontmatter["type"] == "Source"
    assert frontmatter["captured"]["sha256"] == hashlib.sha256(body.encode("utf-8")).hexdigest()
    assert frontmatter["captured"]["bytes"] == len(body.encode("utf-8"))


def test_v02_ignored_files_are_not_walked(fixtures_dir: Path):
    bundle = fixtures_dir / "v02_full"
    assert (bundle / "drafts" / "scratch-1.md").is_file()
    assert (bundle / ".github" / "notes.md").is_file()
    ids = [concept.concept_id for concept in walk_bundle(bundle).concepts]
    assert ids == ["llm/lifecycle", "llm/old-pattern", "llm/schema-layer", "references/karpathy-gist", "schema"]
