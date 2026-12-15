"""Tests for okf.py open: the viewer command (OKF-8 WI-3)."""

from __future__ import annotations

from pathlib import Path
import subprocess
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
    """Fakes subprocess.run, used only for the short "ok init" call."""

    def __init__(self, result: Any = None, results: list[Any] | None = None):
        self.calls: list[dict[str, Any]] = []
        self._result = result if result is not None else SimpleNamespace(returncode=0, stdout="", stderr="")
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


class FakePopen:
    """Fakes subprocess.Popen, used for the long-running viewer process."""

    def __init__(self, argv, cwd=None, start_new_session=False, *, returncode=0, wait_effects=None):
        self.argv = list(argv)
        self.cwd = cwd
        self.start_new_session = start_new_session
        self.pid = 999999
        self._returncode = returncode
        self._wait_effects = list(wait_effects) if wait_effects is not None else None
        self.wait_calls = 0

    def wait(self, timeout: float | None = None):
        self.wait_calls += 1
        if self._wait_effects:
            effect = self._wait_effects.pop(0)
            if isinstance(effect, BaseException):
                raise effect
            return effect
        return self._returncode


class PopenFactory:
    def __init__(self, *, returncode: int = 0, wait_effects: list[Any] | None = None, oserror: OSError | None = None):
        self.calls: list[dict[str, Any]] = []
        self.instances: list[FakePopen] = []
        self._returncode = returncode
        self._wait_effects = wait_effects
        self._oserror = oserror

    def __call__(self, argv, cwd=None, start_new_session=False):
        self.calls.append({"argv": list(argv), "cwd": cwd, "start_new_session": start_new_session})
        if self._oserror is not None:
            raise self._oserror
        instance = FakePopen(argv, cwd=cwd, start_new_session=start_new_session, returncode=self._returncode, wait_effects=self._wait_effects)
        self.instances.append(instance)
        return instance


