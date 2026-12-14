"""tests/fixtures/karpathy_wiki: a converted Karpathy wiki end to end (PRD OKF-13 WI-6)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path


def _copy(fixtures_dir: Path, tmp_path: Path) -> Path:
    bundle = tmp_path / "karpathy_wiki"
    shutil.copytree(fixtures_dir / "karpathy_wiki", bundle)
    return bundle


def _okf(scripts_dir: Path, command: str, bundle: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), command, "--bundle", str(bundle), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def test_fixture_validates(fixtures_dir, tmp_path, scripts_dir):
    bundle = _copy(fixtures_dir, tmp_path)
    result = _okf(scripts_dir, "validate", bundle)
    assert result.returncode == 0, result.stdout + result.stderr


def test_fixture_has_no_path_or_diagram_findings(fixtures_dir, tmp_path, scripts_dir):
    bundle = _copy(fixtures_dir, tmp_path)
    result = _okf(scripts_dir, "lint", bundle, "--json")
    findings = json.loads(result.stdout)
    assert not any(finding["code"].startswith(("L_PATH_", "L_DIAGRAM_")) for finding in findings), findings
    assert not any(finding["code"] == "L_ORPHAN" and finding["path"] == "wiki/toc.md" for finding in findings), findings


def test_reindex_is_a_no_op_on_fixture(fixtures_dir, tmp_path, scripts_dir):
    bundle = _copy(fixtures_dir, tmp_path)
    before = {path: path.read_bytes() for path in bundle.rglob("*") if path.is_file()}

    result = _okf(scripts_dir, "reindex", bundle)

    assert result.returncode == 0
    assert result.stdout == "ok - reindexed 0 index file(s)\n"
    assert "wrote reading path" not in result.stdout
    after = {path: path.read_bytes() for path in bundle.rglob("*") if path.is_file()}
    assert after == before


def test_start_here_is_first_link(fixtures_dir, tmp_path, scripts_dir):
    bundle = _copy(fixtures_dir, tmp_path)
    _okf(scripts_dir, "reindex", bundle)
    content = (bundle / "index.md").read_text(encoding="utf-8")
    first_link = re.search(r"\[[^\]]*\]\(([^)]+)\)", content)
    assert first_link is not None
    assert first_link.group(1) == "wiki/toc.md"


def test_dropping_a_concept_from_the_order_reports_missing(fixtures_dir, tmp_path, scripts_dir):
    bundle = _copy(fixtures_dir, tmp_path)
    order = (bundle / ".okf" / "reading-path.yml").read_text(encoding="utf-8")
    (bundle / ".okf" / "reading-path.yml").write_text(order.replace("      - wiki/terms\n", ""), encoding="utf-8")

    reindex = _okf(scripts_dir, "reindex", bundle)
    assert reindex.returncode == 0

    lint = _okf(scripts_dir, "lint", bundle)
    assert "LINT L_PATH_MISSING wiki/terms.md:" in lint.stdout


def test_stale_observation_reports_stale(fixtures_dir, tmp_path, scripts_dir):
    bundle = _copy(fixtures_dir, tmp_path)
    live = bundle / "raw" / "artifacts" / "live.yaml"
    live.write_text(live.read_text(encoding="utf-8").replace('version: "v1"', 'version: "v2"'), encoding="utf-8")

    result = _okf(scripts_dir, "lint", bundle)

    stale_lines = [line for line in result.stdout.splitlines() if line.startswith("LINT L_DIAGRAM_STALE ")]
    assert len(stale_lines) == 2
    assert any("demo-slu-01" in line for line in stale_lines)
    assert any("demo-slu-02" in line for line in stale_lines)
