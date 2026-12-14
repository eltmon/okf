"""Tests for okf.readable: HTML readability-lite, PDF via pdftotext, decoding and canonical text (PRD OKF-5 WI-1)."""

from pathlib import Path

import pytest

from okf.frontmatter import serialize_concept, split_frontmatter
from okf.readable import body_digest, canonical_text, classify, decode, html_to_text, read_original

ARTICLE_HTML = (
    '<html><head><title>T</title><meta name="description" content="D"></head>'
    '<body><nav>Menu</nav><article><h2>Heading</h2><p>One  <a href="/x">link</a>\n text.</p>'
    "<script>x()</script><ul><li>A</li><li>B</li></ul></article><footer>F</footer></body></html>"
)


def test_html_article_wins_and_chrome_is_dropped() -> None:
    text, title, description = html_to_text(ARTICLE_HTML)
    assert text == "## Heading\n\nOne link text.\n\n- A\n\n- B\n"
    assert title == "T"
    assert description == "D"


def test_html_main_then_body_fallback() -> None:
    main_html = "<body><p>Outside</p><main><p>Inside main</p></main><article></article></body>"
    assert html_to_text(main_html)[0] == "Inside main\n"
    body_html = "<body><header>Site</header><div>First</div><p>Second<br>line</p><aside>Ad</aside></body>"
    assert html_to_text(body_html)[0] == "First\n\nSecond\nline\n"
    assert html_to_text("<html><body><nav>Only chrome</nav></body></html>") == ("", None, None)


def test_pre_keeps_whitespace() -> None:
    text, _, _ = html_to_text("<body><p>Run   it:</p><pre>a  b\n    c</pre></body>")
    assert text == "Run it:\n\na  b\n    c\n"


def test_entities_decoded() -> None:
    text, title, _ = html_to_text("<title>A &amp; B</title><p>Fish &amp; chips &lt;3</p>")
    assert text == "Fish & chips <3\n"
    assert title == "A & B"


def test_newline_between_inline_tags_is_a_space() -> None:
    assert html_to_text("<p><b>a</b>\n<i>b</i></p>")[0] == "a b\n"
    assert html_to_text("<table><tr><td>x</td>\n<td>y</td></tr></table>")[0] == "x y\n"
    assert html_to_text("<p>a<br>\nb</p><pre>c<br>d</pre>")[0] == "a\nb\n\nc\nd\n"


def test_list_item_prefix_survives_nested_block() -> None:
    assert html_to_text("<ul><li><p>x</p></li><li>y</li></ul><p>z</p>")[0] == "- x\n\n- y\n\nz\n"
    assert html_to_text("<h2></h2><p>after</p>")[0] == "after\n"


def test_og_description_and_head_without_close() -> None:
    html = '<head><title>T</title><meta property="og:description" content="OG"><body><p>Text</p></body>'
    assert html_to_text(html) == ("Text\n", "T", "OG")


def test_canonical_text_round_trips_through_serialize() -> None:
    raw = "\n\n  Body\r\nline\r\n\n"
    canonical = canonical_text(raw)
    assert canonical == "Body\nline\n"
    assert split_frontmatter(serialize_concept({"type": "Source"}, canonical))[1] == canonical
    assert canonical_text("  \n") == ""
    assert split_frontmatter(serialize_concept({"type": "Source"}, ""))[1] == ""
    assert body_digest("") == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


@pytest.mark.parametrize(
    ("data", "media_type", "suffix", "expected"),
    [
        (b"anything", "text/html", None, "html"),
        (b"anything", "application/xhtml+xml; charset=utf-8", None, "html"),
        (b"plain", None, ".htm", "html"),
        (b"<!DOCTYPE html><p>x</p>", None, None, "html"),
        (b"%PDF-1.7 ...", None, None, "pdf"),
        (b"x", "application/pdf", None, "pdf"),
        (b"x", None, ".pdf", "pdf"),
        (b"# Notes", None, ".md", "text"),
        (b"plain text", None, None, "text"),
        (b"<!doctype html><p>x</p>", "text/plain", None, "text"),
        (b"<html>", "application/octet-stream", None, "html"),
        (b"\x00\x01", None, None, "other"),
        (b"\xff\xfe\xfa", None, None, "other"),
    ],
)
def test_classify_table(data: bytes, media_type: str | None, suffix: str | None, expected: str) -> None:
    assert classify(data, media_type, suffix) == expected


def _fake_pdftotext(directory: Path, script: str) -> None:
    executable = directory / "pdftotext"
    executable.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
    executable.chmod(0o755)


def test_pdf_with_fake_pdftotext(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_pdftotext(tmp_path, "printf 'Page one.\\fPage two.'")
    monkeypatch.setenv("PATH", str(tmp_path))
    result = read_original(b"%PDF-1.4 fake", None, None, None)
    assert (result.kind, result.outcome, result.reason) == ("pdf", "ok", None)
    assert result.text == "Page one.\nPage two.\n"
    assert result.asset_ext == ".pdf"


def test_pdf_tool_failure_is_unreadable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_pdftotext(tmp_path, "echo 'Syntax Error: broken' >&2\nexit 3")
    monkeypatch.setenv("PATH", str(tmp_path))
    result = read_original(b"%PDF-1.4 fake", None, None, None)
    assert result.outcome == "unreadable"
    assert result.reason == "pdftotext exited 3: Syntax Error: broken"
    assert result.asset_ext == ".pdf"


def test_pdf_without_pdftotext(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    result = read_original(b"%PDF-1.4 fake", "application/pdf", ".pdf", None)
    assert result.outcome == "unreadable"
    assert result.reason is not None and result.reason.startswith("pdftotext not found")
    assert result.text == ""
    assert result.asset_ext == ".pdf"


def test_charset_from_meta() -> None:
    data = b'<html><head><meta charset="latin-1"></head><body><p>caf\xe9</p></body></html>'
    assert decode(data, None, html=True).count("é") == 1
    result = read_original(data, None, ".html", None)
    assert "café" in result.text
    assert decode("﻿hi".encode("utf-8"), None, html=False) == "hi"
    assert decode(b"caf\xe9", "no-such-codec", html=False) == "caf�"
    assert decode(b"caf\xe9", "latin-1", html=False) == "café"


def test_read_original_outcomes() -> None:
    html = read_original(ARTICLE_HTML.encode("utf-8"), "text/html; charset=utf-8", None, "utf-8")
    assert (html.kind, html.outcome, html.title, html.description, html.asset_ext) == ("html", "ok", "T", "D", ".html")
    silent = read_original(b"<html><body><nav>x</nav></body></html>", "text/html", None, None)
    assert (silent.outcome, silent.reason, silent.text, silent.asset_ext) == ("silent", "no text extracted", "", ".html")
    text = read_original(b"\r\n# Talk notes\r\n\r\nBody\r\n", None, ".md", None)
    assert (text.kind, text.outcome, text.title, text.asset_ext) == ("text", "ok", "Talk notes", None)
    assert text.text == "# Talk notes\n\nBody\n"
    other = read_original(b"\x00\x01", "image/png", None, None)
    assert (other.kind, other.outcome, other.reason, other.asset_ext) == (
        "other",
        "unreadable",
        "unsupported media type image/png",
        ".bin",
    )
    assert read_original(b"\x00", None, None, None).reason == "unsupported media type unknown"
