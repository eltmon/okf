"""End to end on karpathy_demo: capture, scripted synthesis, reindex, log, validate, lint (PRD OKF-5 WI-12, issue AC 5).

"Scripted synthesis" is this test writing the stub concept the way the ingest
playbook (references/ops/ingest.md) tells an agent to; it is not a command.
"""

import re
import shutil
import subprocess
import sys
from pathlib import Path

from http_stub import GetStubServer

PAGE = (
    b"<html><head><title>LLM wiki notes</title></head><body><nav>Home</nav><article>"
    b"<p>Index files avoid the need for embedding-based RAG infrastructure at this scale.</p>"
    b"<p>Lint finds orphan pages and stale claims.</p></article></body></html>"
)
REAL_QUOTE = '"Index files avoid the need for embedding-based RAG infrastructure at this scale."'
FAKE_QUOTE = '"Embeddings are always required."'
CONCEPT = """---
type: Concept
title: Index files
description: Index files replace embedding retrieval at small scale.
sources:
  - id: llm-wiki-notes
    resource: /references/llm-wiki-notes.md
    title: LLM wiki notes
generated:
  by: claude-code/test
  at: "2026-12-14T00:00:00Z"
status: draft
---

# Index files

The wiki keeps its own index; see [Lifecycle](/llm/lifecycle.md). Index files replace embedding retrieval at small scale.[^llm-wiki-notes]

[^llm-wiki-notes]: {quote}
"""
NEW_PATHS = ("references/llm-wiki-notes.md", "llm/index-files.md")
NEW_SOURCE_CODES = ("L_SOURCE_MUTATED", "L_SOURCE_OUTCOME", "L_QUOTE_NOT_IN_SOURCE", "L_UNSOURCED", "L_LINK_TARGET_MISSING")
INGEST_TEXT = "[LLM wiki notes](/references/llm-wiki-notes.md) → created [Index files](/llm/index-files.md)"


def _okf(scripts_dir: Path, bundle: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), *args, "--bundle", str(bundle)],
        cwd=bundle,
        text=True,
        capture_output=True,
        check=False,
    )


def _all_lines(result: subprocess.CompletedProcess) -> list[str]:
    return (result.stdout + result.stderr).splitlines()


def test_karpathy_ingest_end_to_end(tmp_path: Path, scripts_dir: Path, fixtures_dir: Path) -> None:
    bundle = tmp_path / "karpathy_demo"
    shutil.copytree(fixtures_dir / "karpathy_demo", bundle)

    with GetStubServer({"/llm-wiki-notes.html": (200, "text/html; charset=utf-8", PAGE)}) as server:
        capture = _okf(scripts_dir, bundle, "source", "add", f"{server.url}/llm-wiki-notes.html")
    assert capture.returncode == 0, capture.stdout + capture.stderr
    assert (bundle / "references" / "llm-wiki-notes.md").is_file()
    assert (bundle / "references" / "assets" / "llm-wiki-notes.html").read_bytes() == PAGE

    concept = bundle / "llm" / "index-files.md"
    concept.write_text(CONCEPT.format(quote=REAL_QUOTE), encoding="utf-8")

    reindex = _okf(scripts_dir, bundle, "reindex")
    assert reindex.returncode == 0, reindex.stdout + reindex.stderr
    log = _okf(scripts_dir, bundle, "log", "ingest", INGEST_TEXT)
    assert log.returncode == 0, log.stdout + log.stderr

    validate = _okf(scripts_dir, bundle, "validate")
    assert validate.returncode == 0, validate.stdout + validate.stderr
    assert not [line for line in _all_lines(validate) if line.startswith("ERROR")]

    lint = _okf(scripts_dir, bundle, "lint")
    lines = _all_lines(lint)
    assert not [line for line in lines if line.startswith("ERROR")], lint.stdout + lint.stderr
    assert not [line for line in lines if line.startswith("LINT L_INDEX_STALE ")], lint.stdout
    flagged = [
        line
        for line in lines
        for code in NEW_SOURCE_CODES
        for path in NEW_PATHS
        if line.startswith(f"LINT {code} {path}:")
    ]
    assert flagged == [], lint.stdout

    log_lines = (bundle / "log.md").read_text(encoding="utf-8").splitlines()
    newest = log_lines.index(next(line for line in log_lines if re.match(r"^## \d{4}-\d{2}-\d{2}$", line)))
    day = log_lines[newest + 1 : newest + 3]
    assert day[0] == f"* **Ingest**: {INGEST_TEXT}"
    assert day[1].startswith("* **Capture**: [LLM wiki notes](/references/llm-wiki-notes.md) (ok, ")

    concept.write_text(CONCEPT.format(quote=FAKE_QUOTE), encoding="utf-8")
    fabricated = _okf(scripts_dir, bundle, "lint")
    assert [line for line in fabricated.stdout.splitlines() if line.startswith("LINT L_QUOTE_NOT_IN_SOURCE ")] == [
        'LINT L_QUOTE_NOT_IN_SOURCE llm/index-files.md: footnote [^llm-wiki-notes] quotes text that is not in '
        'references/llm-wiki-notes: "Embeddings are always required."'
    ]
