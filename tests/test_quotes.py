"""Tests for okf.quotes: quoted footnote parsing and quote matching (PRD OKF-5 WI-2, D11)."""

from okf.quotes import FootnoteQuote, footnote_quotes, normalize_ws, quote_in

BODY = "can be filed back into the wiki"


def test_straight_and_curly_quotes() -> None:
    body = 'Claim.[^a] Other.[^b]\n\n[^a]: "Good answers can be filed back."\n[^b]: “Curly quoted words.”\n'
    assert footnote_quotes(body) == [
        FootnoteQuote("a", "Good answers can be filed back."),
        FootnoteQuote("b", "Curly quoted words."),
    ]


def test_text_after_closing_quote_is_ignored() -> None:
    assert footnote_quotes('[^src]: "Exact words." (p. 3)\n') == [FootnoteQuote("src", "Exact words.")]


def test_inner_quote_last_closing_quote_wins() -> None:
    assert footnote_quotes('[^a]: "He said "yes" twice"\n') == [FootnoteQuote("a", 'He said "yes" twice')]


def test_unquoted_empty_and_unclosed_footnotes_yield_nothing() -> None:
    body = '[^a]: See the gist.\n[^b]: ""\n[^c]: "never closed\n[^d]:\n'
    assert footnote_quotes(body) == []


def test_footnote_in_fenced_code_is_ignored() -> None:
    body = '```markdown\n[^a]: "Inside a fence."\n```\n\n~~~\n[^b]: "Tilde fence."\n~~~\n'
    assert footnote_quotes(body) == []


def test_continuation_lines_are_not_read() -> None:
    body = '[^a]: "First line."\n    "continuation line"\n'
    assert footnote_quotes(body) == [FootnoteQuote("a", "First line.")]


def test_quote_in_normalises_whitespace_only() -> None:
    assert normalize_ws("  a\t b\n\fc  ") == "a b c"
    assert quote_in("filed  back\ninto", BODY) is True
    assert quote_in("Filed back", BODY) is False
    assert quote_in("filed back, into", BODY) is False
