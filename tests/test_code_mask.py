"""okf.code_mask: which positions of a Markdown body are code, text or unclear (PRD OKF-9 D16)."""

from __future__ import annotations

import pytest

from okf.code_mask import CODE, TEXT, UNCLEAR, CodeMask


def _kinds(body: str) -> list[str]:
    """Classify every `@` in the body, in order."""
    lines = body.split("\n")
    mask = CodeMask(lines)
    assert not mask.broken
    return [mask.at(i, at) for i, line in enumerate(lines) for at, char in enumerate(line) if char == "@"]


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("@\n\n```\n@\n```\n\n@", [TEXT, CODE, TEXT]),
        ("- item @\n\n  ```js\n  @\n  ```\n\n  @", [TEXT, CODE, TEXT]),
        ("- ```\n  @\n  ```\n- @", [CODE, TEXT]),
        ("> ```\n> @\n> ```\n> @", [CODE, TEXT]),
        ("````\n```\n@\n````\n@", [CODE, TEXT]),
        ("```\n~~~\n@\n```\n@", [CODE, TEXT]),
        ("~~~ a`b\n@\n~~~\n@", [CODE, TEXT]),
        ("Text @\n\n    @\n\n@", [TEXT, CODE, TEXT]),
        ("Text\n    still the paragraph @", [TEXT]),
        ("1. Step\n\n   more @\n\n    more @", [TEXT, TEXT]),
        ("- a\n  - b @\n\n    b again @\n- c @", [TEXT, TEXT, TEXT]),
        ("- a\n\n      @", [UNCLEAR]),
        ("`@` @ ``a ` @`` @", [CODE, TEXT, CODE, TEXT]),
        ("run `a\n@ b` then @", [CODE, TEXT]),
        ("a stray ` tick @\n\n@ ` @", [TEXT, TEXT, TEXT]),
        ("\\`@`", [TEXT]),
        ("- a `\n- @ ` @", [UNCLEAR, UNCLEAR]),
        ("| `@` | @ |\n| --- | --- |", [CODE, TEXT]),
        ("<pre>\n@\n</pre>\n\n@", [UNCLEAR, TEXT]),
        ("<code>@</code> @ <!-- @ --> `<pre>` @", [UNCLEAR, TEXT, UNCLEAR, TEXT]),
    ],
)
def test_positions(body: str, expected: list[str]) -> None:
    assert _kinds(body) == expected


@pytest.mark.parametrize("body", ["```\nnever closed", "- ```\n  code\n\nText\n```", "> ```\n> code\n\nText"])
def test_a_fence_that_does_not_close_cleanly_is_broken(body: str) -> None:
    assert CodeMask(body.split("\n")).broken


def test_text_empties_only_fenced_code() -> None:
    assert CodeMask(["a", "```", "# b", "```", "", "    c", "`d`"]).text == ["a", "", "", "", "", "    c", "`d`"]
