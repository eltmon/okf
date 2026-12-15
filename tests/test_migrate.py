"""okf.migrate: splice OKF v0.1 fields into v0.2 text (PRD OKF-9 WI-1, D9-D18)."""

from __future__ import annotations

from pathlib import Path
import shutil

import pytest

from okf.frontmatter import split_frontmatter
from okf.migrate import Migration, migrate_page, plan_migration
from okf.model import legacy_citations

SHA = "abcdef123456"
PINNED = {"src/payroll/calc.py", "src/payroll/rates.py"}
STAMP = "timestamp: 2026-07-07T00:00:00Z\n"
GENERATED = "generated:\n  by: unknown/unknown\n  at: 2026-07-07T00:00:00Z\n"
ENTRIES = "# Citations\n\n[1] [Payroll README](https://example.com/payroll)\n[2] src/payroll/calc.py\n"


def _pin(path: str, at: str) -> "str | None":
    return f"repo:{path}@{SHA}" if path in PINNED else None


def _no_pin(path: str, at: str) -> "str | None":
    return None


def _migrate(text: str, *, status: "str | None" = None, pin=_pin, in_bundle=lambda target: False):
    return migrate_page(text, by="unknown/unknown", status=status, pin=pin, in_bundle=in_bundle)


def _page(frontmatter: str, body: str = "# X\n\nBody.\n") -> str:
    return f"---\ntype: Module\n{frontmatter}---\n\n{body}"


def _front(text: str) -> dict:
    return split_frontmatter(text)[0]


def _body(text: str) -> str:
    return split_frontmatter(text)[1]


def _plan(bundle: Path, *selectors: str) -> Migration:
    return plan_migration(bundle, selectors=selectors, by="unknown/unknown", status=None, pin=_pin)


def _apply(bundle: Path, plan: Migration) -> None:
    for change in plan.changes:
        (bundle / change.path).write_text(change.after, encoding="utf-8", newline="\n")


@pytest.mark.parametrize("value", ["2026-07-07T00:00:00Z", "2026-07-07", "2026-07-07T02:00:00+02:00"])
def test_timestamp_becomes_generated(value: str) -> None:
    after, unpinned, problems = _migrate(_page(f"title: X\ntimestamp: {value}\ntags: [a]\n"))
    assert after == _page(f"title: X\n{GENERATED}tags: [a]\n")
    assert (unpinned, problems) == ([], [])


def test_other_frontmatter_bytes_are_kept() -> None:
    before = _page(f"x: [1, 2]   # keep\n{STAMP}y: 'single'\nwhen: 2026-01-01T00:00:00Z\n", f"Text.\n\n{ENTRIES}")
    after, _, problems = _migrate(before)
    assert problems == []
    assert after.startswith("---\ntype: Module\nx: [1, 2]   # keep\nsources:\n")
    assert f"{GENERATED}y: 'single'\nwhen: 2026-01-01T00:00:00Z\n---\n" in after


def test_bad_timestamp_is_reported_and_kept() -> None:
    after, unpinned, problems = _migrate(_page("timestamp: last week\n", f"Text.[1]\n\n{ENTRIES}"))
    assert problems == ["timestamp last week is not an ISO 8601 instant"]
    front = _front(after)
    assert front["timestamp"] == "last week"
    assert "generated" not in front
    assert [source["id"] for source in front["sources"]] == ["c1", "c2"]
    assert unpinned == ["src/payroll/calc.py"]  # no instant, so no commit to pin to
    assert "# Citations" not in after


def test_existing_generated_wins() -> None:
    kept = "generated: {by: a/b, at: 2026-01-01T00:00:00Z}\n"
    after, _, problems = _migrate(_page(f"{kept}{STAMP}title: X\n"))
    assert (after, problems) == (_page(f"{kept}title: X\n"), [])

    before = _page(f"generated: a/b\n{STAMP}")
    after, _, problems = _migrate(before)
    assert after == before
    assert problems == ["has both timestamp and a generated without at; merge them by hand"]


def test_empty_generated_is_reported() -> None:
    before = _page(f"generated:\n{STAMP}")
    after, _, problems = _migrate(before)
    assert after == before
    assert problems == ["has both timestamp and a generated without at; merge them by hand"]


def test_citations_become_sources() -> None:
    body = (
        "Text.\n\n# Citations\n\n"
        "[1] [Payroll README](https://example.com/payroll) section 2\n"
        "[2] https://example.com/rates.\n"
        "[3] `src/payroll/calc.py:1-2` rounding\n"
        "[4] `src/payroll/calc.py:1-2`, `src/payroll/rates.py:9`\n"
        "[5] src/payroll/rates.py holds the\n"
        "    base rate\n"
    )
    after, unpinned, problems = _migrate(_page(STAMP, body))
    assert (unpinned, problems) == ([], [])
    assert _front(after)["sources"] == [
        {"id": "c1", "resource": "https://example.com/payroll", "title": "Payroll README section 2"},
        {"id": "c2", "resource": "https://example.com/rates", "title": "https://example.com/rates."},
        {"id": "c3", "resource": f"repo:src/payroll/calc.py@{SHA}", "title": "src/payroll/calc.py:1-2 rounding"},
        {
            "id": "c4",
            "resource": f"repo:src/payroll/calc.py@{SHA}",
            "title": "src/payroll/calc.py:1-2, src/payroll/rates.py:9",
        },
        {"id": "c4-2", "resource": f"repo:src/payroll/rates.py@{SHA}"},
        {"id": "c5", "resource": f"repo:src/payroll/rates.py@{SHA}", "title": "src/payroll/rates.py holds the base rate"},
    ]
    assert _body(after) == "Text.\n"


