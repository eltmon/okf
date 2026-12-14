"""Characterization tests for scripts/build_index.py and scripts/search.py (ported from selftest.sh)."""

import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

FAKE_MANIFEST = """okf_embeddings_version: "0.1"
default_profile: test
profiles:
  test:
    provider: fake
    model: fake-embed
    dim: 4
    share: true
chunking:
  strategy: concept
  max_tokens: 512
hash: sha256
vectors_dir: embeddings
"""


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _run_json(*args: str, env: dict | None = None) -> dict:
    proc = subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, check=False)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_bm25_hybrid_budget_rebuild_and_mnemos(tmp_path: Path, scripts_dir: Path):
    search = str(scripts_dir / "search.py")
    bundle = tmp_path / "bundle"
    _write(bundle / "okf-embeddings.yaml", FAKE_MANIFEST)
    _write(
        bundle / "lexical.md",
        "---\ntype: Guide\ntitle: Lexical\ndescription: Alpha payroll words.\n---\n\n"
        "alpha alpha alpha payroll overtime ledger words\n",
    )
    _write(
        bundle / "semantic.md",
        "---\ntype: Guide\ntitle: Semantic\ndescription: Related policy.\n---\n\n"
        "zeta theta kappa benefits accrual policy\n",
    )
    _write(bundle / "tiny.md", "---\ntype: Guide\ntitle: Tiny\n---\n\nshort\n")

    bm25 = _run_json(
        sys.executable, search, "alpha payroll", "--bundle", str(bundle),
        "--backend", "builtin", "--format", "json", "--limit", "3",
    )
    assert bm25["tier"] == "bm25-only"
    assert bm25["results"][0]["id"] == "lexical"

    subprocess.run(
        [sys.executable, str(scripts_dir / "embed.py"), "--bundle", str(bundle), "--profile", "test"],
        text=True, check=True, stdout=subprocess.PIPE,
    )
    subprocess.run(
        [sys.executable, str(scripts_dir / "build_index.py"), "--bundle", str(bundle), "--rebuild"],
        text=True, check=True, stdout=subprocess.PIPE,
    )
    hybrid = _run_json(
        sys.executable, search, "zeta theta", "--bundle", str(bundle),
        "--backend", "builtin", "--profile", "test", "--format", "json", "--limit", "3",
    )
    assert hybrid["tier"] == "hybrid"
    assert hybrid["results"][0]["source"] in {"bm25+vector", "vector"}

    budgeted = _run_json(
        sys.executable, search, "Guide", "--bundle", str(bundle),
        "--backend", "builtin", "--format", "json", "--budget", "2",
    )
    assert sum(item["tokens"] for item in budgeted["results"]) <= 2

    shutil.rmtree(bundle / ".okf-index")
    rebuilt = _run_json(sys.executable, search, "alpha payroll", "--bundle", str(bundle), "--backend", "builtin", "--format", "json")
    assert rebuilt["results"]
    assert (bundle / ".okf-index" / "okf.db").exists()

    empty_path = tmp_path / "empty-path"
    empty_path.mkdir()
    no_mnemos_env = dict(os.environ)
    no_mnemos_env["PATH"] = str(empty_path)
    builtin = _run_json(sys.executable, search, "alpha payroll", "--bundle", str(bundle), "--format", "json", env=no_mnemos_env)
    assert builtin["tier"] in {"hybrid", "bm25-only"}

    stub_dir = tmp_path / "stub-bin"
    stub_dir.mkdir()
    stub = stub_dir / "mnemos"
    stub.write_text(
        f"#!{sys.executable}\n"
        "import json\n"
        "print(json.dumps([{'citation':'semantic.md#Summary','title':'Semantic','description':'Stubbed','text':'stub result'}]))\n",
        encoding="utf-8",
    )
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    stub_env = dict(os.environ)
    stub_env["PATH"] = f"{stub_dir}{os.pathsep}{stub_env.get('PATH', '')}"
    # OKF-3 D9: mnemos on PATH is no longer used by --backend auto unless .okf/config.yml configures it.
    auto = _run_json(sys.executable, search, "anything", "--bundle", str(bundle), "--format", "json", env=stub_env)
    assert auto["tier"] != "mnemos"
    mnemos = _run_json(sys.executable, search, "anything", "--bundle", str(bundle), "--backend", "mnemos", "--format", "json", env=stub_env)
    assert mnemos["tier"] == "mnemos"
    assert mnemos["results"][0]["id"] == "semantic"


def test_prompt_format_states_tier_and_cites_existing_concepts(tmp_path: Path, scripts_dir: Path):
    bundle = tmp_path
    _write(
        bundle / "payroll.md",
        "---\ntype: Guide\ntitle: Payroll\ndescription: Payroll overtime policy.\n---\n\nOvertime payroll context.\n",
    )
    _write(
        bundle / "benefits.md",
        "---\ntype: Guide\ntitle: Benefits\ndescription: Benefits policy.\n---\n\nBenefits context.\n",
    )
    proc = subprocess.run(
        [
            sys.executable, str(scripts_dir / "search.py"), "overtime payroll", "--bundle", str(bundle),
            "--format", "prompt", "--budget", "500",
        ],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    output = proc.stdout
    assert output.startswith("tier: "), output
    assert len(output.split()) <= 500
    concept_ids = re.findall(r"^## ([A-Za-z0-9_./-]+)$", output, flags=re.MULTILINE)
    assert concept_ids, output
    for concept_id in concept_ids:
        assert (bundle / f"{concept_id}.md").exists(), concept_id
