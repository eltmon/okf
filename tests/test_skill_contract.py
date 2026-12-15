"""SKILL.md is the portable contract: frontmatter, size, and a command table that resolves (PRD OKF-9 WI-5, WI-6)."""

from pathlib import Path
import re

import pytest
import yaml

from okf.cli import build_parsers
from okf.usagedoc import SKILL, USAGE, parse_verbs, updated_usage

REPO_ROOT = Path(__file__).resolve().parents[1]
BODY_LIMIT = 150
HELPERS = {"commit", "log", "reindex"}  # named in the sentence under the table
NAMED_FILE = re.compile(r"(?:references|docs|templates)/[A-Za-z0-9_./-]+\.md")


def _split() -> tuple[dict, str]:
    _, frontmatter, body = SKILL.read_text(encoding="utf-8").split("---\n", 2)
    return yaml.safe_load(frontmatter), body


def unresolved(text: str, commands: set[str], ops: Path) -> list[str]:
    """Return the table verbs whose CLI subcommand or playbook file does not exist."""
    problems = []
    for verb in parse_verbs(text):
        if verb.kind in ("CLI", "both") and verb.name not in commands:
            problems.append(f"{verb.name}: no okf.py subcommand")
        if verb.kind in ("playbook", "both") and not (ops / f"{verb.name}.md").is_file():
            problems.append(f"{verb.name}: no playbook")
    return problems


def test_frontmatter_has_only_name_and_description():
    frontmatter, _ = _split()
    assert list(frontmatter) == ["name", "description"]
    assert frontmatter["name"] == "okf"
    assert 0 < len(frontmatter["description"]) <= 1024


def test_body_is_at_most_150_lines():
    _, body = _split()
    assert len(body.splitlines()) <= BODY_LIMIT


def test_every_verb_resolves():
    commands = set(build_parsers()[1])
    ops = REPO_ROOT / "references" / "ops"
    text = SKILL.read_text(encoding="utf-8")
    assert unresolved(text, commands, ops) == []
    assert unresolved(text, commands - {"extract"}, ops) == ["extract: no okf.py subcommand"]
    assert "convert: no playbook" in unresolved(text, commands, REPO_ROOT / "references")


def test_table_and_cli_and_playbooks_cover_each_other():
    verbs = {verb.name: verb.kind for verb in parse_verbs(SKILL.read_text(encoding="utf-8"))}
    commands = set(build_parsers()[1])
    assert {name for name, kind in verbs.items() if kind != "playbook"} == commands - HELPERS
    playbooks = {path.stem for path in (REPO_ROOT / "references" / "ops").glob("*.md")}
    assert {name for name, kind in verbs.items() if kind != "CLI"} == playbooks
    body = _split()[1]
    for name in HELPERS:
        assert f"`okf.py {name}" in body


def test_every_file_skill_md_names_exists():
    named = {name for name in NAMED_FILE.findall(SKILL.read_text(encoding="utf-8")) if "<" not in name}
    assert named
    assert sorted(name for name in named if not (REPO_ROOT / name).is_file()) == []


@pytest.mark.parametrize("row", ["| `/okf x` | script | Does x. |", "| /okf x | CLI | Does x. |", "| `/okf x` | CLI |"])
def test_bad_rows_are_refused(row: str):
    with pytest.raises(ValueError, match="bad command row"):
        parse_verbs(f"| Command | Kind | What it does |\n| --- | --- | --- |\n{row}\n")


def test_usage_table_matches_skill():
    usage = USAGE.read_text(encoding="utf-8")
    assert usage == updated_usage(usage, SKILL.read_text(encoding="utf-8")), (
        "docs/USAGE.md is stale; run: PYTHONPATH=scripts python3 -m okf.usagedoc"
    )
