"""Shared pytest setup: put the repo's scripts/ directory on sys.path; git helpers for temporary repositories."""

import os
import subprocess
import sys
from pathlib import Path
from typing import Callable

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))


@pytest.fixture
def scripts_dir() -> Path:
    return SCRIPTS_DIR


@pytest.fixture
def fixture_bundle() -> Path:
    return Path(__file__).parent / "fixtures" / "publish_bundle"


@pytest.fixture
def fixtures_dir() -> Path:
    return Path(__file__).parent / "fixtures"


# git never reads the developer's global or system config in tests (PRD OKF-2 NFR-3).
GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
GIT_OPTIONS = [
    "-c",
    "user.name=okf-test",
    "-c",
    "user.email=okf-test@example.invalid",
    "-c",
    "commit.gpgsign=false",
    "-c",
    "init.defaultBranch=main",
]


@pytest.fixture
def git_env() -> dict:
    return dict(GIT_ENV)


@pytest.fixture
def git_run() -> Callable[[Path], Callable[..., subprocess.CompletedProcess]]:
    """git_run(repo) returns run(*args, input=None), which runs git in repo with an isolated config and raises on failure."""

    def bind(repo: Path) -> Callable[..., subprocess.CompletedProcess]:
        def run(*args: str, input: str | None = None) -> subprocess.CompletedProcess:
            return subprocess.run(
                ["git", *GIT_OPTIONS, *args],
                cwd=repo,
                env=GIT_ENV,
                input=input,
                text=True,
                capture_output=True,
                check=True,
            )

        return run

    return bind
