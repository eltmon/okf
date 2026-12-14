"""Characterization tests for okf_common (ported from selftest.sh)."""

from pathlib import Path

import okf_common

PAYROLL = """---
type: Module
title: Payroll
description: Payroll rules.
x_custom: keep-me
timestamp: 2026-07-07T00:00:00Z
---

# Payroll

See [overtime](/policies/overtime.md).

```markdown
[ignored](ignored.md)
```
"""


def _payroll(bundle: Path) -> Path:
    concept = bundle / "systems" / "payroll.md"
    concept.parent.mkdir()
    concept.write_text(PAYROLL, encoding="utf-8")
    return concept


def test_round_trip_keeps_custom_keys(tmp_path: Path):
    parsed = okf_common.parse_concept(_payroll(tmp_path), tmp_path)
    assert parsed.concept_id == "systems/payroll"
    serialized = okf_common.serialize_concept(parsed.frontmatter, parsed.body)
    frontmatter, body = okf_common.split_frontmatter(serialized)
    assert frontmatter["x_custom"] == "keep-me"
    assert frontmatter["type"] == "Module"
    assert "# Payroll" in body


def test_hash_ignores_timestamp_change(tmp_path: Path):
    parsed = okf_common.parse_concept(_payroll(tmp_path), tmp_path)
    changed = dict(parsed.frontmatter)
    changed["timestamp"] = "2026-07-08T00:00:00Z"
    assert okf_common.normalized_content_hash(
        parsed.frontmatter, parsed.body
    ) == okf_common.normalized_content_hash(changed, parsed.body)


def test_fenced_links_are_skipped(tmp_path: Path):
    concept = _payroll(tmp_path)
    parsed = okf_common.parse_concept(concept, tmp_path)
    assert okf_common.resolved_concept_links(concept, parsed.body, tmp_path) == ["policies/overtime"]
    assert okf_common.markdown_links("```markdown\n[ignored](other.md)\n```\n") == []
