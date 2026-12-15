"""references/hosts/*.md: install, context, permission, sandbox and model notes (PRD OKF-9 WI-4, D6, D7)."""

from __future__ import annotations

import json
from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parents[1]
HOSTS = REPO_ROOT / "references" / "hosts"
HARNESSES = ("claude-code", "codex", "pi")
JSON_BLOCK = re.compile(r"^```json\n(.*?)^```$", re.MULTILINE | re.DOTALL)
DOC_LINK = re.compile(r"\]\((?!https?://)([^)#\s]+\.md)(?:#[^)]*)?\)")


def _text(name: str) -> str:
    return (HOSTS / f"{name}.md").read_text(encoding="utf-8")


def test_each_host_note_has_its_sections() -> None:
    extra = {"claude-code": {"Permissions"}, "codex": {"Sandbox"}}
    assert sorted(path.stem for path in HOSTS.glob("*.md")) == sorted([*HARNESSES, "overdeck"])
    for name in (*HARNESSES, "overdeck"):
        headings = set(re.findall(r"^## (.+)$", _text(name), re.MULTILINE))
        assert {"Install", "Automatic context", "Models"} | extra.get(name, set()) <= headings, name


def test_hosts_call_model_a_hint() -> None:
    for name in HARNESSES:
        assert "`--model <model>` is a hint." in _text(name), name


def test_permission_example_is_json() -> None:
    blocks = [json.loads(block) for block in JSON_BLOCK.findall(_text("claude-code"))]
    assert len(blocks) == 2
    rules = [rule for block in blocks for rule in block.get("permissions", {}).get("allow", [])]
    assert rules == ["Bash(python3 /home/you/.claude/skills/okf/scripts/okf.py *)"]
    assert rules[0].count("*") == 1  # an earlier * would match any text, so also other scripts


def test_relative_links_resolve() -> None:
    docs = [REPO_ROOT / "README.md", REPO_ROOT / "docs" / "USAGE.md", *sorted(HOSTS.glob("*.md"))]
    links = [(doc, target) for doc in docs for target in DOC_LINK.findall(doc.read_text(encoding="utf-8"))]
    assert {f"references/hosts/{name}.md" for name in (*HARNESSES, "overdeck")} <= {target for _, target in links}
    missing = [(doc.name, target) for doc, target in links if not (doc.parent / target).is_file()]
    assert missing == []
