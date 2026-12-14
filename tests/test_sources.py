"""Tests for okf.sources: capture into references/, re-add rules, naming and log lines (PRD OKF-5 WI-3)."""

from pathlib import Path

import pytest

from http_stub import GetStubServer
from okf import sources
from okf.frontmatter import split_frontmatter
from okf.readable import body_digest
from okf.sources import SourceArgsError, capture, plan_inputs

PAGE = (
    b"<html><head><title>LLM Wiki</title><meta name='description' content='Notes on wikis.'></head>"
    b"<body><nav>Home</nav><article><p>Good answers can be filed back into the wiki.</p></article></body></html>"
)
HTML = "text/html; charset=utf-8"
D18_KEYS = ["type", "title", "description", "resource", "generated", "captured", "status", "x_visibility"]


@pytest.fixture
def bundle(tmp_path: Path) -> Path:
    root = tmp_path / "kb"
    root.mkdir()
    return root


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sources, "_now", lambda: "2026-12-14T10:00:00Z")


def _spec(raw: str, cwd: Path, **options):
    defaults = {"id": None, "title": None, "description": None, "resource": None}
    return plan_inputs([raw], **{**defaults, **options}, cwd=cwd)[0]


def _capture_url(bundle: Path, url: str):
    return capture(bundle, _spec(url, bundle))


def _read(path: Path):
    return split_frontmatter(path.read_text(encoding="utf-8"))


def _log_lines(bundle: Path) -> list[str]:
    return [line for line in (bundle / "log.md").read_text(encoding="utf-8").split("\n") if line.startswith("* ")]


def test_slug_rules(tmp_path: Path) -> None:
    assert _spec("https://example.com/blog/llm-wiki.html", tmp_path).slug_hint == "llm-wiki"
    assert _spec("https://www.example.com/", tmp_path).slug_hint == "example-com"
    assert _spec("https://x.org/docs/index.html", tmp_path).slug_hint == "docs"
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "index.md").write_text("# Notes\n", encoding="utf-8")
    assert _spec("notes/index.md", tmp_path).slug_hint == "index-source"
    assert sources.slugify("Ünïcode Talk: Part 2!") == "unicode-talk-part-2"
    assert sources.slugify("***") == "source"
    assert len(sources.slugify("a" * 80)) == 60


def test_file_resource_never_absolute(tmp_path: Path) -> None:
    cwd = tmp_path / "work"
    (cwd / "docs").mkdir(parents=True)
    inside = cwd / "docs" / "talk.md"
    inside.write_text("Talk.\n", encoding="utf-8")
    outside = tmp_path / "elsewhere" / "paper.txt"
    outside.parent.mkdir()
    outside.write_text("Paper.\n", encoding="utf-8")
    assert _spec("docs/talk.md", cwd).resource == "docs/talk.md"
    assert _spec(str(inside), cwd).resource == "docs/talk.md"
    assert _spec(str(outside), cwd).resource == "paper.txt"
    assert _spec(str(outside), cwd, resource="papers/paper.txt").resource == "papers/paper.txt"


@pytest.mark.parametrize(
    ("inputs", "options"),
    [
        (["-"], {}),
        (["-", "-"], {"id": "talk"}),
        (["ftp://example.com/file.txt"], {}),
        (["missing.md"], {}),
        (["https://a.example/x", "https://b.example/y"], {"title": "Both"}),
        (["https://a.example/x"], {"id": "Bad_Id"}),
        (["https://a.example/x"], {"id": "index"}),
    ],
)
def test_plan_inputs_rejects_bad_arguments(bundle: Path, inputs: list[str], options: dict) -> None:
    before = sorted(bundle.rglob("*"))
    defaults = {"id": None, "title": None, "description": None, "resource": None}
    with pytest.raises(SourceArgsError):
        plan_inputs(inputs, **{**defaults, **options}, cwd=bundle)
    assert sorted(bundle.rglob("*")) == before


def test_html_capture_writes_source_and_asset(bundle: Path) -> None:
    with GetStubServer({"/blog/llm-wiki.html": (200, HTML, PAGE)}) as server:
        result = _capture_url(bundle, f"{server.url}/blog/llm-wiki.html")
        user_agent = server.requests[0]["headers"]["User-Agent"]
    assert user_agent == sources.USER_AGENT
    assert (result.status, result.outcome, result.path) == ("created", "ok", "references/llm-wiki.md")
    frontmatter, body = _read(bundle / "references" / "llm-wiki.md")
    assert list(frontmatter) == D18_KEYS
    assert body == "Good answers can be filed back into the wiki.\n"
    assert frontmatter["title"] == "LLM Wiki"
    assert frontmatter["description"] == "Notes on wikis."
    assert frontmatter["resource"] == f"{server.url}/blog/llm-wiki.html"
    assert frontmatter["generated"] == {"by": "process:okf-capture", "at": "2026-12-14T10:00:00Z"}
    assert frontmatter["captured"] == {
        "sha256": body_digest(body),
        "outcome": "ok",
        "via": "url",
        "bytes": len(body.encode("utf-8")),
        "asset": "/references/assets/llm-wiki.html",
    }
    assert (frontmatter["status"], frontmatter["x_visibility"]) == ("stable", "private")
    assert (bundle / "references" / "assets" / "llm-wiki.html").read_bytes() == PAGE
    assert _log_lines(bundle) == [f"* **Capture**: [LLM Wiki](/references/llm-wiki.md) (ok, {result.bytes} bytes)"]


