"""okf.py open: launch a local viewer for the bundle (OKF-8 D3-D9)."""

from __future__ import annotations

import argparse
from pathlib import Path
import signal
import socket
import subprocess
import sys

from okf.cli import resolve_or_report
from okf.doctor import SystemProbes
from okf.findings import command_error
from okf.snapshot import make_snapshot, remove_snapshot
from okf.viewer import Launch, NoViewer, launch_line, no_viewer_lines, ok_init_argv, ok_start_argv, plan_viewer

NAME = "open"
HELP = "open the bundle in a local viewer: Overdeck's read-only viewer through pan or npx, or ok on request"
DESCRIPTION = (
    "Launch a local viewer in the foreground until Ctrl-C. --viewer auto (the default) tries pan knowledge open "
    "--native (only when the bundle came from .okf.yml), then overdeck-okf on PATH, then npx @overdeck/okf "
    "(Node.js 22 or newer; skipped with --no-install). --viewer ok runs the separately licensed OpenKnowledge "
    "editor on a temporary copy of the bundle that is deleted when it stops; okf never installs it. The first "
    "line printed names the viewer and its command; --dry-run prints only that line. Exit 0 when the viewer "
    "stops normally, 2 when no viewer is available (E_NO_VIEWER) or the viewer fails (E_VIEWER_FAILED)."
)


def _port(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid int value: {text!r}") from None
    if not 0 <= value <= 65535:
        raise argparse.ArgumentTypeError("must be between 0 and 65535")
    return value


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--viewer", choices=["auto", "ok"], default="auto", help="which viewer to launch")
    parser.add_argument("--no-install", action="store_true", help="skip the npx tier, which may download a package")
    parser.add_argument("--no-browser", action="store_true", help="print the URL instead of opening a browser")
    parser.add_argument("--dry-run", action="store_true", help="print the launch line and run nothing")
    parser.add_argument("--port", type=_port, metavar="N", help="port for the viewer, 0-65535")


def _sigterm_to_keyboard_interrupt(signum: int, frame: object) -> None:
    raise KeyboardInterrupt


def _run_foreground(argv: list[str], cwd: Path | None, bundle: Path, tier: str) -> int:
    previous_handler = signal.signal(signal.SIGTERM, _sigterm_to_keyboard_interrupt)
    try:
        try:
            completed = subprocess.run(list(argv), cwd=cwd, check=False)
        except KeyboardInterrupt:
            return 0
        except OSError as error:
            print(command_error("E_VIEWER_FAILED", str(bundle), str(error)), file=sys.stderr)
            return 2
    finally:
        signal.signal(signal.SIGTERM, previous_handler)
    if completed.returncode in (0, 130, -2):
        return 0
    print(command_error("E_VIEWER_FAILED", str(bundle), f"{tier} exited with code {completed.returncode}"), file=sys.stderr)
    return 2


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _run_ok(launch: Launch, bundle: Path, args: argparse.Namespace, probes: SystemProbes) -> int:
    ok_path = launch.argv[0]
    open_browser = not args.no_browser
    ui_display = str(args.port) if args.port is not None else "<ui-port>"
    print(launch_line(launch, ok_start_argv(ok_path, "<snapshot>", "<api-port>", ui_display, open_browser)))
    sys.stdout.flush()
    if args.dry_run:
        return 0

    snapshot = make_snapshot(bundle, probes.which("git"))
    try:
        init_result = subprocess.run(ok_init_argv(ok_path, str(snapshot)), capture_output=True, text=True, check=False)
        if init_result.returncode != 0:
            print(command_error("E_VIEWER_FAILED", str(bundle), f"ok init exited with code {init_result.returncode}"), file=sys.stderr)
            return 2

        api_port = _free_port()
        ui_port = args.port if args.port is not None else _free_port()
        print(f"Viewer: http://127.0.0.1:{ui_port}/")
        print("Edits in this viewer change a temporary copy and are discarded when it stops.")
        sys.stdout.flush()

        start_argv = ok_start_argv(ok_path, str(snapshot), str(api_port), str(ui_port), open_browser)
        return _run_foreground(start_argv, None, bundle, "ok")
    finally:
        remove_snapshot(snapshot)


def run(args: argparse.Namespace) -> int:
    resolution = resolve_or_report(args)
    if resolution is None:
        return 2
    probes = SystemProbes()
    result = plan_viewer(
        resolution,
        probes,
        viewer=args.viewer,
        no_install=args.no_install,
        no_browser=args.no_browser,
        port=args.port,
    )
    if isinstance(result, NoViewer):
        print(command_error("E_NO_VIEWER", str(resolution.bundle), "no viewer is available"), file=sys.stderr)
        for line in no_viewer_lines(resolution.bundle, result, args.viewer):
            print(line, file=sys.stderr)
        return 2

    if result.tier == "ok":
        return _run_ok(result, resolution.bundle, args, probes)

    print(launch_line(result, list(result.argv)))
    sys.stdout.flush()
    if args.dry_run:
        return 0
    return _run_foreground(list(result.argv), result.cwd, resolution.bundle, result.tier)
