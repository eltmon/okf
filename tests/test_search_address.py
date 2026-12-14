import json
from pathlib import Path

import search
from okf_common import parse_address

CONCEPT = """---
type: mechanism
title: Kafka capture log
description: How capture writes to Kafka.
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


def make_bundle(tmp_path: Path) -> Path:
    bundle = tmp_path / "bundle"
    (bundle / "capture").mkdir(parents=True)
    (bundle / "capture" / "kafka-capture-log.md").write_text(CONCEPT, encoding="utf-8")
    return bundle


def test_address_prompt_output(tmp_path, capsys):
    bundle = make_bundle(tmp_path)
    assert search.main(["capture/kafka-capture-log#two-layers", "--bundle", str(bundle)]) == 0
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines[0] == "tier: address"
    assert "## capture/kafka-capture-log#two-layers" in lines
    assert "citation: capture/kafka-capture-log.md" in lines
    assert "## Two layers {#two-layers}\n\nThe log has two layers.\n\n### Detail\n\nLayer detail.\n" in out
    assert "Retention sibling text" not in out
    assert not (bundle / ".okf-index").exists()


def test_address_json(tmp_path, capsys):
    bundle = make_bundle(tmp_path)
    assert search.main(["capture/kafka-capture-log#two-layers", "--bundle", str(bundle), "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["tier"] == "address"
    assert len(payload["results"]) == 1
    result = payload["results"][0]
    assert result["section"] == "two-layers"
    assert result["source"] == "address"
    assert result["path"] == "capture/kafka-capture-log.md"
    assert result["title"] == "Kafka capture log"
    assert result["type"] == "mechanism"
    assert result["rank"] == 1
    # OKF-3: tokens are estimated tokens (characters / 4, rounded up), no longer words.
    assert result["tokens"] == (len(result["body"]) + 3) // 4


def test_address_unresolved_exit_2(tmp_path, capsys):
    bundle = make_bundle(tmp_path)
    assert search.main(["capture/kafka-capture-log#missing", "--bundle", str(bundle)]) == 2
    lines = capsys.readouterr().out.splitlines()
    assert lines == [
        "tier: address-unresolved",
        "error: concept capture/kafka-capture-log has no section ID missing",
    ]


def test_hash_query_that_is_not_an_address_searches(tmp_path):
    bundle = make_bundle(tmp_path)
    assert parse_address("C# generics") is None
    payload = search.search(bundle, "C# generics", None, 10, None, "builtin")
    assert payload["tier"] not in {"address", "address-unresolved"}
