"""okf.py source add: CLI output, exit codes, log lines and git behaviour (PRD OKF-5 WI-4)."""

import json
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from http_stub import GetStubServer
from okf.frontmatter import split_frontmatter

PAGE = b"<html><head><title>LLM Wiki</title></head><body><article><p>Good answers are filed back.</p></article></body></html>"
HTML = "text/html; charset=utf-8"


@pytest.fixture
def bundle(tmp_path: Path) -> Path:
    root = tmp_path / "kb"
    root.mkdir()
    return root


def _source_add(scripts_dir: Path, bundle: Path, *args: str, stdin: str | None = None, cwd: Path | None = None):
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "source", "add", *args, "--bundle", str(bundle)],
        cwd=cwd or bundle,
        input=stdin,
        text=True,
        capture_output=True,
        check=False,
    )


def _log(bundle: Path) -> str:
    return (bundle / "log.md").read_text(encoding="utf-8")


def test_capture_writes_source_and_asset_and_log(scripts_dir: Path, bundle: Path) -> None:
    with GetStubServer({"/llm-wiki.html": (200, HTML, PAGE)}) as server:
        result = _source_add(scripts_dir, bundle, f"{server.url}/llm-wiki.html")
    assert result.returncode == 0, result.stderr
    frontmatter, body = split_frontmatter((bundle / "references" / "llm-wiki.md").read_text(encoding="utf-8"))
    size = len(body.encode("utf-8"))
    assert result.stdout == f"ok - captured references/llm-wiki.md (ok, {size} bytes)\n"
    assert frontmatter["captured"]["outcome"] == "ok"
    assert (bundle / "references" / "assets" / "llm-wiki.html").read_bytes() == PAGE
    assert f"* **Capture**: [LLM Wiki](/references/llm-wiki.md) (ok, {size} bytes)" in _log(bundle)


def test_unchanged_readd_logs_skipped_with_no_new_commit(scripts_dir: Path, bundle: Path, git_run) -> None:
    git = git_run(bundle)
    git("init", "-q")
    with GetStubServer({"/llm-wiki.html": (200, HTML, PAGE)}) as server:
        url = f"{server.url}/llm-wiki.html"
        assert _source_add(scripts_dir, bundle, url).returncode == 0
        git("add", "-A")
        git("commit", "-q", "-m", "capture")
        again = _source_add(scripts_dir, bundle, url)
    assert again.returncode == 0, again.stderr
    assert again.stdout.rstrip("\n").endswith("unchanged; logged Skipped")
    assert git("rev-list", "--count", "HEAD").stdout.strip() == "1"
    assert git("status", "--porcelain").stdout == " M log.md\n"
    added = [
        line[1:]
        for line in git("diff", "--", "log.md").stdout.splitlines()
        if line.startswith("+") and not line.startswith("+++")
    ]
    assert added == ["* **Skipped**: [LLM Wiki](/references/llm-wiki.md) (unchanged)"]


def test_404_records_unreadable_and_a_log_line(scripts_dir: Path, bundle: Path) -> None:
    with GetStubServer({}) as server:
        result = _source_add(scripts_dir, bundle, f"{server.url}/gone.html")
    assert result.returncode == 1
    assert result.stdout.startswith("recorded - references/")
    assert result.stdout == "recorded - references/gone.md (unreadable: HTTP 404 Not Found)\n"
    assert result.stderr == ""
    frontmatter, _ = split_frontmatter((bundle / "references" / "gone.md").read_text(encoding="utf-8"))
    assert frontmatter["captured"]["outcome"] == "unreadable"
    assert frontmatter["captured"]["reason"] == "HTTP 404 Not Found"
    assert "(unreadable: HTTP 404 Not Found)" in _log(bundle)


def test_connection_refused_is_unreadable(scripts_dir: Path, bundle: Path) -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    result = _source_add(scripts_dir, bundle, f"http://127.0.0.1:{port}/page.html", "--json")
    assert result.returncode == 1
    [item] = json.loads(result.stdout)
    assert item["outcome"] == "unreadable"
    assert item["reason"].startswith("network error:")


def test_stdin_requires_id(scripts_dir: Path, bundle: Path) -> None:
    result = _source_add(scripts_dir, bundle, "-", stdin="text")
    assert result.returncode == 2
    assert result.stderr.startswith("ERROR E_SOURCE_FAILED -: ")
    assert result.stdout == ""
    assert list(bundle.iterdir()) == []


def test_stdin_capture(scripts_dir: Path, bundle: Path) -> None:
    result = _source_add(scripts_dir, bundle, "-", "--id", "talk", stdin="# Talk\n\nWhat was said.\n")
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("ok - captured references/talk.md (ok, ")
    frontmatter, body = split_frontmatter((bundle / "references" / "talk.md").read_text(encoding="utf-8"))
    assert frontmatter["captured"]["via"] == "stdin"
    assert "resource" not in frontmatter
    assert body == "# Talk\n\nWhat was said.\n"


def test_json_output_keys(scripts_dir: Path, bundle: Path, tmp_path: Path) -> None:
    first, second = tmp_path / "one.txt", tmp_path / "two.md"
    first.write_text("One.\n", encoding="utf-8")
    second.write_text("Two.\n", encoding="utf-8")
    result = _source_add(scripts_dir, bundle, str(first), str(second), "--json")
    assert result.returncode == 0, result.stderr
    items = json.loads(result.stdout)
    assert [sorted(item) for item in items] == [["bytes", "input", "outcome", "path", "reason", "sha256", "status"]] * 2
    assert [item["path"] for item in items] == ["references/one.md", "references/two.md"]
    assert items[0]["reason"] is None


def test_bad_scheme_writes_nothing(scripts_dir: Path, bundle: Path) -> None:
    result = _source_add(scripts_dir, bundle, "https://example.invalid/a", "ftp://example.invalid/b")
    assert result.returncode == 2
    assert result.stderr.startswith("ERROR E_SOURCE_FAILED ftp://example.invalid/b: unsupported URL scheme ftp")
    assert list(bundle.iterdir()) == []


def test_works_from_vendored_scripts(scripts_dir: Path, tmp_path: Path, git_run, git_env: dict) -> None:
    code = tmp_path / "acme"
    code.mkdir()
    git_run(code)("init", "-q")
    init = subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "init", "--local", "kb"],
        cwd=code,
        env=git_env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert init.returncode == 0, init.stdout + init.stderr
    bundle = code / "kb"
    talk = tmp_path / "talk.md"
    talk.write_text("# Talk\n\nNotes.\n", encoding="utf-8")
    env = {key: value for key, value in git_env.items() if key not in {"PYTHONPATH", "OKF_BUNDLE"}}
    result = subprocess.run(
        [sys.executable, ".okf/scripts/okf.py", "source", "add", str(talk), "--bundle", "."],
        cwd=bundle,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (bundle / "references" / "talk.md").is_file()
