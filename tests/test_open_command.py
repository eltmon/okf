"""Tests for okf.py open: the viewer command (OKF-8 WI-3)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import okf.commands.open as open_command
from okf.cli import main


class FakeProbes:
    def __init__(self, which: dict[str, str] | None = None, run: dict[tuple[str, ...], tuple[int, str] | None] | None = None):
        self._which = which or {}
        self._run = run or {}

    def which(self, name: str) -> str | None:
        return self._which.get(name)

    def run(self, argv: list[str], cwd: Path | None = None) -> tuple[int, str] | None:
        return self._run.get(tuple(argv))

    def get_json(self, url: str) -> tuple[Any | None, str | None]:
        raise NotImplementedError


class Recorder:
    def __init__(self, result: Any = None, results: list[Any] | None = None):
        self.calls: list[dict[str, Any]] = []
        self._result = result if result is not None else SimpleNamespace(returncode=0, stdout="")
        self._results = results

    def __call__(self, argv: list[str], cwd: Path | None = None, check: bool = False, capture_output: bool = False, text: bool = False):
        self.calls.append({"argv": list(argv), "cwd": cwd, "capture_output": capture_output})
        if self._results is not None:
            outcome = self._results[len(self.calls) - 1]
        else:
            outcome = self._result
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def _bundle(tmp_path: Path) -> Path:
    bundle = tmp_path / "kb"
    bundle.mkdir()
    return bundle


def _main(capsys, *args: str) -> tuple[int, str, str]:
    code = main(list(args))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_dry_run_prints_launch_line(monkeypatch, tmp_path, capsys):
    bundle = _bundle(tmp_path)
    probes = FakeProbes(
        which={"npx": "/fake/npx", "node": "/fake/node"},
        run={("/fake/node", "--version"): (0, "v22.1.0\n")},
    )
    monkeypatch.setattr(open_command, "SystemProbes", lambda: probes)
    recorder = Recorder()
    monkeypatch.setattr(open_command.subprocess, "run", recorder)

    code, out, err = _main(capsys, "open", "--bundle", str(bundle), "--dry-run", "--no-browser")

    resolved = bundle.resolve()
    assert out == f"okf open: npx: /fake/npx @overdeck/okf {resolved} --no-open\n"
    assert err == ""
    assert recorder.calls == []
    assert code == 0


def test_ok_tier_runs_init_then_start_on_snapshot(monkeypatch, tmp_path, capsys):
    bundle = _bundle(tmp_path)
    probes = FakeProbes(which={"ok": "/fake/ok"})
    monkeypatch.setattr(open_command, "SystemProbes", lambda: probes)
    recorder = Recorder()
    monkeypatch.setattr(open_command.subprocess, "run", recorder)

    code, out, err = _main(capsys, "open", "--bundle", str(bundle), "--viewer", "ok", "--no-browser")

    assert code == 0
    assert err == ""
    assert "Viewer: http://127.0.0.1:" in out
    assert len(recorder.calls) == 2

    init_call, start_call = recorder.calls
    assert init_call["argv"][0] == "/fake/ok"
    assert "init" in init_call["argv"]
    assert start_call["argv"][0] == "/fake/ok"
    assert "start" in start_call["argv"]

    snapshot_index = init_call["argv"].index("--cwd") + 1
    snapshot = Path(init_call["argv"][snapshot_index])
    assert snapshot != bundle.resolve()
    assert start_call["argv"][start_call["argv"].index("--cwd") + 1] == str(snapshot)
    assert not snapshot.parent.exists()


def test_runs_viewer_in_foreground(monkeypatch, tmp_path, capsys):
    bundle = _bundle(tmp_path)
    probes = FakeProbes(
        which={"npx": "/fake/npx", "node": "/fake/node"},
        run={("/fake/node", "--version"): (0, "v22.1.0\n")},
    )
    monkeypatch.setattr(open_command, "SystemProbes", lambda: probes)
    recorder = Recorder(result=SimpleNamespace(returncode=0, stdout=""))
    monkeypatch.setattr(open_command.subprocess, "run", recorder)

    code, out, err = _main(capsys, "open", "--bundle", str(bundle))

    assert code == 0
    assert len(recorder.calls) == 1
    resolved = bundle.resolve()
    assert recorder.calls[0]["argv"] == ["/fake/npx", "@overdeck/okf", str(resolved)]
    assert recorder.calls[0]["cwd"] is None


@pytest.mark.parametrize("outcome", [SimpleNamespace(returncode=0), SimpleNamespace(returncode=130), SimpleNamespace(returncode=-2), KeyboardInterrupt()])
def test_sigint_return_is_success(monkeypatch, tmp_path, capsys, outcome):
    bundle = _bundle(tmp_path)
    probes = FakeProbes(
        which={"npx": "/fake/npx", "node": "/fake/node"},
        run={("/fake/node", "--version"): (0, "v22.1.0\n")},
    )
    monkeypatch.setattr(open_command, "SystemProbes", lambda: probes)
    recorder = Recorder(result=outcome)
    monkeypatch.setattr(open_command.subprocess, "run", recorder)

    code, _out, err = _main(capsys, "open", "--bundle", str(bundle))

    assert code == 0
    assert err == ""


def test_viewer_failure_is_e_viewer_failed(monkeypatch, tmp_path, capsys):
    bundle = _bundle(tmp_path)
    probes = FakeProbes(
        which={"npx": "/fake/npx", "node": "/fake/node"},
        run={("/fake/node", "--version"): (0, "v22.1.0\n")},
    )
    monkeypatch.setattr(open_command, "SystemProbes", lambda: probes)
    recorder = Recorder(result=SimpleNamespace(returncode=3))
    monkeypatch.setattr(open_command.subprocess, "run", recorder)

    code, _out, err = _main(capsys, "open", "--bundle", str(bundle))

    resolved = bundle.resolve()
    assert code == 2
    assert err == f"ERROR E_VIEWER_FAILED {resolved}: npx exited with code 3\n"
    assert len(recorder.calls) == 1


def test_bad_port_exits_2(tmp_path):
    bundle = _bundle(tmp_path)
    with pytest.raises(SystemExit) as excinfo:
        main(["open", "--bundle", str(bundle), "--port", "70000"])
    assert excinfo.value.code == 2
