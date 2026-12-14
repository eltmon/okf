from pathlib import Path

import pytest

from okf_common import (
    InboundDocument,
    body_sections,
    load_inbound,
    parse_address,
    parse_heading_text,
    resolve_address,
    section_text,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Two layers {#two-layers}", ("Two layers", "two-layers", None)),
        ("T {#x} ##", ("T", "x", None)),
        ("T ## {#x}", ("T", "x", None)),
        ("T {#Bad_ID}", ("T {#Bad_ID}", None, "Bad_ID")),
        ("T {#fn-x}", ("T {#fn-x}", None, "fn-x")),
        ("T {#}", ("T {#}", None, "")),
        ("T \\{#x\\}", ("T \\{#x\\}", None, None)),
        ("{#x}", ("", "x", None)),
        ("C#", ("C#", None, None)),
    ],
)
def test_parse_heading_text(raw, expected):
    assert parse_heading_text(raw) == expected


def test_body_sections_skips_fences_and_quotes():
    body = "\n".join(
        [
            "Intro.",
            "```",
            "## In backticks {#a}",
            "```",
            "~~~~",
            "## In tildes {#b}",
            "~~~",
            "## Still in tildes {#c}",
            "~~~~~",
            "> ## Quoted {#q}",
            "    ## Indented four {#i}",
            "   ## Three spaces {#t}",
            "Text.",
        ]
    )
    sections = body_sections(body)
    assert [(s.text, s.section_id, s.line) for s in sections] == [("Three spaces", "t", 12)]


def test_section_ranges():
    body = "\n".join(
        [
            "# A",  # 1
            "text a",  # 2
            "## B {#b}",  # 3
            "text b",  # 4
            "### C",  # 5
            "text c",  # 6
            "",  # 7
            "## D",  # 8
            "text d",  # 9
            "",  # 10
            "",  # 11
        ]
    )
    sections = {s.text: s for s in body_sections(body)}
    assert [(s.level, s.line, s.end_line) for s in body_sections(body)] == [
        (1, 1, 9),
        (2, 3, 6),
        (3, 5, 6),
        (2, 8, 9),
    ]
    assert sections["B"].section_id == "b"
    assert sections["C"].section_id is None
    lines = body.split("\n")
    for section in sections.values():
        assert lines[section.end_line - 1].strip()


def test_section_text():
    body = "# A\n\n## B {#b}\nline one\n\nline two\n\n\n## C\nother\n"
    section = next(s for s in body_sections(body) if s.section_id == "b")
    assert section_text(body, section) == "## B {#b}\nline one\n\nline two\n"


def test_parse_address():
    assert parse_address("a/b") == ("a/b", None)
    assert parse_address("a/b#two-layers") == ("a/b", "two-layers")
    for address in ["", "/a/b#x", "a/b.md#x", "a//b", "a/../b", ".hidden/x", "a/b#", "a/b#Two", "a/b#0", "a b#x"]:
        assert parse_address(address) is None, address


def write_concept(root: Path, concept_id: str, body: str, frontmatter: str = "title: T\n") -> None:
    path = root / f"{concept_id}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{frontmatter}---\n\n{body}", encoding="utf-8")


def test_resolve_address_statuses(tmp_path):
    write_concept(tmp_path, "topic/x", "# X\n\n## Two layers {#two-layers}\ntext\n")
    write_concept(tmp_path, "index", "# Index\n")
    write_concept(tmp_path, "topic/log", "# Log\n")
    (tmp_path / "broken.md").write_text("no frontmatter\n", encoding="utf-8")
    (tmp_path / "bad-yaml.md").write_text("---\ntitle: [unclosed\n---\n", encoding="utf-8")
    (tmp_path / "bad-bytes.md").write_bytes(b"---\ntitle: \xff\n---\n")

    def check(address, status, reason):
        result = resolve_address(tmp_path, address)
        assert (result.status, result.reason) == (status, reason), address
        return result

    check("a/b#", "malformed", "the address is malformed; use concept-id or concept-id#section-id")
    check("topic/missing", "concept-missing", "concept topic/missing does not exist")
    check("index", "concept-missing", "concept index does not exist")
    check("topic/log#x", "concept-missing", "concept topic/log does not exist")
    check("broken", "concept-missing", "concept broken does not parse")
    check("bad-yaml", "concept-missing", "concept bad-yaml does not parse")
    check("bad-bytes", "concept-missing", "concept bad-bytes does not parse")
    whole = check("topic/x", "ok", "")
    assert whole.concept is not None and whole.section is None
    check("topic/x#nope", "section-missing", "concept topic/x has no section ID nope")
    found = check("topic/x#two-layers", "ok", "")
    assert found.section is not None and found.section.text == "Two layers"


