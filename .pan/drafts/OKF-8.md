# OKF-8: Standalone viewer: `okf.py open` without Overdeck (Overdeck's read-only viewer through `pan` or `npx`, `ok` only on request)

Issue: https://github.com/eltmon/okf/issues/8. Parent plan: `.pan/drafts/okf-v0.2-redesign.md` §6 "OKF-8" (line 750), §4.3 `open` row (line 357), §4.6 viewer row (line 422).

**Scope comes from the operator's triage comment of 2026-12-14, which supersedes the issue body and §6:**

> drop the static `okf viz` half. `npx @overdeck/okf <bundle>` (overdeck PAN-6403, on npm since 0.96.x) is already a working standalone read-only viewer. Re-scope #8 to: `/okf open` falls back in order `pan knowledge open` → `npx @overdeck/okf <bundle>` → `ok` (with consent), and SKILL.md stops installing the GPL `@inkeep/open-knowledge` viewer by default. With `okf viz` gone, #8 no longer depends on #6 (trust badges).

Planned on 2026-12-14 in `pan plan --auto` mode on `feature/okf-8` at `17ed07cf78` (main after OKF-6). Every file and line reference below was checked against that tree. Where a line number may drift, the quoted text is the search anchor.

---

## Glossary

- **Bundle.** An OKF knowledge directory. `okf.py` commands resolve it with `--bundle`, then `$OKF_BUNDLE`, then the nearest `.okf.yml` `bundle:` key (up to the git root), then the current directory (`scripts/okf/resolve.py`, `def resolve_bundle(`). The result is a `Resolution` (`scripts/okf/resolve.py:26`) with `bundle` (absolute path), `source` (`"flag"`, `"env"`, `"okf.yml"` or `"cwd"`), `pointer` (the `.okf.yml` path or `None`), `exists` and `errors`.
- **Viewer.** A local program that serves the bundle to a browser. This issue launches one of four.
- **Native viewer.** Overdeck's read-only wiki viewer (PAN-6403). Three ways to start it:
  - `pan knowledge open --native [--no-browser] [--port <n>]` — ships inside Overdeck; resolves the bundle itself from the current directory's Overdeck project (`projects.yaml` `knowledge_repo`) or that directory's `.okf.yml`. It takes no path argument.
  - `overdeck-okf <path> [--no-open] [--port <n>]` — the bin of the npm package `@overdeck/okf` when it is installed globally.
  - `npx @overdeck/okf <path> [--no-open] [--port <n>]` — npm downloads the package on first use (MIT, no dependencies, Node.js 22+). Verified 2026-12-14: `npm view @overdeck/okf version` → `0.96.4`; `npx @overdeck/okf tests/fixtures/v02_full --no-open --port 4791 </dev/null` printed `Wiki viewer: http://127.0.0.1:4791/` and `Press Ctrl-C to stop.`, and `curl` got HTTP 200.
  All three serve on `127.0.0.1`, answer only GET/HEAD, never write a file, and **run in the foreground until Ctrl-C**.
- **`ok`.** The `ok` binary of `@inkeep/open-knowledge` ("OpenKnowledge", GPL-3.0-or-later, an independent editor that understands OKF; needs Node.js 24). It writes `.ok/` state and lets the user edit files, so it must only ever see a disposable copy of the bundle. Verified flags (`ok` 0.35.1): global `--cwd <path>`; `ok init --no-mcp --no-skills --local-only --content-dir <dir> --json`; `ok start --port <p> --ui-port <p> --host <h> --mode browser [--open]`. `--local-only` writes `.git/info/exclude`, so the copy needs a git repo.
- **Snapshot.** A temporary copy of the bundle made for `ok`, with `.git`, `.ok` and `.okf-index` excluded, then `git init`-ed. Deleted when `ok` exits.
- **Tier.** One way to launch a viewer, tried in a fixed order. Tier names (used in output and tests): `pan`, `overdeck-okf`, `npx`, `ok`.
- **Probes.** The injectable system interface in `scripts/okf/doctor.py:40` (`class Probes(Protocol)`): `which(name)`, `run(argv, cwd)` (captured output, 5 s timeout, returns `(returncode, stdout)` or `None`), `get_json(url)`. `SystemProbes` (`scripts/okf/doctor.py:48`) is the real one. Tests pass fakes.
- **Command error.** One line `ERROR <CODE> <path>: <message>` on stderr with exit 2, built by `okf.findings.command_error` (`scripts/okf/findings.py:71`), registered in `COMMAND_CODES` (`scripts/okf/findings.py:18`) and documented in `references/conformance.md` "## Command errors" (line 122).

---

## Problem

Re-checked on 2026-12-14:

1. There is no `okf.py open` command. `scripts/okf/commands/` has no `open.py`; `/okf open` is prose only (`SKILL.md:144-154`).
2. The default `/okf open` path installs a GPL program. `SKILL.md:150`: "By default, an explicit open request progressively installs the separately licensed GPL-3.0 `@inkeep/open-knowledge` program." `docs/USAGE.md:46` says the same. Under Overdeck, plain `pan knowledge open` (no `--native`) runs `ensureOpenKnowledge({ autoInstall: true })` and prompts to install it (overdeck `src/cli/commands/knowledge.ts`, `knowledgeOpenCommand`).
3. The no-install viewer exists but is opt-in: `--native` (`SKILL.md:153`) — "with pan available, run `pan knowledge open --native` …; without pan, run `npx @overdeck/okf <bundle path>`". Standalone users must know to ask for it.
4. Each harness re-derives the fallback order from prose, so results differ.

---

## Decisions

