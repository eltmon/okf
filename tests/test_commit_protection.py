"""okf.commit: write_mode and GitHub branch protection detection (PRD OKF-6 WI-9)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from okf.commit import Protection, branch_protection, github_repo, protection_advice, write_mode
from okf.config import BundleConfig

BUNDLE = Path("/kb")
ORIGIN = ("git", "-C", "/kb", "remote", "get-url", "origin")
HEAD_REF = ("git", "-C", "/kb", "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
REPO_VIEW = ("gh", "repo", "view", "o/r", "--json", "defaultBranchRef", "--jq", ".defaultBranchRef.name")
BRANCHES = ("gh", "api", "repos/o/r/branches/main", "--jq", ".protected")
RULES = ("gh", "api", "repos/o/r/rules/branches/main", "--jq", '[.[].type] | join(",")')


class FakeProbes:
    """Answers `run` from a dict keyed by tuple(argv); fails the test on any other call."""

    def __init__(self, answers: dict[tuple[str, ...], tuple[int, str] | None], tools: tuple[str, ...] = ("git", "gh")):
        self.answers = answers
        self.tools = tools
        self.calls: list[tuple[str, ...]] = []

    def which(self, name: str) -> str | None:
        return f"/usr/bin/{name}" if name in self.tools else None

    def run(self, argv: list[str], cwd: Path | None = None) -> tuple[int, str] | None:
        key = tuple(argv)
        self.calls.append(key)
        if key not in self.answers:
            pytest.fail(f"unexpected call: {argv}")
        return self.answers[key]


GITHUB = {ORIGIN: (0, "git@github.com:o/r.git\n"), HEAD_REF: (0, "origin/main\n")}


def _protection(answers: dict, tools: tuple[str, ...] = ("git", "gh")) -> Protection:
    return branch_protection(BUNDLE, FakeProbes(answers, tools))


def test_protected_branch() -> None:
    assert _protection({**GITHUB, BRANCHES: (0, "true\n")}) == Protection("main", True, "main has branch protection")


def test_unprotected_branch_without_rules() -> None:
    protection = _protection({**GITHUB, BRANCHES: (0, "false\n"), RULES: (0, "non_fast_forward\n")})
    assert (protection.default_branch, protection.protected) == ("main", False)


@pytest.mark.parametrize("rules", ["pull_request\n", "deletion,required_status_checks\n", "update\n"])
def test_rulesets_can_protect(rules: str) -> None:
    protection = _protection({**GITHUB, BRANCHES: (0, "false\n"), RULES: (0, rules)})
    assert protection.protected is True
    assert protection.detail.startswith("main has repository rules (")


def test_rules_failure_leaves_false() -> None:
    assert _protection({**GITHUB, BRANCHES: (0, "false\n"), RULES: (1, "HTTP 404\n")}).protected is False
    assert _protection({**GITHUB, BRANCHES: (0, "false\n"), RULES: None}).protected is False


def test_default_branch_from_gh_repo_view() -> None:
    answers = {ORIGIN: (0, "https://github.com/o/r\n"), HEAD_REF: (128, ""), REPO_VIEW: (0, "main\n"), BRANCHES: (0, "true\n")}
    assert _protection(answers).default_branch == "main"


@pytest.mark.parametrize(
    ("answers", "tools", "expected"),
    [
        ({}, ("gh",), Protection(None, None, "git is not on PATH")),
        ({ORIGIN: (2, "")}, ("git", "gh"), Protection(None, None, "no origin remote")),
        ({ORIGIN: (0, "git@gitlab.com:o/r.git\n")}, ("git", "gh"), Protection(None, None, "origin is not a GitHub repository")),
        ({**GITHUB, HEAD_REF: (128, "")}, ("git",), Protection(None, None, "default branch unknown")),
        ({**GITHUB, HEAD_REF: (128, ""), REPO_VIEW: (1, "")}, ("git", "gh"), Protection(None, None, "default branch unknown")),
        (GITHUB, ("git",), Protection("main", None, "gh is not on PATH")),
        ({**GITHUB, BRANCHES: (1, "HTTP 403\n")}, ("git", "gh"), Protection("main", None, "gh api failed")),
        ({**GITHUB, BRANCHES: (0, "null\n")}, ("git", "gh"), Protection("main", None, "gh api failed")),
        ({**GITHUB, BRANCHES: None}, ("git", "gh"), Protection("main", None, "gh api failed")),
    ],
)
def test_unknown_paths(answers: dict, tools: tuple[str, ...], expected: Protection) -> None:
    assert _protection(answers, tools) == expected


@pytest.mark.parametrize(
    ("url", "repo"),
    [
        ("https://github.com/o/r.git", "o/r"),
        ("https://github.com/o/r/", "o/r"),
        ("git@github.com:o/r.git", "o/r"),
        ("ssh://git@github.com/o/r.git", "o/r"),
        ("https://gitlab.com/o/r.git", None),
        ("https://github.com/o", None),
    ],
)
def test_github_repo(url: str, repo: str | None) -> None:
    assert github_repo(url) == repo


def _config(data: dict[str, Any]) -> BundleConfig:
    return BundleConfig(path=None, data=data, ignore=(), errors=())


def test_write_mode() -> None:
    assert write_mode(_config({})) == ("direct", None)
    assert write_mode(_config({"write_mode": "branch"})) == ("branch", None)
    assert write_mode(_config({"write_mode": "pr"})) == ("pr", None)
    assert write_mode(_config({"write_mode": "merge"})) == ("merge", "write_mode must be one of direct, branch, pr")


def test_protection_advice() -> None:
    protected = Protection("main", True, "main has branch protection")
    assert protection_advice("direct", protected) == (
        "write_mode is direct but main is protected; set write_mode: branch or pr in .okf/config.yml"
    )
    assert protection_advice("pr", protected) is None
    assert protection_advice("direct", Protection("main", None, "gh is not on PATH")) is None
    assert protection_advice("direct", Protection("main", False, "main is not protected")) is None
