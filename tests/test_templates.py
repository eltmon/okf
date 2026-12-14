"""Characterization tests for templates/repo (template part of the selftest.sh init block).

The init block's discovery-line and .okf.yml helpers are not ported: they only
tested themselves (PRD D15). Scaffolding logic arrives with OKF-4.
"""

import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]


def _scaffold(tmp_path: Path) -> Path:
    knowledge = tmp_path / "acme-knowledge"
    shutil.copytree(REPO_ROOT / "templates" / "repo", knowledge)
    shutil.copy2(REPO_ROOT / "templates" / "okf-embeddings.yaml", knowledge / "okf-embeddings.yaml")
    return knowledge


def _okf(scripts_dir: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def test_template_validates_and_lints(tmp_path: Path, scripts_dir: Path):
    knowledge = _scaffold(tmp_path)
    validate = _okf(scripts_dir, "validate", "--bundle", str(knowledge))
    assert validate.returncode == 0, validate.stdout + validate.stderr
    lint = _okf(scripts_dir, "lint", "--bundle", str(knowledge), "--gate")
    assert lint.returncode == 0, lint.stdout + lint.stderr


def _workflow(knowledge: Path) -> dict:
    return yaml.safe_load((knowledge / ".github" / "workflows" / "okf.yml").read_text(encoding="utf-8"))


VALIDATE_RUN = "python3 .okf/scripts/okf.py validate --bundle ."
LINT_RUN = 'python3 .okf/scripts/okf.py lint --bundle . --gate --base "origin/${{ github.base_ref }}"'


def test_template_workflow_runs_okf_commands(tmp_path: Path):
    assert not (REPO_ROOT / "templates" / "repo" / ".github" / "workflows" / "conformance.yml").exists()
    knowledge = _scaffold(tmp_path)
    workflow = _workflow(knowledge)
    triggers = workflow.get("on", workflow.get(True))
    assert set(triggers) == {"pull_request", "push"}
    steps = workflow["jobs"]["okf"]["steps"]
    checkout = next(step for step in steps if str(step.get("uses", "")).startswith("actions/checkout@"))
    assert checkout["with"]["fetch-depth"] == 0
    validate = next(step for step in steps if step.get("run") == VALIDATE_RUN)
    assert "if" not in validate
    lint = next(step for step in steps if step.get("run") == LINT_RUN)
    assert lint["if"] == "github.event_name == 'pull_request'"


def test_template_workflow_commands_pass_with_vendored_package(tmp_path: Path, scripts_dir: Path, git_run, git_env):
    knowledge = _scaffold(tmp_path)
    vendored = knowledge / ".okf" / "scripts"
    vendored.mkdir(parents=True, exist_ok=True)
    shutil.copy2(scripts_dir / "okf.py", vendored / "okf.py")
    shutil.copytree(scripts_dir / "okf", vendored / "okf", ignore=shutil.ignore_patterns("__pycache__"))
    run = git_run(knowledge)
    run("init", "-q")
    run("add", "-A")
    run("commit", "-q", "-m", "scaffold")

    steps = _workflow(knowledge)["jobs"]["okf"]["steps"]
    commands = [step["run"] for step in steps if ".okf/scripts/okf.py" in step.get("run", "")]
    assert len(commands) == 2
    for command in commands:
        line = command.replace('"origin/${{ github.base_ref }}"', "HEAD")
        argv = shlex.split(line)
        assert argv[0] == "python3"
        proc = subprocess.run(
            [sys.executable, *argv[1:]],
            cwd=knowledge,
            env=git_env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        assert proc.returncode == 0, f"{line}\n{proc.stdout}{proc.stderr}"


def test_template_embeddings_and_gitignore(tmp_path: Path):
    knowledge = _scaffold(tmp_path)
    manifest = yaml.safe_load((knowledge / "okf-embeddings.yaml").read_text(encoding="utf-8"))
    profile = manifest["profiles"][manifest["default_profile"]]
    assert profile["provider"] == "ollama"
    assert profile["model"] == "nomic-embed-text"
    assert profile["dim"] == 768
    assert profile["share"] is True
    assert ".okf-index/" in (knowledge / ".gitignore").read_text(encoding="utf-8")
