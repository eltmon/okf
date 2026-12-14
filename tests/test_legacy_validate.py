"""Characterization tests for scripts/validate.py and scripts/diff_lint.py (ported from selftest.sh)."""

import shutil
import subprocess
import sys
from pathlib import Path


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _run(script: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(script), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def test_missing_type_is_an_error(tmp_path: Path, scripts_dir: Path):
    _write(tmp_path / "missing.md", "---\ntitle: Missing type\n---\n\nBody.\n")
    proc = _run(scripts_dir / "validate.py", "--bundle", str(tmp_path))
    assert proc.returncode == 2
    assert "E_TYPE_MISSING" in proc.stdout


def test_missing_description_is_loose_warning_strict_error(tmp_path: Path, scripts_dir: Path):
    _write(tmp_path / "warn.md", "---\ntype: Guide\n---\n\nBody.\n")
    loose = _run(scripts_dir / "validate.py", "--bundle", str(tmp_path))
    strict = _run(scripts_dir / "validate.py", "--bundle", str(tmp_path), "--strict")
    assert loose.returncode == 1
    assert strict.returncode == 2
    assert "L_DESCRIPTION_MISSING" in loose.stdout


def test_diff_lint_reports_only_new_findings(tmp_path: Path, scripts_dir: Path):
    base = tmp_path / "base"
    head = tmp_path / "head"
    _write(base / "warn.md", "---\ntype: Guide\n---\n\nBody.\n")
    shutil.copytree(base, head)
    diff_lint = scripts_dir / "diff_lint.py"
    same = _run(diff_lint, "--base", str(base), "--head", str(head))
    assert same.returncode == 0, same.stdout + same.stderr

    _write(head / "bad.md", "---\ntitle: Bad\n---\n\nBody.\n")
    changed = _run(diff_lint, "--base", str(base), "--head", str(head))
    assert changed.returncode == 2
    assert "NEW ERROR E_TYPE_MISSING" in changed.stdout


def test_embeddings_manifest_and_shard_validate_clean(tmp_path: Path, scripts_dir: Path):
    _write(
        tmp_path / "okf-embeddings.yaml",
        'okf_embeddings_version: "0.1"\ndefault_profile: local\nprofiles: {}\n'
        "chunking: {strategy: concept, max_tokens: 512}\nhash: sha256\nvectors_dir: embeddings\n",
    )
    _write(
        tmp_path / "embeddings" / "local.okfe.jsonl",
        '{"id":"known#0","concept":"known","hash":"sha256:x","dim":2,"v":[0.6,0.8]}\n',
    )
    _write(tmp_path / "known.md", "---\ntype: Guide\ndescription: Known.\nx_embed: exclude\n---\n\nKnown body.\n")
    clean = _run(scripts_dir / "validate.py", "--bundle", str(tmp_path))
    assert clean.returncode == 0, clean.stdout + clean.stderr
