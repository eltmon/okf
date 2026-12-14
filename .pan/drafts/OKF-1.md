# OKF-1: One CLI and library with an OKF v0.2 model, robust bundle walking, and pytest

Issue: https://github.com/eltmon/okf/issues/1. Parent plan: `.pan/drafts/okf-v0.2-redesign.md` §6 "OKF-1" (operator-accepted 2026-09-29). Depends on PAN-A (eltmon/overdeck#4408, closed 2026-09-30). Blocks OKF-2 (#2).

Planned 2026-12-14 in `pan plan --auto` mode against `main` at `d97b469` (v0.1.1, includes OKF-11 publish). Baseline: `uv run --no-project --python 3.12 --with pyyaml --with pytest python -m pytest -q tests` → 82 passed; same on 3.10; `bash scripts/selftest.sh` passes.

---

## 1. Glossary

- **Bundle** — a directory tree of UTF-8 `.md` files in Open Knowledge Format (OKF). Each non-reserved `.md` file is a *concept*.
- **Concept ID** — the bundle-relative POSIX path of a concept file minus `.md` (`systems/payroll`).
- **Reserved file** — `index.md` and `log.md`, at any directory level. They are never concepts.
- **Frontmatter** — the YAML mapping between a first line `---` and the next line `---`.
- **Walk / walker** — the one function that lists a bundle's markdown files and applies the ignore rules (§4.3). Today there are three walkers; after OKF-1 there is one (`scripts/okf/walk.py`), except `validate.py`, which OKF-2 rewrites.
- **Walk error** — a per-file problem found while walking (unreadable file, non-UTF-8, missing or unparseable frontmatter). Walk errors are collected and returned, never raised.
- **Ignore rules** — the rules that keep a path out of the walk: any path component that starts with `.`, any `node_modules` component, an explicit `exclude` directory, and globs from `.okf/config.yml` key `ignore`.
- **Bundle config** — the optional file `<bundle>/.okf/config.yml`.
- **Pointer file** — `.okf.yml` in a code repository, with key `bundle:` naming the bundle directory relative to the pointer file.
- **Resolution** — choosing the bundle root from `--bundle`, env `OKF_BUNDLE`, a pointer file, or the current directory (§4.5).
- **Shim** — an old script or module name (`scripts/okf_common.py`, `scripts/reindex.py`, `scripts/publish.py`) that now only imports from the `okf` package and keeps its old command-line behaviour. Shims are kept for one release and removed in v0.3.
- **Launcher** — `scripts/okf.py`: three lines that call `okf.cli.main()`.
- **Command module** — a module in `scripts/okf/commands/` that defines one `okf.py` subcommand (§4.6).
- **v0.1 / v0.2** — OKF spec versions. v0.1 uses frontmatter `timestamp` and a body `# Citations` list. v0.2 uses `generated: {by, at}`, `verified`, `sources[]`, `status`, `stale_after`.
- **Trust tier** — derived from `verified`: `human-reviewed` if any entry has `by` starting `human:`, else `machine-confirmed` if any mapping entry exists, else `unverified`.
- **Characterization test** — a pytest test that pins today's behaviour of a script before the script's code moves, so the move can be proven behaviour-preserving.
- **Doctor report** — the JSON printed by `okf.py doctor --json` (§4.8).
- **Probe** — one capability check in the doctor (which binary exists, does `gh auth status` exit 0, is the embedding endpoint reachable).
- **Snapshot test** — a test that compares the doctor report of a fixture bundle with a committed JSON file under `tests/snapshots/`.
- **VC** — the verify-command prefix used in this document: `uv run --no-project --python 3.12 --with pyyaml --with pytest`. **VC310** is the same with `--python 3.10`.

---

## 2. Current state (verified 2026-12-14 at `d97b469`)

| Claim | Evidence (path, line, grep anchor) |
| --- | --- |
| The walker visits every `.md`, including `.github/`, `.ok/`, `node_modules/` | `scripts/okf_common.py:174-177` `def iter_concept_paths(bundle_root: Path)` → `sorted(bundle_root.rglob("*.md"))` |
| A file without frontmatter raises | `scripts/okf_common.py:47-48` `raise OkfError("concept is missing YAML frontmatter")`; callers `scripts/build_index.py:83-84` `for path in iter_concept_paths(bundle_root): concept = parse_concept(path, bundle_root)` and `scripts/reindex.py:30-31` `concept = parse_concept(concept_path, bundle_root)` do not catch it |
| Bad YAML raises a different exception | `scripts/okf_common.py:60` `parsed = yaml.safe_load(raw_frontmatter)` raises `yaml.YAMLError`, which `scripts/validate.py:65` `except OkfError as error:` does not catch |
| Reindex lists every child directory | `scripts/reindex.py:24` `child_dirs = sorted(path for path in directory.iterdir() if path.is_dir() and path.name not in {".okf-index", ".git", ".okf"})`; entry text is fixed at `scripts/reindex.py:28` `- Subdirectory` |
| The template index lists `.github/` | `templates/repo/index.md:4` `* [.github/](.github/) - Subdirectory` |
| validate's stale-index check uses reindex's listing | `scripts/validate.py:12` `from reindex import BEGIN, END, listing_for_directory`; `scripts/validate.py:54` |
| Log insertion assumes a title line | `scripts/reindex.py:83` `title, _, remainder = existing.partition("\n")`; heading match is a substring test at `scripts/reindex.py:77` `if heading in existing:` |
| Publish has its own walker and trust tier | `scripts/publish_model.py:153` `def walk_markdown(bundle_root: Path, exclude: Path | None = None)`; `scripts/publish_model.py:174` `def trust_tier(frontmatter: dict) -> str:` |
| Publish assets path is relative to the module file | `scripts/publish_render.py:13` `ASSETS_DIR = Path(__file__).resolve().parent / "publish_assets"` |
| A test pins the assets path | `tests/test_publish_search.py:8` `SEARCH_JS = Path(__file__).resolve().parents[1] / "scripts" / "publish_assets" / "search.js"` |
| Publish visibility keys | `scripts/publish_model.py:14-16` `VISIBILITY_KEY = "x_visibility"`, `DEFAULT_KEY = "x_visibility_default"`, `SCHEMA_FILE = "schema.md"` |
| Tests import scripts as top-level modules | `tests/conftest.py:8-9` `SCRIPTS_DIR = ...; sys.path.insert(0, str(SCRIPTS_DIR))` |
| The content hash ignores only `timestamp` | `scripts/okf_common.py:164` `stable_frontmatter = {key: value for key, value in frontmatter.items() if key != "timestamp"}` |
| selftest is greps plus inline Python | `scripts/selftest.sh:12` `require_grep()`; Python blocks start at lines 41, 95, 185, 248, 371, 459 (search prompt), 496 (reindex), 549 (validate/diff_lint), 606 (templates); final import greps at lines 666-676 |
| CI runs one Python version | `.github/workflows/ci.yml` `python-version: '3.12'` |

Probe results recorded during planning:

- With both `scripts/okf.py` and `scripts/okf/__init__.py` present, `import okf` resolves to the **package** (checked on Python 3.14; the import system checks for a package directory before a module file). So `okf.py` cannot hold importable code: it is only a launcher, and `main()` lives in `okf/cli.py`.
- PyYAML 6.0.4 on 3.10 and 3.12: `2026-09-29T14:00:00Z` → `datetime(..., tzinfo=UTC)`; `2026-09-29` → `date`; `2026-09-29 14:00:00` → naive `datetime`; a quoted value stays `str`.
- `sys.stdlib_module_names` exists on 3.10+ and contains `__future__`.
- The `origin` remote is HTTPS and the `gh` token's scopes are `gist, read:org, repo` (no `workflow`, checked 2026-12-14). GitHub refuses an HTTPS push that adds a commit changing `.github/workflows/ci.yml`; SSH (`git@github.com:eltmon/okf.git`) authenticates. WI-23b is therefore the last commit and is pushed over SSH.
- `git ls-remote --tags origin` lists only `v0.1.0` and `v0.1.1`. The local clone holds many unrelated tags, including a `v0.2.0` that is not an okf release; never push local tags.

---

## 3. Decisions (made here; `--auto` mode, recorded in `plan.autoDecisions`)

