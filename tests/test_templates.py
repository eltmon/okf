"""End-to-end tests for okf.py init and the bundles it scaffolds from templates/repo (OKF-4 WI-9).

Every test runs okf.py init inside a temporary git repository it created, with an isolated
git config (git_env), in peer mode (../acme-knowledge) and, where marked, local mode (acme/knowledge).
The bundle's own vendored scripts run with the working directory at the bundle and no PYTHONPATH,
the way bundle CI runs them (D3).
"""

import shlex
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
MODES = {"peer": (), "local": ("--local", "knowledge")}
MARKER = "<!-- okf:discovery -->"
VALIDATE_RUN = "python3 .okf/scripts/okf.py validate --bundle ."
LINT_RUN = 'python3 .okf/scripts/okf.py lint --bundle . --gate --base "origin/${{ github.base_ref }}"'


def _okf_init(scripts_dir: Path, code: Path, git_env: dict, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "init", *args],
        cwd=code,
        env=git_env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def _init(tmp_path: Path, scripts_dir: Path, git_run, git_env: dict, mode: str) -> tuple[Path, Path]:
    """git init tmp_path/acme, run okf.py init there, and return (code repo, bundle)."""
    code = tmp_path / "acme"
    code.mkdir()
    git_run(code)("init", "-q")
    proc = _okf_init(scripts_dir, code, git_env, *MODES[mode])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    bundle = tmp_path / "acme-knowledge" if mode == "peer" else code / "knowledge"
    assert proc.stdout.endswith(f"ok - initialized OKF bundle at {bundle.resolve()}\n")
    return code, bundle


def _bundle_env(git_env: dict) -> dict:
    env = dict(git_env)
    env.pop("PYTHONPATH", None)
    env.pop("OKF_BUNDLE", None)
    return env