- **D1 — Scope follows the triage comment.** No `okf viz`, no `viz_template.html`, no Cytoscape. The issue-body AC "falls through to `viz` and prints the file path" becomes FR-6: with no viewer available, `open` exits 2 and prints the bundle path and the `npx @overdeck/okf` hint. This is a later operator decision, not a contradiction, so planning does not halt.
- **D2 — `okf.py open` is a script.** New library module `scripts/okf/viewer.py` (pure tier planning), new `scripts/okf/snapshot.py` (the `ok` copy), new command `scripts/okf/commands/open.py`. The library module is **not** named `open.py`, so `from okf import open` never shadows the builtin.
- **D3 — Flags.** `okf.py open [--bundle B] [--viewer auto|ok] [--no-install] [--no-browser] [--port N] [--dry-run]`.
  - `--viewer auto` (default): tiers `pan` → `overdeck-okf` → `npx`, first eligible wins. `ok` is **never** chosen by `auto`.
  - `--viewer ok`: tier `ok` only. This flag is the user's consent to run the separately licensed OpenKnowledge editor.
  - `--no-install`: skip the `npx` tier (it may download a package). `pan` and `overdeck-okf` install nothing; `ok` is never installed by okf.
  - `--no-browser`: `pan` gets `--no-browser`, `overdeck-okf`/`npx` get `--no-open`, `ok start` gets no `--open`.
  - `--port N` (integer 0..65535, else argparse error, exit 2): passed as `--port N` to `pan`, `overdeck-okf`, `npx`; for `ok` it is the UI port (`--ui-port N`).
  - `--dry-run`: print the launch line (D7) and exit 0 without running anything or making a snapshot.
  - The old slash-command flag `--native` is removed: the native viewer is now the default. The strings `pan knowledge open --native` and `npx @overdeck/okf <bundle path>` stay in SKILL.md (two pinned contract rows, `tests/test_docs_contract.py:134-135`).
