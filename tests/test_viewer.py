"""Tests for scripts/okf/viewer.py: tier planning for okf.py open (OKF-8 D4)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from okf.resolve import Resolution
from okf.viewer import Launch, NoViewer, ok_init_argv, ok_start_argv, no_viewer_lines, plan_viewer


class FakeProbes:
    def __init__(
        self,
        which: dict[str, str] | None = None,
        run: dict[tuple[str, ...], tuple[int, str] | None] | None = None,
    ):
        self._which = which or {}
        self._run = run or {}
        self.run_calls: list[tuple[str, ...]] = []

    def which(self, name: str) -> str | None:
        return self._which.get(name)

    def run(self, argv: list[str], cwd: Path | None = None) -> tuple[int, str] | None:
        key = tuple(argv)
        self.run_calls.append(key)
        return self._run.get(key)

    def get_json(self, url: str) -> tuple[Any | None, str | None]:
        raise NotImplementedError


def _resolution(source: str, bundle: Path = Path("/kb"), pointer: Path | None = None) -> Resolution:
    return Resolution(bundle=bundle, source=source, pointer=pointer, exists=True, errors=())


def test_pan_tier_from_pointer():
    resolution = _resolution("okf.yml", pointer=Path("/proj/.okf.yml"))
    probes = FakeProbes(
        which={"pan": "pan"},
        run={("pan", "knowledge", "open", "--help"): (0, "usage: pan knowledge open [--native]")},
    )
    result = plan_viewer(resolution, probes, no_browser=True, port=4700)
    assert result == Launch(
        "pan",
        ("pan", "knowledge", "open", "--native", "--no-browser", "--port", "4700"),
        Path("/proj"),
    )


def test_pan_skipped_for_flag_bundle():
    resolution = _resolution("flag")
    probes = FakeProbes(
        which={"pan": "pan", "npx": "npx", "node": "node"},
        run={("node", "--version"): (0, "v22.1.0\n")},
    )
    result = plan_viewer(resolution, probes)
    assert isinstance(result, Launch)
    assert result.tier == "npx"
    assert probes.run_calls == [("node", "--version")]


def test_pan_without_native_falls_to_overdeck_okf():
    resolution = _resolution("okf.yml", pointer=Path("/proj/.okf.yml"))
    probes = FakeProbes(
        which={"pan": "pan", "overdeck-okf": "overdeck-okf"},
        run={("pan", "knowledge", "open", "--help"): (0, "usage: pan knowledge open")},
    )
    result = plan_viewer(resolution, probes)
    assert result == Launch("overdeck-okf", ("overdeck-okf", str(resolution.bundle)), None)


def test_npx_requires_node_22():
    resolution = _resolution("cwd")
    probes = FakeProbes(
        which={"npx": "npx", "node": "node"},
        run={("node", "--version"): (0, "v20.11.0\n")},
    )
    result = plan_viewer(resolution, probes)
    assert isinstance(result, NoViewer)
    assert "node: v20.11.0 is older than 22" in result.reasons


def test_no_install_skips_npx():
    resolution = _resolution("cwd")
    probes = FakeProbes(which={"npx": "npx", "node": "node"})
    result = plan_viewer(resolution, probes, no_install=True)
    assert isinstance(result, NoViewer)
    assert "npx: skipped (--no-install)" in result.reasons
    assert probes.run_calls == []


def test_auto_never_picks_ok():
    resolution = _resolution("cwd")
    probes = FakeProbes(which={"ok": "ok"})
    result = plan_viewer(resolution, probes)
    assert isinstance(result, NoViewer)
    assert result.ok_available is True


def test_viewer_ok():
    resolution = _resolution("cwd")
    present = FakeProbes(which={"ok": "ok"})
    assert plan_viewer(resolution, present, viewer="ok") == Launch("ok", ("ok",), None)

    absent = FakeProbes()
    result = plan_viewer(resolution, absent, viewer="ok")
    assert result == NoViewer(reasons=("ok: not on PATH",), ok_available=False)


def test_no_flags_when_not_requested():
    pan_resolution = _resolution("okf.yml", pointer=Path("/proj/.okf.yml"))
    pan_probes = FakeProbes(
        which={"pan": "pan"},
        run={("pan", "knowledge", "open", "--help"): (0, "usage: pan knowledge open [--native]")},
    )
    pan_result = plan_viewer(pan_resolution, pan_probes)
    assert isinstance(pan_result, Launch)
    assert "--no-browser" not in pan_result.argv
    assert "--port" not in pan_result.argv

    overdeck_resolution = _resolution("cwd")
    overdeck_probes = FakeProbes(which={"overdeck-okf": "overdeck-okf"})
    overdeck_result = plan_viewer(overdeck_resolution, overdeck_probes)
    assert isinstance(overdeck_result, Launch)
    assert "--no-open" not in overdeck_result.argv
    assert "--port" not in overdeck_result.argv

    npx_resolution = _resolution("cwd")
    npx_probes = FakeProbes(
        which={"npx": "npx", "node": "node"},
        run={("node", "--version"): (0, "v22.1.0\n")},
    )
    npx_result = plan_viewer(npx_resolution, npx_probes)
    assert isinstance(npx_result, Launch)
    assert "--no-open" not in npx_result.argv
    assert "--port" not in npx_result.argv


def test_ok_argv_shapes():
    assert ok_init_argv("ok", "/tmp/snap") == [
        "ok",
        "--cwd",
        "/tmp/snap",
        "init",
        "--no-mcp",
        "--no-skills",
        "--local-only",
        "--content-dir",
        ".",
        "--json",
    ]
    with_open = ok_start_argv("ok", "/tmp/snap", "9001", "9002", True)
    assert with_open == [
        "ok",
        "--cwd",
        "/tmp/snap",
        "start",
        "--port",
        "9001",
        "--ui-port",
        "9002",
        "--host",
        "127.0.0.1",
        "--mode",
        "browser",
        "--open",
    ]
    without_open = ok_start_argv("ok", "/tmp/snap", "9001", "9002", False)
    assert "--open" not in without_open
    assert without_open == with_open[:-1]


def test_no_viewer_lines_name_npx_hint():
    bundle = Path("/kb")
    result = NoViewer(
        reasons=("pan: not on PATH", "overdeck-okf: not on PATH", "npx: not on PATH"),
        ok_available=True,
    )
    lines = no_viewer_lines(bundle, result, "auto")
    assert any("npx @overdeck/okf /kb" in line for line in lines)
    assert any("okf.py open --viewer ok --bundle /kb" in line for line in lines)