def test_resolve_address_hint(tmp_path):
    write_concept(tmp_path, "x", "# X\n\n## Two layers\ntext\n")
    result = resolve_address(tmp_path, "x#two-layers")
    assert result.status == "section-missing"
    assert result.reason == 'concept x has no section ID two-layers; heading "Two layers" could take {#two-layers}'


def test_resolve_address_duplicate_takes_first(tmp_path):
    write_concept(tmp_path, "x", "## First {#dup}\none\n\n## Second {#dup}\ntwo\n")
    result = resolve_address(tmp_path, "x#dup")
    assert result.status == "ok"
    assert result.section is not None and (result.section.text, result.section.line) == ("First", 1)


def write_inbound(root: Path, text: str) -> None:
    path = root / "references" / "inbound.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_load_inbound_absent(tmp_path):
    assert load_inbound(tmp_path) == ((), [])


def test_load_inbound_valid(tmp_path):
    write_inbound(
        tmp_path,
        'okf_inbound_version: "0.1"\n'
        "documents:\n"
        "  - title: Q3 platform roadmap deck\n"
        "    url: https://example.com/deck/q3\n"
        "    visibility: public\n"
        "    cites: [capture/kafka-capture-log#two-layers, capture/kafka-capture-log]\n"
        "  - title: Ticket\n"
        "    cites: [a/b]\n",
    )
    assert load_inbound(tmp_path) == (
        (
            InboundDocument(
                "Q3 platform roadmap deck",
                "https://example.com/deck/q3",
                "public",
                ("capture/kafka-capture-log#two-layers", "capture/kafka-capture-log"),
            ),
            InboundDocument("Ticket", "", "private", ("a/b",)),
        ),
        [],
    )


VERSION = 'okf_inbound_version: "0.1"\n'


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("key: [unclosed\n", "does not parse as YAML"),
        ("- a\n", "top level must be a mapping"),
        (VERSION + "documents: []\nextra: 1\n", "unknown key extra"),
        ("okf_inbound_version: 0.1\ndocuments: []\n", 'okf_inbound_version must be the string "0.1"'),
        ("documents: []\n", 'okf_inbound_version must be the string "0.1"'),
        (VERSION + "documents: {}\n", "documents must be a list"),
        (VERSION, "documents must be a list"),
        (VERSION + "documents: [x]\n", "documents[0] must be a mapping"),
        (VERSION + "documents:\n  - {title: T, cites: [a], other: 1}\n", "documents[0] has unknown key other"),
        (VERSION + "documents:\n  - {title: '', cites: [a]}\n", "documents[0].title must be a non-empty string"),
        (VERSION + "documents:\n  - {title: T, url: 3, cites: [a]}\n", "documents[0].url must be a string"),
        (
            VERSION + "documents:\n  - {title: T, visibility: team, cites: [a]}\n",
            "documents[0].visibility must be public or private",
        ),
        (VERSION + "documents:\n  - {title: T, cites: []}\n", "documents[0].cites must be a non-empty list of strings"),
        (VERSION + "documents:\n  - {title: T, cites: [1]}\n", "documents[0].cites must be a non-empty list of strings"),
    ],
)
def test_load_inbound_errors(tmp_path, text, error):
    write_inbound(tmp_path, text)
    assert load_inbound(tmp_path) == ((), [error])


def test_load_inbound_bad_bytes(tmp_path):
    path = tmp_path / "references" / "inbound.yaml"
    path.parent.mkdir()
    path.write_bytes(b"title: \xff\n")
    assert load_inbound(tmp_path) == ((), ["does not parse as YAML"])


def test_load_inbound_error_order(tmp_path):
    write_inbound(
        tmp_path,
        "zeta: 1\nalpha: 2\ndocuments:\n  - {b: 1, a: 2, title: T, cites: [x]}\n  - {cites: [x]}\n",
    )
    assert load_inbound(tmp_path) == (
        (),
        [
            "unknown key alpha",
            "unknown key zeta",
            'okf_inbound_version must be the string "0.1"',
            "documents[0] has unknown key a",
            "documents[0] has unknown key b",
            "documents[1].title must be a non-empty string",
        ],
    )


# okf_common.py and reindex.py are shims over the scripts/okf package since OKF-1, and the
# template does not vendor that package yet, so its copies stay full single-file scripts.
# OKF-4 (eltmon/okf#4) vendors the package and restores them to this list.
@pytest.mark.parametrize("name", ["validate.py", "diff_lint.py"])
def test_vendored_scripts_match(name):
    source = (REPO_ROOT / "scripts" / name).read_bytes()
    vendored = (REPO_ROOT / "templates" / "repo" / ".okf" / "scripts" / name).read_bytes()
    assert source == vendored, f"templates/repo/.okf/scripts/{name} differs from scripts/{name}"