- **D4 — Tier eligibility (exact rules, checked in this order).**
  1. `pan`: `probes.which("pan")` is not None **and** `resolution.source == "okf.yml"` **and** `probes.run([pan, "knowledge", "open", "--help"], cwd=resolution.pointer.parent)` returns `(0, out)` with `"--native"` in `out`. The source rule exists because `pan` takes no path and resolves its own bundle from its working directory; with `--bundle`, `$OKF_BUNDLE` or no pointer, okf cannot make `pan` open the same bundle, so it skips to the next tier. Reasons when skipped: `pan: not on PATH`, `pan: skipped (bundle not resolved from .okf.yml)`, `pan: knowledge open --native not supported`.
     argv: `[pan, "knowledge", "open", "--native"]` + `["--no-browser"]` if no_browser + `["--port", str(port)]` if port is not None; cwd `resolution.pointer.parent`.
  2. `overdeck-okf`: `probes.which("overdeck-okf")` is not None. argv `[path, str(bundle)]` + `["--no-open"]` if no_browser + `["--port", str(port)]` if port is not None; cwd None. Reason: `overdeck-okf: not on PATH`.
  3. `npx`: not `--no-install`, `which("npx")` and `which("node")` not None, and `probes.run([node, "--version"])` returns `(0, out)` where `out.strip()` matches `^v(\d+)\.` with major ≥ 22. argv `[npx, "@overdeck/okf", str(bundle)]` + `["--no-open"]` if no_browser + `["--port", str(port)]` if port is not None; cwd None. No `--yes`: on a TTY npm asks before downloading (that prompt is the user's consent); off a TTY npm assumes yes. Reasons: `npx: skipped (--no-install)`, `npx: not on PATH`, `node: not on PATH`, `node: <version> is older than 22` (or `node: version unknown`).
  4. `ok` (only with `--viewer ok`): `which("ok")` not None. Reason: `ok: not on PATH`.
  argv[0] is always the path `which()` returned. The package name is unpinned (`@overdeck/okf`), matching the triage text and the pinned doc row.
- **D5 — Process lifetime.** The chosen viewer runs in the **foreground** with inherited stdin/stdout/stderr, and `okf.py open` returns when it exits. It never daemonizes and never captures the child's output. SKILL.md tells agents to run `okf.py open --no-browser` as a background process and read the URL the viewer prints. Exit mapping: child returncode 0, 130 or -2 (SIGINT) → exit 0; `KeyboardInterrupt` in okf → exit 0; any other returncode → `ERROR E_VIEWER_FAILED <bundle>: <tier> exited with code <n>`, exit 2; `OSError` launching → `E_VIEWER_FAILED` with the error text, exit 2. A tier that fails is **not** followed by the next tier: it may have served for an hour before failing.
  **Stopping it (corrected twice, 2026-12-15, first two review cycles — see "Review corrections" below for why):** `npx` serves from a grandchild in the direct child's own process group (`npm exec → sh -c → node`); `ok` 0.35.1 is worse: `open-knowledge-server` spawns its `ui` sibling with `setsid()`, in **its own session and process group**, separate from the server's. Stopping only the direct child, or only its own process group, both orphan a real server. okf launches the viewer with `subprocess.Popen(argv, cwd=cwd, start_new_session=True)`, which makes it the leader of its own process group, and before launching installs the same handler (`raise KeyboardInterrupt`) on `SIGTERM`, `SIGINT` and `SIGHUP` — `SIGINT` because the new group takes the viewer out of the terminal's foreground group, so Ctrl-C would otherwise reach okf but not the viewer; `SIGHUP` because the same move means a hangup no longer reaches the viewer either. On the handler firing, okf walks `ps -A -o pid=,ppid=` (resolved independent of `PATH` via `shutil.which("ps") or shutil.which("ps", path=os.defpath)`, since okf's own `PATH` may be the viewer's only) from the direct child's pid to find **every** descendant pid, snapshotted before any signal is sent (a sibling like `ui` is reparented, losing its ppid link, once its own parent exits), then takes the **set of distinct process groups** those pids belong to. It sends `SIGTERM` to every group in that set with `os.killpg`, confirms with `os.killpg(pgid, 0)` that each one is gone — polling for a few seconds after the direct child itself reaps, since a sibling or grandchild can outlive it — escalating to `SIGKILL` on every group still present. While stopping, `SIGTERM`/`SIGINT`/`SIGHUP` are set to `SIG_IGN` (not re-handled as another `KeyboardInterrupt`), since `ok`'s own shutdown message says it "can take a few seconds" and a second signal in that window must not escape uncaught and skip the `SIGKILL` escalation. The `finally` then removes an `ok` snapshot, and okf exits 0.
- **D6 — `ok` tier steps.** (a) `snapshot = make_snapshot(bundle, git=probes.which("git"))` (D8); (b) run `ok_init_argv(ok, snapshot)` = `[ok, "--cwd", str(snapshot), "init", "--no-mcp", "--no-skills", "--local-only", "--content-dir", ".", "--json"]` with captured output; non-zero → `E_VIEWER_FAILED <bundle>: ok init exited with code <n>`; (c) allocate ports: API port = a free port, UI port = `--port` or a second free port (bind `("127.0.0.1", 0)`, read the port, close); (d) print `Viewer: http://127.0.0.1:<ui>/` and `Edits in this viewer change a temporary copy and are discarded when it stops.`; (e) run `ok_start_argv(ok, snapshot, api, ui, open_browser)` = `[ok, "--cwd", str(snapshot), "start", "--port", str(api), "--ui-port", str(ui), "--host", "127.0.0.1", "--mode", "browser"]` + `["--open"]` unless `--no-browser`, foreground (D5); (f) in `finally`, `remove_snapshot(snapshot)`. These are the arguments Overdeck uses (overdeck `src/lib/installers/open-knowledge.ts`, `startOpenKnowledgeServer`). **Implementation checkpoint:** if a newer `ok` rejects one of these flags, keep the argv as written (the test stubs pin it) and record the observed `ok --version` and error in the PR; do not add version sniffing.
- **D7 — Launch line.** Before running (and as the only output of `--dry-run`), print to stdout one line: `okf open: <tier>: <shlex.join(argv)>`, with ` (in <cwd>)` appended when cwd is not None. For `ok`, argv is the `ok start` argv with the snapshot shown as `<snapshot>` and the ports as `<api-port>`/`<ui-port>` (or the `--port` value). Flush stdout before launching.
- **D8 — Snapshot rules.** `make_snapshot(bundle, git)` copies into `Path(tempfile.mkdtemp(prefix="okf-open-")) / "bundle"` with `shutil.copytree(bundle, dest, symlinks=False, ignore=...)`; the ignore callable drops entries named `.git`, `.ok` or `.okf-index` at every level. When `git` is not None, it runs `[git, "init", "--quiet", str(dest)]` (`check=False`, output captured). It never writes inside `bundle`. `remove_snapshot(snapshot)` runs `shutil.rmtree(snapshot.parent, ignore_errors=True)`.
- **D9 — No viewer.** When no tier is eligible: stderr gets `ERROR E_NO_VIEWER <bundle>: no viewer is available`, then one line per skip reason indented by two spaces, then (for `auto`) `Install Node.js 22 or newer, then run: npx @overdeck/okf <bundle>`, and, when `which("ok")` is not None, `Or run the OpenKnowledge editor on a copy: okf.py open --viewer ok`. Exit 2. okf never installs anything itself.
- **D10 — Consent wording in SKILL.md.** Agents never install `@inkeep/open-knowledge` on their own. Only when the user explicitly asks for the OpenKnowledge editor and `ok` is missing, the agent asks first, then may run `npm install -g @inkeep/open-knowledge` (Node.js 24), then `okf.py open --viewer ok`.
- **D11 — Viewer notes stay in `references/overdeck.md`.** The issue body's "`references/hosts/overdeck.md` (moved viewer notes)" belongs to OKF-9, which creates `references/hosts/{claude-code,codex,pi,overdeck}.md` (parent PRD §6 OKF-9). OKF-8 updates the existing sections in place. `## Write Boundary` there is pinned by `tests/test_docs_contract.py`.
- **D12 — Doctor is unchanged.** Reporting `node`/`npx`/`overdeck-okf` in `okf.py doctor` would rewrite four snapshot files (`tests/snapshots/doctor_*.json`); `open --dry-run` already states which viewer would run.

---

## Requirements

### Functional

- **FR-1** `okf.py open` exists as a command module discovered by `okf.commands.iter_commands()`, takes `--bundle`, and documents itself in `docs/CLI.md`.
- **FR-2** In `auto` mode the first eligible tier of `pan` → `overdeck-okf` → `npx` is launched with the argv and cwd of D4.
- **FR-3** The `pan` tier is used only when the bundle came from `.okf.yml` and `pan knowledge open --help` lists `--native`.
- **FR-4** `--no-install` skips the `npx` tier; nothing in okf installs a package.
- **FR-5** `--viewer ok` runs `ok` on a snapshot that excludes `.git`, `.ok` and `.okf-index`, never on the canonical bundle, and removes the snapshot afterwards; `auto` never runs `ok`.
- **FR-6** With no eligible tier, `open` prints `ERROR E_NO_VIEWER <bundle>: …`, the skip reasons and the `npx @overdeck/okf` hint on stderr, and exits 2.
- **FR-7** `--dry-run` prints the launch line and runs nothing.
- **FR-8** The viewer runs in the foreground; Ctrl-C or a 0/130/-2 return is exit 0; any other return is `E_VIEWER_FAILED`, exit 2, with no fall-through.
- **FR-9** SKILL.md, README.md, docs/USAGE.md and references/overdeck.md describe `okf.py open` and no longer say that `/okf open` installs the GPL viewer by default.

### Non-functional

- **NFR-1** Stdlib + PyYAML only; Python 3.10 compatible (no `tomllib`, no `datetime.UTC`, no `typing.Self`).
- **NFR-2** `viewer.plan_viewer` is pure given a `Probes`: no subprocess, socket or file write of its own. Tests use fake probes and never start a real viewer or touch the network.
- **NFR-3** Running `open` leaves the canonical bundle's files and directory mtime unchanged.
- **NFR-4** Argparse help strings and `DESCRIPTION` contain no `%` (`tests/test_cli_docs.py`, `test_no_help_string_contains_percent`).

---

## Intersecting repo rules (restated)

- Command module contract (`scripts/okf/commands/__init__.py`): module defines `NAME`, `HELP`, `DESCRIPTION`, `add_arguments(parser)`, `run(args) -> int`. Commands resolve with `okf.cli.resolve_or_report(args)` and return 2 when it returns `None`.
- Style (`conventions.md`): `from __future__ import annotations`, module docstring on every file, frozen dataclasses, type hints on public functions, `as_posix()` for bundle-relative paths in output.
- Exit codes: 0 ok, 2 errors / bad input.
- New `E_*` codes go in three places together: `okf.findings.COMMAND_CODES`, the `references/conformance.md` "Command errors" table, and (for files that use them) `CODE_SOURCES` in `tests/test_docs_contract.py`; `test_conformance_doc_lists_exactly_emitted_codes` checks all three.
- `docs/CLI.md` is generated: `PYTHONPATH=scripts python3 -m okf.clidoc > docs/CLI.md`; `tests/test_cli_docs.py:21` pins the sorted command list.
- SKILL.md and README.md command rows must match exactly (`test_readme_command_table_matches_skill`), so change both in one commit.
- CLI subprocess tests run `[sys.executable, scripts/okf.py, ...]` with a stub-binary `PATH`, the pattern in `tests/test_doctor.py:150-171` (`_stub`, `stub_env`). Fixture bundles are copied to `tmp_path` before any test writes.
- No real network, no real viewer, no real `npx` in tests. No real-time sleeps.
- Local gates: compile `uv run --no-project --python 3.10 python -m compileall -q scripts tests`; test `uv run --no-project --python 3.12 --with pyyaml --with pytest sh -c 'bash scripts/selftest.sh && python -m pytest -q tests'`.

---

## Work items

Test command prefix used below: `PYT="uv run --no-project --python 3.12 --with pyyaml --with pytest python -m pytest -q"`.

### WI-1 `viewer-core`: `scripts/okf/viewer.py` tier planning (FR-2, FR-3, FR-4, FR-6; NFR-1, NFR-2) — **inspection required**

New file. Contents:

```python
"""Pick the viewer okf.py open launches (OKF-8 D4): pan, overdeck-okf, npx, or ok on request.

plan_viewer() is pure given Probes: it runs only `pan knowledge open --help` and `node --version` through probes.run.
"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import re
from okf.doctor import Probes
from okf.resolve import Resolution

NPX_PACKAGE = "@overdeck/okf"
MIN_NODE_MAJOR = 22

@dataclass(frozen=True)
class Launch:
    tier: str                    # "pan" | "overdeck-okf" | "npx" | "ok"
    argv: tuple[str, ...]        # for "ok": (ok_path,) only; the command builds init/start argv
    cwd: Path | None

@dataclass(frozen=True)
class NoViewer:
    reasons: tuple[str, ...]     # D4 reason strings, in tier order
    ok_available: bool

def plan_viewer(resolution: Resolution, probes: Probes, *, viewer: str = "auto",
                no_install: bool = False, no_browser: bool = False, port: int | None = None) -> Launch | NoViewer: ...
def ok_init_argv(ok: str, snapshot: str) -> list[str]: ...          # D6 (b)
def ok_start_argv(ok: str, snapshot: str, api_port: str, ui_port: str, open_browser: bool) -> list[str]: ...  # D6 (e)
def launch_line(launch: Launch, argv: list[str]) -> str: ...        # D7
def no_viewer_lines(bundle: Path, result: NoViewer, viewer: str) -> list[str]: ...  # D9, without the ERROR line
```

The skipped-directory set lives in `snapshot.py`, not here. Ports in `ok_start_argv` are strings so the dry-run can pass `<api-port>`. `plan_viewer` implements D4 exactly, collecting a reason for every skipped tier; with `viewer="ok"` it checks only the `ok` tier.

Tests — new `tests/test_viewer.py` with a `FakeProbes(which: dict[str, str], run: dict[tuple, tuple[int, str] | None])` class:
- `test_pan_tier_from_pointer` — source `okf.yml`, `pan` present, help lists `--native` → tier `pan`, argv `[pan, knowledge, open, --native, --no-browser, --port, 4700]`, cwd = pointer parent.
- `test_pan_skipped_for_flag_bundle` — source `flag` → tier `npx` (node `v22.1.0`), and the `pan` help command was never run.
- `test_pan_without_native_falls_to_overdeck_okf`.
- `test_npx_requires_node_22` — node `v20.11.0` → `NoViewer` with reason `node: v20.11.0 is older than 22`.
- `test_no_install_skips_npx` — reason `npx: skipped (--no-install)`.
- `test_auto_never_picks_ok` — only `ok` on PATH → `NoViewer(ok_available=True)`.
- `test_viewer_ok` — `ok` present → `Launch("ok", (ok_path,), None)`; absent → `NoViewer` with `ok: not on PATH`.
- `test_no_flags_when_not_requested` — with `no_browser=False` and `port=None`, the `pan`, `overdeck-okf` and `npx` argv contain none of `--no-browser`, `--no-open`, `--port`.
- `test_ok_argv_shapes` — `ok_init_argv`/`ok_start_argv` equal the D6 lists; `--open` only when `open_browser`.
- `test_no_viewer_lines_name_npx_hint` — lines include `npx @overdeck/okf <bundle>` and, when `ok_available`, `okf.py open --viewer ok`.

### WI-2 `snapshot`: `scripts/okf/snapshot.py` disposable copy for `ok` (FR-5; NFR-3)

New file with `SKIPPED = frozenset({".git", ".ok", ".okf-index"})`, `make_snapshot(bundle: Path, git: str | None) -> Path` and `remove_snapshot(snapshot: Path) -> None`, exactly as D8.

Tests — new `tests/test_snapshot.py`:
- `test_snapshot_excludes_git_ok_and_index` — copy `tests/fixtures/v02_full` to `tmp_path/b`, add `b/.git/MARKER`, `b/.ok/x`, `b/.okf-index/i`, `b/llm/.git/MARKER`; snapshot has `llm/lifecycle.md`, `.okf/VERSION`, `.github/notes.md`, and none of the four added paths.
- `test_snapshot_leaves_bundle_untouched` — `os.stat(b).st_mtime_ns` and the sorted file list of `b` are equal before and after `make_snapshot` + `remove_snapshot`.
- `test_snapshot_git_init` — with `git=shutil.which("git")` (skip if None) the snapshot has a `.git` directory that has no `MARKER`.
- `test_remove_snapshot` — the snapshot's parent directory no longer exists.

### WI-3 `open-command`: `scripts/okf/commands/open.py`, codes and CLI reference (FR-1, FR-7, FR-8; NFR-4) — **inspection required**

New command module:

```python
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
```

`add_arguments`: `--viewer` (`choices=["auto", "ok"]`, default `auto`), `--no-install`, `--no-browser`, `--dry-run` (all `store_true`), `--port` (`type=_port`, an int 0..65535 parser raising `argparse.ArgumentTypeError`).

`run(args)`: `resolution = resolve_or_report(args)`; `None` → 2. `probes = SystemProbes()`. `result = plan_viewer(...)`. `NoViewer` → print `command_error("E_NO_VIEWER", str(resolution.bundle), "no viewer is available")` then `no_viewer_lines(...)` to stderr, return 2. For `pan`/`overdeck-okf`/`npx`: print `launch_line`, flush, return if `--dry-run` (0), else `subprocess.run(list(argv), cwd=cwd, check=False)` with the D5 mapping. For `ok`: D6 steps (a)–(f), with `--dry-run` printing the placeholder line and returning 0 before step (a).

Also in this item (same commit, or tests fail):
- `scripts/okf/findings.py` `COMMAND_CODES` (after `"E_COMMIT_FAILED"`, line 29): add `"E_NO_VIEWER": "okf.py open finds no viewer it may launch"` and `"E_VIEWER_FAILED": "okf.py open cannot start the viewer, or the viewer exits with an error"`.
- `references/conformance.md` "## Command errors" table (after the `E_COMMIT_FAILED` row, line 138): two rows with the same text.
- `tests/test_docs_contract.py` `CODE_SOURCES` (ends at line 212): add `"scripts/okf/viewer.py"` and `"scripts/okf/commands/open.py"`.
- `tests/test_cli_docs.py:21`: add `"open"` to the sorted list (between `"log"` and `"publish"`).
- Regenerate `docs/CLI.md` with `PYTHONPATH=scripts python3 -m okf.clidoc > docs/CLI.md`.

Tests — new `tests/test_open_command.py`, calling `okf.cli.main([...])` with `monkeypatch` replacing `okf.commands.open.SystemProbes` by a fake and `okf.commands.open.subprocess.run` by a recorder:
- `test_dry_run_prints_launch_line` — with `--dry-run --no-browser` (npx tier), stdout is exactly `okf open: npx: <npx> @overdeck/okf <bundle> --no-open\n`, recorder not called, exit 0.
- `test_ok_tier_runs_init_then_start_on_snapshot` — `--viewer ok --no-browser` with fake probes (`ok`, no `git`): the recorder gets the D6 `ok init` argv, then the `ok start` argv, both with `--cwd` = a directory other than the bundle; stdout has `Viewer: http://127.0.0.1:`; after `run` returns the snapshot directory no longer exists.
- `test_runs_viewer_in_foreground` — recorder called once with the planned argv and `cwd`; returncode 0 → exit 0.
- `test_sigint_return_is_success` — returncode 130 and -2 → exit 0; `KeyboardInterrupt` raised by the recorder → exit 0.
- `test_viewer_failure_is_e_viewer_failed` — returncode 3 → exit 2, stderr `ERROR E_VIEWER_FAILED <bundle>: npx exited with code 3`, recorder called exactly once (no fall-through).
- `test_bad_port_exits_2` — `--port 70000` → `SystemExit` code 2.

### WI-4 `open-e2e`: subprocess tests with stub binaries for the issue's acceptance criteria (FR-3, FR-5, FR-6; NFR-3)

New `tests/test_open_e2e.py`. Stubs follow `tests/test_doctor.py:150-171`: each stub is a Python script on a `PATH` that holds only the stub directory; it appends `json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd()})` to `$OKF_STUB_LOG` and exits with `$OKF_STUB_EXIT` (default 0). The `pan` stub prints `--native` when its argv ends in `--help`; the `node` stub prints `$OKF_STUB_NODE` (default `v22.1.0`). The `ok` stub additionally records `os.path.exists(os.path.join(cwd_arg, ".git", "MARKER"))` and writes `edited.md` into its `--cwd` directory (an edit) on `start`.

Tests (each runs `[sys.executable, scripts/okf.py, "open", ...]`):
- `test_pan_tier_via_pointer` — project dir with `.git/` and `.okf.yml` (`bundle: kb`), bundle copied from `v02_full` to `project/kb`; run with `cwd=project`, `--no-browser`; log shows `pan` called with `knowledge open --native --no-browser` in `project`.
- `test_flag_bundle_uses_npx` — same layout plus `--bundle kb`; the `pan` stub is never called (the source rule is checked before the help probe), and `npx` gets `@overdeck/okf <abs kb> --no-open`.
- `test_no_viewer_with_no_install` — stub directory holds only `npx` and `node` (no `pan`, no `overdeck-okf`, no `ok`), and `--no-install` is passed: exit 2, stderr contains `ERROR E_NO_VIEWER`, the absolute bundle path and `npx @overdeck/okf`.
- `test_viewer_ok_uses_snapshot` — bundle copy with `.git/MARKER`; `--viewer ok --no-browser`: exit 0; the `ok` calls are `init` then `start`, both with `--cwd` ≠ the bundle; the stub saw no `.git/MARKER`; afterwards the bundle has no `edited.md`, no `.ok/`, unchanged directory `st_mtime_ns` and file list, and the recorded snapshot directory no longer exists.
- `test_sigterm_stops_viewer_and_removes_snapshot` (skipped on Windows) — `--viewer ok --no-browser` with an `ok` stub whose `start` writes its pid to the log and then sleeps 30 s; start okf with `subprocess.Popen`, poll the log (every 0.05 s, at most 5 s) until the pid appears, send `SIGTERM` to okf, `wait(timeout=10)`: okf exits 0, the stub pid no longer runs (`os.kill(pid, 0)` raises `ProcessLookupError`, after a bounded 5 s poll), and the snapshot directory no longer exists. Bounded polling of a real child process is not a retry/backoff test, so the fake-timer rule does not apply.
- `test_auto_ignores_installed_ok` — only `ok` on PATH, no `--viewer`: exit 2, `ok` never called, stderr contains `okf.py open --viewer ok`.

### WI-5 `skill-readme-open`: SKILL.md and README rows and sections, contract rows (FR-9)

`SKILL.md`:
- Row at line 32 → `| \`/okf open [--viewer ok] [--no-install] [--no-browser]\` | Open the bundle in a local viewer (\`okf.py open\`): Overdeck's read-only viewer by default, the OpenKnowledge editor only with \`--viewer ok\`. | \`references/overdeck.md\` |`
- Frontmatter `description` is unchanged (it already lists `open`).
- Replace the section at lines 144-154 with:

```markdown
## `/okf open [--viewer ok] [--no-install] [--no-browser]`

Open the bundle in a local viewer with `python3 <okf-skill-dir>/scripts/okf.py open`. It runs in the foreground until Ctrl-C: start it as a background process with `--no-browser` and give the user the URL it prints.

- The default viewer is Overdeck's read-only viewer. okf tries `pan knowledge open --native` (only when the bundle came from `.okf.yml`), then `overdeck-okf` on PATH, then `npx @overdeck/okf <bundle path>`, which needs Node.js 22+.
- `--no-install` skips npx, which may download the package. `--dry-run` prints the viewer it would start.
- `--viewer ok` runs the separately licensed GPL-3.0 OpenKnowledge editor (`ok`) on a temporary copy of the bundle; edits there are discarded. Use it only when the user asks for that editor.
- Never install `@inkeep/open-knowledge` on your own. When the user asks for the OpenKnowledge editor and `ok` is missing, ask first, then run `npm install -g @inkeep/open-knowledge` (Node.js 24) and `okf.py open --viewer ok`.
- When `okf.py open` exits with `E_NO_VIEWER`, tell the user what it printed: install Node.js 22 or newer, or install Overdeck. When it also prints `okf.py open --viewer ok`, ask the user whether to open the OpenKnowledge editor on a copy; on yes, rerun with `--viewer ok`.
- To stop the viewer, press Ctrl-C or end the background process (SIGTERM); okf stops the viewer and deletes the `ok` copy.
```

`README.md`:
- Row at line 83 → the same command cell as SKILL.md, summary `Open the bundle in a local viewer: Overdeck's read-only viewer by default, the OpenKnowledge editor only with \`--viewer ok\`.`
- In the CLI block (after the `embed --init` line, line 116) add: `python3 scripts/okf.py open --no-browser                # read-only viewer: pan, overdeck-okf or npx @overdeck/okf`
- New section `## Viewing a bundle` immediately before `## Publishing a bundle` (line 159):

```markdown
## Viewing a bundle

`/okf open` (`python3 scripts/okf.py open`) serves the bundle in Overdeck's read-only viewer on `127.0.0.1` until you press Ctrl-C. It uses the first of `pan knowledge open --native` (when Overdeck is installed and the bundle comes from `.okf.yml`), an installed `overdeck-okf`, or `npx @overdeck/okf <bundle>` (Node.js 22 or newer; npm downloads it on first use, and `--no-install` skips this). Nothing else is installed. `--dry-run` prints which viewer it would start.

The OpenKnowledge editor (`ok`, from `@inkeep/open-knowledge`, GPL-3.0, Node.js 24) runs only when you ask for it with `--viewer ok`. okf copies the bundle to a temporary directory without `.git`, starts `ok` there and deletes the copy when `ok` stops, so edits never reach the bundle.
```

`tests/test_docs_contract.py`:
- Add `"open"` to `COMMANDS` (line 16).
- Add rows: `("SKILL.md", r"scripts/okf\.py open", "SKILL.md runs okf.py open")`, `("README.md", "^## Viewing a bundle$", "README describes viewing a bundle")`, `("README.md", r"npx @overdeck/okf", "README names the npx viewer")`.
- Keep the two rows at lines 134-135.
- New test `test_no_doc_installs_the_gpl_viewer_by_default`: for `SKILL.md`, `README.md`, `docs/USAGE.md`, assert `"progressively installs"` not in the text lower-cased (`docs/USAGE.md:46` today has "Progressively installs" with a capital P). This test needs WI-6's USAGE.md rewrite, so WI-6 lands first.

### WI-6 `usage-overdeck-open`: `docs/USAGE.md` and `references/overdeck.md` (FR-9)

`docs/USAGE.md` lines 33-49 → heading `## \`/okf open [--viewer ok] [--no-install] [--no-browser]\``, one sentence `Open the bundle in a local viewer with \`okf.py open\`.`, examples `/okf open`, `/okf open --no-browser`, `/okf open --no-install`, `/okf open --viewer ok`, and bullets: tier order as in WI-5; `--no-install` skips npx; `--no-browser` prints the URL without launching a browser; `--viewer ok` runs the GPL OpenKnowledge editor on a temporary copy, only on request; nothing is installed by okf.

`references/overdeck.md`:
- `## OpenKnowledge Viewer Runtime` (line 14): prepend one sentence: `` `/okf open` never takes this path by default: it runs `pan knowledge open --native`. The flow below applies when an operator runs `pan knowledge open` without `--native`. ``
- `## Standalone Viewer` (line 20): add: `` `okf.py open` uses this viewer by default: `pan knowledge open --native` when the bundle comes from `.okf.yml` (pan resolves its own bundle and takes no path), otherwise `overdeck-okf` or `npx @overdeck/okf <bundle path>`. ``
- Leave every other section, including `## Write Boundary`, unchanged.

---

## Acceptance criteria (map 1:1 to work items)

- **AC-1 (WI-1)** `tests/test_viewer.py` passes; it proves the D4 order, the `.okf.yml`-only `pan` rule, the Node 22 floor, `--no-install`, and that `auto` never returns tier `ok`.
- **AC-2 (WI-2)** `tests/test_snapshot.py` passes; the snapshot excludes `.git`, `.ok`, `.okf-index` at every level and the source directory's `st_mtime_ns` is unchanged.
- **AC-3 (WI-3)** `tests/test_open_command.py`, `tests/test_cli_docs.py` and `tests/test_docs_contract.py::test_conformance_doc_lists_exactly_emitted_codes` pass; `docs/CLI.md` has a `## \`open\`` section.
- **AC-4 (WI-4)** `tests/test_open_e2e.py` passes, including the mocked-`ok` test (canonical bundle unchanged, `.git` not copied) and the `--no-install` no-viewer test (exit 2, bundle path and `npx @overdeck/okf` on stderr).
- **AC-5 (WI-5)** `tests/test_docs_contract.py` passes with the new rows; `! grep -qi "progressively installs" SKILL.md README.md docs/USAGE.md` exits 0.
- **AC-6 (WI-6)** `docs/USAGE.md` contains `--viewer ok` and no `--native` in the open heading; `references/overdeck.md` contains the text `uses this viewer by default` and still has `## Write Boundary`.
- Full suite: `bash scripts/selftest.sh` passes under Python 3.12, and `compileall` passes under 3.10.

---

## Non-goals

- No `okf viz` command, no `.okf-index/viz.html`, no viz template, no Cytoscape or marked (dropped at triage, D1).
- No installing of `@inkeep/open-knowledge` or Node.js by okf scripts (D9, D10).
- No changes to `okf.py doctor` or its snapshots (D12).
- No `references/hosts/overdeck.md` (OKF-9, D11).
- No changes to Overdeck (`pan knowledge open`, `@overdeck/okf`).
- No viewer reuse, lock files or health polling; one foreground process per run (D5).
- No edits to the untracked `.claude/skills/okf/` copy.

---

## Hazards

- **H1** OKF-7 runs in parallel and edits SKILL.md, README.md and `tests/test_docs_contract.py`; expect a textual merge conflict in the command tables and `CHECKS`. Resolve by keeping both rows.
- **H2** `pan`'s bundle can differ from okf's `.okf.yml` bundle when `projects.yaml` sets `knowledge_repo`. That is Overdeck's canonical setting and is accepted (documented in `references/overdeck.md`).
- **H3** A real `pan`, `npx` or `ok` on the developer's PATH would make tests launch real viewers. Every test sets `PATH` to the stub directory only, and in-process tests replace `SystemProbes` and `subprocess.run`.
- **H4** `ok`'s flags come from `ok` 0.35.1 and Overdeck's code (implementation checkpoint in D6).
- **H5** Two free-port lookups can race with another process; accepted for a local viewer.
- **H6** `tests/test_imports.py` `test_no_overdeck_code_dependency_under_scripts` fails on **any line** under `scripts/` (code, comment or docstring) matching `from +(overdeck|pan)` or `import +(overdeck|pan)`. Never write phrases such as "falls back from pan" or "import pan" in `viewer.py`, `snapshot.py` or `commands/open.py`; say "after pan" or "the pan tier" instead.
- **H7** An Overdeck project with `projects.yaml` `knowledge_repo` but no `.okf.yml` resolves to the current directory in okf, so the `pan` tier is skipped and `npx` gets that directory; `@overdeck/okf` then looks for a wiki up to three levels below it or reports none. Accepted: `/okf init` writes `.okf.yml`.

---

## Planning Q&A

Auto mode (`pan plan --auto`): no questions were asked. Defaults chosen in place of questions:

- **Should `okf viz` still be built?** Options: build it as the issue body says; drop it as the triage comment says. Chosen: drop it (the operator's later comment, D1).
- **Is the `ok` tier automatic?** Options: use an installed `ok` automatically after the native tiers; use it only with `--viewer ok`. Chosen: only with `--viewer ok`, the literal reading of "`ok` (with consent)" and the safe one for an editor whose edits are discarded (D3).
- **Where do the viewer notes go?** Options: new `references/hosts/overdeck.md` now; keep `references/overdeck.md`. Chosen: keep it; OKF-9 creates the hosts files (D11).

---

## Review corrections, round 1 (2026-12-15, first review cycle)

Code review of PR #23 at `472bbbe7` found that D5's stop mechanism was wrong, plus four smaller gaps. These corrections replace the affected text; the rest of the PRD is unchanged.

- **D5 correction, round 1 — SIGTERM must stop the whole process tree, not just the direct child.** Launched the viewer with `subprocess.Popen(..., start_new_session=True)` and, on the handler firing, sent `SIGTERM` to **the viewer's own process group** via `os.killpg`. Verified against a real `npm exec → sh -c → node` tree (a disposable fake npm package): it fully dies from one `os.killpg(pgid, SIGTERM)`. **This round's claim that `ok` 0.35.1 also fully dies the same way was wrong** — see round 2.
- **NB (`ok init` failure, open.py)** — the `E_VIEWER_FAILED "ok init exited with code <n>"` message now appends the last non-empty line of `ok init`'s captured stderr, when there is one, so the error is actionable instead of only naming the exit code.
- **NB (snapshot failure path)** — `make_snapshot` (D8) now wraps its own `copytree`/`git init` in `try: ... except BaseException: shutil.rmtree(temp_dir, ignore_errors=True); raise`, so a mid-copy failure (for example a dangling symlink in the bundle, which makes `shutil.copytree` raise `shutil.Error` after copying everything else it could) never leaves a snapshot directory behind. `okf.py open`'s `--viewer ok` path installs its `SIGTERM`/`SIGINT`/`SIGHUP` handler *before* calling `make_snapshot`, and catches `KeyboardInterrupt` there (exit 0, nothing to report) and `OSError`/`shutil.Error` there (exit 2, `E_VIEWER_FAILED`) separately from the later `ok init`/`ok start` steps, so a signal or a copy failure during the snapshot step no longer produces an uncaught traceback.
- **NB (`--port 0` for the `ok` tier)** — `ok_start_argv`'s UI port is now "the user's `--port` when it is **not** 0, else a free port allocated the same way as when `--port` is omitted." `--port 0` on the `pan`/`overdeck-okf`/`npx` tiers is unchanged (forwarded as-is): those tiers print their own URL once started, so okf never constructs a misleading one for them the way it did for `ok`.
- **NB (E_NO_VIEWER's Node.js hint, declined)** — the reviewer suggested showing "Install Node.js 22 or newer…" only when Node itself (not `--no-install`) was the reason the `npx` tier was skipped. Declined: FR-6 and `tests/test_open_e2e.py::test_no_viewer_with_no_install` (open-e2e.ac2) specifically require this line verbatim even with `--no-install`, and the reviewer's own write-up noted the existing behaviour already matches D9 as literally written. The `okf.py open --viewer ok` hint *was* changed, independently of this: it now appends `--bundle <shlex.quote(bundle)>`, since the bare command would otherwise re-resolve a different bundle when the original run used `--bundle`/`$OKF_BUNDLE`.

## Review corrections, round 2 (2026-12-15, second review cycle)

Round 1's `ok`-dies-from-one-`killpg` claim was wrong: `ok` 0.35.1's `open-knowledge-server` spawns its `ui` sibling with `setsid()` into **its own session and process group**, so signalling only the direct child's own group (round 1's fix) never reached `ui`, which kept serving the editor UI (and a stale port) after `okf.py open` exited.

- **D5 correction, round 2 — track every descendant pid, not one process group.** See the corrected D5 above for the mechanism: a `ps -A -o pid=,ppid=` walk from the direct child's pid, snapshotted before signalling (a sibling like `ui` loses its ppid link once its own parent exits), reduced to the *set* of distinct process groups those pids belong to, each signalled and each confirmed gone before escalating. `ps` is resolved independent of `PATH` (`shutil.which("ps") or shutil.which("ps", path=os.defpath)`), since okf's own `PATH` may be the viewer's only — the first version of this fix silently fell back to the round-1, single-group behavior whenever `ps` was not already on `PATH` (as in every e2e test here, which sets `PATH` to a stub directory only), with no error. Verified against the real `ok` 0.35.1 end to end through `okf.py open --viewer ok`: before `SIGTERM`, `cli.mjs ui` is running and its URL returns 200; after, the process is gone and the URL is unreachable. `tests/test_open_e2e.py::test_sigterm_kills_oks_detached_ui_sibling_too` reproduces the shape with a stub that forks a grandchild and calls `os.setsid()` in it, same as `ok` does for real.
- **NB (second stop signal during the grace period, fixed)** — `SIGTERM`/`SIGINT`/`SIGHUP` are set to `SIG_IGN` while `_stop_process_group` runs, restored afterward. Without this, a second signal in that window (plausible: `ok`'s own shutdown message says it "can take a few seconds") raised a second `KeyboardInterrupt` that escaped `_run_foreground` uncaught, skipping the `SIGKILL` escalation.
- **NB (stale AC wording, declined — out of this role's scope)** — the finalized xBRIEF spec's AC text for open-command.ac2/ac3 still says `subprocess.run`, though the viewer now launches via `subprocess.Popen` (the behavior described, not the implementation detail, is what those ACs check, and `tests/test_open_command.py` asserts against `Popen` calls). `.pan/specs/` is immutable once finalized; this PRD note is the correction of record.
