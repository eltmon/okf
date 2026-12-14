from pathlib import Path

import pytest

from okf_common import body_sections, parse_heading_text, section_text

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


@pytest.mark.parametrize("name", ["okf_common.py", "validate.py", "reindex.py", "diff_lint.py"])
def test_vendored_scripts_match(name):
    source = (REPO_ROOT / "scripts" / name).read_bytes()
    vendored = (REPO_ROOT / "templates" / "repo" / ".okf" / "scripts" / name).read_bytes()
    assert source == vendored, f"templates/repo/.okf/scripts/{name} differs from scripts/{name}"
