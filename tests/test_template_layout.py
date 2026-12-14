"""templates/repo holds bundle layout v2, and tests/fixtures/v01_era_bundle is the v0.1 template (OKF-4 WI-2)."""

import shutil
import subprocess
import sys
from pathlib import Path

import yaml

from okf.eval import load_eval_config
from okf.frontmatter import split_frontmatter
from okf.lint import DEFAULT_GATE, load_lint_settings

REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = REPO_ROOT / "templates" / "repo"
V01_FIXTURE = Path(__file__).parent / "fixtures" / "v01_era_bundle"


def _files(root: Path) -> list[Path]:
    return sorted(path for path in root.rglob("*") if path.is_file())


def test_template_v2_files_exist():
    for name in ("schema.md", "references/index.md", "answers/index.md", ".okf/config.yml"):
        assert (TEMPLATE / name).is_file(), name
    for name in ("decisions", ".okf/scripts", ".okf/README", ".okf/VERSION"):
        assert not (TEMPLATE / name).exists(), name


def test_template_has_no_sync_sources_or_citations():
    for path in _files(TEMPLATE):
        text = path.read_text(encoding="utf-8")
        assert "sync-sources" not in text, path
        assert "# Citations" not in text, path


def test_template_root_index_version():
    frontmatter, _ = split_frontmatter((TEMPLATE / "index.md").read_text(encoding="utf-8"))
    assert frontmatter == {"okf_version": "0.2"}
    for index in TEMPLATE.rglob("index.md"):
        assert ".github/" not in index.read_text(encoding="utf-8"), index


def test_template_schema_is_policy():
    frontmatter, body = split_frontmatter((TEMPLATE / "schema.md").read_text(encoding="utf-8"))
    assert frontmatter["type"] == "Policy"
    assert frontmatter["x_visibility_default"] == "private"
    headings = [line for line in body.splitlines() if line.startswith("## ")]
    for anchor in ("{#taxonomy}", "{#voice-rule}", "{#coverage-topics}"):
        assert any(line.endswith(anchor) for line in headings), anchor


def test_template_config_keys(tmp_path: Path):
    copy = tmp_path / "bundle"
    shutil.copytree(TEMPLATE, copy)
    config = yaml.safe_load((copy / ".okf" / "config.yml").read_text(encoding="utf-8"))
    assert config["write_mode"] == "direct"
    assert set(config["lint"]["gate"]) == DEFAULT_GATE
    assert config["search"]["backend"] == "builtin"
    eval_config, eval_errors = load_eval_config(copy)
    assert eval_errors == []
    assert eval_config is not None and len(eval_config.questions) == 1
    _, lint_errors = load_lint_settings(copy)
    assert lint_errors == []


def test_template_reindex_is_fixed_point(tmp_path: Path, scripts_dir: Path):
    copy = tmp_path / "bundle"
    shutil.copytree(TEMPLATE, copy)
    proc = subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "reindex", "--bundle", str(copy)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == "ok - reindexed 0 index file(s)\n"


def test_template_codeowners_is_comment_only():
    lines = (TEMPLATE / "CODEOWNERS").read_text(encoding="utf-8").splitlines()
    assert lines
    assert all(line.startswith("#") for line in lines if line.strip())


def test_v01_era_fixture_shape():
    scripts = V01_FIXTURE / ".okf" / "scripts"
    # Only files: the compile gate (compileall scripts tests) may add a __pycache__ directory here.
    assert sorted(path.name for path in scripts.iterdir() if path.is_file()) == [
        "diff_lint.py",
        "okf_common.py",
        "reindex.py",
        "validate.py",
    ]
    assert not (V01_FIXTURE / ".okf" / "VERSION").exists()
    assert "* [.github/](.github/) - Subdirectory" in (V01_FIXTURE / "index.md").read_text(encoding="utf-8")