def test_ids_match_the_v01_reader(fixtures_dir: Path) -> None:
    text = (fixtures_dir / "v01_minimal" / "systems" / "payroll.md").read_text(encoding="utf-8")
    expected = [ref.id for ref in legacy_citations(_body(text))]
    assert expected == ["c1", "c2"]
    after, _, _ = _migrate(text)
    assert [source["id"] for source in _front(after)["sources"]] == expected


def test_markers_become_footnotes() -> None:
    def converted(prose: str) -> str:
        after, _, problems = _migrate(_page(STAMP, f"{prose}\n\n{ENTRIES}"))
        assert problems == []
        return _body(after)

    one = "[^c1]: [Payroll README](https://example.com/payroll)\n"
    two = "[^c2]: src/payroll/calc.py\n"
    assert converted("A claim.[1]") == f"A claim.[^c1]\n\n{one}"
    assert converted("A claim.[1][2]") == f"A claim.[^c1][^c2]\n\n{one}{two}"
    assert converted("A claim.[1, 2]") == f"A claim.[^c1][^c2]\n\n{one}{two}"
    assert converted("One.[1] Two.[1]") == f"One.[^c1] Two.[^c1]\n\n{one}"
    for prose in (
        "See [text][1].",
        "See [1](https://example.com).",
        r"An escaped \[1] marker.",
        "An unknown [3] marker.",
        "A mixed [1, 3] marker.",
        "Inline `row[1]` and ``[2]`` code.",
        "```\nrow[1] = [2]\n```",
    ):
        assert converted(prose) == f"{prose}\n"


@pytest.mark.parametrize(
    "code",
    [
        "1. Read the first argument:\n\n   ```js\n   const first = process.argv[1];\n   ```",
        "- Read it:\n  ```js\n  const first = process.argv[1];\n  ```",
        "Read it:\n\n    first = argv[1]",
        "````md\n```\nargv[1]\n````",
        "```\n~~~\nargv[1]\n```",
        "Run `first\nargv[1]` now.",
        "1. Build it:\n```sh\nmake\n```\n\n    first = argv[1]",
        "1. Build it:\n```sh\nmake\n```\n    first = argv[1]",
    ],
    ids=["fence-in-item", "fence-under-bullet", "indented", "long-fence", "other-fence-inside", "wrapped-span", "after-fence-under-item", "right-after-fence"],
)
def test_markers_in_every_form_of_code_are_kept(code: str) -> None:
    after, _, problems = _migrate(_page(STAMP, f"{code}\n\nA claim.[1]\n\n{ENTRIES}"))
    assert problems == []
    assert _body(after) == f"{code}\n\nA claim.[^c1]\n\n[^c1]: [Payroll README](https://example.com/payroll)\n"


def test_a_paragraph_in_a_list_item_still_converts() -> None:
    after, _, problems = _migrate(_page(STAMP, f"1. Step one\n\n    More on it.[1]\n\n{ENTRIES}"))
    assert problems == []
    assert "    More on it.[^c1]\n" in after


def test_uncited_entries_get_no_footnote() -> None:
    after, _, _ = _migrate(_page(STAMP, f"No marker here.\n\n{ENTRIES}"))
    assert len(_front(after)["sources"]) == 2
    assert "[^" not in after


def test_text_after_citations_is_kept() -> None:
    after, _, problems = _migrate(_page(STAMP, f"A claim.[1]\n\n{ENTRIES}\n# Notes\n\nMore text.[2]\n"))
    assert problems == []
    assert _body(after) == (
        "A claim.[^c1]\n\n# Notes\n\nMore text.[^c2]\n\n"
        "[^c1]: [Payroll README](https://example.com/payroll)\n[^c2]: src/payroll/calc.py\n"
    )


