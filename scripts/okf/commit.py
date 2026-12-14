"""okf write modes: one commit per write op with an Okf-Op trailer, and branch protection (PRD OKF-6 D5, D7).

`write_mode` reads `.okf/config.yml` `write_mode` (`direct`, `branch` or `pr`;
absent means `direct`). `branch_protection` asks GitHub, through `gh`, whether
the bundle's default branch blocks direct pushes; it answers unknown (`None`)
whenever it cannot tell, and an unknown never blocks a commit.

Probes are any object with `which(name)` and `run(argv, cwd=None)`, such as
`okf.doctor.SystemProbes`; this module does not import `okf.doctor`, which
imports it.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

from okf.code_evidence import Probes
from okf.config import CONFIG_PATH, BundleConfig

WRITE_MODES = ("direct", "branch", "pr")
DEFAULT_WRITE_MODE = "direct"
WRITE_MODE_ERROR = "write_mode must be one of direct, branch, pr"
PROTECTING_RULES = ("pull_request", "required_status_checks", "update")
GITHUB_URLS = (
    re.compile(r"^https://github\.com/(?P<owner>[^/\s]+)/(?P<repo>[^/\s]+?)(?:\.git)?/?$", re.IGNORECASE),
    re.compile(r"^git@github\.com:(?P<owner>[^/\s]+)/(?P<repo>[^/\s]+?)(?:\.git)?$", re.IGNORECASE),
    re.compile(r"^ssh://git@github\.com/(?P<owner>[^/\s]+)/(?P<repo>[^/\s]+?)(?:\.git)?/?$", re.IGNORECASE),
)


@dataclass(frozen=True)
class Protection:
    default_branch: str | None
    protected: bool | None  # None when it cannot be told
    detail: str


def write_mode(config: BundleConfig) -> tuple[str, str | None]:
    """Return (mode, error): absent is ("direct", None); an invalid value is (its text, WRITE_MODE_ERROR)."""
    raw = config.data.get("write_mode")
    if raw is None:
        return DEFAULT_WRITE_MODE, None
    if isinstance(raw, str) and raw in WRITE_MODES:
        return raw, None
    return str(raw), WRITE_MODE_ERROR


def github_repo(url: str) -> str | None:
    """Return `owner/repo` for a GitHub HTTPS, SCP-like or ssh URL, else None (D7 step 3)."""
    for pattern in GITHUB_URLS:
        match = pattern.match(url.strip())
        if match:
            return f"{match.group('owner')}/{match.group('repo')}"
    return None


def _first_line(result: tuple[int, str] | None) -> str | None:
    if result is None or result[0] != 0:
        return None
    lines = [line.strip() for line in result[1].splitlines() if line.strip()]
    return lines[0] if lines else None


def _default_branch(bundle: Path, repo: str, probes: Probes) -> str | None:
    ref = _first_line(probes.run(["git", "-C", str(bundle), "symbolic-ref", "--short", "refs/remotes/origin/HEAD"]))
    if ref:
        return ref.removeprefix("origin/")
    if probes.which("gh") is None:
        return None
    return _first_line(
        probes.run(["gh", "repo", "view", repo, "--json", "defaultBranchRef", "--jq", ".defaultBranchRef.name"])
    )


def branch_protection(bundle: Path, probes: Probes) -> Protection:
    """Report whether GitHub blocks direct pushes to the bundle's default branch (D7)."""
    if probes.which("git") is None:
        return Protection(None, None, "git is not on PATH")
    origin = _first_line(probes.run(["git", "-C", str(bundle), "remote", "get-url", "origin"]))
    if origin is None:
        return Protection(None, None, "no origin remote")
    repo = github_repo(origin)
    if repo is None:
        return Protection(None, None, "origin is not a GitHub repository")
    branch = _default_branch(bundle, repo, probes)
    if branch is None:
        return Protection(None, None, "default branch unknown")
    if probes.which("gh") is None:
        return Protection(branch, None, "gh is not on PATH")

    answer = probes.run(["gh", "api", f"repos/{repo}/branches/{branch}", "--jq", ".protected"])
    lines = [line.strip() for line in answer[1].splitlines()] if answer is not None and answer[0] == 0 else []
    flag = next((line for line in lines if line in ("true", "false")), None)
    if flag is None:
        return Protection(branch, None, "gh api failed")
    if flag == "true":
        return Protection(branch, True, f"{branch} has branch protection")

    rules = probes.run(["gh", "api", f"repos/{repo}/rules/branches/{branch}", "--jq", '[.[].type] | join(",")'])
    names = (_first_line(rules) or "").split(",")
    matched = [name.strip() for name in names if name.strip() in PROTECTING_RULES]
    if matched:
        return Protection(branch, True, f"{branch} has repository rules ({', '.join(matched)})")
    return Protection(branch, False, f"{branch} is not protected")


def protection_advice(mode: str, protection: Protection) -> str | None:
    """Return the D8 advice when a direct write would hit a protected default branch, else None."""
    if mode != "direct" or protection.protected is not True:
        return None
    return (
        f"write_mode is direct but {protection.default_branch} is protected; "
        f"set write_mode: branch or pr in {CONFIG_PATH}"
    )
