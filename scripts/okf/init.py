"""Scaffold an OKF bundle and connect it to its code repository (OKF-4 D6, D9-D15).

init_bundle() never overwrites an existing file except the idempotent cases in D6.
Every check runs before the first write, so a rejected init writes nothing.
Subprocesses go through a Runner so tests never reach the real gh or the user's git config.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Mapping, Protocol

import okf
from okf.doctor import skill_dir
from okf.log import append_log_entry, format_op_entry, log_day
from okf.reindex import reindex_directory
from okf.upgrade import VERSION_PATH, parse_version, read_vendored_version, vendor_into

GIT_TIMEOUT = 30.0
GH_TIMEOUT = 120.0
GITHUB_HANDLE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}$")
REPO_ROOT_ONLY = (".github", "CODEOWNERS")  # GitHub reads these only at the repository root (D13)


class InitError(Exception):
    """A problem that stops init; .path is the path the command error names."""

    def __init__(self, path: str, message: str) -> None:
        super().__init__(f"{path}: {message}")
        self.path = path
        self.message = message


class Runner(Protocol):
    def which(self, name: str) -> str | None: ...

    def run(self, argv: list[str], cwd: Path, timeout: float) -> tuple[int, str]: ...


@dataclass
class SubprocessRunner:
    """Runs real subprocesses; env None means os.environ. An OSError or timeout is exit 127."""

    env: Mapping[str, str] | None = None

    def which(self, name: str) -> str | None:
        path = self.env.get("PATH") if self.env is not None else None
        return shutil.which(name, path=path)

    def run(self, argv: list[str], cwd: Path, timeout: float) -> tuple[int, str]:
        try:
            proc = subprocess.run(
                argv,
                cwd=cwd,
                env=dict(self.env) if self.env is not None else None,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return 127, f"{argv[0]} timed out after {timeout:g}s"
        except OSError as error:
            return 127, f"{argv[0]}: {error.strerror or error}"
        return proc.returncode, proc.stdout or ""


@dataclass(frozen=True)
class InitResult:
    bundle: Path
    actions: tuple[str, ...]  # "created <path>", "updated <path>", "ran git init in <path>", ...
    notes: tuple[str, ...]  # complete lines, already prefixed "note - " or "next - "


def _first_line(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return "no output"


def find_code_repo(cwd: Path, ceiling: Path | None = None) -> Path | None:
    """The nearest directory from cwd up to ceiling (default: the filesystem root) that holds .git (D21)."""
    start = cwd.resolve()
    stop = ceiling.resolve() if ceiling is not None else None
    for directory in (start, *start.parents):
        if (directory / ".git").exists():
            return directory
        if directory == stop:
            return None
    return None


def _inside(path: Path, root: Path) -> bool:
    return path != root and root in path.parents


def plan_target(code_repo: Path, cwd: Path, dir_arg: str | None, local_arg: str | None) -> tuple[Path, str, str]:
    """Return (target, "peer" or "local", pointer value) for the D9 target rules; raise InitError."""
    repo = code_repo.resolve()
    if dir_arg and local_arg:
        raise InitError(dir_arg, "--dir and --local cannot be used together")
    if local_arg:
        if Path(local_arg).is_absolute():
            raise InitError(local_arg, "--local must be a relative subdirectory of the code repository")
        target = (repo / local_arg).resolve()
        if not _inside(target, repo):
            raise InitError(local_arg, "--local must be a subdirectory of the code repository")
        mode = "local"
    else:
        if dir_arg:
            target = (cwd / dir_arg).resolve()
            if target == repo or _inside(target, repo):
                raise InitError(dir_arg, "--dir is inside the code repository; use --local <subdir>")
        else:
            target = repo.parent / f"{repo.name}-knowledge"
        mode = "peer"
    return target, mode, Path(os.path.relpath(target, repo)).as_posix()


def resolve_owner(code_repo: Path, runner: Runner) -> str | None:
    """The CODEOWNERS owner: git config github.user, else user.name, when it is a GitHub handle (D12)."""
    for key in ("github.user", "user.name"):
        code, output = runner.run(["git", "config", "--get", key], code_repo, GIT_TIMEOUT)
        value = output.strip()
        if code == 0 and GITHUB_HANDLE.match(value):
            return value
    return None


def _template_files(template_dir: Path, local: bool) -> list[str]:
    files: list[str] = []
    for root, dirs, names in os.walk(template_dir):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(names):
            rel = (Path(root) / name).relative_to(template_dir)
            if local and rel.parts[0] in REPO_ROOT_ONLY:
                continue
            files.append(rel.as_posix())
    return files


def _copy_template(target: Path, template_dir: Path, local: bool, owner: str | None, actions: list[str]) -> set[str]:
    created: set[str] = set()
    for rel in _template_files(template_dir, local):
        destination = target / rel
        if destination.exists() or destination.is_symlink():
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        if rel == "CODEOWNERS" and owner is not None:
            destination.write_text(f"* @{owner}\n", encoding="utf-8")
        else:
            shutil.copyfile(template_dir / rel, destination)
        created.add(rel)
        actions.append(f"created {rel}")
    return created


def _vendor(target: Path, scripts_dir: Path, actions: list[str], notes: list[str]) -> None:
    if not (target / VERSION_PATH).exists():
        actions.extend(vendor_into(target, scripts_dir).changed)
        return
    vendored = read_vendored_version(target)
    vendored_key = parse_version(vendored) if vendored is not None else None
    current_key = parse_version(okf.__version__)
    if vendored_key is not None and current_key is not None and vendored_key < current_key:
        notes.append(f"note - .okf/scripts is okf {vendored}; run okf.py upgrade-bundle to refresh it")


def init_bundle(
    code_repo: Path,
    cwd: Path,
    *,
    dir_arg: str | None = None,
    local_arg: str | None = None,
    remote: bool = False,
    today: str | None = None,
    runner: Runner | None = None,
    template_dir: Path | None = None,
    scripts_dir: Path | None = None,
) -> InitResult:
    """Scaffold or connect the bundle for code_repo and report what changed; raise InitError."""
    runner = runner if runner is not None else SubprocessRunner()
    scripts_dir = scripts_dir if scripts_dir is not None else skill_dir()
    template_dir = template_dir if template_dir is not None else skill_dir().parent / "templates" / "repo"
    repo = code_repo.resolve()

    # Step 1: every check, before any write.
    if not template_dir.is_dir():
        raise InitError(
            str(template_dir),
            "templates/repo not found; run okf.py init from the okf skill checkout, not from a bundle's .okf/scripts",
        )
    try:
        day = log_day(today)
    except ValueError as error:
        raise InitError("log.md", str(error)) from error
    target, mode, value = plan_target(repo, cwd, dir_arg, local_arg)
    if target.exists() and not target.is_dir():
        raise InitError(str(target), "the bundle path exists and is not a directory")
    local = mode == "local"
    owner = None if local else resolve_owner(repo, runner)

    actions: list[str] = []
    notes: list[str] = []
    try:
        # Step 2-6: the bundle directory, template files, root listing, log entry, vendored scripts.
        target.mkdir(parents=True, exist_ok=True)
        created = _copy_template(target, template_dir, local, owner, actions)
        if "index.md" in created:
            reindex_directory(target, target)
        if "log.md" in created:
            entry = format_op_entry("init", f"Created this knowledge bundle with okf {okf.__version__}.")
            append_log_entry(target, entry, day)
        _vendor(target, scripts_dir, actions, notes)
    except OSError as error:
        raise InitError(str(error.filename or target), error.strerror or str(error)) from error

    # Step 7: a peer bundle is its own git repository.
    if not local and not (target / ".git").exists():
        code, output = runner.run(["git", "init", "-q"], target, GIT_TIMEOUT)
        if code != 0:
            raise InitError(str(target), f"git init failed: {_first_line(output)}")
        actions.append(f"ran git init in {target}")
        notes.append(f'next - git -C {target} add -A && git -C {target} commit -m "okf init"')

    if local:
        notes.append(
            f'note - local bundle: add "python3 {value}/.okf/scripts/okf.py validate --bundle {value}" '
            "to the code repository's CI"
        )
    return InitResult(bundle=target, actions=tuple(actions), notes=tuple(notes))
