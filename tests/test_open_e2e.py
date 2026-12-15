"""Subprocess tests for okf.py open with stub pan/npx/node/ok binaries (OKF-8 WI-4).

Every test's PATH holds only a stub directory: a real pan, npx, node, ok or git
is never on PATH here (H3). Stubs are Python scripts on that stub directory;
each appends a JSON line to $OKF_STUB_LOG and exits $OKF_STUB_EXIT (default 0).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

import pytest

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "v02_full"

PAN_BODY = """
argv = sys.argv[1:]
entry = {"bin": "pan", "argv": argv, "cwd": os.getcwd()}
log_path = os.environ.get("OKF_STUB_LOG")
if log_path:
    with open(log_path, "a") as fh:
        fh.write(json.dumps(entry) + "\\n")
if argv[-1:] == ["--help"]:
    print("usage: pan knowledge open [--native]")
    sys.exit(0)
sys.exit(int(os.environ.get("OKF_STUB_EXIT", "0")))
"""

NODE_BODY = """
argv = sys.argv[1:]
entry = {"bin": "node", "argv": argv, "cwd": os.getcwd()}
log_path = os.environ.get("OKF_STUB_LOG")
if log_path:
    with open(log_path, "a") as fh:
        fh.write(json.dumps(entry) + "\\n")
if argv == ["--version"]:
    print(os.environ.get("OKF_STUB_NODE", "v22.1.0"))
    sys.exit(0)
sys.exit(int(os.environ.get("OKF_STUB_EXIT", "0")))
"""

NPX_BODY = """
argv = sys.argv[1:]
entry = {"bin": "npx", "argv": argv, "cwd": os.getcwd()}
log_path = os.environ.get("OKF_STUB_LOG")
if log_path:
    with open(log_path, "a") as fh:
        fh.write(json.dumps(entry) + "\\n")
sys.exit(int(os.environ.get("OKF_STUB_EXIT", "0")))
"""

NPX_TREE_BODY = """
import time as _time
argv = sys.argv[1:]
grandchild_pid = os.fork()
if grandchild_pid == 0:
    _time.sleep(30)
    os._exit(0)
entry = {"bin": "npx", "argv": argv, "cwd": os.getcwd(), "pid": os.getpid(), "grandchild_pid": grandchild_pid}
log_path = os.environ.get("OKF_STUB_LOG")
if log_path:
    with open(log_path, "a") as fh:
        fh.write(json.dumps(entry) + "\\n")
os.waitpid(grandchild_pid, 0)
sys.exit(int(os.environ.get("OKF_STUB_EXIT", "0")))
"""

OK_BODY = """
import time as _time
argv = sys.argv[1:]
cwd_arg = argv[argv.index("--cwd") + 1] if "--cwd" in argv else None
marker_exists = os.path.exists(os.path.join(cwd_arg, ".git", "MARKER")) if cwd_arg else False
entry = {"bin": "ok", "argv": argv, "cwd": os.getcwd(), "git_marker_exists": marker_exists, "pid": os.getpid()}
log_path = os.environ.get("OKF_STUB_LOG")
if log_path:
    with open(log_path, "a") as fh:
        fh.write(json.dumps(entry) + "\\n")
if "start" in argv and cwd_arg is not None:
    with open(os.path.join(cwd_arg, "edited.md"), "w") as fh:
        fh.write("edit\\n")
sleep_seconds = float(os.environ.get("OKF_STUB_SLEEP", "0"))
if sleep_seconds and "start" in argv:
    _time.sleep(sleep_seconds)
sys.exit(int(os.environ.get("OKF_STUB_EXIT", "0")))
"""

OK_TREE_BODY = """
import time as _time
argv = sys.argv[1:]
log_path = os.environ.get("OKF_STUB_LOG")

def _log(entry):
    if log_path:
        with open(log_path, "a") as fh:
            fh.write(json.dumps(entry) + "\\n")

if "start" in argv:
    grandchild_pid = os.fork()
    if grandchild_pid == 0:
        os.setsid()
        _time.sleep(30)
        os._exit(0)
    _log({"bin": "ok", "argv": argv, "cwd": os.getcwd(), "pid": os.getpid(), "grandchild_pid": grandchild_pid})
    _time.sleep(30)
    sys.exit(0)

