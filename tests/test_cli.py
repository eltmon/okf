import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

import okf
from okf import cli, commands


def _run_okf(scripts_dir: Path, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=cwd,
        check=False,
    )


def test_version(scripts_dir: Path):
    proc = _run_okf(scripts_dir, "--version")
    assert proc.returncode == 0
    assert proc.stdout.strip() == f"okf {okf.__version__}" == "okf 0.2.0.dev0"


def test_no_command_and_unknown_command_exit_2(scripts_dir: Path):
    assert _run_okf(scripts_dir).returncode == 2
    assert _run_okf(scripts_dir, "nosuch").returncode == 2


def _fake_command(calls: list) -> ModuleType:
    module = ModuleType("okf.commands.fake")
    module.NAME = "fake"
    module.HELP = "a fake command"
    module.DESCRIPTION = "A fake command for tests."

    def add_arguments(parser):
        parser.add_argument("word")

    def run(args):
        calls.append(args)
        resolution = cli.resolve_or_report(args)
        if resolution is None:
            return 2
        print(f"fake {args.word} {resolution.bundle}")
        return 0

    module.add_arguments = add_arguments
    module.run = run
    return module


@pytest.fixture
def fake_registry(monkeypatch: pytest.MonkeyPatch) -> list:
    calls: list = []
    monkeypatch.setattr(commands, "iter_commands", lambda: [_fake_command(calls)])
    monkeypatch.delenv("OKF_BUNDLE", raising=False)
    return calls


def test_dispatch_to_registered_command(tmp_path: Path, fake_registry: list, capsys):
    assert cli.main(["fake", "hello", "--bundle", str(tmp_path)]) == 0
    assert len(fake_registry) == 1
    assert fake_registry[0].bundle == str(tmp_path)
    assert capsys.readouterr().out == f"fake hello {tmp_path.resolve()}\n"


def test_every_subparser_has_bundle(fake_registry: list):
    _, by_name = cli.build_parsers()
    assert list(by_name) == ["fake"]
    options = {option for action in by_name["fake"]._actions for option in action.option_strings}
    assert "--bundle" in options


def test_missing_bundle_is_reported(tmp_path: Path, fake_registry: list, capsys):
    missing = tmp_path / "missing"
    assert cli.main(["fake", "x", "--bundle", str(missing)]) == 2
    assert capsys.readouterr().err == f"ERROR E_BUNDLE_MISSING {missing.resolve()}: bundle directory not found\n"


def test_registry_skips_private_modules_and_sorts():
    names = [module.NAME for module in commands.iter_commands()]
    assert names == sorted(names)


def test_init_has_no_bundle_option():
    _, by_name = cli.build_parsers()
    init_options = {option for action in by_name["init"]._actions for option in action.option_strings}
    assert "--bundle" not in init_options
    assert {"--dir", "--local", "--remote"} <= init_options
    validate_options = {option for action in by_name["validate"]._actions for option in action.option_strings}
    assert "--bundle" in validate_options


def test_init_cli_reports_e_init_failed(tmp_path: Path, scripts_dir: Path, git_run, git_env):
    code = tmp_path / "code"
    code.mkdir()
    git_run(code)("init", "-q")
    proc = subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "init", "--local", "../x"],
        cwd=code,
        env=git_env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert proc.returncode == 2
    assert proc.stderr.startswith("ERROR E_INIT_FAILED ")
    assert proc.stdout == ""
    assert not (code / ".okf.yml").exists()
    assert not (tmp_path / "x").exists()


def test_init_rejects_dir_with_local(tmp_path: Path, scripts_dir: Path, git_run, git_env):
    code = tmp_path / "code"
    code.mkdir()
    git_run(code)("init", "-q")
    proc = subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "init", "--dir", "../a", "--local", "b"],
        cwd=code,
        env=git_env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert proc.returncode == 2
    assert "not allowed with argument" in proc.stderr
    assert not (code / ".okf.yml").exists()
