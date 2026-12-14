"""okf.embed: every provider failure becomes EmbedError (PRD OKF-3 WI-1, FR-1, NFR-2, NFR-3).

HTTP tests talk only to a ThreadingHTTPServer on 127.0.0.1 that the test
starts. Timeouts are produced by monkeypatching urllib.request.urlopen; no
test sleeps or waits on a real timeout.
"""

from __future__ import annotations

import json
from pathlib import Path
import socket
import subprocess
import sys
import urllib.request

import pytest

from http_stub import OLLAMA_404, StubServer
from okf.embed import DEFAULT_MANIFEST, EmbedError, current_vectors, load_bundle_manifest, provider_embed, update_shard

REPO_ROOT = Path(__file__).resolve().parents[1]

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


def _ollama(endpoint: str) -> dict:
    return {"provider": "ollama", "model": "nomic-embed-text", "dim": 768, "endpoint": endpoint}


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_ollama_404_becomes_embed_error():
    with StubServer([(404, OLLAMA_404)]) as server:
        with pytest.raises(EmbedError) as caught:
            provider_embed(_ollama(server.url), ["x"])
    assert str(caught.value) == 'ollama returned HTTP 404: model "nomic-embed-text" not found, try pulling it first'
    assert server.requests[0]["path"] == "/api/embed"


def test_connection_refused_becomes_embed_error():
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    with pytest.raises(EmbedError) as caught:
        provider_embed(_ollama(f"http://127.0.0.1:{port}"), ["x"])
    assert f"unreachable at http://127.0.0.1:{port}" in str(caught.value)
    assert str(caught.value).startswith("ollama unreachable at ")


def test_timeout_becomes_embed_error(monkeypatch):
    def slow(*args, **kwargs):
        raise TimeoutError("timed out")

    monkeypatch.setattr(urllib.request, "urlopen", slow)
    with pytest.raises(EmbedError) as caught:
        provider_embed(_ollama("http://127.0.0.1:9"), ["x"], timeout=10)
    assert str(caught.value) == "ollama timed out after 10s"


def test_non_json_and_wrong_shape():
    with StubServer([(200, "not json"), (200, '{"embeddings": "x"}'), (200, "[]"), (200, '{"embeddings": [["a"]]}')]) as server:
        profile = _ollama(server.url)
        messages = []
        for _ in range(4):
            with pytest.raises(EmbedError) as caught:
                provider_embed(profile, ["x"])
            messages.append(str(caught.value))
    assert messages[0] == "ollama returned a response that is not JSON"
    assert messages[1] == "ollama returned 0 embeddings for 1 texts"
    assert messages[2].startswith("ollama returned an unexpected response: ")
    assert messages[3].startswith("ollama returned an unexpected response: ")


def test_openai_error_message_shape(monkeypatch):
    monkeypatch.setenv("OKF_TEST_KEY", "sk-dummy-secret")
    with StubServer([(401, '{"error": {"message": "bad key", "type": "invalid_request_error"}}')]) as server:
        profile = {"provider": "openai", "model": "m", "dim": 4, "endpoint": server.url, "api_key_env": "OKF_TEST_KEY"}
        with pytest.raises(EmbedError) as caught:
            provider_embed(profile, ["x"])
    assert str(caught.value) == "openai returned HTTP 401: bad key"
    assert "sk-dummy-secret" not in str(caught.value)


def test_http_detail_is_capped_at_200_characters():
    with StubServer([(500, "x" * 5000)]) as server:
        with pytest.raises(EmbedError) as caught:
            provider_embed(_ollama(server.url), ["x"])
    assert str(caught.value) == "ollama returned HTTP 500: " + "x" * 200


def test_update_shard_skips_unparseable_file(tmp_path: Path):
    _write(tmp_path / "okf-embeddings.yaml", FAKE_MANIFEST)
    _write(tmp_path / "good.md", "---\ntype: Guide\ntitle: Good\n---\n\nGood body.\n")
    _write(tmp_path / "notes" / "raw.md", "Just text, no frontmatter.\n")
    manifest = load_bundle_manifest(tmp_path)
    rewritten, total, shard, errors = update_shard(tmp_path, manifest, "test", manifest["profiles"]["test"])
    assert (rewritten, total) == (1, 1)
    assert [(error.code, error.path) for error in errors] == [("E_FRONTMATTER_PARSE", "notes/raw.md")]
    lines = shard.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["id"] for line in lines] == ["good#0"]
    vectors = current_vectors(tmp_path, manifest, "test")
    assert list(vectors) == ["good"]
    assert vectors["good"][0] == json.loads(lines[0])["hash"]


