"""Characterization tests for scripts/embed.py (ported from selftest.sh)."""

import json
import math
import subprocess
import sys
from pathlib import Path

FAKE_MANIFEST = """okf_embeddings_version: "0.1"
default_profile: test
profiles:
  test:
    provider: fake
    model: fake-embed
    dim: 4
    share: true
chunking:
  strategy: concept
  max_tokens: 512
hash: sha256
vectors_dir: embeddings
"""


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _embed(scripts_dir: Path, bundle: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "embed.py"), "--bundle", str(bundle), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def test_fake_provider_shards_are_incremental_and_respect_exclusions(tmp_path: Path, scripts_dir: Path):
    bundle = tmp_path
    _write(bundle / "okf-embeddings.yaml", FAKE_MANIFEST)
    _write(bundle / "a.md", "---\ntype: Guide\ntitle: A\n---\n\nAlpha body.\n")
    _write(bundle / "b.md", "---\ntype: Guide\ntitle: B\n---\n\nBeta body.\n")
    _write(bundle / "skip.md", "---\ntype: Guide\ntitle: Skip\nx_embed: exclude\n---\n\nSkip body.\n")

    first = _embed(scripts_dir, bundle, "--profile", "test")
    assert first.returncode == 0, first.stderr
    shard = bundle / "embeddings" / "test.okfe.jsonl"
    first_lines = shard.read_text(encoding="utf-8").splitlines()
    first_records = [json.loads(line) for line in first_lines]
    assert [record["id"] for record in first_records] == ["a#0", "b#0"]
    for record in first_records:
        assert all(round(value, 6) == value for value in record["v"])
        assert math.isclose(sum(value * value for value in record["v"]), 1.0, rel_tol=0, abs_tol=0.000002)

    _write(bundle / "b.md", "---\ntype: Guide\ntitle: B\n---\n\nBeta body changed.\n")
    second = _embed(scripts_dir, bundle, "--profile", "test")
    assert second.returncode == 0, second.stderr
    second_lines = shard.read_text(encoding="utf-8").splitlines()
    assert first_lines[0] == second_lines[0], "unchanged concept line changed"
    assert first_lines[1] != second_lines[1], "edited concept line did not change"
    roundtrip = [json.dumps(json.loads(line), sort_keys=True, separators=(",", ":")) for line in second_lines]
    assert roundtrip == second_lines

    _write(bundle / "skip.md", "---\ntype: Guide\ntitle: Skip\n---\n\nSkip body.\n")
    third = _embed(scripts_dir, bundle, "--profile", "test")
    assert third.returncode == 0, third.stderr
    third_records = [json.loads(line) for line in shard.read_text(encoding="utf-8").splitlines()]
    assert [record["id"] for record in third_records] == ["a#0", "b#0", "skip#0"]


def test_ollama_endpoint_must_be_localhost(tmp_path: Path, scripts_dir: Path):
    bundle = tmp_path
    _write(
        bundle / "okf-embeddings.yaml",
        """okf_embeddings_version: "0.1"
default_profile: bad
profiles:
  bad:
    provider: ollama
    model: nomic-embed-text
    dim: 768
    endpoint: http://example.com:11434
chunking:
  strategy: concept
  max_tokens: 512
hash: sha256
vectors_dir: embeddings
""",
    )
    _write(bundle / "a.md", "---\ntype: Guide\n---\n\nAlpha body.\n")
    bad = _embed(scripts_dir, bundle)
    assert bad.returncode == 2
    assert "ollama endpoint must be localhost" in bad.stderr
    assert not (bundle / "embeddings").exists()


def test_profile_without_model_is_rejected(tmp_path: Path, scripts_dir: Path):
    bundle = tmp_path
    _write(
        bundle / "okf-embeddings.yaml",
        """okf_embeddings_version: "0.1"
default_profile: bad
profiles:
  bad:
    provider: fake
    dim: 4
chunking:
  strategy: concept
  max_tokens: 512
hash: sha256
vectors_dir: embeddings
""",
    )
    missing = _embed(scripts_dir, bundle)
    assert missing.returncode == 2
    assert "missing model" in missing.stderr
