"""docs/CLI.md is generated from the okf.py argparse definitions and must not drift."""

import argparse
from pathlib import Path

from okf.cli import build_parsers
from okf.clidoc import render_markdown

CLI_DOC = Path(__file__).resolve().parents[1] / "docs" / "CLI.md"


def test_cli_doc_matches_generated_reference():
    assert CLI_DOC.read_text(encoding="utf-8") == render_markdown(), (
        "docs/CLI.md is stale; run: PYTHONPATH=scripts python3 -m okf.clidoc > docs/CLI.md"
    )


def test_every_command_has_a_section():
    _root, by_name = build_parsers()
    text = render_markdown()
    assert sorted(by_name) == ["commit", "context", "doctor", "embed", "eval", "extract", "init", "lint", "log", "migrate", "open", "publish", "reindex", "review", "source", "sync", "upgrade-bundle", "validate", "verify"]
    for name in by_name:
        assert f"\n## `{name}`\n" in text


def test_doc_states_resolution_and_ignore_rules():
    text = CLI_DOC.read_text(encoding="utf-8")
    assert "## Bundle resolution" in text
    assert "OKF_BUNDLE" in text and ".okf.yml" in text
    assert "## Walk ignore rules" in text
    assert "node_modules" in text and "fnmatch.fnmatchcase" in text


def test_no_help_string_contains_percent():
    root, by_name = build_parsers()
    for parser in [root, *by_name.values()]:
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                continue
            assert "%" not in (action.help or ""), f"{parser.prog} {action.dest}"
        assert "%" not in (parser.description or "")
