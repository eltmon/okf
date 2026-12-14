"""okf.search: BM25 ranking, Source exclusion, tier none, addresses, backend config (PRD OKF-3 WI-3).

Fixture bundles are copied to tmp_path before any search (NFR-5, H4).
"""

from __future__ import annotations

from pathlib import Path
import shutil

import pytest

from okf.search import fts_match, navigation_text, search

FIXTURES = Path(__file__).parent / "fixtures"

ADDRESS_CONCEPT = """---
type: mechanism
title: Kafka capture log
description: How capture writes to Kafka.
status: draft
---

# Kafka capture log

Intro.

## Two layers {#two-layers}

The log has two layers.

### Detail

Layer detail.

## Retention {#retention}

Retention sibling text.
"""


@pytest.fixture
def karpathy(tmp_path: Path) -> Path:
    bundle = tmp_path / "karpathy_demo"
    shutil.copytree(FIXTURES / "karpathy_demo", bundle)
    return bundle


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _ids(result) -> list[str]:
    return [hit.concept_id for hit in result.hits]


def test_fts_match_quotes_and_drops_stopwords():
    assert fts_match("How does the wiki grow?") == '"wiki" OR "grow"'
    assert fts_match("NOT the") == '"NOT"'
    assert fts_match("the a") == '"the" OR "a"'
    assert fts_match("?!") is None
    assert fts_match('say "hi" AND NEAR') == '"say" OR "hi" OR "NEAR"'


def test_operator_words_do_not_break_the_query(karpathy: Path):
    result = search(karpathy, 'NOT AND NEAR "wiki" ( * )')
    assert result.tier in {"bm25-only", "none"}


def test_no_match_is_tier_none(karpathy: Path):
    result = search(karpathy, "quantum chromodynamics lattice")
    assert result.tier == "none"
    assert result.hits == ()
    assert result.vectors["status"] == "skipped"
    assert "[llm/](llm/)" in result.navigation
    assert "OKF:INDEX" not in result.navigation


def test_query_without_words_is_tier_none(karpathy: Path):
    result = search(karpathy, "?!")
    assert result.tier == "none" and result.hits == ()


def test_sources_excluded_by_default(karpathy: Path):
    query = "Good answers can be filed back into the wiki as new pages"
    default = search(karpathy, query)
    assert default.hits
    assert not any(concept_id.startswith("references/") for concept_id in _ids(default))
    included = search(karpathy, query, include_sources=True)
    assert "references/karpathy-llm-wiki-gist" in _ids(included)


def test_sources_never_push_concepts_out_of_the_limit(karpathy: Path):
    result = search(karpathy, "How does the wiki grow when answers become pages?", limit=2)
    assert _ids(result) == ["llm/lifecycle", "llm/index-first-reading"]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("How does the wiki grow when answers become pages?", "llm/lifecycle"),
        ("Which document states structure and conventions?", "llm/schema-layer"),
        ("Should I read the index before any page?", "llm/index-first-reading"),
    ],
)
def test_karpathy_questions_rank_expected_first(karpathy: Path, query: str, expected: str):
    result = search(karpathy, query)
    assert result.tier == "bm25-only"
    assert result.hits[0].concept_id == expected
    assert result.hits[0].rank == 1 and result.hits[0].source == "bm25"
    assert result.vectors["status"] == "off"


def test_hits_carry_status_trust_and_body(karpathy: Path):
    hit = search(karpathy, "How does the wiki grow when answers become pages?").hits[0]
    assert hit.path == "llm/lifecycle.md"
    assert hit.status == "draft"
    assert hit.trust_tier == "unverified"
    assert hit.body.strip()


def test_new_concept_is_found_after_first_search(karpathy: Path):
    assert search(karpathy, "zeppelin").tier == "none"
    _write(karpathy / "llm" / "zeppelin.md", "---\ntype: Concept\ndescription: Airships.\n---\n\nA zeppelin floats.\n")
    assert _ids(search(karpathy, "zeppelin")) == ["llm/zeppelin"]


def test_address_does_not_open_index(tmp_path: Path):
    bundle = tmp_path / "bundle"
    _write(bundle / "capture" / "kafka-capture-log.md", ADDRESS_CONCEPT)
    result = search(bundle, "capture/kafka-capture-log#two-layers")
    assert result.tier == "address"
    (hit,) = result.hits
    assert hit.concept_id == "capture/kafka-capture-log#two-layers"
    assert hit.path == "capture/kafka-capture-log.md"
    assert hit.section == "two-layers"
    assert hit.source == "address"
    assert (hit.title, hit.type, hit.status, hit.trust_tier) == ("Kafka capture log", "mechanism", "draft", "unverified")
    assert hit.body == "## Two layers {#two-layers}\n\nThe log has two layers.\n\n### Detail\n\nLayer detail.\n"
    assert not (bundle / ".okf-index").exists()


def test_address_unresolved(tmp_path: Path):
    bundle = tmp_path / "bundle"
    _write(bundle / "capture" / "kafka-capture-log.md", ADDRESS_CONCEPT)
    result = search(bundle, "capture/kafka-capture-log#missing")
    assert result.tier == "address-unresolved"
    assert result.hits == ()
    assert result.error == "concept capture/kafka-capture-log has no section ID missing"
    assert not (bundle / ".okf-index").exists()


def test_hash_query_that_is_not_an_address_searches(tmp_path: Path):
    bundle = tmp_path / "bundle"
    _write(bundle / "capture" / "kafka-capture-log.md", ADDRESS_CONCEPT)
    assert search(bundle, "C# generics").tier not in {"address", "address-unresolved"}


def test_config_backend_warning(karpathy: Path):
    _write(karpathy / ".okf" / "config.yml", "search:\n  backend: elastic\n")
    result = search(karpathy, "wiki")
    assert result.backend["configured"] == "builtin"
    assert result.backend["used"] == "builtin"
    assert any("search.backend" in warning for warning in result.backend["warnings"])


def test_unparseable_config_warns_and_searches(karpathy: Path):
    _write(karpathy / ".okf" / "config.yml", "search: [unclosed\n")
    result = search(karpathy, "wiki")
    assert result.tier == "bm25-only"
    assert any("does not parse" in warning for warning in result.backend["warnings"])


def test_navigation_without_markers_or_file(tmp_path: Path):
    assert navigation_text(tmp_path) == "(no root index.md)"
    _write(tmp_path / "index.md", "---\nokf_version: '0.2'\n---\n\n# Root\n\n* [a](a.md)\n")
    assert navigation_text(tmp_path) == "# Root\n\n* [a](a.md)"