def test_manifest_and_shard_problems_are_embed_errors(tmp_path: Path):
    assert load_bundle_manifest(tmp_path) is None
    _write(tmp_path / "okf-embeddings.yaml", "profiles: [unclosed\n")
    with pytest.raises(EmbedError, match="manifest does not parse"):
        load_bundle_manifest(tmp_path)
    _write(tmp_path / "okf-embeddings.yaml", FAKE_MANIFEST)
    manifest = load_bundle_manifest(tmp_path)
    shard = tmp_path / "embeddings" / "test.okfe.jsonl"
    _write(shard, "{not json\n")
    with pytest.raises(EmbedError, match="line 1 is not JSON"):
        current_vectors(tmp_path, manifest, "test")
    _write(shard, '{"id":"a#0","concept":"a","hash":"sha256:x","dim":2,"v":["a",1]}\n')
    with pytest.raises(EmbedError, match="non-numeric vector"):
        current_vectors(tmp_path, manifest, "test")


def test_template_equals_default_manifest():
    assert (REPO_ROOT / "templates" / "okf-embeddings.yaml").read_bytes() == DEFAULT_MANIFEST.encode("utf-8")


# --- okf.py embed (WI-8) --------------------------------------------------


def _okf(scripts_dir: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(scripts_dir / "okf.py"), *args], text=True, capture_output=True, check=False)


def test_embed_init_writes_manifest_once(tmp_path: Path, scripts_dir: Path):
    first = _okf(scripts_dir, "embed", "--init", "--bundle", str(tmp_path))
    assert first.returncode == 0, first.stderr
    assert first.stdout == (
        "ok - wrote okf-embeddings.yaml (profile local: ollama nomic-embed-text); "
        "pull the model with: ollama pull nomic-embed-text; then run okf.py embed\n"
    )
    assert (tmp_path / "okf-embeddings.yaml").read_text(encoding="utf-8") == DEFAULT_MANIFEST
    (tmp_path / "okf-embeddings.yaml").write_text(FAKE_MANIFEST, encoding="utf-8")
    second = _okf(scripts_dir, "embed", "--init", "--bundle", str(tmp_path))
    assert second.returncode == 0, second.stderr
    assert second.stdout == "ok - okf-embeddings.yaml already exists; unchanged\n"
    assert (tmp_path / "okf-embeddings.yaml").read_text(encoding="utf-8") == FAKE_MANIFEST


def test_embed_command_fake_profile(tmp_path: Path, scripts_dir: Path):
    _write(tmp_path / "okf-embeddings.yaml", FAKE_MANIFEST)
    _write(tmp_path / "a.md", "---\ntype: Guide\ntitle: A\n---\n\nAlpha body.\n")
    _write(tmp_path / "notes" / "raw.md", "no frontmatter\n")
    result = _okf(scripts_dir, "embed", "--bundle", str(tmp_path))
    assert result.returncode == 0, result.stderr
    assert result.stdout == "ok - profile=test rewritten=1 total=1 shard=embeddings/test.okfe.jsonl\n"
    assert result.stderr.startswith("ERROR E_FRONTMATTER_PARSE notes/raw.md:")
    assert [json.loads(line)["id"] for line in (tmp_path / "embeddings" / "test.okfe.jsonl").read_text().splitlines()] == ["a#0"]


def test_embed_command_provider_error(tmp_path: Path, scripts_dir: Path):
    _write(tmp_path / "a.md", "---\ntype: Guide\n---\n\nAlpha body.\n")
    with StubServer([(404, OLLAMA_404)]) as server:
        _write(tmp_path / "okf-embeddings.yaml", DEFAULT_MANIFEST.replace("http://localhost:11434", server.url))
        result = _okf(scripts_dir, "embed", "--bundle", str(tmp_path))
    assert result.returncode == 2
    assert result.stderr.startswith("ERROR E_EMBED_FAILED okf-embeddings.yaml: ollama returned HTTP 404")
    assert not (tmp_path / "embeddings").exists()


def test_embed_command_without_manifest_points_to_init(tmp_path: Path, scripts_dir: Path):
    result = _okf(scripts_dir, "embed", "--bundle", str(tmp_path))
    assert result.returncode == 2
    assert result.stderr == "ERROR E_EMBED_FAILED okf-embeddings.yaml: no okf-embeddings.yaml at the bundle root; run okf.py embed --init\n"
