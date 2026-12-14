from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

from okf.frontmatter import split_frontmatter
from okf.model import (
    ConceptDocument,
    SourceRef,
    Stamp,
    concept_from_document,
    legacy_citations,
    to_instant,
    trust_tier,
)

ROOT = Path("/bundle")


def _concept(text: str, concept_id: str = "a"):
    frontmatter, body = split_frontmatter(text)
    document = ConceptDocument(path=ROOT / f"{concept_id}.md", concept_id=concept_id, frontmatter=frontmatter, body=body)
    return concept_from_document(document, ROOT)


def test_timestamp_becomes_generated_at():
    concept = _concept("---\ntype: Module\ntimestamp: 2026-07-07T00:00:00Z\n---\n\nBody.\n")
    assert concept.generated == Stamp(None, "2026-07-07T00:00:00Z")
    assert concept.path == "a.md"


def test_generated_mapping_without_at_falls_back_to_timestamp():
    concept = _concept("---\ngenerated: {by: x}\ntimestamp: 2026-07-07T00:00:00Z\n---\n")
    assert concept.generated == Stamp("x", "2026-07-07T00:00:00Z")


def test_generated_mapping_and_string_forms():
    assert _concept("---\ngenerated: {by: codex/gpt-5, at: 2026-09-29T14:05:00Z}\n---\n").generated == Stamp(
        "codex/gpt-5", "2026-09-29T14:05:00Z"
    )
    assert _concept("---\ngenerated: claude-code\ntimestamp: 2026-07-07\n---\n").generated == Stamp(
        "claude-code", "2026-07-07"
    )
    assert _concept("---\ntype: Guide\n---\n").generated is None


def test_bare_verified_mapping_is_one_stamp_and_human_reviewed():
    concept = _concept("---\nverified: {by: 'human:a', at: 2026-10-01T09:00:00Z}\n---\n")
    assert concept.verified == (Stamp("human:a", "2026-10-01T09:00:00Z"),)
    assert concept.trust_tier == "human-reviewed"


def test_verified_list_of_strings_is_ignored():
    concept = _concept("---\nverified: ['human:a']\n---\n")
    assert concept.verified == ()
    assert concept.trust_tier == "unverified"


def test_verified_list_keeps_mapping_entries():
    concept = _concept("---\nverified: [{by: 'process:okf-ci', at: 2026-10-02T00:00:00Z}, junk]\n---\n")
    assert concept.verified == (Stamp("process:okf-ci", "2026-10-02T00:00:00Z"),)
    assert concept.trust_tier == "machine-confirmed"


def test_sources_forms():
    text = (
        "---\nsources:\n"
        "  - {id: karpathy-gist, resource: /references/karpathy-gist.md, title: Gist, author: Karpathy}\n"
        "  - src/a.py\n"
        "  - {id: no-resource}\n"
        "  - ''\n"
        "---\n\n# Citations\n\n[1] ignored.md\n"
    )
    assert _concept(text).sources == (
        SourceRef("/references/karpathy-gist.md", "karpathy-gist", "Gist", "Karpathy"),
        SourceRef("src/a.py"),
    )
    assert _concept("---\nsources: {resource: https://x}\n---\n").sources == (SourceRef("https://x"),)
    assert _concept("---\nsources: []\n---\n\n# Citations\n\n[1] a.md\n").sources == ()


def test_legacy_citations_fallback():
    text = "---\ntype: Module\n---\n\nBody.\n\n# Citations\n\n[1] [T](https://x)\n[2] src/a.py\n\n## Next\n\n[3] not-a-citation\n"
    assert _concept(text).sources == (
        SourceRef("https://x", "c1", "T", None, True),
        SourceRef("src/a.py", "c2", None, None, True),
    )


def test_legacy_citations_accept_list_markers_and_heading_case():
    body = "## citations\n\n- [1] a.md\n* [2] [B](b.md)\n"
    assert legacy_citations(body) == (
        SourceRef("a.md", "c1", None, None, True),
        SourceRef("b.md", "c2", "B", None, True),
    )


def test_citations_heading_inside_fence_is_ignored():
    body = "```markdown\n# Citations\n\n[1] a.md\n```\n"
    assert legacy_citations(body) == ()
    assert _concept("---\ntype: Guide\n---\n\n" + body).sources == ()


def test_status_default_and_other_fields():
    concept = _concept(
        "---\ntype: Concept\ntitle: T\ndescription: D\ntags: payroll\nresource: https://r\n"
        "stale_after: 2027-03-29T00:00:00Z\ncontested: {claim: c}\n---\n"
    )
    assert concept.status == "stable"
    assert concept.tags == ("payroll",)
    assert (concept.type, concept.title, concept.description, concept.resource) == ("Concept", "T", "D", "https://r")
    assert concept.stale_after == "2027-03-29T00:00:00Z"
    assert concept.contested == ({"claim": "c"},)
    assert _concept("---\nstatus: draft\ntags: [a, b]\ncontested: [{claim: x}, 1]\n---\n").status == "draft"
    assert _concept("---\nstatus: ''\n---\n").status == "stable"
    assert _concept("---\ntags: [a, 2]\n---\n").tags == ("a", "2")
    assert _concept("---\ncontested: [{claim: x}, 1]\n---\n").contested == ({"claim": "x"},)


def test_raw_frontmatter_and_body_are_kept():
    concept = _concept("---\nx_custom: keep\n---\n\nBody.\n")
    assert concept.frontmatter == {"x_custom": "keep"}
    assert concept.body == "Body.\n"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        (datetime(2026, 9, 29, 14, 0, tzinfo=timezone.utc), "2026-09-29T14:00:00Z"),
        (datetime(2026, 9, 29, 14, 0, 0, 500, tzinfo=timezone.utc), "2026-09-29T14:00:00.000500Z"),
        (datetime(2026, 9, 29, 14, 0, tzinfo=timezone(timedelta(hours=2))), "2026-09-29T14:00:00+02:00"),
        (datetime(2026, 9, 29, 14, 0), "2026-09-29T14:00:00"),
        (date(2026, 9, 29), "2026-09-29"),
        ("2026-09-29T14:00:00Z", "2026-09-29T14:00:00Z"),
        (5, "5"),
    ],
)
def test_to_instant(value, expected):
    assert to_instant(value) == expected


def test_to_instant_on_yaml_values():
    loaded = yaml.safe_load(
        "a: 2026-09-29T14:00:00Z\nb: 2026-09-29\nc: 2026-09-29 14:00:00\nd: '2026-09-29T14:00:00Z'\ne: 2026-09-29T16:00:00+02:00\n"
    )
    assert to_instant(loaded["a"]) == "2026-09-29T14:00:00Z"
    assert to_instant(loaded["b"]) == "2026-09-29"
    assert to_instant(loaded["c"]) == "2026-09-29T14:00:00"
    assert to_instant(loaded["d"]) == "2026-09-29T14:00:00Z"
    assert to_instant(loaded["e"]) == "2026-09-29T16:00:00+02:00"


def test_trust_tier_matches_publish_cases():
    assert trust_tier({"verified": [{"by": "process:ci"}, {"by": "human:host"}]}) == "human-reviewed"
    assert trust_tier({"verified": {"by": "process:ci", "at": "x"}}) == "machine-confirmed"
    assert trust_tier({}) == "unverified"
    assert trust_tier({"verified": None}) == "unverified"
    assert trust_tier({"verified": ["human:host"]}) == "unverified"
