"""okf.upgrade: version parsing, the vendored set, vendor_into and the validate version warning (OKF-4)."""

import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

import okf
from okf.upgrade import (
    VENDORED_README,
    parse_version,
    vendor_into,
    vendored_files,
    version_warning,
)

HINT = "run okf.py upgrade-bundle from the okf skill"
V01_FIXTURE = Path(__file__).parent / "fixtures" / "v01_era_bundle"


def _okf(scripts_dir: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def _v01_copy(tmp_path: Path) -> Path:
    copy = tmp_path / "v01"
    shutil.copytree(V01_FIXTURE, copy)
    return copy


def test_parse_version_order():
    chain = ["0.1.0", "0.2.0.dev0", "0.2.0a1", "0.2.0rc1", "0.2.0", "0.2.1", "0.10.0"]
    keys = [parse_version(v) for v in chain]
    assert all(key is not None for key in keys)
    assert all(a < b for a, b in zip(keys, keys[1:]))
    assert sorted(keys) == keys
    assert parse_version("x") is None
    assert parse_version("") is None
    assert parse_version("1") is None
    assert parse_version(" 0.2.0\n") == parse_version("0.2.0")


def test_vendored_files_set(tmp_path: Path, scripts_dir: Path):
    copy = tmp_path / "scripts"
    shutil.copytree(scripts_dir, copy, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (copy / "okf" / "__pycache__").mkdir()
    (copy / "okf" / "__pycache__" / "x.pyc").write_bytes(b"\0")
    (copy / "okf" / "stray.pyc").write_bytes(b"\0")
    files = vendored_files(copy)
    for name in (
        "okf.py",
        "validate.py",
        "reindex.py",
        "okf_common.py",
        "diff_lint.py",
        "okf/__init__.py",
        "okf/cli.py",
        "okf/publish/assets/style.css",
    ):
        assert name in files
        assert files[name] == copy / name
    assert not any("__pycache__" in key or key.endswith(".pyc") for key in files)
    for name in ("search.py", "build_index.py", "embed.py", "publish.py", "selftest.sh"):
        assert name not in files
    assert list(files) == sorted(files)
    package = {p.relative_to(copy).as_posix() for p in (copy / "okf").rglob("*") if p.is_file()}
    package = {p for p in package if "__pycache__" not in p and not p.endswith(".pyc")}
    assert package <= set(files)


def test_vendor_into_fresh_then_noop(tmp_path: Path, scripts_dir: Path):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    result = vendor_into(bundle, scripts_dir)
    files = vendored_files(scripts_dir)
    for rel, source in files.items():
        assert (bundle / ".okf" / "scripts" / rel).read_bytes() == source.read_bytes()
        assert f"created .okf/scripts/{rel}" in result.changed
    assert (bundle / ".okf" / "VERSION").read_text(encoding="utf-8") == okf.__version__ + "\n"
    assert (bundle / ".okf" / "README").read_text(encoding="utf-8") == VENDORED_README
    assert "created .okf/VERSION" in result.changed
    assert "created .okf/README" in result.changed
    assert vendor_into(bundle, scripts_dir).changed == ()


def test_vendor_into_updates_changed_files(tmp_path: Path, scripts_dir: Path):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    vendor_into(bundle, scripts_dir)
    (bundle / ".okf" / "scripts" / "validate.py").write_text("old\n", encoding="utf-8")
    (bundle / ".okf" / "VERSION").write_text("0.1.0\n", encoding="utf-8")
    assert vendor_into(bundle, scripts_dir).changed == (
        "updated .okf/scripts/validate.py",
        "updated .okf/VERSION",
    )


def test_vendor_into_removes_stale_package_file(tmp_path: Path, scripts_dir: Path):
    bundle = tmp_path / "bundle"
    package = bundle / ".okf" / "scripts" / "okf"
    (package / "old_dir").mkdir(parents=True)
    (package / "gone.py").write_text("gone\n", encoding="utf-8")
    (package / "old_dir" / "x.py").write_text("x\n", encoding="utf-8")
    (package / "__pycache__").mkdir()
    (package / "__pycache__" / "cli.cpython-312.pyc").write_bytes(b"\0")
    (bundle / ".okf" / "scripts" / "custom.py").write_text("custom\n", encoding="utf-8")
    result = vendor_into(bundle, scripts_dir)
    assert "removed .okf/scripts/okf/gone.py" in result.changed
    assert "removed .okf/scripts/okf/old_dir/x.py" in result.changed
    assert not (package / "gone.py").exists()
    assert not (package / "old_dir").exists()
    assert (package / "__pycache__" / "cli.cpython-312.pyc").exists()
    assert (bundle / ".okf" / "scripts" / "custom.py").read_text(encoding="utf-8") == "custom\n"
    assert not any("__pycache__" in line or "custom.py" in line for line in result.changed)


def test_version_warning_cases(tmp_path: Path):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    assert version_warning(bundle, "0.2.0.dev0") is None
    (bundle / ".okf" / "scripts").mkdir(parents=True)
    assert version_warning(bundle, "0.2.0.dev0") == f".okf/scripts has no .okf/VERSION; {HINT}"
    version = bundle / ".okf" / "VERSION"
    version.write_text("banana\n", encoding="utf-8")
    assert version_warning(bundle, "0.2.0.dev0") == f'.okf/VERSION "banana" is not a version; {HINT}'
    version.write_text("0.1.0\n", encoding="utf-8")
    assert version_warning(bundle, "0.2.0.dev0") == f".okf/VERSION is 0.1.0, older than okf 0.2.0.dev0; {HINT}"
    version.write_text("0.2.0.dev0\n", encoding="utf-8")
    assert version_warning(bundle, "0.2.0.dev0") is None
    version.write_text("0.2.0\n", encoding="utf-8")
    assert version_warning(bundle, "0.2.0.dev0") is None
    assert version_warning(bundle) is None


def test_validate_warns_on_missing_version(tmp_path: Path, scripts_dir: Path):
    bundle = _v01_copy(tmp_path)
    missing = f"warning - .okf/scripts has no .okf/VERSION; {HINT}\n"
    proc = _okf(scripts_dir, "validate", "--bundle", str(bundle))
    assert proc.returncode == 0
    assert proc.stdout == "ok - bundle is conformant\n"
    assert proc.stderr == missing
    proc = _okf(scripts_dir, "validate", "--bundle", str(bundle), "--json")
    assert proc.returncode == 0
    assert proc.stdout == "[]\n"
    assert proc.stderr == missing


def test_validate_warns_on_older_version_only(tmp_path: Path, scripts_dir: Path):
    bundle = _v01_copy(tmp_path)
    (bundle / ".okf" / "VERSION").write_text("0.1.0\n", encoding="utf-8")
    proc = _okf(scripts_dir, "validate", "--bundle", str(bundle))
    assert proc.returncode == 0
    assert proc.stdout == "ok - bundle is conformant\n"
    assert proc.stderr == f"warning - .okf/VERSION is 0.1.0, older than okf {okf.__version__}; {HINT}\n"
    (bundle / ".okf" / "VERSION").write_text(okf.__version__ + "\n", encoding="utf-8")
    proc = _okf(scripts_dir, "validate", "--bundle", str(bundle))
    assert proc.returncode == 0
    assert proc.stderr == ""


def _snapshot(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
    }


def _bundle_env() -> dict[str, str]:
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env.pop("OKF_BUNDLE", None)  # resolution must fall to the bundle (cwd), never a developer's real bundle
    return env


def _run_in(bundle: Path, argv: list[str]) -> subprocess.CompletedProcess:
    """Run a python3 command line the way bundle CI does: cwd at the bundle, no PYTHONPATH."""
    assert argv[0] == "python3"
    return subprocess.run(
        [sys.executable, *argv[1:]],
        cwd=bundle,
        env=_bundle_env(),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def test_upgrade_v01_era_fixture(tmp_path: Path, scripts_dir: Path):
    bundle = _v01_copy(tmp_path)
    proc = _okf(scripts_dir, "upgrade-bundle", "--bundle", str(bundle))
    assert proc.returncode == 0, proc.stderr
    for rel, source in vendored_files(scripts_dir).items():
        assert (bundle / ".okf" / "scripts" / rel).read_bytes() == source.read_bytes(), rel
    for name in ("validate.py", "reindex.py", "okf_common.py", "diff_lint.py"):
        assert f"updated .okf/scripts/{name}" in proc.stdout.splitlines()
    assert "created .okf/scripts/okf.py" in proc.stdout.splitlines()
    assert (bundle / ".okf" / "VERSION").read_text(encoding="utf-8") == okf.__version__ + "\n"
    readme = (bundle / ".okf" / "README").read_text(encoding="utf-8")
    assert readme == VENDORED_README
    assert "sync-sources" not in readme
    assert f"ok - vendored okf {okf.__version__} into .okf/scripts (" in proc.stdout


def test_upgrade_second_run_is_noop(tmp_path: Path, scripts_dir: Path):
    bundle = _v01_copy(tmp_path)
    assert _okf(scripts_dir, "upgrade-bundle", "--bundle", str(bundle)).returncode == 0
    before = _snapshot(bundle)
    proc = _okf(scripts_dir, "upgrade-bundle", "--bundle", str(bundle))
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == f"ok - .okf/scripts is already okf {okf.__version__}; nothing changed\n"
    assert _snapshot(bundle) == before


def test_upgraded_v01_ci_commands_pass_after_reindex(tmp_path: Path, scripts_dir: Path):
    bundle = _v01_copy(tmp_path)
    proc = _okf(scripts_dir, "upgrade-bundle", "--bundle", str(bundle))
    assert proc.returncode == 0, proc.stderr
    assert f"next - run okf.py reindex --bundle {bundle}, then commit the result" in proc.stdout.splitlines()
    workflow = yaml.safe_load((bundle / ".github" / "workflows" / "conformance.yml").read_text(encoding="utf-8"))
    steps = [step["run"] for step in workflow["jobs"]["validate"]["steps"] if ".okf/scripts/" in step.get("run", "")]
    assert len(steps) == 2
    strict = next(step for step in steps if "validate.py" in step)
    before = _run_in(bundle, shlex.split(strict))
    assert before.returncode == 2
    assert "LINT L_INDEX_STALE index.md" in before.stdout

    reindex = _run_in(bundle, ["python3", ".okf/scripts/okf.py", "reindex"])
    assert reindex.returncode == 0, reindex.stderr
    for step in steps:
        result = _run_in(bundle, shlex.split(step))
        assert result.returncode == 0, f"{step}\n{result.stdout}{result.stderr}"
    for index in bundle.rglob("index.md"):
        assert ".github/" not in index.read_text(encoding="utf-8"), index


def test_upgrade_refuses_downgrade(tmp_path: Path, scripts_dir: Path):
    bundle = _v01_copy(tmp_path)
    (bundle / ".okf" / "VERSION").write_text("99.0.0\n", encoding="utf-8")
    before = _snapshot(bundle)
    proc = _okf(scripts_dir, "upgrade-bundle", "--bundle", str(bundle))
    assert proc.returncode == 2
    assert proc.stderr.startswith("ERROR E_UPGRADE_FAILED .okf/VERSION: bundle scripts are okf 99.0.0, newer than")
    assert proc.stdout == ""
    assert _snapshot(bundle) == before


def test_upgrade_from_vendored_copy_is_noop(tmp_path: Path, scripts_dir: Path):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    vendor_into(bundle, scripts_dir)
    before = _snapshot(bundle)
    proc = _run_in(bundle, ["python3", ".okf/scripts/okf.py", "upgrade-bundle", "--bundle", str(bundle)])
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.startswith("ok - running from this bundle's vendored copy")
    assert _snapshot(bundle) == before


def test_upgrade_missing_bundle(tmp_path: Path, scripts_dir: Path):
    proc = _okf(scripts_dir, "upgrade-bundle", "--bundle", str(tmp_path / "missing"))
    assert proc.returncode == 2
    assert proc.stderr.startswith("ERROR E_BUNDLE_MISSING ")
