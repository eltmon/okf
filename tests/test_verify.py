"""okf.verify: splice verified and status into frontmatter text (PRD OKF-6 WI-7)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml

from okf.model import ConceptDocument, concept_from_document
from okf.frontmatter import split_frontmatter
from okf.verify import VerifyError, is_valid_actor, verified_text

UTC = timezone.utc
AT = datetime(2027, 4, 1, tzinfo=UTC)
FIXTURES = Path(__file__).parent / "fixtures" / "v02_full" / "llm"


def _fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def _frontmatter_lines(text: str) -> list[str]:
    lines = text.split("\n")
    closing = lines.index("---", 1)
    return lines[1:closing]


def _parsed(text: str) -> dict:
    return yaml.safe_load("\n".join(_frontmatter_lines(text)))


def _page(frontmatter: str, body: str = "# X\n\nBody.\n") -> str:
    return f"---\n{frontmatter}---\n{body}"


def test_list_form_appends_and_promotes() -> None:
    text, status = verified_text(_fixture("schema-layer.md"), "human:alice", AT)
    parsed = _parsed(text)
    assert parsed["verified"] == [
        {"by": "process:okf-ci", "at": datetime(2026, 10, 2, tzinfo=UTC)},
        {"by": "human:alice", "at": AT},
    ]
    assert (parsed["status"], status) == ("stable", "stable")
    block = (
        "verified:\n  - by: process:okf-ci\n    at: 2026-10-02T00:00:00Z\n"
        "  - by: human:alice\n    at: 2027-04-01T00:00:00Z\n"
    )
    assert block in text
    assert "\nstatus: stable\n" in text


def test_process_actor_keeps_draft() -> None:
    text, status = verified_text(_fixture("schema-layer.md"), "process:x", AT)
    assert (_parsed(text)["status"], status) == ("draft", "draft")
    assert len(_parsed(text)["verified"]) == 2


def test_bare_mapping_round_trip(tmp_path: Path) -> None:
    once, status = verified_text(_fixture("lifecycle.md"), "human:alice", AT)
    assert status == "stable"
    assert [entry["by"] for entry in _parsed(once)["verified"]] == ["human:eltmon", "human:alice"]
    twice, _ = verified_text(once, "human:alice", AT)
    assert [entry["by"] for entry in _parsed(twice)["verified"]] == ["human:eltmon", "human:alice", "human:alice"]
    frontmatter, body = split_frontmatter(once)
    concept = concept_from_document(
        ConceptDocument(path=tmp_path / "llm/lifecycle.md", concept_id="llm/lifecycle", frontmatter=frontmatter, body=body),
        tmp_path,
    )
    assert (concept.trust_tier, len(concept.verified)) == ("human-reviewed", 2)


def test_bytes_outside_the_two_blocks_are_kept() -> None:
    original = _fixture("lifecycle.md")
    text, _ = verified_text(original, "human:alice", AT)
    before, after = _frontmatter_lines(original), _frontmatter_lines(text)

    def outside(lines: list[str]) -> list[str]:
        kept, skipping = [], False
        for line in lines:
            if line.startswith(("verified:", "status:")):
                skipping = True
                continue
            if skipping and line.startswith((" ", "-")):
                continue
            skipping = False
            kept.append(line)
        return kept

    assert outside(after) == outside(before)
    assert "tags: [llm-wiki]" in after and "  at: 2026-09-29T14:05:00Z" in after
    assert text.split("\n---\n", 1)[1] == original.split("\n---\n", 1)[1]


def test_block_is_inserted_before_the_closing_delimiter() -> None:
    original = _page("type: Concept\ndescription: X.\nstatus: draft\n")
    text, status = verified_text(original, "human:bob", AT)
    assert text == _page(
        "type: Concept\ndescription: X.\nstatus: stable\nverified:\n  - by: human:bob\n    at: 2027-04-01T00:00:00Z\n"
    )
    assert status == "stable"


def test_flow_mapping_is_converted() -> None:
    original = _page("type: Concept\nverified: {by: process:ci, at: 2026-01-01T00:00:00Z}\ntitle: T\n")
    text, _ = verified_text(original, "process:ci", AT)
    assert _frontmatter_lines(text) == [
        "type: Concept",
        "verified:",
        "  - by: process:ci",
        "    at: 2026-01-01T00:00:00Z",
        "  - by: process:ci",
        "    at: 2027-04-01T00:00:00Z",
        "title: T",
    ]


def test_deprecated_status_is_kept() -> None:
    text, status = verified_text(_page("type: Concept\nstatus: deprecated\n"), "human:a", AT)
    assert (_parsed(text)["status"], status) == ("deprecated", "deprecated")


def test_absent_status_stays_absent() -> None:
    text, status = verified_text(_page("type: Concept\n"), "human:a", AT)
    assert "status" not in _parsed(text)
    assert status == "stable"


def test_extra_keys_are_re_emitted_and_parse_equal() -> None:
    original = _page(
        "type: Concept\nverified:\n  - by: human:x\n    at: 2026-01-01T00:00:00Z\n    note: \"two words\"\n"
        "    when: '2020-01-01'\n    count: 3\n    flag: 'yes'\n"
    )
    text, _ = verified_text(original, "human:y", AT)
    assert _parsed(text)["verified"][0] == {
        "by": "human:x",
        "at": datetime(2026, 1, 1, tzinfo=UTC),
        "note": "two words",
        "when": "2020-01-01",
        "count": 3,
        "flag": "yes",
    }
    assert '    note: "two words"' in text


def test_microseconds_and_offsets_are_normalised_to_utc_seconds() -> None:
    at = datetime(2027, 4, 1, 2, 0, 0, 999999, tzinfo=timezone.utc).astimezone()
    text, _ = verified_text(_page("type: Concept\n"), "human:a", at)
    assert "    at: 2027-04-01T02:00:00Z" in text


def test_crlf_file_is_written_with_lf() -> None:
    text, _ = verified_text(_page("type: Concept\n").replace("\n", "\r\n"), "human:a", AT)
    assert "\r" not in text


@pytest.mark.parametrize(
    ("actor", "valid"),
    [
        ("human:eltmon", True),
        ("process:okf-ci", True),
        ("claude-code/claude-opus-5-5", True),
        ("codex/gpt-5:high", True),
        ("human:a b", False),
        ("human:", False),
        ("alice", False),
        ("/x", False),
    ],
)
def test_is_valid_actor(actor: str, valid: bool) -> None:
    assert is_valid_actor(actor) is valid


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("# No frontmatter\n", "has no YAML frontmatter"),
        ("---\ntype: Concept\n", "frontmatter has no closing ---"),
        ("---\n- a list\n---\n", "frontmatter must be a mapping"),
        ("---\ntype: Concept\nverified: yes\n---\n", "verified is not a list of {by, at} entries; edit verified by hand"),
    ],
)
def test_unwritable_frontmatter(text: str, message: str) -> None:
    with pytest.raises(VerifyError) as raised:
        verified_text(text, "human:a", AT)
    assert raised.value.message == message


def test_unexpected_change_is_refused() -> None:
    # A duplicate top-level key: the splice replaces the first block, but YAML keeps the last value.
    original = _page("type: Concept\nverified: []\nverified: []\n")
    with pytest.raises(VerifyError) as raised:
        verified_text(original, "human:a", AT)
    assert raised.value.message == "frontmatter changed unexpectedly; edit verified by hand"