_log({"bin": "ok", "argv": argv, "cwd": os.getcwd(), "pid": os.getpid()})
sys.exit(int(os.environ.get("OKF_STUB_EXIT", "0")))
"""


def _stub(directory: Path, name: str, body: str) -> None:
    path = directory / name
    path.write_text(f"#!{sys.executable}\nimport json, os, sys\n{body}", encoding="utf-8")
    path.chmod(0o755)


STUB_BODIES = {"pan": PAN_BODY, "node": NODE_BODY, "npx": NPX_BODY, "ok": OK_BODY}


def _make_env(tmp_path: Path, binaries: list[str], overrides: dict[str, str] | None = None) -> tuple[dict[str, str], Path]:
    stub_dir = tmp_path / "stub-bin"
    stub_dir.mkdir()
    bodies = {**STUB_BODIES, **(overrides or {})}
    for name in binaries:
        _stub(stub_dir, name, bodies[name])
    log_path = tmp_path / "stub.log"
    env = dict(os.environ)
    env["PATH"] = str(stub_dir)
    env["OKF_STUB_LOG"] = str(log_path)
    env.pop("OKF_BUNDLE", None)
    return env, log_path


def _log_entries(log_path: Path) -> list[dict]:
    if not log_path.exists():
        return []
    return [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _run_open(scripts_dir: Path, env: dict[str, str], cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "open", *args],
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def test_pan_tier_via_pointer(tmp_path: Path, scripts_dir: Path):
    project = tmp_path / "project"
    project.mkdir()
    (project / ".git").mkdir()
    (project / ".okf.yml").write_text("bundle: kb\n", encoding="utf-8")
    shutil.copytree(FIXTURE, project / "kb")

    env, log_path = _make_env(tmp_path, ["pan"])
    proc = _run_open(scripts_dir, env, project, "--no-browser")

    assert proc.returncode == 0, proc.stderr
    entries = [entry for entry in _log_entries(log_path) if entry["bin"] == "pan"]
    launches = [entry for entry in entries if entry["argv"][-1:] != ["--help"]]
    assert len(launches) == 1
    assert launches[0]["argv"] == ["knowledge", "open", "--native", "--no-browser"]
    assert Path(launches[0]["cwd"]) == project.resolve()


def test_flag_bundle_uses_npx(tmp_path: Path, scripts_dir: Path):
    project = tmp_path / "project"
    project.mkdir()
    (project / ".git").mkdir()
    (project / ".okf.yml").write_text("bundle: kb\n", encoding="utf-8")
    kb = project / "kb"
    shutil.copytree(FIXTURE, kb)

    env, log_path = _make_env(tmp_path, ["pan", "node", "npx"])
    proc = _run_open(scripts_dir, env, project, "--bundle", "kb", "--no-browser")

    assert proc.returncode == 0, proc.stderr
    entries = _log_entries(log_path)
    assert [entry for entry in entries if entry["bin"] == "pan"] == []
    npx_calls = [entry for entry in entries if entry["bin"] == "npx"]
    assert len(npx_calls) == 1
    assert npx_calls[0]["argv"] == ["@overdeck/okf", str(kb.resolve()), "--no-open"]


def test_no_viewer_with_no_install(tmp_path: Path, scripts_dir: Path):
    bundle = tmp_path / "kb"
    shutil.copytree(FIXTURE, bundle)

    env, _log_path = _make_env(tmp_path, ["npx", "node"])
    proc = _run_open(scripts_dir, env, tmp_path, "--bundle", "kb", "--no-install")

    assert proc.returncode == 2
    assert "ERROR E_NO_VIEWER" in proc.stderr
    assert str(bundle.resolve()) in proc.stderr
    assert "npx @overdeck/okf" in proc.stderr


def test_viewer_ok_uses_snapshot(tmp_path: Path, scripts_dir: Path):
    bundle = tmp_path / "kb"
    shutil.copytree(FIXTURE, bundle)
    (bundle / ".git").mkdir()
    (bundle / ".git" / "MARKER").write_text("x", encoding="utf-8")

    before_mtime = os.stat(bundle).st_mtime_ns
    before_files = sorted(str(path.relative_to(bundle)) for path in bundle.rglob("*"))

    env, log_path = _make_env(tmp_path, ["ok"])
    proc = _run_open(scripts_dir, env, tmp_path, "--bundle", "kb", "--viewer", "ok", "--no-browser")

    assert proc.returncode == 0, proc.stderr
    entries = [entry for entry in _log_entries(log_path) if entry["bin"] == "ok"]
    assert len(entries) == 2
    init_entry, start_entry = entries
    assert "init" in init_entry["argv"]
    assert "start" in start_entry["argv"]
    snapshot = Path(init_entry["argv"][init_entry["argv"].index("--cwd") + 1])
    assert snapshot != bundle.resolve()
    assert init_entry["git_marker_exists"] is False
    assert start_entry["git_marker_exists"] is False

    assert not (bundle / "edited.md").exists()
    assert not (bundle / ".ok").exists()
    assert os.stat(bundle).st_mtime_ns == before_mtime
    assert sorted(str(path.relative_to(bundle)) for path in bundle.rglob("*")) == before_files
    assert not snapshot.parent.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals only")
def test_sigterm_stops_viewer_and_removes_snapshot(tmp_path: Path, scripts_dir: Path):
    bundle = tmp_path / "kb"
    shutil.copytree(FIXTURE, bundle)

    env, log_path = _make_env(tmp_path, ["ok"])
    env["OKF_STUB_SLEEP"] = "30"

    proc = subprocess.Popen(
        [sys.executable, str(scripts_dir / "okf.py"), "open", "--bundle", "kb", "--viewer", "ok", "--no-browser"],
        cwd=tmp_path,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 5
        stub_pid = None
        while time.monotonic() < deadline:
            entries = [entry for entry in _log_entries(log_path) if entry["bin"] == "ok" and "start" in entry["argv"]]
            if entries:
                stub_pid = entries[0]["pid"]
                break
            time.sleep(0.05)
        assert stub_pid is not None, "ok stub never logged a start call"

        os.kill(proc.pid, signal.SIGTERM)
        returncode = proc.wait(timeout=10)
        assert returncode == 0

        deadline = time.monotonic() + 5
        stub_alive = True
        while time.monotonic() < deadline:
            try:
                os.kill(stub_pid, 0)
            except ProcessLookupError:
                stub_alive = False
                break
            time.sleep(0.05)
        assert not stub_alive

        init_entry = [entry for entry in _log_entries(log_path) if entry["bin"] == "ok" and "init" in entry["argv"]][0]
        snapshot = Path(init_entry["argv"][init_entry["argv"].index("--cwd") + 1])
        assert not snapshot.parent.exists()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals/fork only")
def test_sigterm_kills_a_non_exec_grandchild_too(tmp_path: Path, scripts_dir: Path):
    """npx and ok each serve from a grandchild; a stub that execs can't catch a leaked one (review finding)."""
    bundle = tmp_path / "kb"
    shutil.copytree(FIXTURE, bundle)

    env, log_path = _make_env(tmp_path, ["npx", "node"], overrides={"npx": NPX_TREE_BODY})

    proc = subprocess.Popen(
        [sys.executable, str(scripts_dir / "okf.py"), "open", "--bundle", "kb", "--no-browser"],
        cwd=tmp_path,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 5
        grandchild_pid = None
        while time.monotonic() < deadline:
            entries = [entry for entry in _log_entries(log_path) if entry["bin"] == "npx"]
            if entries:
                grandchild_pid = entries[0]["grandchild_pid"]
                break
            time.sleep(0.05)
        assert grandchild_pid is not None, "npx stub never logged its grandchild pid"
        os.kill(grandchild_pid, 0)  # still alive before we signal anything

        os.kill(proc.pid, signal.SIGTERM)
        returncode = proc.wait(timeout=10)
        assert returncode == 0

        deadline = time.monotonic() + 5
        grandchild_alive = True
        while time.monotonic() < deadline:
            try:
                os.kill(grandchild_pid, 0)
            except ProcessLookupError:
                grandchild_alive = False
                break
            time.sleep(0.05)
        assert not grandchild_alive, "the grandchild outlived SIGTERM to okf.py open"
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        if grandchild_pid is not None:
            try:
                os.kill(grandchild_pid, signal.SIGKILL)
            except OSError:
                pass


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals/fork only")
def test_sigterm_kills_oks_detached_ui_sibling_too(tmp_path: Path, scripts_dir: Path):
    """The real ok 0.35.1 spawns its `ui` server with setsid(), in its own session and
    process group, separate from open-knowledge-server's (review finding, cycle 2).
    A stub that reproduces that shape must still have its grandchild killed."""
    bundle = tmp_path / "kb"
    shutil.copytree(FIXTURE, bundle)

    env, log_path = _make_env(tmp_path, ["ok"], overrides={"ok": OK_TREE_BODY})

    proc = subprocess.Popen(
        [sys.executable, str(scripts_dir / "okf.py"), "open", "--bundle", "kb", "--viewer", "ok", "--no-browser"],
        cwd=tmp_path,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    grandchild_pid = None
    try:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            entries = [entry for entry in _log_entries(log_path) if entry.get("bin") == "ok" and "grandchild_pid" in entry]
            if entries:
                grandchild_pid = entries[0]["grandchild_pid"]
                stub_pid = entries[0]["pid"]
                break
            time.sleep(0.05)
        assert grandchild_pid is not None, "ok stub never logged its detached grandchild pid"
        os.kill(grandchild_pid, 0)  # still alive before we signal anything
        assert os.getpgid(grandchild_pid) != os.getpgid(stub_pid), "test setup bug: grandchild did not detach into its own group"

        os.kill(proc.pid, signal.SIGTERM)
        returncode = proc.wait(timeout=10)
        assert returncode == 0

        deadline = time.monotonic() + 5
        grandchild_alive = True
        while time.monotonic() < deadline:
            try:
                os.kill(grandchild_pid, 0)
            except ProcessLookupError:
                grandchild_alive = False
                break
            time.sleep(0.05)
        assert not grandchild_alive, "ok's detached grandchild outlived SIGTERM to okf.py open"
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        if grandchild_pid is not None:
            try:
                os.kill(grandchild_pid, signal.SIGKILL)
            except OSError:
                pass


def test_auto_ignores_installed_ok(tmp_path: Path, scripts_dir: Path):
    bundle = tmp_path / "kb"
    shutil.copytree(FIXTURE, bundle)

    env, log_path = _make_env(tmp_path, ["ok"])
    proc = _run_open(scripts_dir, env, tmp_path, "--bundle", "kb")

    assert proc.returncode == 2
    assert _log_entries(log_path) == []
    assert "okf.py open --viewer ok" in proc.stderr
