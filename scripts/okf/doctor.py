"""okf.py doctor: report the bundle, its versions and config, walk errors and capabilities (PRD §4.8).

Probes are injected so tests never touch the network or real binaries.
SystemProbes never raises: subprocesses time out after 5 s and HTTP after 2 s.
"""

from __future__ import annotations

import http.client
import json
from pathlib import Path
import shutil
import subprocess
from typing import Any, Protocol
import urllib.request

import yaml

import okf
from okf.config import load_config
from okf.frontmatter import OkfError, split_frontmatter
from okf.resolve import Resolution
from okf.walk import walk_bundle

SUBPROCESS_TIMEOUT = 5
HTTP_TIMEOUT = 2
MANIFEST = "okf-embeddings.yaml"


class Probes(Protocol):
    def which(self, name: str) -> str | None: ...

    def run(self, argv: list[str], cwd: Path | None = None) -> tuple[int, str] | None: ...

    def get_json(self, url: str) -> tuple[Any | None, str | None]: ...


class SystemProbes:
    def which(self, name: str) -> str | None:
        return shutil.which(name)

    def run(self, argv: list[str], cwd: Path | None = None) -> tuple[int, str] | None:
        try:
            proc = subprocess.run(
                argv,
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=SUBPROCESS_TIMEOUT,
                check=False,
            )
        except (OSError, subprocess.SubprocessError, ValueError):
            return None
        return proc.returncode, proc.stdout

    def get_json(self, url: str) -> tuple[Any | None, str | None]:
        try:
            with urllib.request.urlopen(url, timeout=HTTP_TIMEOUT) as response:
                return json.loads(response.read().decode("utf-8")), None
        except (OSError, ValueError, http.client.HTTPException) as error:
            return None, " ".join(str(error).split()) or type(error).__name__


def skill_dir() -> Path:
    """The scripts/ directory that holds okf.py and the okf package."""
    return Path(okf.__file__).resolve().parent.parent


def _root_okf_version(bundle: Path) -> str | None:
    index = bundle / "index.md"
    try:
        text = index.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    if not text.startswith("---"):
        return None
    try:
        frontmatter, _body = split_frontmatter(text)
    except (OkfError, yaml.YAMLError):
        return None
    value = frontmatter.get("okf_version")
    return None if value is None else str(value)


def _vendored_version(bundle: Path) -> str | None:
    try:
        lines = (bundle / ".okf" / "VERSION").read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    first = lines[0].strip() if lines else ""
    return first or None


def _bundle_section(resolution: Resolution) -> dict[str, Any]:
    bundle = resolution.bundle
    section: dict[str, Any] = {
        "path": str(bundle),
        "source": resolution.source,
        "pointer": None if resolution.pointer is None else str(resolution.pointer),
        "exists": resolution.exists,
        "resolution_errors": list(resolution.errors),
        "config": None,
        "config_errors": [],
        "okf_version": None,
        "vendored_version": None,
        "concepts": 0,
        "index_files": 0,
        "log_files": 0,
        "walk_errors": [],
    }
    if not resolution.exists:
        return section
    config = load_config(bundle)
    walk = walk_bundle(bundle, ignore_globs=config.ignore)
    section.update(
        {
            "config": None if config.path is None else config.path.relative_to(bundle).as_posix(),
            "config_errors": list(config.errors),
            "okf_version": _root_okf_version(bundle),
            "vendored_version": _vendored_version(bundle),
            "concepts": len(walk.concepts),
            "index_files": len(walk.index_files),
            "log_files": len(walk.log_files),
            "walk_errors": [{"code": e.code, "path": e.path, "message": e.message} for e in walk.errors],
        }
    )
    return section


def _git(resolution: Resolution, probes: Probes) -> dict[str, Any]:
    available = probes.which("git") is not None
    repo = False
    remote = None
    if available and resolution.exists:
        inside = probes.run(["git", "-C", str(resolution.bundle), "rev-parse", "--is-inside-work-tree"])
        repo = inside is not None and inside[0] == 0 and inside[1].strip() == "true"
        if repo:
            origin = probes.run(["git", "-C", str(resolution.bundle), "remote", "get-url", "origin"])
            if origin is not None and origin[0] == 0:
                remote = origin[1].strip() or None
    return {"available": available, "repo": repo, "remote": remote}


def _gh(probes: Probes) -> dict[str, Any]:
    available = probes.which("gh") is not None
    authenticated = None
    if available:
        status = probes.run(["gh", "auth", "status"])
        authenticated = None if status is None else status[0] == 0
    return {"available": available, "authenticated": authenticated}


def _embeddings(resolution: Resolution, probes: Probes) -> dict[str, Any]:
    report: dict[str, Any] = {
        "configured": False,
        "profile": None,
        "provider": None,
        "model": None,
        "reachable": None,
        "model_present": None,
        "detail": f"no {MANIFEST}",
    }
    if resolution.exists and (resolution.bundle / MANIFEST).is_file():
        report.update({"configured": True, "detail": "manifest invalid: not yet probed"})
    return report


def build_report(resolution: Resolution, probes: Probes) -> dict[str, Any]:
    return {
        "okf_doctor": 1,
        "skill": {"version": okf.__version__, "path": str(skill_dir())},
        "bundle": _bundle_section(resolution),
        "capabilities": {
            "git": _git(resolution, probes),
            "gh": _gh(probes),
            "pan": {"available": probes.which("pan") is not None},
            "ok": {"available": probes.which("ok") is not None},
            "mnemos": {"available": probes.which("mnemos") is not None},
            "embeddings": _embeddings(resolution, probes),
        },
    }


def _yes_no(value: Any) -> str:
    return {True: "yes", False: "no", None: "unknown"}.get(value, str(value))


def render_text(report: dict[str, Any]) -> str:
    bundle = report["bundle"]
    caps = report["capabilities"]
    lines = [
        f"okf {report['skill']['version']} ({report['skill']['path']})",
        f"bundle: {bundle['path']} (from {bundle['source']}){'' if bundle['exists'] else ' - MISSING'}",
    ]
    for error in bundle["resolution_errors"]:
        lines.append(f"  resolution error: {error}")
    if bundle["exists"]:
        lines.append(f"  okf_version: {bundle['okf_version'] or '-'}; vendored: {bundle['vendored_version'] or '-'}")
        lines.append(f"  config: {bundle['config'] or '-'}")
        for error in bundle["config_errors"]:
            lines.append(f"  config error: {error}")
        lines.append(
            f"  concepts: {bundle['concepts']}; index files: {bundle['index_files']}; log files: {bundle['log_files']}"
        )
        for error in bundle["walk_errors"]:
            lines.append(f"  ERROR {error['code']} {error['path']}: {error['message']}")
    lines.append("capabilities:")
    git = caps["git"]
    lines.append(f"  git: available {_yes_no(git['available'])}; repo {_yes_no(git['repo'])}; remote {git['remote'] or '-'}")
    lines.append(f"  gh: available {_yes_no(caps['gh']['available'])}; authenticated {_yes_no(caps['gh']['authenticated'])}")
    for name in ("pan", "ok", "mnemos"):
        lines.append(f"  {name}: available {_yes_no(caps[name]['available'])}")
    embeddings = caps["embeddings"]
    lines.append(f"  embeddings: {embeddings['detail']}")
    return "\n".join(lines) + "\n"