def test_unchanged_readd_is_byte_identical(bundle: Path) -> None:
    with GetStubServer({"/llm-wiki.html": (200, HTML, PAGE)}) as server:
        url = f"{server.url}/llm-wiki.html"
        _capture_url(bundle, url)
        source, asset = bundle / "references" / "llm-wiki.md", bundle / "references" / "assets" / "llm-wiki.html"
        before = [(path.read_bytes(), path.stat().st_mtime_ns) for path in (source, asset)]
        result = _capture_url(bundle, url)
    assert result.status == "unchanged"
    assert [(path.read_bytes(), path.stat().st_mtime_ns) for path in (source, asset)] == before
    lines = _log_lines(bundle)
    assert len(lines) == 2
    assert lines[0] == "* **Skipped**: [LLM Wiki](/references/llm-wiki.md) (unchanged)"


def test_changed_content_updates_in_place(bundle: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with GetStubServer({"/llm-wiki.html": (200, HTML, PAGE)}) as server:
        url = f"{server.url}/llm-wiki.html"
        _capture_url(bundle, url)
        server.routes["/llm-wiki.html"] = (200, HTML, PAGE.replace(b"Good answers", b"Better answers"))
        monkeypatch.setattr(sources, "_now", lambda: "2026-12-15T09:00:00Z")
        result = _capture_url(bundle, url)
    assert (result.status, result.outcome, result.path) == ("updated", "ok", "references/llm-wiki.md")
    frontmatter, body = _read(bundle / "references" / "llm-wiki.md")
    assert body.startswith("Better answers")
    assert frontmatter["generated"]["at"] == "2026-12-15T09:00:00Z"
    assert frontmatter["captured"]["sha256"] == body_digest(body)
    assert sorted(path.name for path in (bundle / "references").glob("*.md")) == ["llm-wiki.md"]
    assert _log_lines(bundle)[0].endswith(f"(ok, {result.bytes} bytes, updated)")


def test_hand_edited_body_is_restored_on_readd(bundle: Path) -> None:
    with GetStubServer({"/llm-wiki.html": (200, HTML, PAGE)}) as server:
        url = f"{server.url}/llm-wiki.html"
        _capture_url(bundle, url)
        source = bundle / "references" / "llm-wiki.md"
        original = source.read_bytes()
        source.write_bytes(original + b"An added sentence.\n")
        result = _capture_url(bundle, url)
    assert result.status == "updated"
    assert source.read_bytes() == original


def test_failed_recapture_keeps_ok_capture(bundle: Path) -> None:
    with GetStubServer({"/llm-wiki.html": (200, HTML, PAGE)}) as server:
        url = f"{server.url}/llm-wiki.html"
        _capture_url(bundle, url)
        source, asset = bundle / "references" / "llm-wiki.md", bundle / "references" / "assets" / "llm-wiki.html"
        before = (source.read_bytes(), asset.read_bytes())
        del server.routes["/llm-wiki.html"]
        result = _capture_url(bundle, url)
    assert (result.status, result.outcome, result.reason) == ("kept", "unreadable", "HTTP 404 Not Found")
    assert (source.read_bytes(), asset.read_bytes()) == before
    assert _log_lines(bundle)[0] == (
        "* **Capture**: [LLM Wiki](/references/llm-wiki.md) (unreadable: HTTP 404 Not Found; kept the earlier ok capture)"
    )


def test_nonok_is_retried_not_unchanged(bundle: Path) -> None:
    with GetStubServer({}) as server:
        url = f"{server.url}/gone.html"
        first = _capture_url(bundle, url)
        second = _capture_url(bundle, url)
    assert (first.status, first.outcome) == ("created", "unreadable")
    assert (second.status, second.outcome) == ("updated", "unreadable")
    frontmatter, body = _read(bundle / "references" / "gone.md")
    assert body == ""
    assert frontmatter["captured"]["reason"] == "HTTP 404 Not Found"
    assert frontmatter["captured"]["sha256"] == body_digest("")
    assert frontmatter["description"] == "Not captured (unreadable): HTTP 404 Not Found"
    assert "asset" not in frontmatter["captured"]
    assert _log_lines(bundle)[0] == "* **Capture**: [gone](/references/gone.md) (unreadable: HTTP 404 Not Found)"


def test_recovered_capture_replaces_failed_one(bundle: Path) -> None:
    with GetStubServer({}) as server:
        url = f"{server.url}/page.html"
        _capture_url(bundle, url)
        server.routes["/page.html"] = (200, HTML, PAGE)
        result = _capture_url(bundle, url)
    assert (result.status, result.outcome) == ("updated", "ok")
    frontmatter, _ = _read(bundle / "references" / "page.md")
    assert "reason" not in frontmatter["captured"]
    assert frontmatter["captured"]["asset"] == "/references/assets/page.html"


def test_too_large_is_skipped(bundle: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sources, "MAX_BYTES", 10)
    big = bundle.parent / "big.html"
    big.write_bytes(PAGE)
    result = capture(bundle, _spec(str(big), bundle))
    assert (result.outcome, result.reason) == ("skipped:too-large", "original is over 10 bytes")
    assert not (bundle / "references" / "assets").exists()
    frontmatter, body = _read(bundle / "references" / "big.md")
    assert (body, frontmatter["captured"]["outcome"]) == ("", "skipped:too-large")


def test_markdown_file_gets_no_asset(bundle: Path) -> None:
    talk = bundle.parent / "talk.md"
    talk.write_text("# Talk notes\n\nThe talk said this.\n", encoding="utf-8")
    result = capture(bundle, _spec(str(talk), bundle))
    assert (result.status, result.outcome) == ("created", "ok")
    assert not (bundle / "references" / "assets").exists()
    frontmatter, body = _read(bundle / "references" / "talk.md")
    assert body == "# Talk notes\n\nThe talk said this.\n"
    assert (frontmatter["title"], frontmatter["resource"]) == ("Talk notes", "talk.md")
    assert frontmatter["captured"]["via"] == "file"
    assert "asset" not in frontmatter["captured"]


def test_stdin_capture_without_resource(bundle: Path, tmp_path: Path) -> None:
    stream = tmp_path / "stdin.txt"
    stream.write_bytes(b"Pasted transcript.\n")
    with stream.open("rb") as handle:
        result = capture(bundle, _spec("-", bundle, id="talk"), handle)
    assert result.path == "references/talk.md"
    frontmatter, body = _read(bundle / "references" / "talk.md")
    assert "resource" not in frontmatter
    assert (frontmatter["captured"]["via"], body) == ("stdin", "Pasted transcript.\n")


def test_collision_with_other_resource_gets_suffix(bundle: Path) -> None:
    with GetStubServer({"/a/notes.html": (200, HTML, PAGE), "/b/notes.html": (200, HTML, PAGE)}) as server:
        first = _capture_url(bundle, f"{server.url}/a/notes.html")
        second = _capture_url(bundle, f"{server.url}/b/notes.html")
        again = _capture_url(bundle, f"{server.url}/b/notes.html")
    assert (first.path, second.path) == ("references/notes.md", "references/notes-2.md")
    assert (again.path, again.status) == ("references/notes-2.md", "unchanged")
    assert (bundle / "references" / "assets" / "notes-2.html").exists()


def test_id_naming_another_source_is_an_error(bundle: Path) -> None:
    with GetStubServer({"/a.html": (200, HTML, PAGE), "/b.html": (200, HTML, PAGE)}) as server:
        capture(bundle, _spec(f"{server.url}/a.html", bundle, id="shared"))
        with pytest.raises(SourceArgsError):
            capture(bundle, _spec(f"{server.url}/b.html", bundle, id="shared"))


TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def test_source_template_keys_match_capture() -> None:
    template, _ = _read(TEMPLATES / "source.md")
    written = sources.source_frontmatter(
        title="T", description="D", resource="https://x", at="2026-12-14T10:00:00Z", sha256="0" * 64,
        outcome="ok", via="url", size=1, asset="/references/assets/x.html", reason=None,
    )
    assert list(template) == list(written)
    assert list(template["captured"]) == list(written["captured"])
    assert (template["type"], template["generated"]["by"], template["x_visibility"]) == (
        "Source", "process:okf-capture", "private"
    )


def test_concept_template_is_v02() -> None:
    text = (TEMPLATES / "concept.md").read_text(encoding="utf-8")
    frontmatter, body = split_frontmatter(text)
    assert {"generated", "sources", "status"} <= set(frontmatter)
    assert "timestamp" not in frontmatter
    assert frontmatter["status"] == "draft"
    assert frontmatter["sources"][0]["resource"] == "/references/<source-id>.md"
    assert "# Citations" not in body
    assert '[^<source-id>]: "' in body
