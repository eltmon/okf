"""okf.search: BM25 ranking, Source exclusion, tier none, addresses, backend config, vectors, mnemos (PRD OKF-3 WI-3, WI-4, WI-5).

Fixture bundles are copied to tmp_path before any search (NFR-5, H4).
"""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import socket

import pytest

from http_stub import OLLAMA_404, StubServer
from okf.embed import load_bundle_manifest, shard_line, update_shard, write_shard
from okf.frontmatter import normalized_content_hash
import okf.search
from okf.search import fts_match, navigation_text, search
from okf.walk import walk_bundle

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


# --- vectors (WI-4) -------------------------------------------------------

FAKE_MANIFEST = """okf_embeddings_version: "0.1"
default_profile: test
profiles:
  test:
    provider: fake
    model: fake-embed
    dim: 4
chunking:
  strategy: concept
  max_tokens: 512
hash: sha256
vectors_dir: embeddings
"""


def _ollama_manifest(endpoint: str) -> str:
    return FAKE_MANIFEST.replace("provider: fake\n    model: fake-embed\n    dim: 4", f"provider: ollama\n    model: nomic-embed-text\n    dim: 4\n    endpoint: {endpoint}")


def _embed_fake(bundle: Path) -> None:
    _write(bundle / "okf-embeddings.yaml", FAKE_MANIFEST)
    manifest = load_bundle_manifest(bundle)
    update_shard(bundle, manifest, "test", manifest["profiles"]["test"])


def _write_current_shard(bundle: Path) -> None:
    """A shard whose hashes match the concepts, written without calling a provider."""
    lines = {}
    for concept in walk_bundle(bundle).concepts:
        chunk_id = f"{concept.concept_id}#0"
        lines[chunk_id] = shard_line(
            {
                "id": chunk_id,
                "concept": concept.concept_id,
                "hash": normalized_content_hash(concept.frontmatter, concept.body),
                "dim": 4,
                "v": [0.5, 0.5, 0.5, 0.5],
            }
        )
    write_shard(bundle / "embeddings" / "test.okfe.jsonl", lines)


def test_hybrid_with_fake_provider(karpathy: Path):
    _embed_fake(karpathy)
    result = search(karpathy, "How does the wiki grow when answers become pages?")
    assert result.tier == "hybrid"
    assert result.vectors == {"status": "used", "profile": "test", "reason": None}
    assert [hit.rank for hit in result.hits] == list(range(1, len(result.hits) + 1))
    assert {hit.source for hit in result.hits} <= {"bm25", "vector", "bm25+vector"}
    assert not any(hit.concept_id.startswith("references/") for hit in result.hits)


def test_stale_vector_is_ignored(karpathy: Path, monkeypatch):
    _embed_fake(karpathy)
    for concept in ("llm/lifecycle", "llm/index-first-reading", "llm/schema-layer", "schema"):
        path = karpathy / f"{concept}.md"
        path.write_text(path.read_text(encoding="utf-8") + "\nEdited after embedding.\n", encoding="utf-8")

    def must_not_call(*args, **kwargs):
        raise AssertionError("provider called without a current vector")

    monkeypatch.setattr(okf.search, "provider_embed", must_not_call)
    result = search(karpathy, "How does the wiki grow when answers become pages?")
    assert result.tier == "bm25-only"
    assert result.vectors["status"] == "unavailable"
    assert result.vectors["reason"].startswith("no current vectors for profile test")


def test_ollama_404_degrades_to_bm25_only(karpathy: Path):
    _write_current_shard(karpathy)
    with StubServer([(404, OLLAMA_404)]) as server:
        _write(karpathy / "okf-embeddings.yaml", _ollama_manifest(server.url))
        result = search(karpathy, "wiki")
    assert result.tier == "bm25-only"
    assert result.hits
    assert result.vectors["status"] == "unavailable"
    assert "HTTP 404" in result.vectors["reason"]


def test_connection_refused_degrades(karpathy: Path):
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    _write_current_shard(karpathy)
    _write(karpathy / "okf-embeddings.yaml", _ollama_manifest(f"http://127.0.0.1:{port}"))
    result = search(karpathy, "wiki")
    assert result.tier == "bm25-only"
    assert result.vectors["status"] == "unavailable"
    assert "unreachable" in result.vectors["reason"]
    assert len(result.vectors["reason"]) <= 160


def test_invalid_manifest_degrades(karpathy: Path):
    _write(karpathy / "okf-embeddings.yaml", "profiles: [unclosed\n")
    result = search(karpathy, "wiki")
    assert result.tier == "bm25-only"
    assert result.vectors["status"] == "unavailable"
    assert result.vectors["reason"]