def _run_in(bundle: Path, git_env: dict, *argv: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, *argv],
        cwd=bundle,
        env=_bundle_env(git_env),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def _okf(scripts_dir: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def _snapshot(*roots: Path) -> dict[str, bytes]:
    snapshot: dict[str, bytes] = {}
    for root in roots:
        for path in sorted(root.rglob("*")):
            rel = path.relative_to(root)
            if not path.is_file() or ".git" in rel.parts or "__pycache__" in rel.parts or path.suffix == ".pyc":
                continue
            snapshot[f"{root.name}/{rel.as_posix()}"] = path.read_bytes()
    return snapshot


def _bundle_files(bundle: Path) -> list[Path]:
    return [
        path
        for path in sorted(bundle.rglob("*"))
        if path.is_file() and ".git" not in path.relative_to(bundle).parts
        and "__pycache__" not in path.parts and path.suffix != ".pyc"
    ]


def _indexes_list_github(bundle: Path) -> list[str]:
    return [str(path) for path in bundle.rglob("index.md") if ".github/" in path.read_text(encoding="utf-8")]


def _workflow(bundle: Path) -> dict:
    return yaml.safe_load((bundle / ".github" / "workflows" / "okf.yml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("mode", list(MODES))
def test_init_bundle_validates_and_lints(tmp_path: Path, scripts_dir: Path, git_run, git_env, mode: str):
    _, bundle = _init(tmp_path, scripts_dir, git_run, git_env, mode)
    validate = _okf(scripts_dir, "validate", "--bundle", str(bundle))
    assert validate.returncode == 0, validate.stdout + validate.stderr
    assert validate.stderr == ""
    lint = _okf(scripts_dir, "lint", "--bundle", str(bundle), "--gate")
    assert lint.returncode == 0, lint.stdout + lint.stderr


@pytest.mark.parametrize("mode", list(MODES))
def test_bundle_own_scripts_pass(tmp_path: Path, scripts_dir: Path, git_run, git_env, mode: str):
    _, bundle = _init(tmp_path, scripts_dir, git_run, git_env, mode)
    for argv in (
        (".okf/scripts/okf.py", "validate"),
        (".okf/scripts/okf.py", "lint", "--gate"),
        (".okf/scripts/validate.py", "--bundle", ".", "--strict"),
        (".okf/scripts/okf.py", "eval"),
    ):
        proc = _run_in(bundle, git_env, *argv)
        assert proc.returncode == 0, f"{argv}\n{proc.stdout}{proc.stderr}"
    reindex = _run_in(bundle, git_env, ".okf/scripts/okf.py", "reindex")
    assert reindex.returncode == 0, reindex.stderr
    assert reindex.stdout == "ok - reindexed 0 index file(s)\n"


@pytest.mark.parametrize("mode", list(MODES))
def test_second_init_noop(tmp_path: Path, scripts_dir: Path, git_run, git_env, mode: str):
    code, bundle = _init(tmp_path, scripts_dir, git_run, git_env, mode)
    roots = (code, bundle) if mode == "peer" else (code,)
    before = _snapshot(*roots)
    proc = _okf_init(scripts_dir, code, git_env, *MODES[mode])
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.endswith(f"ok - {bundle.resolve()} is already initialized; nothing changed\n")
    assert _snapshot(*roots) == before
    markers = sum(
        (code / name).read_text(encoding="utf-8").count(MARKER)
        for name in ("AGENTS.md", "CLAUDE.md")
        if (code / name).exists()
    )
    assert markers == 1


def test_generated_bundle_has_no_sync_sources(tmp_path: Path, scripts_dir: Path, git_run, git_env):
    _, bundle = _init(tmp_path, scripts_dir, git_run, git_env, "peer")
    for path in _bundle_files(bundle):
        assert b"sync-sources" not in path.read_bytes(), path
    assert "python3 .okf/scripts/okf.py validate" in (bundle / "README.md").read_text(encoding="utf-8")


def test_index_never_lists_github(tmp_path: Path, scripts_dir: Path, git_run, git_env):
    _, bundle = _init(tmp_path, scripts_dir, git_run, git_env, "peer")
    assert (bundle / ".github" / "workflows" / "okf.yml").is_file()
    assert _indexes_list_github(bundle) == []
    reindex = _run_in(bundle, git_env, ".okf/scripts/okf.py", "reindex")
    assert reindex.returncode == 0, reindex.stderr
    assert _indexes_list_github(bundle) == []


def test_template_workflow_runs_okf_commands(tmp_path: Path, scripts_dir: Path, git_run, git_env):
    assert not (REPO_ROOT / "templates" / "repo" / ".github" / "workflows" / "conformance.yml").exists()
    _, bundle = _init(tmp_path, scripts_dir, git_run, git_env, "peer")
    workflow = _workflow(bundle)
    triggers = workflow.get("on", workflow.get(True))
    assert set(triggers) == {"pull_request", "push"}
    steps = workflow["jobs"]["okf"]["steps"]
    checkout = next(step for step in steps if str(step.get("uses", "")).startswith("actions/checkout@"))
    assert checkout["with"]["fetch-depth"] == 0
    validate = next(step for step in steps if step.get("run") == VALIDATE_RUN)
    assert "if" not in validate
    lint = next(step for step in steps if step.get("run") == LINT_RUN)
    assert lint["if"] == "github.event_name == 'pull_request'"


def test_workflow_commands_pass(tmp_path: Path, scripts_dir: Path, git_run, git_env):
    _, bundle = _init(tmp_path, scripts_dir, git_run, git_env, "peer")
    run = git_run(bundle)
    run("add", "-A")
    run("commit", "-q", "-m", "okf init")

    steps = _workflow(bundle)["jobs"]["okf"]["steps"]
    commands = [step["run"] for step in steps if ".okf/scripts/okf.py" in step.get("run", "")]
    assert len(commands) == 2
    for command in commands:
        line = command.replace('"origin/${{ github.base_ref }}"', "HEAD")
        argv = shlex.split(line)
        assert argv[0] == "python3"
        proc = _run_in(bundle, git_env, *argv[1:])
        assert proc.returncode == 0, f"{line}\n{proc.stdout}{proc.stderr}"


def test_init_has_no_embeddings_and_ignores_index(tmp_path: Path, scripts_dir: Path, git_run, git_env):
    _, bundle = _init(tmp_path, scripts_dir, git_run, git_env, "peer")
    assert not (bundle / "okf-embeddings.yaml").exists()
    gitignore = (bundle / ".gitignore").read_text(encoding="utf-8")
    assert ".okf-index/" in gitignore
    assert "__pycache__/" in gitignore