- **D1 Layout.** `scripts/okf.py` is a launcher only. All code is in the package `scripts/okf/`. Package-internal imports are absolute (`from okf.frontmatter import ...`), which works because every entry point (`okf.py`, shims, `tests/conftest.py`) has `scripts/` on `sys.path`.
- **D2 Module split.** The issue's module list `{__init__, model, walk, resolve, config, frontmatter}` is extended with `links.py` (link extraction and resolution), `log.py`, `reindex.py`, `doctor.py`, `cli.py`, `clidoc.py`, the `commands/` subpackage and the `publish/` subpackage. Link helpers get their own module because they are neither frontmatter nor model.
- **D3 Scope of moves.** OKF-1 moves `okf_common.py`, `reindex.py` and the publish modules into the package. `validate.py`, `diff_lint.py`, `search.py`, `embed.py` stay where they are (OKF-2 and OKF-3 rewrite them as package modules) and keep working through the `okf_common` shim. `build_index.py` stays where it is but switches to the new walker, because the acceptance criteria require the index build not to crash.
- **D4 Shims.** Kept: `scripts/okf_common.py` (module, re-exports every public and the two private names other code uses), `scripts/reindex.py` (CLI, keeps `--log-entry` and `--date`), `scripts/publish.py` (CLI). The internal modules `publish_markdown.py`, `publish_model.py`, `publish_redact.py`, `publish_render.py`, `publish_search.py` are deleted, not shimmed: nothing outside this repo imports them, and their tests move to the new import paths. Shims keep the old `--bundle` default of `.`; only `okf.py` uses resolution (§4.5).
- **D5 Publish fold (from the operator's triage comment on #1, 2026-12-14).** Destination `scripts/okf/publish/` with modules `cli.py` (was `publish.py`), `markdown.py`, `model.py`, `redact.py`, `render.py`, `search.py`, and `assets/search.js`, `assets/style.css`. `walk_markdown` and `trust_tier` in `okf/publish/model.py` become thin re-uses of `okf.walk` and `okf.model`, keeping their names so `tests/test_publish_model.py` assertions do not change. The `schema.md` key `x_visibility_default` and the concept key `x_visibility` stay exactly as they are; nothing moves into `.okf/config.yml`.
- **D6 Walker semantics.** Ignore any bundle-relative path component that starts with `.` (directories and files; the bundle root's own name never counts, which is what "dot-directories except the root" means), any component named `node_modules`, the `exclude` directory, and config `ignore` globs. Directories are pruned during the walk (`os.walk(followlinks=False)`), so `node_modules` is never descended. Symlinked directories are not followed; a symlinked `.md` file that resolves to a regular file is included.
- **D7 Ignore glob semantics.** Each glob (trailing `/` stripped) is matched with `fnmatch.fnmatchcase` against the file's bundle-relative POSIX path and against each ancestor directory's bundle-relative path. A match on either excludes the file. `*` matches `/` (stdlib `fnmatch` behaviour; documented in `docs/CLI.md`).
- **D8 Walk error codes.** `E_FRONTMATTER_PARSE` for `OkfError` and `yaml.YAMLError`; `E_ENCODING` for `UnicodeDecodeError`; `E_READ` for any other `OSError`. YAML messages use the publish format: `frontmatter does not parse: <problem> (frontmatter line N)`.
- **D9 Reindex behaviour.** Index only directories that contain at least one *valid* concept, plus the root. List a child directory only if a valid concept exists somewhere beneath it. Process directories deepest first. A new index file still starts as `# Index\n\n`, so a fresh subdirectory still reads `Subdirectory`. A child `index.md` with a level-1 heading other than `Index` supplies the description; otherwise its first prose line; otherwise `Subdirectory`. Walk errors print to stderr; reindex still exits 0.
- **D10 Log behaviour.** Exact-line heading match (not substring). Same-day entries go directly under the existing heading (newest first). A new date heading goes before the first existing date heading that is older, so a back-dated `--date` keeps the file newest-first; if no older heading exists, it goes at the end. A file without a title or without date headings works.
- **D11 Doctor probes are injected.** `build_report(resolution, probes)` takes a `Probes` object; tests pass fakes. The default probes never raise and use timeouts (5 s for subprocesses, 2 s for HTTP). Remote embedding providers (openai, voyage, custom) are not contacted; doctor only reports whether their API-key variable is set. Ollama is contacted only on a localhost endpoint (same rule as `embed.py:59-63`).
- **D12 Timestamp type.** The v0.2 model stores instants as strings: a `datetime` with zero UTC offset renders as `YYYY-MM-DDTHH:MM:SSZ`, other aware datetimes with `isoformat()`, naive datetimes and dates with `isoformat()`, strings unchanged. Never call `datetime.fromisoformat` on a `Z` string (fails on 3.10).
- **D13 v0.1 citations fallback.** When frontmatter has no `sources` key, the model reads the body `# Citations` list into sources with ids `c<n>` and `legacy=True`. OKF-9's `migrate` can reuse it.
- **D14 Content hash unchanged.** `normalized_content_hash` still excludes only `timestamp`. Changing it would rewrite every embedding shard; OKF-6 owns that decision.
- **D15 Selftest disposition.** Python blocks that test repo code are ported to pytest *before* any code moves (characterization). Prose greps are ported unchanged into one parametrized table (`tests/test_docs_contract.py`) so doc drift stays guarded until OKF-9 rewrites the docs. Deleted, because they test only themselves (lesson M15): the codex stub block (`selftest.sh:95-152`) and the init block's own `append_discovery` and `.okf.yml` writes (inside `selftest.sh:606-664`; the scaffold logic is OKF-4's). The two final greps become `tests/test_imports.py`.
- **D16 Command registry.** `okf/commands/__init__.py` discovers command modules with `pkgutil.iter_modules`, sorted by name, skipping names that start with `_`. Each command item adds a new file and edits no shared file, so command items can run in parallel.
- **D17 CLI docs are generated from parser structure,** not from `format_help()`, because argparse help text changes between Python versions and terminal widths. Help strings must not contain `%`.
- **D18 Version.** `okf.__version__ = "0.2.0.dev0"`. OKF-9 sets `0.2.0` at release.
- **D19 Templates.** `templates/repo/**` belongs to OKF-4. The one exception: delete the `.github/` line from `templates/repo/index.md`, so `validate.py --strict` on the template keeps exiting 0 under the new listing. No `decisions/index.md` is added.
- **D20 Size.** The plan exceeds the finalize surface metric (it counts every flat `scripts/*.py` and `tests/test_*.py` file as a subsystem). The operator sized OKF-1 as one issue in a filed nine-issue chain, and the publish fold was assigned to it in the triage comment. The real subsystems are three: the `scripts/okf` package, `tests/`, and docs/CI. Recorded as `plan.metadata.sizeJustification`.

---

## 4. Design

### 4.1 Package layout after OKF-1

```
scripts/
  okf.py                      # launcher
  okf_common.py               # shim (module)
  reindex.py                  # shim (CLI)
  publish.py                  # shim (CLI)
  build_index.py              # unchanged location; uses okf.walk
  validate.py diff_lint.py search.py embed.py   # unchanged (OKF-2/OKF-3)
  selftest.sh                 # runs pytest
  okf/
    __init__.py               # __version__
    frontmatter.py links.py model.py walk.py config.py resolve.py
    log.py reindex.py doctor.py cli.py clidoc.py
    commands/__init__.py doctor.py log.py publish.py reindex.py
    publish/__init__.py cli.py markdown.py model.py redact.py render.py search.py
    publish/assets/search.js publish/assets/style.css
```

### 4.2 Moved functions (no behaviour change)

| From `scripts/okf_common.py` | To |
| --- | --- |
| `OkfError`, `FRONTMATTER_DELIMITER`, `read_text`, `normalize_newlines`, `strip_trailing_space`, `split_frontmatter`, `dump_frontmatter`, `serialize_concept`, `normalized_content`, `normalized_content_hash` | `okf/frontmatter.py` |
| `LINK_PATTERN`, `_body_without_fenced_code`, `markdown_links`, `_is_external_link`, `resolve_concept_link`, `resolved_concept_links` | `okf/links.py` |
| `RESERVED_FILENAMES`, `ConceptDocument`, `concept_id_for_path`, `parse_concept` | `okf/model.py` |
| `iter_concept_paths` | `okf/walk.py` (moved unchanged in WI-4; rewritten in WI-6) |

The shim after WI-4:

```python
#!/usr/bin/env python3
"""Deprecated shim for the okf package (scripts/okf/). Kept for one release; removed in v0.3."""

from __future__ import annotations

from okf.frontmatter import (
    FRONTMATTER_DELIMITER, OkfError, dump_frontmatter, normalize_newlines, normalized_content,
    normalized_content_hash, read_text, serialize_concept, split_frontmatter, strip_trailing_space,
)
from okf.links import (
    LINK_PATTERN, _body_without_fenced_code, _is_external_link, markdown_links,
    resolve_concept_link, resolved_concept_links,
)
from okf.model import RESERVED_FILENAMES, ConceptDocument, concept_id_for_path, parse_concept
from okf.walk import iter_concept_paths
```

### 4.3 Walker (`okf/walk.py`, WI-6)

```python
@dataclass(frozen=True)
class WalkError:
    code: str      # "E_FRONTMATTER_PARSE" | "E_ENCODING" | "E_READ"
    path: str      # bundle-relative POSIX path
    message: str
    def line(self) -> str:
        return f"ERROR {self.code} {self.path}: {self.message}"

@dataclass(frozen=True)
class BundleWalk:
    root: Path                              # resolved bundle root
    concepts: tuple[ConceptDocument, ...]   # parsed, sorted by concept_id
    index_files: tuple[Path, ...]           # every walked index.md, sorted
    log_files: tuple[Path, ...]             # every walked log.md, sorted
    errors: tuple[WalkError, ...]           # sorted by path

def is_ignored(relative: str, ignore_globs: Sequence[str]) -> bool: ...
def iter_markdown(bundle_root: Path, *, ignore_globs: Sequence[str] | None = None,
                  exclude: Path | None = None) -> list[Path]: ...   # all walked .md incl. reserved, sorted by relative POSIX path
def iter_concept_paths(bundle_root: Path, *, ignore_globs: Sequence[str] | None = None) -> list[Path]: ...  # non-reserved only
def walk_bundle(bundle_root: Path, *, ignore_globs: Sequence[str] | None = None,
                exclude: Path | None = None) -> BundleWalk: ...
```

Path contract: every function first does `root = bundle_root.resolve()`. Returned paths are absolute and under `root`; `ConceptDocument.path` is absolute; concept ids and `WalkError.path` are relative to `root`. A relative `bundle_root` such as `.` therefore gives the same ids as an absolute one.

`ignore_globs=None` means "load from `okf.config.load_config(bundle_root).ignore`". `walk_bundle` reads each non-reserved file once, calls `split_frontmatter`, and records a `WalkError` instead of raising for `OkfError`, `yaml.YAMLError`, `UnicodeDecodeError`, `OSError`.

Before / after for the shared walker:

```python
# before (scripts/okf_common.py:174)
def iter_concept_paths(bundle_root: Path) -> Iterable[Path]:
    for path in sorted(bundle_root.rglob("*.md")):
        if path.name not in RESERVED_FILENAMES:
            yield path

# after (scripts/okf/walk.py)
def iter_concept_paths(bundle_root: Path, *, ignore_globs: Sequence[str] | None = None) -> list[Path]:
    return [path for path in iter_markdown(bundle_root, ignore_globs=ignore_globs)
            if path.name not in RESERVED_FILENAMES]
```

### 4.4 Bundle config (`okf/config.py`, WI-5)

```python
CONFIG_PATH = ".okf/config.yml"

@dataclass(frozen=True)
class BundleConfig:
    path: Path | None                 # None when the file is absent
    data: dict[str, Any]              # {} when absent or invalid
    ignore: tuple[str, ...]           # () unless `ignore` is a list of strings
    errors: tuple[str, ...]           # human-readable problems; never raised

def load_config(bundle_root: Path) -> BundleConfig: ...
```

Error messages (exact): `".okf/config.yml does not parse: <problem>"`, `".okf/config.yml must be a mapping"`, `".okf/config.yml ignore must be a list of strings"`. Other keys are kept in `data` untouched for later issues (`write_mode`, `lint`, `search`, `eval`).

### 4.5 Resolution (`okf/resolve.py`, WI-8)

```python
ENV_VAR = "OKF_BUNDLE"
POINTER = ".okf.yml"

@dataclass(frozen=True)
class Resolution:
    bundle: Path            # absolute, resolved
    source: str             # "flag" | "env" | "okf.yml" | "cwd"
    pointer: Path | None    # the .okf.yml used, if any
    exists: bool            # bundle.is_dir()
    errors: tuple[str, ...]

def resolve_bundle(flag: str | None, *, cwd: Path | None = None,
                   environ: Mapping[str, str] | None = None) -> Resolution: ...
```

Order: a non-empty `flag`; else a non-empty `environ["OKF_BUNDLE"]`; else the first `.okf.yml` found by checking `cwd` and its ancestors up to and including the first directory that contains `.git` (file or directory) — when no ancestor contains `.git`, only `cwd` is checked; else `cwd`. Relative flag and env values resolve against `cwd`. A pointer's `bundle:` resolves against the pointer's directory. A pointer that does not parse, is not a mapping, or lacks a string `bundle` adds an error (`".okf.yml at <path>: <problem>"`) and resolution continues to `cwd`.

### 4.6 CLI (`okf/cli.py`, `okf/commands/`, WI-9)

```python
# scripts/okf.py
#!/usr/bin/env python3
"""okf command-line entry point. The code lives in the okf package next to this file."""
from okf.cli import main
if __name__ == "__main__":
    raise SystemExit(main())
```

```python
# scripts/okf/cli.py
def build_parsers() -> tuple[argparse.ArgumentParser, dict[str, argparse.ArgumentParser]]: ...
def main(argv: list[str] | None = None) -> int: ...
def resolve_or_report(args: argparse.Namespace) -> Resolution | None:
    """Resolve args.bundle; print `ERROR E_BUNDLE_MISSING <path>: bundle directory not found` to stderr and return None when it does not exist."""
```

Root parser: `prog="okf.py"`, `--version` prints `okf <version>`, required subcommand. Every subparser gets `--bundle` with help `bundle root (default: $OKF_BUNDLE, then .okf.yml, then the current directory)`. Each command module defines `NAME: str`, `HELP: str`, `DESCRIPTION: str`, `add_arguments(parser) -> None`, `run(args) -> int`. `okf/commands/__init__.py`:

```python
def iter_commands() -> list[ModuleType]:
    names = sorted(info.name for info in pkgutil.iter_modules(__path__) if not info.name.startswith("_"))
    return [importlib.import_module(f"{__name__}.{name}") for name in names]
```

After OKF-1 the commands are exactly `doctor`, `log`, `publish`, `reindex`.

### 4.7 v0.2 model (`okf/model.py`, WI-7)

```python
@dataclass(frozen=True)
class Stamp:
    by: str | None
    at: str | None

@dataclass(frozen=True)
class SourceRef:
    resource: str
    id: str | None = None
    title: str | None = None
    author: str | None = None
    legacy: bool = False           # True when read from a v0.1 `# Citations` list

@dataclass(frozen=True)
class Concept:
    concept_id: str
    path: str                      # bundle-relative POSIX
    type: str | None
    title: str | None
    description: str | None
    tags: tuple[str, ...]
    resource: str | None
    sources: tuple[SourceRef, ...]
    generated: Stamp | None
    verified: tuple[Stamp, ...]
    status: str                    # default "stable"
    stale_after: str | None
    contested: tuple[dict[str, Any], ...]
    trust_tier: str
    frontmatter: dict[str, Any]    # raw, unmodified
    body: str

def to_instant(value: Any) -> str | None: ...
def trust_tier(frontmatter: dict) -> str: ...        # same results as scripts/publish_model.py:174-188
def legacy_citations(body: str) -> tuple[SourceRef, ...]: ...
def concept_from_document(document: ConceptDocument, bundle_root: Path) -> Concept: ...
```

Normalisation rules:

| Field | Rule |
| --- | --- |
| `generated` | mapping → `Stamp(by=str or None, at=to_instant(at))`; when `at` is missing, `at = to_instant(timestamp)`. A non-empty string → `Stamp(by=value, at=to_instant(timestamp))`. Absent with `timestamp` present → `Stamp(by=None, at=to_instant(timestamp))`. Both absent → `None`. |
| `verified` | absent/None → `()`; mapping → one `Stamp`; list → one `Stamp` per mapping entry (other entries dropped); anything else → `()`. |
| `sources` | key present: list → `SourceRef` per mapping with a non-empty `resource` (`id`, `title`, `author` copied as strings) and per non-empty string entry (`resource=value`); a single mapping counts as a one-element list. Key absent → `legacy_citations(body)`. |
| `legacy_citations` | Ignore fenced code (`okf.links._body_without_fenced_code`). Find a heading line matching `^#{1,6}\s+Citations\s*$` (case-insensitive). Read lines until the next heading. Each line matching `^\s*(?:[-*]\s+)?\[(\d+)\]\s+(.+?)\s*$` gives `n` and `rest`. If `rest` starts with a markdown link `[title](url)`, `title`/`resource` come from the link; else `resource = rest`. `id = f"c{n}"`, `legacy = True`. |
| `status` | non-empty value → `str(value)`; else `"stable"`. |
| `stale_after` | `to_instant(value)`. |
| `contested` | list → mapping entries; single mapping → one entry; else `()`. |
| `tags` | list → strings; scalar → one-element tuple; None → `()`. |
| `to_instant` | `None` → `None`; aware `datetime` with zero offset → `value.strftime("%Y-%m-%dT%H:%M:%S") + ("." + microseconds if any) + "Z"`; other `datetime`/`date` → `isoformat()`; `str` → unchanged; else `str(value)`. |

### 4.8 Doctor (`okf/doctor.py`, WI-14, WI-15)

```python
class Probes(Protocol):
    def which(self, name: str) -> str | None: ...
    def run(self, argv: list[str], cwd: Path | None = None) -> tuple[int, str] | None: ...  # None on OSError/timeout
    def get_json(self, url: str) -> tuple[Any | None, str | None]: ...                    # (data, error)

class SystemProbes: ...   # shutil.which; subprocess.run(timeout=5, capture_output, text); urllib GET timeout=2

def build_report(resolution: Resolution, probes: Probes) -> dict[str, Any]: ...
def render_text(report: dict[str, Any]) -> str: ...
```

Report keys (all always present; JSON printed with `json.dumps(report, indent=2, sort_keys=True)` plus a newline):

```json
{
  "okf_doctor": 1,
  "skill": {"version": "0.2.0.dev0", "path": "<absolute scripts/ directory>"},
  "bundle": {
    "path": "<absolute bundle path>", "source": "flag|env|okf.yml|cwd", "pointer": null, "exists": true,
    "resolution_errors": [], "config": ".okf/config.yml or null", "config_errors": [],
    "okf_version": "root index.md frontmatter okf_version as a string, or null",
    "vendored_version": "first line of .okf/VERSION stripped, or null",
    "concepts": 0, "index_files": 0, "log_files": 0,
    "walk_errors": [{"code": "...", "path": "...", "message": "..."}]
  },
  "capabilities": {
    "git": {"available": false, "repo": false, "remote": null},
    "gh": {"available": false, "authenticated": null},
    "pan": {"available": false},
    "ok": {"available": false},
    "mnemos": {"available": false},
    "embeddings": {"configured": false, "profile": null, "provider": null, "model": null,
                   "reachable": null, "model_present": null, "detail": "no okf-embeddings.yaml"}
  }
}
```

Probe rules: `git.repo` is true when `git -C <bundle> rev-parse --is-inside-work-tree` exits 0 and prints `true`; `git.remote` is the stripped stdout of `git -C <bundle> remote get-url origin` when it exits 0. Both are false/null when git is unavailable or the bundle does not exist. `gh.authenticated` is `gh auth status` exit code 0 → true, non-zero → false, timeout or not available → null.

Embeddings (WI-15), read from `<bundle>/okf-embeddings.yaml` with a minimal parse in `doctor.py` (no import of `scripts/embed.py`):

| Case | `reachable` | `model_present` | `detail` |
| --- | --- | --- | --- |
| no manifest | null | null | `no okf-embeddings.yaml` |
| manifest unreadable or no usable `default_profile`/profile | null | null | `manifest invalid: <reason>` (`configured: true`) |
| provider `fake` | true | true | `fake provider (no network)` |
| provider `ollama`, endpoint host not localhost/127.0.0.1/::1 | false | null | `ollama endpoint must be localhost` |
| `ollama`, GET `<endpoint>/api/tags` fails | false | null | `ollama unreachable: <error>` |
| `ollama`, reachable | true | model listed? | `ollama reachable; model present` or `ollama reachable; model not pulled` |
| `openai`, `voyage`, `custom` | null | null | `<provider>: not probed (remote provider); <ENV> set` or `... <ENV> missing` |
| other provider | null | null | `unsupported provider: <name>` |

A model is "listed" when the tags response `models[].name` contains `model`, or `f"{model}:latest"` when `model` has no `:`. The API-key variable is the profile's `api_key_env`, else `OPENAI_API_KEY`/`VOYAGE_API_KEY`; `custom` without `api_key_env` reports `no api_key_env`.

Exit code: 0 when the bundle exists, 2 otherwise (the report still prints). Text output (no `--json`) is `render_text(report)`; tests check only that it names the bundle path and each capability name.

### 4.9 Reindex (`okf/reindex.py`, WI-11, WI-12) and log (`okf/log.py`, WI-10)

`okf/reindex.py` keeps the public names `BEGIN`, `END`, `relative_link`, `listing_for_directory(bundle_root, directory, walk=None)`, `replace_marked_section`, `reindex_directory`, `directories_to_index`, and adds `reindex_bundle(bundle_root) -> ReindexResult(changed: int, errors: tuple[WalkError, ...])` and `describe_directory(directory) -> str`. `listing_for_directory` with `walk=None` walks the bundle itself, so `validate.py:54` keeps working unchanged.

Before / after of the subdirectory entry:

```python
# before (scripts/reindex.py:24-28)
child_dirs = sorted(path for path in directory.iterdir() if path.is_dir() and path.name not in {".okf-index", ".git", ".okf"})
for child in child_dirs:
    lines.append(f"* [{child.name}/]({child.name}/) - Subdirectory")

# after (scripts/okf/reindex.py)
child_dirs = sorted({c.path.parent.relative_to(directory).parts[0] for c in walk.concepts
                     if directory in c.path.parents and c.path.parent != directory})
for name in child_dirs:
    lines.append(f"* [{name}/]({name}/) - {describe_directory(directory / name)}")
```

`describe_directory(d)`: read `d/index.md` if it exists (UTF-8; on error return `Subdirectory`); drop a leading frontmatter block; the first line matching `^#\s+(.+?)\s*$` gives the title — use it unless it equals `Index` (case-insensitive); otherwise the first stripped line that is non-empty and does not start with `#`, `<!--`, `* [` or `- [`; otherwise `Subdirectory`.

`okf/log.py`:

```python
def format_op_entry(op: str, text: str) -> str:      # "**Ingest**: text"; ValueError on empty or multi-line op/text
def append_log_entry(bundle_root: Path, entry: str, entry_date: str | None = None) -> Path:   # entry without the leading "* "
```

`entry_date` must match `^\d{4}-\d{2}-\d{2}$` and parse with `date.fromisoformat`, else `ValueError`. Insertion follows D10. A missing `log.md` is created as `# Directory Update Log\n\n## <day>\n* <entry>\n`, which keeps the legacy assertion `log_text.splitlines()[2] == "## 2026-07-07"`.

Command `okf.py log <op> <text> [--date YYYY-MM-DD] [--bundle B]` prints `ok - logged under ## <day>: * <entry>` and exits 0; bad input prints `ERROR E_LOG_ARGS: <reason>` to stderr and exits 2.

Command `okf.py reindex [--bundle B]` prints each walk error to stderr as `WalkError.line()`, then `ok - reindexed <n> index file(s)` to stdout, then, only when errors exist, `warning - skipped <m> file(s) that do not parse` to stdout. Exit 0.

The `scripts/reindex.py` shim keeps `--bundle` (default `.`), `--log-entry`, `--date`, and the output line `ok - reindexed <n> index file(s)`.

### 4.10 Fixture bundles (WI-16, WI-17)

Fixture `index.md` files are produced by running `okf.py reindex` on the fixture and are committed reindex-clean: a reindex of a copy changes 0 files. Tests always copy a fixture to `tmp_path` before writing to it.

**`tests/fixtures/v01_minimal/`** (v0.1 only; OKF-9 migrates it)
- `index.md` — `# Payroll Knowledge` plus a marker section.
- `log.md` — `# Directory Update Log`, `## 2026-07-07`, `* **Update**: Initial study of payroll.`
- `systems/payroll.md` — frontmatter `type: Module`, `title: Payroll`, `description: Payroll rules.`, `tags: [payroll]`, `timestamp: 2026-07-07T00:00:00Z`; body links `[overtime](/policies/overtime.md)` and ends with `# Citations` then `[1] [Payroll README](https://example.com/payroll)` and `[2] src/payroll/calc.py`.
- `policies/overtime.md` — `type: Policy`, `title: Overtime`, `description: When overtime applies.`, `timestamp: 2026-07-07T00:00:00Z`; no citations.
- `systems/index.md`, `policies/index.md` — generated.
- Counts: concepts 2, index files 3, log files 1, walk errors 0.

**`tests/fixtures/v02_full/`** (every v0.2 field; OKF-6 review snapshot uses it)
- `index.md` — frontmatter `okf_version: "0.2"`, `# LLM Wiki Knowledge`, marker section.
- `log.md` — two date headings, newest first, `* **Ingest**:` and `* **Update**:` entries.
- `schema.md` — `type: Policy`, `title: Schema`, `description: Bundle conventions.`, `x_visibility_default: private`.
- `llm/lifecycle.md` — `type: Concept`, two `sources` (one with `id: karpathy-gist`, `resource: /references/karpathy-gist.md`), `generated: {by: claude-code/claude-opus-5-5, at: 2026-09-29T14:05:00Z}`, bare-mapping `verified: {by: human:eltmon, at: 2026-10-01T09:00:00Z}`, `status: stable`, `stale_after: 2027-03-29T00:00:00Z`, a footnote `[^karpathy-gist]`.
- `llm/schema-layer.md` — `status: draft`, `generated.by: codex/gpt-5`, `verified: [{by: process:okf-ci, at: 2026-10-02T00:00:00Z}]`.
- `llm/old-pattern.md` — `status: deprecated`, `contested: [{claim: "...", sides: [{source: karpathy-gist, says: "..."}, {source: c2, says: "..."}], noted: 2026-10-03T00:00:00Z}]`.
- `references/karpathy-gist.md` — `type: Source`, `resource: https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f`, `generated: {by: process:okf-capture, at: 2026-09-29T14:00:00Z}`, `captured: {sha256: <sha256 of the body>, outcome: ok, bytes: <len>, via: url}`, body of short quoted lines from `.pan/drafts/okf-v0.2-redesign.md` §2.1.
- `drafts/scratch-1.md` — any concept; ignored by config.
- `.okf/config.yml` — `write_mode: direct` and `ignore: ["drafts/scratch-*"]`.
- `.okf/VERSION` — `0.2.0`.
- `.github/notes.md` — no frontmatter; ignored.
- `okf-embeddings.yaml` — `okf_embeddings_version: "0.1"`, `default_profile: test`, profile `test` with `provider: fake`, `model: fake-embed`, `dim: 4`, `chunking: {strategy: concept, max_tokens: 512}`, `hash: sha256`, `vectors_dir: embeddings`.
- `llm/index.md`, `references/index.md` — generated.
- Counts: concepts 5, index files 3, log files 1, walk errors 0.

**`tests/fixtures/broken/`** (one file per walk-error mode)
- `index.md`, `good.md` (valid `type: Guide` concept).
- `notes/raw.md` — `Just notes, no frontmatter.` → `E_FRONTMATTER_PARSE`, `concept is missing YAML frontmatter`.
- `unclosed.md` — `---\ntype: Guide\ntitle: Unclosed\n` → `E_FRONTMATTER_PARSE`, `concept frontmatter is missing closing delimiter`.
- `bad-yaml.md` — `---\ntype: [unclosed\n---\n\nBody.\n` → `E_FRONTMATTER_PARSE`, message starts `frontmatter does not parse:`.
- `list-frontmatter.md` — `---\n- a\n- b\n---\n\nBody.\n` → `E_FRONTMATTER_PARSE`, `concept frontmatter must be a mapping`.
- `.github/notes.md` — ignored.
- Non-UTF-8 files and `node_modules/` are created by the tests in `tmp_path`, never committed.
- Counts: concepts 1, index files 1, log files 0, walk errors 4.

**`tests/fixtures/karpathy_demo/`** (OKF-3 eval and OKF-5 end-to-end extend it)
- `index.md` — `okf_version: "0.2"`, `# Karpathy LLM Wiki Demo`.
- `log.md` — `## 2026-09-29` with `* **Ingest**: [LLM Wiki gist](/references/karpathy-llm-wiki-gist.md) → created [lifecycle](/llm/lifecycle.md)`.
- `schema.md` — `type: Policy`; body states taxonomy, the voice rule (M16) and coverage topics `llm-wiki`, `okf`.
- `references/karpathy-llm-wiki-gist.md` — `type: Source`; body contains the line `Good answers can be filed back into the wiki as new pages.`
- `llm/lifecycle.md` — `type: Concept`, `status: draft`, `sources: [{id: karpathy-gist, resource: /references/karpathy-llm-wiki-gist.md}]`, footnote `[^karpathy-gist]: "Good answers can be filed back into the wiki as new pages."` (an exact substring of the Source body).
- `llm/schema-layer.md`, `llm/index-first-reading.md` — `type: Concept`, `status: draft`, each with one source.
- `llm/index.md`, `references/index.md` — generated.
- Counts: concepts 5, index files 3, log files 1, walk errors 0.

### 4.11 Doctor snapshots (WI-18)

`tests/test_doctor_snapshot.py` copies each fixture to `tmp_path`, runs `[sys.executable, scripts/okf.py, "doctor", "--json", "--bundle", <copy>]` with `env = dict(os.environ)`, then `env["PATH"] = <empty tmp dir>`, `env["HOME"] = <tmp dir>`, `env.pop("OKF_BUNDLE", None)` (the pattern of `selftest.sh:434-436`; never build the env from scratch, because the interpreter may need other variables on a hosted runner), so every binary probe reports unavailable. It replaces the copy path with `<BUNDLE>`, the `scripts/` path with `<SKILL>`, and `okf.__version__` with `<VERSION>`, then compares the parsed JSON with `tests/snapshots/doctor_<fixture>.json`. `OKF_UPDATE_SNAPSHOTS=1` rewrites the files. Expected `doctor_v01_minimal.json`:

```json
{
  "bundle": {"concepts": 2, "config": null, "config_errors": [], "exists": true, "index_files": 3,
             "log_files": 1, "okf_version": null, "path": "<BUNDLE>", "pointer": null,
             "resolution_errors": [], "source": "flag", "vendored_version": null, "walk_errors": []},
  "capabilities": {
    "embeddings": {"configured": false, "detail": "no okf-embeddings.yaml", "model": null,
                   "model_present": null, "profile": null, "provider": null, "reachable": null},
    "gh": {"authenticated": null, "available": false},
    "git": {"available": false, "remote": null, "repo": false},
    "mnemos": {"available": false}, "ok": {"available": false}, "pan": {"available": false}
  },
  "okf_doctor": 1,
  "skill": {"path": "<SKILL>", "version": "<VERSION>"}
}
```

`doctor_v02_full.json` differs in: `config: ".okf/config.yml"`, `okf_version: "0.2"`, `vendored_version: "0.2.0"`, `concepts: 5`, and `embeddings: {configured: true, profile: "test", provider: "fake", model: "fake-embed", reachable: true, model_present: true, detail: "fake provider (no network)"}`. `doctor_broken.json`: `concepts: 1`, `index_files: 1`, `log_files: 0`, four `walk_errors` sorted by path (`bad-yaml.md`, `list-frontmatter.md`, `notes/raw.md`, `unclosed.md`). `doctor_karpathy_demo.json`: `concepts: 5`, `index_files: 3`, `log_files: 1`, `okf_version: "0.2"`.

---

## 5. Requirements

### Functional

- FR-1 `scripts/okf.py` dispatches subcommands `doctor`, `log`, `publish`, `reindex` from the `scripts/okf/` package; `okf.py --help` lists exactly these.
- FR-2 The `okf_common.py` functions move into `okf/frontmatter.py`, `okf/links.py`, `okf/model.py`, `okf/walk.py` with unchanged behaviour; `scripts/okf_common.py` re-exports them.
- FR-3 One walker applies the ignore rules (dot components, `node_modules`, `exclude`, config `ignore` globs) and collects per-file errors instead of raising.
- FR-4 `.okf/config.yml` loads without raising; `ignore` globs feed the walker.
- FR-5 Bundle resolution order is `--bundle`, `OKF_BUNDLE`, `.okf.yml` (up to the git root), current directory.
- FR-6 The v0.2 model reads `sources`, `generated`, `verified` (bare mapping → one-element list), `status`, `stale_after`, `contested`, and the trust tier, with v0.1 fallbacks (`timestamp` → `generated.at`; `# Citations` → `sources`).
- FR-7 `okf.py doctor [--json]` reports bundle, versions, config, walk errors and capabilities (git, gh auth, pan, ok, mnemos, embedding provider reachability and model presence).
- FR-8 `okf.py reindex`: subdirectory entries take their description from the child `index.md`; dot directories never appear; root `index.md` frontmatter (`okf_version`) is preserved; one bad file yields one finding and no crash.
- FR-9 `okf.py log <op> <text>` appends `* **Op**: text` under `## YYYY-MM-DD`, keeping the file newest first.
- FR-10 `build_index.py` builds the search index with the shared walker and skips files that do not parse.
- FR-11 The publish modules live in `scripts/okf/publish/`, use the shared walker and trust tier, and run as `okf.py publish`; `scripts/publish.py` keeps working; `schema.md` `x_visibility_default` keeps working.
- FR-12 Fixture bundles `v01_minimal`, `v02_full`, `broken`, `karpathy_demo` exist under `tests/fixtures/`, and each has a doctor snapshot.
- FR-13 `scripts/selftest.sh` runs pytest; every selftest check that tests repo code or docs is a pytest test.
- FR-14 `docs/CLI.md` is generated from the argparse definitions, and a test fails when it drifts.

### Non-functional

- NFR-1 Python 3.10+ compatible; CI runs the suite on 3.10 and 3.12.
- NFR-2 Runtime imports are stdlib and `yaml` only, checked by a test.
- NFR-3 Behaviour of moved code is proven by characterization tests written before the move.
- NFR-4 Doctor never raises and never blocks longer than its timeouts (5 s subprocess, 2 s HTTP); tests inject probes and use no real network except a local `http.server` on `127.0.0.1`.
- NFR-5 Tests never write into `tests/fixtures/`; they copy to `tmp_path`.

---

## 6. Work items

Every work item commits separately with an `Item: <id>` trailer. "VC" is defined in the glossary. Run `export PYTHONDONTWRITEBYTECODE=1` and never `git add -A` (no repo `.gitignore` exists; `__pycache__/` must not be committed).

### WI-1 `characterize-core-scripts` — pin today's behaviour of okf_common, reindex, validate, diff_lint and the template (FR-13, NFR-3)
Files: `tests/conftest.py` (add a `fixtures_dir` fixture returning `Path(__file__).parent / "fixtures"`), `tests/test_okf_common.py`, `tests/test_legacy_reindex.py`, `tests/test_legacy_validate.py`, `tests/test_templates.py`.
Steps: port `selftest.sh:185-246` (okf_common round-trip, timestamp-stable hash, fenced links) into `test_okf_common.py` using `import okf_common`; port `:496-547` (reindex prose preservation, marker refresh, log entry) into `test_legacy_reindex.py` running `scripts/reindex.py` by subprocess; port `:549-604` (validate exit codes, diff_lint NEW findings, embeddings manifest) into `test_legacy_validate.py`; port the template part of `:606-664` into `test_templates.py` (copy `templates/repo` to `tmp_path`, `validate.py --strict` exits 0, workflow YAML contains the two commands, the embeddings template values, `.gitignore` contains `.okf-index/`). Use `tmp_path`, not `tempfile`. Do not port `append_discovery` or the `.okf.yml` writes (D15). Do not change any script.
Tests prove: the five new test files pass on the unchanged scripts.

### WI-2 `characterize-retrieval-scripts` — pin today's behaviour of embed, build_index and search (FR-13, NFR-3)
Files: `tests/test_legacy_embed.py`, `tests/test_legacy_search.py`.
Steps: port `selftest.sh:248-369` (fake-provider shards, exclusions, ollama localhost guard, manifest errors) `:371-457` (BM25, hybrid, budget, rebuild, mnemos stub) and `:459-494` (prompt output within budget). The mnemos stub must use the shebang `#!{sys.executable}`. Do not change any script.

### WI-3 `docs-contract-tests` — move the prose greps into one pytest table (FR-13)
Files: `tests/test_docs_contract.py`.
Steps: one `CHECKS = [(relative_file, pattern, label), ...]` list holding every `require_grep` call in `selftest.sh:27-93` and `:154-183` (the `for command in ...` loop expands to 11 rows); `@pytest.mark.parametrize` over it; match with `re.search(pattern, text, re.MULTILINE)`. Port the README/SKILL command-table drift block (`:41-62`) as one test including its negative check. A module docstring says OKF-9 replaces this table when it rewrites SKILL.md.

### WI-4 `pkg-core-move` — create the package and move okf_common logic unchanged (FR-2)
Files: `scripts/okf/__init__.py`, `scripts/okf/frontmatter.py`, `scripts/okf/links.py`, `scripts/okf/model.py`, `scripts/okf/walk.py`, `scripts/okf_common.py`.
Steps: `__init__.py` holds a docstring and `__version__ = "0.2.0.dev0"`. Move the functions per §4.2 verbatim (same bodies, same names). `okf/walk.py` holds only the old `iter_concept_paths` for now. Replace `scripts/okf_common.py` with the §4.2 shim. Keep `tests/test_harness.py` working.

### WI-5 `config-loader` — `.okf/config.yml` loader (FR-4)
Files: `scripts/okf/config.py`, `tests/test_config.py`.
Steps: implement §4.4. Tests: absent file; valid `ignore`; YAML error; top-level list; `ignore: "x"`; `ignore: [1]`; unknown keys kept in `data`.

### WI-6 `walk-bundle` — the shared walker with ignore rules and collected errors (FR-3)
Files: `scripts/okf/walk.py`, `tests/test_walk.py`.
Steps: implement §4.3 with `os.walk(root, followlinks=False)`, pruning `dirnames` in place. `iter_concept_paths` now delegates (so `okf_common.iter_concept_paths`, `embed.py` and today's `build_index.py` stop seeing `.github/`). Tests build bundles in `tmp_path`: `.github/x.md`, `.ok/x.md`, `node_modules/p/x.md`, `.hidden.md` are not walked; a bundle root named `.kb` is still walked; `notes/raw.md` without frontmatter gives exactly one `WalkError(E_FRONTMATTER_PARSE, "notes/raw.md", "concept is missing YAML frontmatter")`; bad YAML, list frontmatter, unclosed frontmatter and a latin-1 file (`b"---\ntype: Guide\n---\n\xe9\n"`) each give one error with the D8 code; config `ignore: ["drafts"]` and `["*.tmp.md"]` exclude files; `exclude=` prunes a directory; the order is sorted by relative POSIX path; a relative root `.` (with `monkeypatch.chdir` into the bundle) returns absolute paths and the same concept ids as the absolute root.

### WI-7 `model-v02` — the v0.2 concept view with v0.1 fallbacks (FR-6)
Files: `scripts/okf/model.py`, `tests/test_model.py`.
Steps: add §4.7 to `okf/model.py` (the WI-4 content stays). Tests: `timestamp: 2026-07-07T00:00:00Z` with no `generated` → `generated == Stamp(None, "2026-07-07T00:00:00Z")`; `generated: {by: x}` plus `timestamp` → `at` falls back; bare `verified: {by: human:a, at: 2026-10-01T09:00:00Z}` → one-element tuple and tier `human-reviewed`; `verified: ["human:a"]` → `()` and `unverified`; `sources` mapping/string/missing-resource cases; `# Citations` with `[1] [T](https://x)` and `[2] src/a.py` → `(SourceRef("https://x", "c1", "T", None, True), SourceRef("src/a.py", "c2", None, None, True))`; a `# Citations` inside a fenced block is ignored; `status` default; `to_instant` for aware-UTC, +02:00, naive, date and str; `trust_tier` returns the same values as the cases in `tests/test_publish_model.py:88-93`.

### WI-8 `resolve-bundle` — bundle resolution (FR-5)
Files: `scripts/okf/resolve.py`, `tests/test_resolve.py`.
Steps: implement §4.5 with injected `cwd` and `environ`. Tests: flag beats env; env beats pointer; pointer in a parent directory found below a `.git` root; pointer above the git root ignored; no git root → only `cwd` checked; invalid pointer → error recorded and `source == "cwd"`; relative flag resolves against `cwd`; `exists` false for a missing path.

### WI-9 `cli-entry` — launcher, parser and command registry (FR-1)
Files: `scripts/okf.py`, `scripts/okf/cli.py`, `scripts/okf/commands/__init__.py`, `tests/test_cli.py`.
Steps: implement §4.6. With no command modules yet, `okf.py` with no arguments exits 2 with an argparse error. Tests: `okf.py --version` prints `okf 0.2.0.dev0`; `okf.py` with no command exits 2; `okf.py nosuch` exits 2; a test adds a temporary command module through `monkeypatch` of `okf.commands.iter_commands` and checks dispatch, `--bundle` presence and `resolve_or_report` output for a missing bundle (`E_BUNDLE_MISSING`, exit 2).

### WI-10 `log-command` — `okf.py log` (FR-9)
Files: `scripts/okf/log.py`, `scripts/okf/commands/log.py`, `tests/test_log.py`.
Steps: implement §4.9 log and D10. Tests (all with `--date`): new file layout; same-day second entry lands above the first; a newer date heading goes above older ones; a back-dated entry lands below newer headings and above older ones; a file whose first line is `## 2026-01-01` (no title) works; `## 2026-07-07 extra` is not treated as the `2026-07-07` heading; op `ingest` renders `**Ingest**`; empty op, multi-line text and `--date 29-09-2026` exit 2 with `E_LOG_ARGS`.

### WI-11 `reindex-move` — move reindex into the package; `scripts/reindex.py` becomes a shim (FR-2, NFR-3)
Files: `scripts/okf/reindex.py`, `scripts/reindex.py`.
Steps: move `BEGIN`, `END`, `relative_link`, `listing_for_directory`, `replace_marked_section`, `reindex_directory`, `directories_to_index` unchanged into `okf/reindex.py` (importing `iter_concept_paths` from `okf.walk` and `parse_concept` from `okf.model`). Add `ReindexResult(changed: int, errors: tuple[WalkError, ...])` and `reindex_bundle(bundle_root) -> ReindexResult`, which runs today's loop over `directories_to_index` and returns `errors=()`. `scripts/reindex.py` keeps its argparse (`--bundle` default `.`, `--log-entry`, `--date`) and output line, calls **only** `reindex_bundle`, prints each `result.errors` line to stderr, and appends with `okf.log.append_log_entry`. That writer is the PRD D10 one, so "unchanged" covers the index code only; add one check that two `--log-entry` calls with the same `--date` give one heading with the second entry on top. `validate.py` keeps `from reindex import BEGIN, END, listing_for_directory`, so the shim re-exports those three names. Because the shim calls `reindex_bundle`, WI-12 changes its behaviour without editing `scripts/reindex.py`.

### WI-12 `reindex-behaviour` — walker-based reindex, directory descriptions, `okf.py reindex` (FR-8)
Files: `scripts/okf/reindex.py`, `scripts/okf/commands/reindex.py`, `templates/repo/index.md`, `tests/test_reindex.py`.
Steps: implement D9 and §4.9 by rewriting `reindex_bundle` (walker, deepest-first order, collected errors) and adding `describe_directory` and the `walk=` parameter; `scripts/reindex.py` needs no edit because it already calls `reindex_bundle`. Delete the `.github/` line from `templates/repo/index.md` (D19). Tests: `.github/notes.md` and `node_modules/` never appear in any generated `index.md`; `notes/raw.md` without frontmatter → stderr holds exactly one `ERROR E_FRONTMATTER_PARSE notes/raw.md:` line, exit 0, the valid concepts are listed; a child `index.md` titled `# Frontend Modules` yields `* [frontend/](frontend/) - Frontend Modules`; a child titled `# Index` followed by `Prose line.` yields `- Prose line.`; root `okf_version` frontmatter survives byte-identically; a second run reports `reindexed 0 index file(s)`; `scripts/reindex.py` output and `--log-entry` still pass `tests/test_legacy_reindex.py`; `validate.py --bundle <copy of templates/repo> --strict` exits 0.

### WI-13 `build-index-walk` — the index build skips files that do not parse (FR-10)
Files: `scripts/build_index.py`, `tests/test_build_index.py`.
Steps: `rebuild_index` iterates `walk_bundle(bundle_root).concepts`; add `rebuild_index_with_errors(bundle_root) -> tuple[Path, tuple[WalkError, ...]]` (`rebuild_index` calls it and returns the path, so `search.py` is untouched); `main` prints each error line to stderr. Tests (regression for the crash reproduced 2026-09-29): a bundle with `good.md` and `notes/raw.md` → `build_index.py` exits 0, stderr names `notes/raw.md`, the database holds `good`; `search.py "<word in good.md>" --backend builtin --format json` exits 0 and returns `good`; `.github/x.md` with valid frontmatter is not in the database.

### WI-14 `doctor-core` — `okf.py doctor` with bundle facts and binary probes (FR-7, NFR-4)
Files: `scripts/okf/doctor.py`, `scripts/okf/commands/doctor.py`, `tests/test_doctor.py`.
Steps: implement §4.8 except the embeddings row logic (WI-14 emits the `no okf-embeddings.yaml` shape whenever the manifest is absent and `manifest invalid: not yet probed` otherwise; WI-15 replaces that). Tests with a `FakeProbes`: all-available case (git repo with remote, gh authenticated); `gh auth status` exit 1 → `authenticated: false`; probe `run` returning `None` → `authenticated: null`; missing bundle → `exists: false`, counts 0, exit 2; `okf_version` read from root `index.md` frontmatter; `vendored_version` from `.okf/VERSION`; config errors and walk errors listed; text output names the bundle path. One subprocess test with stub binaries (`git`, `gh` written with shebang `#!{sys.executable}` in a tmp dir used as the whole `PATH`; env copied from `os.environ` with `PATH` replaced and `OKF_BUNDLE` popped).

### WI-15 `doctor-embeddings` — embedding provider reachability and model presence (FR-7, NFR-4)
Files: `scripts/okf/doctor.py`, `tests/test_doctor.py`.
Steps: implement the §4.8 embeddings table. Tests: fake provider; ollama on a non-localhost endpoint (no request made: the fake `get_json` asserts it is not called); a real `http.server.ThreadingHTTPServer` on `127.0.0.1:0` serving `/api/tags` with and without `nomic-embed-text:latest`; a closed port (bind, read the port, close) → `reachable: false`, detail starts `ollama unreachable:`; openai with and without `OPENAI_API_KEY` (monkeypatched env); invalid manifest YAML.

### WI-16 `fixtures-v01-v02` — fixture bundles `v01_minimal` and `v02_full` (FR-12, NFR-5)
Files: `tests/fixtures/v01_minimal/*`, `tests/fixtures/v01_minimal/systems/*`, `tests/fixtures/v01_minimal/policies/*`, `tests/fixtures/v02_full/*`, `tests/fixtures/v02_full/llm/*`, `tests/fixtures/v02_full/references/*`, `tests/fixtures/v02_full/drafts/*`, `tests/fixtures/v02_full/.okf/*`, `tests/fixtures/v02_full/.github/*`, `tests/test_fixtures_v01_v02.py`.
Steps: author per §4.10; generate the index files with `python3 scripts/okf.py reindex --bundle tests/fixtures/<name>`; compute the Source `captured.sha256` with `hashlib.sha256(body.encode()).hexdigest()`. Tests: reindex of a copy changes 0 files; walk counts match §4.10; v01 payroll → `generated.at == "2026-07-07T00:00:00Z"` and two legacy sources `c1`, `c2`; v02 lifecycle → one-element `verified`, tier `human-reviewed`, `stale_after == "2027-03-29T00:00:00Z"`; v02 `drafts/scratch-1` and `.github/notes` absent from the walk.

### WI-17 `fixtures-broken-karpathy` — fixture bundles `broken` and `karpathy_demo` (FR-12, NFR-5)
Files: `tests/fixtures/broken/*`, `tests/fixtures/broken/notes/*`, `tests/fixtures/broken/.github/*`, `tests/fixtures/karpathy_demo/*`, `tests/fixtures/karpathy_demo/llm/*`, `tests/fixtures/karpathy_demo/references/*`, `tests/test_fixtures_broken_karpathy.py`.
Steps: author per §4.10. Tests: `broken` walk yields exactly the four errors with D8 codes and messages; reindex of a `broken` copy exits 0 with four stderr error lines; `karpathy_demo` footnote quote is a substring of the Source body; reindex of a `karpathy_demo` copy changes 0 files.

### WI-18 `doctor-snapshots` — doctor JSON snapshot per fixture (FR-7, FR-12)
Files: `tests/test_doctor_snapshot.py`, `tests/snapshots/*`.
Steps: implement §4.11. Generate with `OKF_UPDATE_SNAPSHOTS=1`, then check each file by hand against §4.11 before committing.

### WI-19 `publish-move` — move publish into `scripts/okf/publish/` unchanged (FR-11, NFR-3)
Files: `scripts/okf/publish/*`, `scripts/okf/publish/assets/*`, `scripts/publish.py`, `scripts/publish_*.py`, `scripts/publish_assets/*`, `tests/test_publish_*.py`.
Steps: `git mv` per D5; rewrite imports (`from publish_model import` → `from okf.publish.model import`; `okf_common` names → `okf.frontmatter` / `okf.links` / `okf.model`); `ASSETS_DIR = Path(__file__).resolve().parent / "assets"`; `scripts/publish.py` becomes `from okf.publish.cli import main` + `sys.exit(main())`; update test imports and `tests/test_publish_search.py:8` to `scripts/okf/publish/assets/search.js`. No logic change: every existing publish test still passes with unchanged assertions.

### WI-20 `publish-shared-walk` — publish uses the shared walker and trust tier (FR-11)
Files: `scripts/okf/publish/model.py`, `tests/test_publish_model.py`.
Steps: `walk_markdown(bundle_root, exclude=None)` returns `okf.walk.iter_markdown(bundle_root, exclude=exclude)`; `trust_tier` is imported from `okf.model` (and still importable from `okf.publish.model`). Add one test: a bundle `.okf/config.yml` `ignore: ["ops"]` keeps `ops/incident-42` out of `build_model`. Existing assertions stay unchanged.

### WI-21 `publish-command` — `okf.py publish` (FR-11)
Files: `scripts/okf/publish/cli.py`, `scripts/okf/commands/publish.py`, `tests/test_publish_command.py`.
Steps: split `okf/publish/cli.py` `main` into argument parsing plus `run(bundle: Path, shown_bundle: str, out: str | None, check: bool, profile: str | None) -> int`; `main` keeps `--bundle` default `.`. The command module defines the same `--out` / `--check` (mutually exclusive, one required) and `--profile`, resolves the bundle, and calls `run`. Tests: `okf.py publish --bundle <copy> --check` and `publish.py --bundle <copy> --check` give the same stdout and exit code; `okf.py publish --bundle <copy> --out <dir>` writes `index.html` and `assets/style.css`; with `OKF_BUNDLE=<copy>` and no `--bundle`, `okf.py publish --check` checks that bundle.

### WI-22 `import-guard` — stdlib-and-yaml import test (NFR-2)
Files: `tests/test_imports.py`.
Steps: `ast.parse` every `scripts/okf.py`, `scripts/*.py` and `scripts/okf/**/*.py` file (enumerate with `Path.rglob` inside the test); collect top-level names from `Import` and level-0 `ImportFrom`; allowed = `sys.stdlib_module_names | {"yaml", "okf"} | {stems of scripts/*.py}`; assert no violations. A second test feeds the same helper `import requests` and `from overdeck import x` and expects both flagged. A third test ports `selftest.sh:672-676`: no `.py`, `.js`, `.sh` file under `scripts/` matches `from +(overdeck|pan)|import +(overdeck|pan)|require\(["'](overdeck|pan)`. This item lands before the package exists (WI-23a needs it, and WI-23a precedes WI-4), so the test enumerates files at run time and covers `scripts/okf/` once it appears.

### WI-23a `selftest-wrapper` — selftest runs pytest (FR-13)
Files: `scripts/selftest.sh`.
Order: this item lands **before WI-4**. `selftest.sh:666-670` greps the imports of `scripts/okf_common.py` against a fixed list, so the WI-4 shim (`from okf.frontmatter import ...`) would fail the old selftest and the `test` quality gate.
Steps: `selftest.sh` becomes `#!/usr/bin/env bash`, `set -euo pipefail`, `ROOT=...`, `exec "${PYTHON:-python3}" -m pytest -q "$ROOT/tests" "$@"`.

### WI-23b `ci-matrix` — CI on Python 3.10 and 3.12 (NFR-1)
Files: `.github/workflows/ci.yml`.
Steps: one job `test` with `strategy.matrix.python-version: ['3.10', '3.12']`, `fail-fast: false`, steps checkout, setup-python `${{ matrix.python-version }}`, `python -m pip install pyyaml pytest`, `bash scripts/selftest.sh`. Checked 2026-12-14: the `gh` HTTPS token has scopes `gist, read:org, repo` (no `workflow`), and SSH to GitHub works. GitHub refuses an HTTPS push of any branch whose new commits change a workflow file, so commit this item **last** and push over SSH: `git push git@github.com:eltmon/okf.git HEAD:feature/okf-1`. Nothing depends on this item.

### WI-24 `cli-reference-doc` — generated `docs/CLI.md` (FR-14) — documentation work item, part 1
Files: `scripts/okf/clidoc.py`, `docs/CLI.md`, `tests/test_cli_docs.py`.
Steps: `render_markdown() -> str` builds from `okf.cli.build_parsers()`: a header (title `# okf.py command reference`, the regenerate command `PYTHONPATH=scripts python3 -m okf.clidoc > docs/CLI.md`, the bundle resolution order, the walk ignore rules and the D7 glob note); then per command in registry order a `## \`<name>\`` heading, its `DESCRIPTION`, and a table `| Argument | Required | Default | Help |` built from `parser._actions` (skip the help action; positionals as `<dest>`; options as `--flag METAVAR`; choices appended as `Choices: a, b.`; mutually exclusive groups noted as `One of --out, --check is required.`). `python -m okf.clidoc` prints it. Tests: `docs/CLI.md` equals `render_markdown()` exactly; every registered command has a section; no help string contains `%`.

### WI-25 `readme-publish-docs` — README CLI section and publish path updates — documentation work item, part 2
Files: `README.md`, `references/publish.md`, `docs/USAGE.md`, `tests/test_docs_contract.py`.
Steps: README gains `## Command-line interface` naming `python3 scripts/okf.py doctor --json`, `reindex`, `log`, `publish`, linking `docs/CLI.md`, stating the resolution order and that `reindex.py`, `publish.py` and `okf_common.py` remain as shims until v0.3. `references/publish.md` line 8 adds `python3 scripts/okf.py publish ...` as the preferred form, and line 101 names `scripts/okf/publish/redact.py`. `docs/USAGE.md` lines 159-160 add the `okf.py publish` form. Add rows to `CHECKS` asserting these strings, and a test that no doc file names `scripts/publish_redact.py`.

---

## 7. Acceptance criteria (issue-level, mechanically checkable)

1. `VC python -m pytest -q tests` and `VC310 python -m pytest -q tests` (VC310 with `--with pyyaml --with pytest`) both exit 0; CI matrix lists `3.10` and `3.12`.
2. `okf.py doctor --json` on each of the four fixtures matches `tests/snapshots/doctor_<fixture>.json` (`tests/test_doctor_snapshot.py`).
3. A `.md` without frontmatter in `notes/` produces exactly one `E_FRONTMATTER_PARSE` finding; `okf.py reindex` and `build_index.py` exit 0 (`tests/test_reindex.py`, `tests/test_build_index.py`).
4. No generated `index.md` contains `.github/` (`tests/test_reindex.py`, `tests/test_fixtures_*.py`; `grep -c '.github/' templates/repo/index.md` prints 0).
5. A v0.1 concept with `timestamp` has `generated.at` equal to it; a bare `verified:` mapping reads as a one-element tuple (`tests/test_model.py`).
6. `tests/test_imports.py` passes and flags a synthetic `import requests`.
7. `bash scripts/selftest.sh` runs pytest and exits 0.
8. `docs/CLI.md` equals the generated reference (`tests/test_cli_docs.py`).
9. All 82 pre-existing tests still pass, with only import-path edits in the publish tests.

---

## 8. Non-goals

- `validate`, `lint`, `diff_lint` changes (OKF-2), including making `validate.py` use the shared walker.
- Retrieval fixes in `search.py` / `embed.py` (OKF-3); `embed.py` still crashes on a frontmatter-less file until OKF-3.
- `init`, `upgrade-bundle`, template layout v2 (OKF-4); `templates/repo/**` changes other than the one `.github/` line; the vendored `templates/repo/.okf/scripts/` copies stay v0.1.
- `source add`, `ingest`, quote checks (OKF-5); `verify`, `review`, write modes (OKF-6); `query`, `open`, `viz` (OKF-7, OKF-8); `migrate`, SKILL.md rewrite, v0.2.0 tag (OKF-9).
- Doctor's per-verb fallback list (PRD §4.3) — added when the verbs exist.
- Changing `normalized_content_hash` (D14) or adding `okf_version` to an index that lacks it.
- Moving publish visibility keys into `.okf/config.yml`.
- Shims for `publish_markdown`, `publish_model`, `publish_redact`, `publish_render`, `publish_search`.
- Any Overdeck change.

---

## 9. Repo rules restated for the executor

- Python 3.10 floor: no `datetime.fromisoformat` on `Z` strings, no `tomllib`, no `datetime.UTC`, no `typing.Self`, no `ExceptionGroup`.
- Runtime imports: stdlib and `yaml` only. Never import Overdeck code; no verb may require `pan`.
- Tests that need delays: none should. The doctor HTTP tests use a local server that answers immediately and a closed port that fails immediately; never sleep. If a timeout path must be tested, inject the probe instead of waiting.
- Tests copy fixtures to `tmp_path`; never write into `tests/fixtures/`.
- No `git stash`; no `git checkout` of other branches in the workspace; never `git add -A`.

---

## 10. Planning Q&A

Planning ran with `pan plan --auto`, so no questions were asked. Every decision a normal session would have asked about is in §3 and in `plan.autoDecisions`.