def test_no_manifest_is_off(karpathy: Path):
    result = search(karpathy, "wiki")
    assert result.tier == "bm25-only"
    assert result.vectors["status"] == "off"


def test_no_bm25_hit_is_none_even_with_vectors(karpathy: Path):
    _embed_fake(karpathy)
    result = search(karpathy, "quantum chromodynamics lattice")
    assert result.tier == "none" and result.hits == ()


# --- mnemos (WI-5) --------------------------------------------------------

MNEMOS_ITEMS = '[{"citation": "llm/lifecycle.md#growth"}, {"file": "nowhere/unknown.md"}, {"citation": "references/karpathy-llm-wiki-gist.md"}]'


def _stub_mnemos(tmp_path: Path, monkeypatch, output: str | None, code: int = 0) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    if output is not None:
        stub = bin_dir / "mnemos"
        stub.write_text(f"#!/bin/sh\nprintf '%s' '{output}'\nexit {code}\n", encoding="utf-8")
        stub.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir))


def _configure_mnemos(bundle: Path) -> None:
    _write(bundle / ".okf" / "config.yml", "search:\n  backend: mnemos\n")


def test_mnemos_on_path_but_unconfigured_is_not_used(karpathy: Path, tmp_path: Path, monkeypatch):
    _stub_mnemos(tmp_path, monkeypatch, MNEMOS_ITEMS)
    result = search(karpathy, "wiki")
    assert result.tier == "bm25-only"
    assert result.backend["configured"] == "builtin" and result.backend["used"] == "builtin"


def test_mnemos_configured_is_used(karpathy: Path, tmp_path: Path, monkeypatch):
    _stub_mnemos(tmp_path, monkeypatch, MNEMOS_ITEMS)
    _configure_mnemos(karpathy)
    result = search(karpathy, "wiki")
    assert result.tier == "mnemos"
    assert _ids(result) == ["llm/lifecycle"]
    assert result.hits[0].source == "mnemos" and result.hits[0].body.strip()
    assert result.backend["used"] == "mnemos" and result.backend["reason"] is None
    assert "references/karpathy-llm-wiki-gist" in _ids(search(karpathy, "wiki", include_sources=True))


def test_mnemos_configured_but_missing_falls_back(karpathy: Path, tmp_path: Path, monkeypatch):
    _stub_mnemos(tmp_path, monkeypatch, None)
    _configure_mnemos(karpathy)
    result = search(karpathy, "wiki")
    assert result.tier == "bm25-only"
    assert result.backend["configured"] == "mnemos" and result.backend["used"] == "builtin"
    assert "mnemos" in result.backend["reason"]


def test_mnemos_bad_json_falls_back(karpathy: Path, tmp_path: Path, monkeypatch):
    _stub_mnemos(tmp_path, monkeypatch, "not json")
    _configure_mnemos(karpathy)
    result = search(karpathy, "wiki")
    assert result.tier == "bm25-only"
    assert result.backend["reason"] == "mnemos printed output that is not JSON"


def test_mnemos_nonzero_exit_falls_back(karpathy: Path, tmp_path: Path, monkeypatch):
    _stub_mnemos(tmp_path, monkeypatch, "[]", code=3)
    _configure_mnemos(karpathy)
    result = search(karpathy, "wiki")
    assert result.tier == "bm25-only"
    assert result.backend["reason"].startswith("mnemos exited 3")


def test_mnemos_timeout_falls_back(karpathy: Path, monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], okf.search.MNEMOS_TIMEOUT)

    monkeypatch.setattr(okf.search.subprocess, "run", timeout)
    _configure_mnemos(karpathy)
    result = search(karpathy, "wiki")
    assert result.tier == "bm25-only"
    assert result.backend["reason"] == "mnemos timed out after 30s"


def test_mnemos_with_only_unknown_ids_is_none(karpathy: Path, tmp_path: Path, monkeypatch):
    _stub_mnemos(tmp_path, monkeypatch, '[{"file": "nowhere/unknown.md"}]')
    _configure_mnemos(karpathy)
    result = search(karpathy, "wiki")
    assert result.tier == "none" and result.navigation


def test_vectors_with_another_dim_are_not_current(karpathy: Path, monkeypatch):
    """A shard written for another dim (model or profile changed) degrades to bm25-only, never an empty hybrid."""
    _write_current_shard(karpathy)  # 4-dimensional vectors
    _write(karpathy / "okf-embeddings.yaml", FAKE_MANIFEST.replace("dim: 4", "dim: 8"))

    def must_not_call(*args, **kwargs):
        raise AssertionError("provider called without a usable vector")

    monkeypatch.setattr(okf.search, "provider_embed", must_not_call)
    result = search(karpathy, "wiki")
    assert result.tier == "bm25-only"
    assert result.vectors["reason"].startswith("no current vectors for profile test")