def _patch_group_kill(
    monkeypatch,
    *,
    gone_after_probes: int = 1,
    descendants: list[tuple[int, int]] | None = None,
    pgid_by_pid: dict[int, int] | None = None,
) -> dict[str, list[Any]]:
    """Replace os.getpgid/os.killpg and _list_pid_parents so SIGTERM/SIGINT handling
    never touches real processes.

    `descendants` are the (pid, ppid) pairs _list_pid_parents reports; the
    default means the direct child (999999) has no further descendants.
    `pgid_by_pid` maps a pid to its process group for getpgid; a pid not
    listed maps to itself, so by default every pid is its own group.

    A killpg(pgid, 0) liveness probe reports that one group gone (raises
    ProcessLookupError) starting from its `gone_after_probes`-th call for
    that group, so _wait_for_exit's polling loop resolves after that many
    checks instead of spinning through GROUP_POLL_MAX_ATTEMPTS. time.sleep
    is also stubbed out, since that loop sleeps between probes.
    """
    calls: dict[str, list[Any]] = {"getpgid": [], "killpg": []}
    probe_calls: dict[int, int] = {}
    pgid_map = pgid_by_pid or {}

    def fake_getpgid(pid: int) -> int:
        calls["getpgid"].append(pid)
        return pgid_map.get(pid, pid)

    def fake_killpg(pgid: int, sig: int) -> None:
        calls["killpg"].append((pgid, sig))
        if sig == 0:
            probe_calls[pgid] = probe_calls.get(pgid, 0) + 1
            if probe_calls[pgid] >= gone_after_probes:
                raise ProcessLookupError()

    monkeypatch.setattr(open_command.os, "getpgid", fake_getpgid)
    monkeypatch.setattr(open_command.os, "killpg", fake_killpg)
    monkeypatch.setattr(open_command.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(open_command, "_list_pid_parents", lambda: descendants or [(999999, 1)])
    return calls


def _bundle(tmp_path: Path) -> Path:
    bundle = tmp_path / "kb"
    bundle.mkdir()
    return bundle


def _main(capsys, *args: str) -> tuple[int, str, str]:
    code = main(list(args))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _npx_probes() -> FakeProbes:
    return FakeProbes(
        which={"npx": "/fake/npx", "node": "/fake/node"},
        run={("/fake/node", "--version"): (0, "v22.1.0\n")},
    )


def test_dry_run_prints_launch_line(monkeypatch, tmp_path, capsys):
    bundle = _bundle(tmp_path)
    monkeypatch.setattr(open_command, "SystemProbes", lambda: _npx_probes())
    run_recorder = Recorder()
    popen_factory = PopenFactory()
    monkeypatch.setattr(open_command.subprocess, "run", run_recorder)
    monkeypatch.setattr(open_command.subprocess, "Popen", popen_factory)

    code, out, err = _main(capsys, "open", "--bundle", str(bundle), "--dry-run", "--no-browser")

    resolved = bundle.resolve()
    assert out == f"okf open: npx: /fake/npx @overdeck/okf {resolved} --no-open\n"
    assert err == ""
    assert run_recorder.calls == []
    assert popen_factory.calls == []
    assert code == 0


def test_ok_tier_runs_init_then_start_on_snapshot(monkeypatch, tmp_path, capsys):
    bundle = _bundle(tmp_path)
    probes = FakeProbes(which={"ok": "/fake/ok"})
    monkeypatch.setattr(open_command, "SystemProbes", lambda: probes)
    run_recorder = Recorder()
    popen_factory = PopenFactory(returncode=0)
    monkeypatch.setattr(open_command.subprocess, "run", run_recorder)
    monkeypatch.setattr(open_command.subprocess, "Popen", popen_factory)

    code, out, err = _main(capsys, "open", "--bundle", str(bundle), "--viewer", "ok", "--no-browser")

    assert code == 0
    assert err == ""
    assert "Viewer: http://127.0.0.1:" in out

    assert len(run_recorder.calls) == 1
    init_call = run_recorder.calls[0]
    assert init_call["argv"][0] == "/fake/ok"
    assert "init" in init_call["argv"]

    assert len(popen_factory.calls) == 1
    start_call = popen_factory.calls[0]
    assert start_call["argv"][0] == "/fake/ok"
    assert "start" in start_call["argv"]
    assert start_call["start_new_session"] is True

    snapshot_index = init_call["argv"].index("--cwd") + 1
    snapshot = Path(init_call["argv"][snapshot_index])
    assert snapshot != bundle.resolve()
    assert start_call["argv"][start_call["argv"].index("--cwd") + 1] == str(snapshot)
    assert not snapshot.parent.exists()


def test_ok_tier_port_zero_allocates_a_free_port(monkeypatch, tmp_path, capsys):
    bundle = _bundle(tmp_path)
    probes = FakeProbes(which={"ok": "/fake/ok"})
    monkeypatch.setattr(open_command, "SystemProbes", lambda: probes)
    monkeypatch.setattr(open_command.subprocess, "run", Recorder())
    popen_factory = PopenFactory(returncode=0)
    monkeypatch.setattr(open_command.subprocess, "Popen", popen_factory)

    code, out, _err = _main(capsys, "open", "--bundle", str(bundle), "--viewer", "ok", "--no-browser", "--port", "0")

    assert code == 0
    assert "Viewer: http://127.0.0.1:0/" not in out
    start_call = popen_factory.calls[0]
    ui_port = start_call["argv"][start_call["argv"].index("--ui-port") + 1]
    assert ui_port != "0"


def test_ok_init_failure_reports_e_viewer_failed_with_stderr_tail(monkeypatch, tmp_path, capsys):
    bundle = _bundle(tmp_path)
    probes = FakeProbes(which={"ok": "/fake/ok"})
    monkeypatch.setattr(open_command, "SystemProbes", lambda: probes)
    run_recorder = Recorder(result=SimpleNamespace(returncode=1, stdout="", stderr="boom\nlast line\n"))
    popen_factory = PopenFactory()
    monkeypatch.setattr(open_command.subprocess, "run", run_recorder)
    monkeypatch.setattr(open_command.subprocess, "Popen", popen_factory)

    code, _out, err = _main(capsys, "open", "--bundle", str(bundle), "--viewer", "ok", "--no-browser")

    assert code == 2
    assert "ok init exited with code 1" in err
    assert "last line" in err
    assert popen_factory.calls == []


def test_runs_viewer_in_foreground(monkeypatch, tmp_path, capsys):
    bundle = _bundle(tmp_path)
    monkeypatch.setattr(open_command, "SystemProbes", lambda: _npx_probes())
    popen_factory = PopenFactory(returncode=0)
    monkeypatch.setattr(open_command.subprocess, "Popen", popen_factory)

    code, out, err = _main(capsys, "open", "--bundle", str(bundle))

    assert code == 0
    assert len(popen_factory.calls) == 1
    resolved = bundle.resolve()
    assert popen_factory.calls[0]["argv"] == ["/fake/npx", "@overdeck/okf", str(resolved)]
    assert popen_factory.calls[0]["cwd"] is None
    assert popen_factory.calls[0]["start_new_session"] is True


@pytest.mark.parametrize("returncode", [0, 130, -2])
def test_clean_exit_codes_are_success(monkeypatch, tmp_path, capsys, returncode):
    bundle = _bundle(tmp_path)
    monkeypatch.setattr(open_command, "SystemProbes", lambda: _npx_probes())
    monkeypatch.setattr(open_command.subprocess, "Popen", PopenFactory(returncode=returncode))

    code, _out, err = _main(capsys, "open", "--bundle", str(bundle))

    assert code == 0
    assert err == ""


def test_sigint_return_is_success(monkeypatch, tmp_path, capsys):
    bundle = _bundle(tmp_path)
    monkeypatch.setattr(open_command, "SystemProbes", lambda: _npx_probes())
    group_calls = _patch_group_kill(monkeypatch)
    popen_factory = PopenFactory(wait_effects=[KeyboardInterrupt(), 0])
    monkeypatch.setattr(open_command.subprocess, "Popen", popen_factory)

    code, _out, err = _main(capsys, "open", "--bundle", str(bundle))

    assert code == 0
    assert err == ""
    assert (999999, open_command.signal.SIGTERM) in group_calls["killpg"]
    assert (999999, open_command.signal.SIGKILL) not in group_calls["killpg"]


def test_stop_signals_every_descendant_process_group(monkeypatch, tmp_path, capsys):
    """ok's `ui` sibling calls setsid() into its own session, a different process
    group from the direct child's: the fix must track pid descendants, not just
    the direct child's own pgid, and signal every distinct group it finds."""
    bundle = _bundle(tmp_path)
    monkeypatch.setattr(open_command, "SystemProbes", lambda: _npx_probes())
    group_calls = _patch_group_kill(
        monkeypatch,
        descendants=[(555555, 999999)],
        pgid_by_pid={999999: 999999, 555555: 555555},
    )
    popen_factory = PopenFactory(wait_effects=[KeyboardInterrupt(), 0])
    monkeypatch.setattr(open_command.subprocess, "Popen", popen_factory)

    code, _out, err = _main(capsys, "open", "--bundle", str(bundle))

    assert code == 0
    assert err == ""
    sigterm_targets = {pgid for pgid, sig in group_calls["killpg"] if sig == open_command.signal.SIGTERM}
    assert sigterm_targets == {999999, 555555}


def test_lingering_grandchild_after_direct_child_exit_escalates_to_sigkill(monkeypatch, tmp_path, capsys):
    """The direct child can exit while a grandchild (npx/ok's real server) lingers."""
    bundle = _bundle(tmp_path)
    monkeypatch.setattr(open_command, "SystemProbes", lambda: _npx_probes())
    group_calls = _patch_group_kill(monkeypatch, gone_after_probes=45)
    popen_factory = PopenFactory(wait_effects=[KeyboardInterrupt(), 0, 0])
    monkeypatch.setattr(open_command.subprocess, "Popen", popen_factory)

    code, _out, err = _main(capsys, "open", "--bundle", str(bundle))

    assert code == 0
    assert err == ""
    sigterm_sends = [call for call in group_calls["killpg"] if call == (999999, open_command.signal.SIGTERM)]
    sigkill_sends = [call for call in group_calls["killpg"] if call == (999999, open_command.signal.SIGKILL)]
    assert len(sigterm_sends) == 1
    assert len(sigkill_sends) == 1, "a grandchild outliving the direct child must still get SIGKILL on the group"


def test_sigterm_escalates_to_sigkill_after_grace_period(monkeypatch, tmp_path, capsys):
    bundle = _bundle(tmp_path)
    monkeypatch.setattr(open_command, "SystemProbes", lambda: _npx_probes())
    group_calls = _patch_group_kill(monkeypatch)
    popen_factory = PopenFactory(
        wait_effects=[KeyboardInterrupt(), subprocess.TimeoutExpired(cmd=["npx"], timeout=open_command.TERMINATE_GRACE_SECONDS), 0]
    )
    monkeypatch.setattr(open_command.subprocess, "Popen", popen_factory)

    code, _out, err = _main(capsys, "open", "--bundle", str(bundle))

    assert code == 0
    assert err == ""
    sigterm_sends = [call for call in group_calls["killpg"] if call == (999999, open_command.signal.SIGTERM)]
    sigkill_sends = [call for call in group_calls["killpg"] if call == (999999, open_command.signal.SIGKILL)]
    assert len(sigterm_sends) == 1
    assert len(sigkill_sends) == 1
    assert group_calls["killpg"].index((999999, open_command.signal.SIGTERM)) < group_calls["killpg"].index(
        (999999, open_command.signal.SIGKILL)
    )


def test_viewer_failure_is_e_viewer_failed(monkeypatch, tmp_path, capsys):
    bundle = _bundle(tmp_path)
    monkeypatch.setattr(open_command, "SystemProbes", lambda: _npx_probes())
    popen_factory = PopenFactory(returncode=3)
    monkeypatch.setattr(open_command.subprocess, "Popen", popen_factory)

    code, _out, err = _main(capsys, "open", "--bundle", str(bundle))

    resolved = bundle.resolve()
    assert code == 2
    assert err == f"ERROR E_VIEWER_FAILED {resolved}: npx exited with code 3\n"
    assert len(popen_factory.calls) == 1


def test_bad_port_exits_2(tmp_path):
    bundle = _bundle(tmp_path)
    with pytest.raises(SystemExit) as excinfo:
        main(["open", "--bundle", str(bundle), "--port", "70000"])
    assert excinfo.value.code == 2