@pytest.mark.parametrize(
    ("frontmatter", "body", "reason"),
    [
        ("", f"Text.[1]\n\n{ENTRIES}Reviewed by the team.\n", "not a numbered entry: Reviewed by the team."),
        ("", f"Text.[1]\n\n{ENTRIES}[1] again\n", "lists [1] twice"),
        ("sources: []\n", f"Text.[1]\n\n{ENTRIES}", "has both sources and # Citations"),
        ("", f"Text.[1]\n\n{ENTRIES}\n## Citations\n\n[1] other\n", "more than one # Citations section"),
        ("", f"- Step\n\n      argv[1]\n\n{ENTRIES}", "has [1] where it may be code: argv[1]"),
        ("", f"For example:\n>     row[1]\n\n{ENTRIES}", "has [1] where it may be code: >     row[1]"),
        ("", f"Text.[1]\n\n```\ncode\n\n{ENTRIES}", "a code fence that does not close cleanly"),
        ("", f"Text.[^c1]\n\n{ENTRIES}\n# Notes\n\n[^c1]: note\n", "already uses [^c<n>] footnotes"),
    ],
    ids=["prose-line", "repeated-number", "sources-present", "second-section", "unclear-code", "code-in-quote", "open-fence", "footnote-present"],
)
def test_unconvertible_sections_are_kept(frontmatter: str, body: str, reason: str) -> None:
    before = _page(frontmatter, body)
    after, unpinned, problems = _migrate(before)
    assert (after, unpinned) == (before, [])
    assert len(problems) == 1
    assert reason in problems[0]

    # The timestamp of such a page still converts; the body stays as it is.
    after, _, problems = _migrate(_page(f"{frontmatter}{STAMP}", body))
    assert after == _page(f"{frontmatter}{GENERATED}", body)
    assert len(problems) == 1


def test_unpinned_path_stays_plain() -> None:
    body = "Text.\n\n# Citations\n\n[1] `src/payroll/calc.py:1-2` rounding\n"
    after, unpinned, problems = _migrate(_page(STAMP, body), pin=_no_pin)
    assert _front(after)["sources"] == [
        {"id": "c1", "resource": "src/payroll/calc.py", "title": "src/payroll/calc.py:1-2 rounding"}
    ]
    assert (unpinned, problems) == (["src/payroll/calc.py"], [])


def test_status_is_added_only_when_asked() -> None:
    assert "status" not in _front(_migrate(_page(STAMP))[0])
    assert _front(_migrate(_page(STAMP), status="draft")[0])["status"] == "draft"
    after, _, _ = _migrate(_page(f"status: deprecated\n{STAMP}"), status="draft")
    assert after == _page(f"status: deprecated\n{GENERATED}")


def test_plan_selects_directories_and_skips_sources(tmp_path: Path) -> None:
    (tmp_path / "index.md").write_text("# Index\n", encoding="utf-8")
    for name, page_type in (("a/x", "Module"), ("ab/y", "Module"), ("references/s", "Source")):
        path = tmp_path / f"{name}.md"
        path.parent.mkdir(parents=True)
        path.write_text(f"---\ntype: {page_type}\n{STAMP}---\n\nText.\n", encoding="utf-8")

    plan = _plan(tmp_path, "a")
    assert [change.path for change in plan.changes] == ["a/x.md"]
    assert (plan.pages, plan.problems) == (1, ())
    assert [change.path for change in _plan(tmp_path).changes] == ["a/x.md", "ab/y.md", "index.md"]


def test_plan_sets_okf_version(tmp_path: Path) -> None:
    index = tmp_path / "index.md"

    def planned(text: str) -> list[str]:
        index.write_text(text, encoding="utf-8")
        plan = _plan(tmp_path)
        assert (plan.pages, plan.problems) == (0, ())
        return [change.after for change in plan.changes]

    assert planned("# Index\n") == ['---\nokf_version: "0.2"\n---\n\n# Index\n']
    assert planned('---\nokf_version: "0.1"\nx: 1  # keep\n---\n\n# Index\n') == [
        '---\nokf_version: "0.2"\nx: 1  # keep\n---\n\n# Index\n'
    ]
    assert planned('---\nokf_version: "0.2"\n---\n\n# Index\n') == []

    for front, reason in (('"okf_version": "0.1"', "by hand"), ("{a: 1}", "does not parse"), ("a: [", "does not parse")):
        index.write_text(f"---\n{front}\n---\n\n# Index\n", encoding="utf-8")
        plan = _plan(tmp_path)
        assert plan.changes == ()
        assert len(plan.problems) == 1
        assert plan.problems[0].startswith("index.md: ") and reason in plan.problems[0]

    index.unlink()
    plan = _plan(tmp_path)
    assert plan.changes == ()
    assert len(plan.problems) == 1
    assert plan.problems[0].startswith("index.md: has no root index.md")


def test_a_quoted_timestamp_key_is_one_pages_problem(tmp_path: Path) -> None:
    (tmp_path / "index.md").write_text('---\nokf_version: "0.2"\n---\n', encoding="utf-8")
    (tmp_path / "bad.md").write_text(_page('"timestamp": 2026-07-07T00:00:00Z\n'), encoding="utf-8")
    (tmp_path / "good.md").write_text(_page(STAMP), encoding="utf-8")
    plan = _plan(tmp_path)
    assert [change.path for change in plan.changes] == ["good.md"]
    assert plan.problems == ("bad.md: timestamp is not a plain top-level key; convert this page by hand",)


def test_second_run_changes_nothing(tmp_path: Path, fixtures_dir: Path) -> None:
    bundle = tmp_path / "bundle"
    shutil.copytree(fixtures_dir / "v01_minimal", bundle)
    first = _plan(bundle)
    assert [change.path for change in first.changes] == ["policies/overtime.md", "systems/payroll.md", "index.md"]
    _apply(bundle, first)
    second = _plan(bundle)
    assert (second.changes, second.pages, second.problems) == ((), 0, ())
