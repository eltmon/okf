"""Characterization tests for templates/repo (template part of the selftest.sh init block).

The init block's discovery-line and .okf.yml helpers are not ported: they only
tested themselves (PRD D15). Scaffolding logic arrives with OKF-4.
"""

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


def test_template_validates_strict(tmp_path: Path, scripts_dir: Path):
    knowledge = _scaffold(tmp_path)
    proc = subprocess.run(
        [sys.executable, str(scripts_dir / "validate.py"), "--bundle", str(knowledge), "--strict"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_template_workflow_runs_conformance_commands(tmp_path: Path):
    knowledge = _scaffold(tmp_path)
    workflow = yaml.safe_load(
        (knowledge / ".github" / "workflows" / "conformance.yml").read_text(encoding="utf-8")
    )
    workflow_text = str(workflow)
    assert "validate.py --bundle . --strict" in workflow_text
    assert "diff_lint.py --base . --head ." in workflow_text


def test_template_embeddings_and_gitignore(tmp_path: Path):
    knowledge = _scaffold(tmp_path)
    manifest = yaml.safe_load((knowledge / "okf-embeddings.yaml").read_text(encoding="utf-8"))
    profile = manifest["profiles"][manifest["default_profile"]]
    assert profile["provider"] == "ollama"
    assert profile["model"] == "nomic-embed-text"
    assert profile["dim"] == 768
    assert profile["share"] is True
    assert ".okf-index/" in (knowledge / ".gitignore").read_text(encoding="utf-8")
