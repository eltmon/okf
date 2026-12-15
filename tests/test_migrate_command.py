"""okf.py migrate: dry run, write, pin, report and exit codes (PRD OKF-9 WI-2, D8, D14, D17, D19, D20)."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys

from okf.frontmatter import split_frontmatter

NOW = "2027-04-01T00:00:00Z"
NOTHING = "ok - nothing to migrate\n"


def _okf(scripts_dir: Path, bundle: Path, *args: str, **environ: str) -> subprocess.CompletedProcess:
    env = {key: value for key, value in os.environ.items() if key not in ("OKF_BUNDLE", "OKF_CODE_REPO")}
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), *args, "--bundle", str(bundle)],
        cwd=bundle,
        env={**env, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "OKF_NOW": NOW, **environ},
        text=True,
        capture_output=True,
        check=False,
    )


def _bundle(fixtures_dir: Path, tmp_path: Path, name: str = "v01_minimal") -> Path:
    bundle = tmp_path / name
    shutil.copytree(fixtures_dir / name, bundle)
    return bundle


def _snapshot(bundle: Path) -> dict[str, bytes]:
    return {path.relative_to(bundle).as_posix(): path.read_bytes() for path in sorted(bundle.rglob("*")) if path.is_file()}


def _page(bundle: Path, relative: str) -> tuple[dict, str]:
    return split_frontmatter((bundle / relative).read_text(encoding="utf-8"))


def test_dry_run_prints_the_diff_and_writes_nothing(scripts_dir: Path, fixtures_dir: Path, tmp_path: Path) -> None:
    bundle = _bundle(fixtures_dir, tmp_path)
    before = _snapshot(bundle)
    result = _okf(scripts_dir, bundle, "migrate", "--dry-run")
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    for expected in (
        "--- a/systems/payroll.md",
        "+++ b/systems/payroll.md",
        "-timestamp: 2026-07-07T00:00:00Z",
        "+  at: 2026-07-07T00:00:00Z",
        "+[^c1]: [Payroll README](https://example.com/payroll)",
    ):
        assert expected in lines
    assert lines[-1] == (
        "ok - dry run: 2 page(s) would change; log.md would gain: * **Migration**: OKF v0.1 → v0.2, 2 page(s)"
    )
    assert _snapshot(bundle) == before


def test_migrate_then_validate(scripts_dir: Path, fixtures_dir: Path, tmp_path: Path) -> None:
    bundle = _bundle(fixtures_dir, tmp_path)
    result = _okf(scripts_dir, bundle, "migrate")
    assert result.returncode == 0, result.stderr
    assert "ok - migrated 2 page(s) to OKF v0.2" in result.stdout.splitlines()

    frontmatter, body = _page(bundle, "systems/payroll.md")
    assert [source["id"] for source in frontmatter["sources"]] == ["c1", "c2"]
    assert "timestamp" not in frontmatter
    assert "hours they log.[^c1]" in body
    assert "extra pay applies.[^c2]" in body
    assert "# Citations" not in body
    assert _page(bundle, "index.md")[0] == {"okf_version": "0.2"}

    log = (bundle / "log.md").read_text(encoding="utf-8")
    assert log.count("**Migration**") == 1
    dated = log.split("## 2027-04-01\n", 1)[1].split("\n## ", 1)[0]
    assert "* **Migration**: OKF v0.1 → v0.2, 2 page(s)" in dated.splitlines()

    validated = _okf(scripts_dir, bundle, "validate")
    assert validated.returncode == 0, validated.stdout + validated.stderr


def test_second_run_prints_nothing_to_migrate(scripts_dir: Path, fixtures_dir: Path, tmp_path: Path) -> None:
    bundle = _bundle(fixtures_dir, tmp_path)
    assert _okf(scripts_dir, bundle, "migrate").returncode == 0
    before = _snapshot(bundle)
    result = _okf(scripts_dir, bundle, "migrate")
    assert (result.returncode, result.stdout) == (0, NOTHING)
    assert _snapshot(bundle) == before


def test_paths_are_pinned_to_the_commit_before_the_timestamp(
    scripts_dir: Path, fixtures_dir: Path, tmp_path: Path, git_env: dict, git_run, monkeypatch
) -> None:
    code = tmp_path / "code"
    scoped = code / "packages" / "@scope" / "p.py"
    scoped.parent.mkdir(parents=True)
    scoped.write_text("P = 1\n", encoding="utf-8")
    source = code / "src" / "payroll" / "calc.py"
    source.parent.mkdir(parents=True)
    git = git_run(code)
    git("init", "-q")

    def commit(text: str, at: str) -> str:
        source.write_text(text, encoding="utf-8")
        git("add", "-A")
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", at],
            cwd=code,
            env={**git_env, "GIT_AUTHOR_DATE": at, "GIT_COMMITTER_DATE": at},
            check=True,
        )
        return git("rev-parse", "HEAD").stdout.strip()

    july = commit("RATE = 1\n", "2026-07-01T00:00:00Z")
    commit("RATE = 2\n", "2026-08-01T00:00:00Z")

    bundle = _bundle(fixtures_dir, tmp_path)
    with (bundle / "systems" / "payroll.md").open("a", encoding="utf-8") as page:
        page.write("[3] [Scoped](packages/@scope/p.py)\n")
    result = _okf(scripts_dir, bundle, "migrate", OKF_CODE_REPO=str(code))
    assert result.returncode == 0
    assert result.stderr.splitlines()[1:] == ["  systems/payroll.md: packages/@scope/p.py"]  # lint cannot read an @ path
    second = _page(bundle, "systems/payroll.md")[0]["sources"][1]
    assert second == {"id": "c2", "resource": f"repo:src/payroll/calc.py@{july[:12]}", "title": "src/payroll/calc.py"}

    linted = _okf(scripts_dir, bundle, "lint", OKF_CODE_REPO=str(code))
    assert any("L_EVIDENCE_CHANGED" in line and "systems/payroll" in line for line in linted.stdout.splitlines())


def test_unpinned_paths_are_named(scripts_dir: Path, fixtures_dir: Path, tmp_path: Path) -> None:
    bundle = _bundle(fixtures_dir, tmp_path)
    result = _okf(scripts_dir, bundle, "migrate")
    assert result.returncode == 0
    assert "1 code citation(s) stay plain paths" in result.stderr
    assert "systems/payroll.md: src/payroll/calc.py" in result.stderr


def test_page_that_needs_a_hand_edit_exits_1(scripts_dir: Path, fixtures_dir: Path, tmp_path: Path) -> None:
    bundle = _bundle(fixtures_dir, tmp_path)
    page = bundle / "systems" / "payroll.md"
    page.write_text(page.read_text(encoding="utf-8") + "Reviewed by the team.\n", encoding="utf-8")
    result = _okf(scripts_dir, bundle, "migrate")
    assert result.returncode == 1
    assert "needs a hand edit - systems/payroll.md:" in result.stderr
    assert "# Citations" in _page(bundle, "systems/payroll.md")[1]
    converted = _page(bundle, "policies/overtime.md")[0]
    assert converted["generated"]["by"] == "unknown/unknown"
    assert "timestamp" not in converted


def test_bad_arguments_exit_2(scripts_dir: Path, fixtures_dir: Path, tmp_path: Path) -> None:
    bundle = _bundle(fixtures_dir, tmp_path)
    before = _snapshot(bundle)
    for args, environ, code in (
        (("--by", "bad"), {}, "E_MIGRATE_FAILED"),
        (("nosuch",), {}, "E_MIGRATE_FAILED"),
        ((), {"OKF_NOW": "soon"}, "E_NOW_INVALID"),
    ):
        result = _okf(scripts_dir, bundle, "migrate", *args, **environ)
        assert (result.returncode, result.stdout) == (2, "")
        assert result.stderr.startswith(f"ERROR {code} ")
        assert _snapshot(bundle) == before


def test_v02_bundle_is_left_alone(scripts_dir: Path, fixtures_dir: Path, tmp_path: Path) -> None:
    bundle = _bundle(fixtures_dir, tmp_path, "v02_full")
    before = _snapshot(bundle)
    result = _okf(scripts_dir, bundle, "migrate")
    assert (result.returncode, result.stdout) == (0, NOTHING)
    assert _snapshot(bundle) == before


def test_cli_docs_show_concepts_as_optional() -> None:
    docs = (Path(__file__).resolve().parents[1] / "docs" / "CLI.md").read_text(encoding="utf-8")
    assert "| `<concepts>` | no |" in docs
