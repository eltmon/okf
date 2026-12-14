# OKF-4: Scripted `init`, bundle layout v2, `schema.md`, `upgrade-bundle`, template fixes

Issue: https://github.com/eltmon/okf/issues/4. Parent plan: `.pan/drafts/okf-v0.2-redesign.md` §6 "OKF-4" (operator-accepted 2026-09-29), with §4.2 (bundle layout), §4.3 (`init`, `upgrade-bundle` rows) and §4.7 ("Bundles: `okf upgrade-bundle` refreshes `.okf/scripts`, and `validate` warns when `.okf/VERSION` is older than the running skill"). Depends on OKF-2 (#2, merged `ff163054a1`). OKF-3 (#3, merged `44b6821c69`) is a sibling that already landed. Blocks OKF-6 (#6).

Planned on 2026-12-14 against `feature/okf-4` at `44b6821c69` (main). Every file and line reference below was checked against that tree. Where a line number may drift, the quoted code is the search anchor.

---

## Glossary

- **Skill checkout.** The `eltmon/okf` tree that holds `scripts/okf.py`, the `scripts/okf/` package and `templates/`. `okf.doctor.skill_dir()` (`scripts/okf/doctor.py`, `def skill_dir() -> Path:`) returns its `scripts/` directory.
- **Bundle.** An OKF knowledge directory: concepts (`*.md` with YAML frontmatter), reserved `index.md`/`log.md` files, and the tooling directory `.okf/`.
- **Code repo.** The git repository the bundle documents. `init` runs inside it. It is the nearest ancestor of the current directory (the current directory included) that contains a `.git` entry (directory or file).
- **Peer mode.** The bundle is a separate directory beside the code repo: `<code repo parent>/<code repo name>-knowledge` by default, or the `--dir` path. It gets its own `git init`.
- **Local mode.** `--local SUB`: the bundle is the subdirectory `SUB` of the code repo. No `git init`, no remote.
- **Pointer.** `.okf.yml` at the code repo root. Keys: `bundle:` (path relative to the code repo root) and optional `remote:` (git URL). `okf.resolve` reads it (`scripts/okf/resolve.py`).
- **Discovery line.** One line in the code repo's `AGENTS.md` or `CLAUDE.md` that tells agents where the bundle is. It ends with the marker `<!-- okf:discovery -->`.
- **Vendored scripts / vendored set.** The copy of okf tooling inside a bundle at `.okf/scripts/`, so the bundle's own CI needs only Python and PyYAML. The vendored set is defined in one function, `okf.upgrade.vendored_files()` (WI-1).
- **`.okf/VERSION`.** One line: the `okf.__version__` of the skill checkout that wrote the vendored set. Today `okf.__version__` is `"0.2.0.dev0"` (`scripts/okf/__init__.py`).
- **Managed file.** A file that `upgrade-bundle` owns and may overwrite or delete: every path in the vendored set, `.okf/VERSION` and `.okf/README`.
- **v0.1-era bundle.** A bundle scaffolded from the old template: `.okf/scripts/` holds single-file v0.1 copies of `validate.py`, `reindex.py`, `okf_common.py`, `diff_lint.py`, there is no `.okf/VERSION`, and CI runs `.github/workflows/conformance.yml` (`python3 .okf/scripts/validate.py --bundle . --strict`, `python3 .okf/scripts/diff_lint.py --base . --head .`).
- **No-op.** A run that changes no byte of any file in the bundle or the code repo, creates no file, and prints the "nothing changed" summary line. `__pycache__` directories and `*.pyc` files are ignored when comparing, because running a vendored script creates them.
- **Command error.** A one-line `ERROR <CODE> <path>: <message>` on stderr with exit 2, registered in `okf.findings.COMMAND_CODES` and documented in `references/conformance.md` "Command errors".

---

## Problem

From the issue, each claim re-checked on 2026-12-14:

1. `/okf init` is prose that each agent re-implements: `SKILL.md:76-86` (`## \`/okf init\``) lists steps, and there is no `scripts/okf/init.py` and no `init` command module in `scripts/okf/commands/`.
2. The template README hard-codes an Overdeck path: `templates/repo/README.md:17` is `python3 ../code-repo/sync-sources/skills/okf/scripts/validate.py --bundle . --strict`. `templates/repo/.okf/README:4` also names `sync-sources/skills/okf/scripts/`.
3. `templates/repo/CODEOWNERS` is `* @knowledge-owners`.
4. `templates/repo/log.md` hard-codes `## 2026-07-07`. (The `.github/` line in `templates/repo/index.md` was deleted by OKF-1 D19; the requirement that no generated index lists `.github/` stays.)
5. There is no `schema.md`, no `references/` and no `answers/` in `templates/repo/`.
6. `templates/repo/.okf/scripts/` holds v0.1 single-file copies (`okf_common.py` 384 lines, `validate.py` 181, `reindex.py` 108, `diff_lint.py` 38) with no version stamp. The template CI (`templates/repo/.github/workflows/okf.yml:23,25`, from OKF-2) already runs `python3 .okf/scripts/okf.py ...`, which does not exist in the template, so **a bundle copied from the template today fails its own CI**. `tests/test_templates.py:66` (`test_template_workflow_commands_pass_with_vendored_package`) papers over this by copying the package in by hand.
7. `templates/repo/decisions/initial.md` says "Maintain project knowledge as an OKF bundle in a PR-gated knowledge repository", which contradicts the v0.2 trust model (parent PRD §0 decision 3: drafts plus human verify, `write_mode: direct` default). It and `templates/repo/overview.md` end in v0.1 `# Citations` sections.

Issue comments (2026-12-14) add two requests, both still valid in intent:
- Add a test that runs the template bundle's own vendored validator, so the template index and the vendored validator agree.
- "Put `okf_common.py` and `reindex.py` back in `test_vendored_scripts_match`." That test no longer exists: OKF-2 deleted it (OKF-2 PRD D20; the remaining comment is at `tests/test_sections.py:237`). D3 below meets the intent another way.

---

## Decisions

- **D1 No vendored copy in the template; init and upgrade copy from the running skill.** `templates/repo/.okf/scripts/` and `templates/repo/.okf/README` are removed from the template (moved with `git mv` into the new fixture `tests/fixtures/v01_era_bundle/`, WI-2). `init` writes the vendored set, `.okf/VERSION` and `.okf/README` by calling the same function `upgrade-bundle` uses. Why: a committed copy of the package in the template is a sixth copy of the code with a drift test (parent PRD lesson M8 "one source of truth"; §3 counts the per-bundle copy as the fifth copy that `upgrade-bundle` exists to fix). The issue's work-item list names `.okf/VERSION` under `templates/repo/`; this decision delivers the same outcome (every scaffolded bundle has `.okf/VERSION`) without committing a version string that would go stale. Recorded in `autoDecisions`.
- **D2 The vendored set.** Relative to `<bundle>/.okf/scripts/`: `okf.py`; every file under `okf/` (the whole package, including `okf/publish/assets/*`), except `__pycache__` directories and `*.pyc` files; and the four deprecated v0.1 script names as shims: `validate.py`, `reindex.py`, `okf_common.py`, `diff_lint.py`, copied from `scripts/`. The shims stay because every v0.1-era bundle's CI (`conformance.yml`) calls `.okf/scripts/validate.py --strict` and `.okf/scripts/diff_lint.py`; after `upgrade-bundle` plus one `okf.py reindex` those calls pass again (they print a deprecation note) until the bundle owner switches to `okf.yml`. The reindex is needed because a real v0.1 root index lists `* [.github/](.github/) - Subdirectory`, the new walker never lists dot directories, and the shim reports that as `L_INDEX_STALE`, which `--strict` fails on. Probed 2026-12-14 on the `0b32247961^:templates/repo` tree with the new scripts copied in: `validate.py --bundle . --strict` exited 2 (`LINT L_INDEX_STALE index.md`), `diff_lint.py --base . --head .` exited 0, and after `okf.py reindex` (2 index files changed) `validate.py --strict` exited 0. `search.py`, `build_index.py`, `embed.py`, `publish.py` are not vendored (v0.1 bundles never had them). One function, `okf.upgrade.vendored_files(scripts_dir)`, returns this set; `init`, `upgrade-bundle` and the tests all use it.
- **D3 Vendored-copy test instead of `test_vendored_scripts_match`.** WI-9 runs an initialized bundle's own `.okf/scripts/okf.py validate`, `.okf/scripts/okf.py lint --gate`, `.okf/scripts/validate.py --bundle . --strict` and `.okf/scripts/okf.py reindex` with the working directory at the bundle and `PYTHONPATH` removed from the environment. WI-1 asserts every vendored file is byte-equal to its source. Together they prove what the old test proved (vendored copies match) and what the comment asked for (the template index and the vendored validator agree).
- **D4 `upgrade-bundle` scope.** It writes only managed files: the vendored set, `.okf/VERSION` (`okf.__version__ + "\n"`), and `.okf/README` (the constant `VENDORED_README`, WI-1). It deletes files under `.okf/scripts/okf/` that are not in the vendored set (a module removed in a newer okf), then any directory under `.okf/scripts/okf/` left empty; `__pycache__` directories and `*.pyc` files are never deleted or counted. Other files directly in `.okf/scripts/` are left alone. It does not run `reindex` (index files are content, not managed files); whenever it changed anything it prints `next - run okf.py reindex --bundle <bundle>, then commit the result` so the D2 stale-index case is fixed in one step. It does **not** create `.okf/config.yml`, replace `.github/workflows/conformance.yml` with `okf.yml`, or change CODEOWNERS (parent PRD §5 step 2 lists those as separate migration steps; PAN-C / OKF-9 `migrate` own them). Recorded in `autoDecisions`.
- **D5 `upgrade-bundle` refusals and self-run.**
  - When `okf.doctor.skill_dir().resolve()` equals `(<bundle>/.okf/scripts).resolve()` (the command is running from the bundle's own vendored copy), it writes nothing, prints `ok - running from this bundle's vendored copy (okf <version>); run upgrade-bundle from the okf skill checkout to upgrade`, and exits 0.
  - When `.okf/VERSION` parses (D7) and is newer than `okf.__version__`, it writes nothing and fails with `ERROR E_UPGRADE_FAILED .okf/VERSION: bundle scripts are okf <bundle version>, newer than this okf <version>; upgrade the okf skill first, or delete .okf/VERSION to force`, exit 2.
  - A missing or unparseable `.okf/VERSION` does not block: the bundle is treated as older.
- **D6 Init never overwrites.** Every template file is copied only when the destination path does not exist. An existing file is never modified, with exactly three exceptions, each idempotent: (a) the root `index.md` marker listing is regenerated **only when init created that `index.md` in this run** (`okf.reindex.reindex_directory(root, root)`, so concepts already in a non-empty target are listed); (b) `.okf.yml` gains a `remote:` line when it has none and a remote is known (D10); (c) the discovery line is replaced in place when its text changed (D11). `.okf/VERSION` present ⇒ the vendored set is left alone (upgrading is `upgrade-bundle`'s job); init then prints `note - .okf/scripts is okf <v>; run okf.py upgrade-bundle to refresh it` when that version is older than the running okf.
- **D7 Version comparison (stdlib only).** `okf.upgrade.parse_version(text)` accepts `MAJOR.MINOR[.PATCH][(a|b|rc)N][.devN]` (regex `^(\d+)\.(\d+)(?:\.(\d+))?(?:(a|b|rc)(\d+))?(?:\.dev(\d+))?$` after `strip()`), and returns the sort key `(major, minor, patch or 0, pre_rank, pre_num, dev_rank, dev_num)` or `None`. `pre_rank`: `a`=0, `b`=1, `rc`=2, none=3, except a `.devN` with no pre-release gets `pre_rank` -1 (so `0.2.0.dev0` sorts before `0.2.0a1`). `dev_rank`: present=0, absent=1. Required order: `0.1.0 < 0.2.0.dev0 < 0.2.0a1 < 0.2.0rc1 < 0.2.0 < 0.2.1 < 0.10.0`. No `packaging` import (stdlib + PyYAML only).
- **D8 The `validate` version warning.** `commands/validate.py` prints `warning - <message>` on **stderr** after the config warnings, from `okf.upgrade.version_warning(bundle)`. It never changes the exit code or the `--json` stdout. Messages:
  - `.okf/scripts` is not a directory → no warning (the bundle vendors nothing).
  - `.okf/VERSION` missing → `.okf/scripts has no .okf/VERSION; run okf.py upgrade-bundle from the okf skill`.
  - first line unparseable → `.okf/VERSION "<first line>" is not a version; run okf.py upgrade-bundle from the okf skill`.
  - older than `okf.__version__` → `.okf/VERSION is <v>, older than okf <version>; run okf.py upgrade-bundle from the okf skill`.
  - equal or newer → no warning.
  The VERSION file's first line, stripped, is the version (same rule as `okf.doctor._vendored_version`). The legacy shim `scripts/validate.py` does not print this warning (its output is pinned by `tests/test_shims.py`). `tests/fixtures/v02_full/.okf/VERSION` is `0.2.0`, newer than `0.2.0.dev0`, so no existing test output changes; no test fixture besides the new `v01_era_bundle` has `.okf/scripts/`.
- **D9 Target rules for init.**
  - `--dir P` and `--local SUB` are mutually exclusive (argparse group). `--remote` with `--local` is a command error.
  - Default target: `<code repo>.parent / f"{code repo name}-knowledge"`.
  - `--dir P` resolves against the current directory. A resolved target equal to the code repo or inside it is a command error: `--dir is inside the code repository; use --local <subdir>`.
  - `--local SUB` must be relative; it resolves against the code repo root; the result must be strictly inside the code repo, else command error.
  - A target that exists and is not a directory is a command error.
  - Pointer `bundle:` value: `os.path.relpath(target, code_repo)` in POSIX form (e.g. `../acme-knowledge`, `knowledge`).
  - No code repo (no `.git` above the current directory) is a command error: `not inside a git repository; run okf.py init from the code repository`.
  - `templates/repo` not found next to the running skill (`skill_dir().parent / "templates" / "repo"`; it is absent when init runs from a bundle's `.okf/scripts/`) is a command error: `templates/repo not found; run okf.py init from the okf skill checkout, not from a bundle's .okf/scripts`.
  - All checks run before the first write, so a failed init writes nothing.
- **D10 Pointer rules.** `.okf.yml` missing ⇒ written as `bundle: <value>\n` plus `remote: <url>\n` when a remote is known. `.okf.yml` present: it must parse as a mapping with a string `bundle:`; its target (resolved against the pointer's directory) must equal the init target, else command error `.okf.yml already points at <its bundle value>; pass --dir <that path> or remove .okf.yml` (checked before any write). When it matches and has no `remote:` key and a remote is known, append the line `remote: <url>\n` to the file text (no YAML re-dump, so comments survive). Otherwise unchanged. A remote is known when the peer bundle's `git remote get-url origin` exits 0 (after `--remote` created it, or because it already existed). Local mode never records a remote.
- **D11 Discovery line rules.** The line is exactly:
  ``- Project knowledge: the OKF bundle at `<bundle value>` (see `.okf.yml`). Read its `index.md` first; use `/okf` to update it. <!-- okf:discovery -->``
  Search `AGENTS.md`, then `CLAUDE.md`, at the code repo root, for a line containing `<!-- okf:discovery -->`. The first file with such a line has that line replaced by the current text (unchanged text ⇒ no write). No marker anywhere ⇒ append to `AGENTS.md` if it exists, else to `CLAUDE.md` if it exists, else create `AGENTS.md` containing `# Agent instructions\n\n<line>\n`. Appending adds a blank line first when the file does not already end with an empty line, and ends the file with `\n`. Both files existing ⇒ AGENTS.md (the cross-harness file; Claude Code users can `@AGENTS.md`-import it). After any number of runs the marker appears in exactly one line across both files.
- **D12 CODEOWNERS owner.** A GitHub CODEOWNERS owner must be `@user` or `@org/team`; a display name with spaces is not valid. Owner resolution, run with `git config --get` in the code repo: (1) `github.user` if it matches `^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}$`; else (2) `user.name` if it matches the same pattern; else (3) no owner. With an owner, init writes `* @<owner>\n`. Without one, it copies the template CODEOWNERS, which is comments only (D14). The issue says "fill the owner from `git config user.name`, falling back to a comment"; step (1) and the handle check exist because a display name such as `Edward Becker` would produce an invalid file. Recorded in `autoDecisions`. Init makes no network call to find the owner.
- **D13 Local mode skips repo-root-only files.** GitHub reads workflows only from the repository root `.github/workflows/` and CODEOWNERS only from the root, `docs/` or `.github/`. In local mode init does not copy `templates/repo/.github/` or `templates/repo/CODEOWNERS`, and prints `note - local bundle: add "python3 <SUB>/.okf/scripts/okf.py validate --bundle <SUB>" to the code repository's CI`. Recorded in `autoDecisions`.
- **D14 Log entry, date and git.** When init created `log.md` in this run, it calls `okf.log.append_log_entry(bundle, okf.log.format_op_entry("init", f"Created this knowledge bundle with okf {okf.__version__}."), today)`, giving `## <today>` / `* **Init**: Created this knowledge bundle with okf 0.2.0.dev0.`. `today` is `date.today().isoformat()` in the command, injectable in the library. A later init never re-stamps. Peer mode runs `git init -q` in the target when `<target>/.git` does not exist. Init never commits (the user reviews and commits the scaffold; OKF-6 owns commit-per-op), and prints the next step `next - git -C <target> add -A && git -C <target> commit -m "okf init"` when it ran `git init`.
- **D15 `--remote`.** Checked before any write: `gh` must be on `PATH` (`shutil.which("gh")`) and `gh auth status` must exit 0, else command error `--remote needs an authenticated gh (run gh auth login)`. After `git init`, if `git -C <target> remote get-url origin` exits 0, that URL is used and nothing is created. Otherwise init runs `gh repo create <target.name> --private --source <target> --remote origin` (no push; the scaffold is uncommitted per D14) and then reads the URL with `git remote get-url origin`. A non-zero exit from `gh repo create` is command error `gh repo create failed: <first line of its output>`; files written before that point stay (they are re-run safe, D6). Subprocesses go through an injected runner (WI-4) so no test can reach the real `gh`.
- **D16 `init` takes no `--bundle`.** `scripts/okf/cli.py:21` adds `--bundle` to every subcommand (`sub.add_argument("--bundle", help=BUNDLE_HELP)`). A command module may now set `TAKES_BUNDLE = False`; `build_parsers` then skips `--bundle` for it. Only `init` sets it, because its target is `--dir`/`--local` and the pointer it writes is what later commands resolve. `upgrade-bundle` resolves its bundle like every other command.
- **D17 Template v2 content.** Exact files are in WI-2. Highlights: root `index.md` has frontmatter `okf_version: "0.2"`; `schema.md` is `type: Policy` with `x_visibility_default: private` (OKF-11 publish reads it, `scripts/okf/publish/model.py:19` `DEFAULT_KEY = "x_visibility_default"`) and sections Taxonomy, Voice rule, Coverage topics; `references/index.md` and `answers/index.md` have empty marker listings; `.okf/config.yml` follows OKF-3 D11 (`search.backend`, `eval`) and sets `lint.gate` to exactly `okf.lint.DEFAULT_GATE`; `overview.md` is a `status: draft` placeholder without `# Citations`; `decisions/initial.md` is deleted. The raw template must stay conformant and reindex-clean, because `tests/test_lint.py:352`, `tests/test_validate.py:317` and `tests/test_reindex.py:131` copy it unrendered; so it holds no placeholder tokens: the date comes from D14 and the owner from D12.
- **D18 Eval example in the template config.** `.okf/config.yml` carries one working eval question (`q: "What is the voice rule and taxonomy of this bundle?"`, `expect: [schema]`, `k: 3`). Probed on 2026-12-14 against a v2 scratch bundle: `okf.py eval` printed `recall 1.00 over 1 question(s); threshold 1.00 - ok`. An `eval` block with no questions would make `okf.py eval` fail with `E_CONFIG_INVALID` (OKF-3 D10), so the example is real, not empty.
- **D19 New command codes.** `E_INIT_FAILED`: "okf.py init cannot scaffold the bundle or write the pointer". `E_UPGRADE_FAILED`: "okf.py upgrade-bundle cannot vendor the scripts into the bundle". Both go in `COMMAND_CODES` (`scripts/okf/findings.py:18-23`) and the `references/conformance.md` "Command errors" table; `tests/test_docs_contract.py:175` checks the two sets are equal.
- **D21 Code-repo search ceiling.** `find_code_repo(cwd, ceiling=None)` walks from `cwd` up to and including `ceiling` (default: the filesystem root) and returns the first directory holding `.git`. Tests pass `ceiling=tmp_path`, so a `.git` above the pytest temp directory can never make a test scaffold beside a real repository. CLI tests only run `okf.py init` inside a temp git repo they created.
- **D20 Size.** One issue: about 40 files (6 code, 12 template, 10 test incl. fixture files, 8 docs). It stays one issue because it is one link in the operator-filed chain (parent PRD §6) and every slice depends on the template and the vendored set. Recorded as `plan.metadata.sizeJustification`.

---

## Requirements

### Functional

- **FR-1** `okf.py init` scaffolds layout v2 into the peer default `../<repo>-knowledge`, a `--dir` path, or a `--local` subdirectory (D9, D13).
- **FR-2** Init writes or checks the `.okf.yml` pointer at the code repo root and refuses a pointer that names another bundle (D10).
- **FR-3** Init leaves exactly one discovery line across `AGENTS.md` and `CLAUDE.md`, creating `AGENTS.md` when neither exists (D11).
- **FR-4** Init fills CODEOWNERS with a valid `@owner` from git config, or keeps the comment-only template (D12).
- **FR-5** Init stamps today's date through a `* **Init**:` log entry when it creates `log.md` (D14).
- **FR-6** A second init with the same arguments is a no-op and prints `ok - <bundle> is already initialized; nothing changed` (D6).
- **FR-7** `--remote` runs `gh repo create` only when requested and `gh` is authenticated, and records the remote in `.okf.yml` (D15).
- **FR-8** Init vendors the vendored set, `.okf/VERSION` and `.okf/README` into a bundle that has no `.okf/VERSION` (D1, D2, D6).
- **FR-9** `okf.py upgrade-bundle` refreshes managed files, removes stale package files, writes `.okf/VERSION`, is a no-op on a second run, refuses a downgrade, and exits cleanly when run from the vendored copy (D4, D5).
- **FR-10** `okf.py validate` warns on stderr when `.okf/VERSION` is missing, unparseable or older than the running okf, without changing its exit code or `--json` output (D7, D8).
- **FR-11** `templates/repo/` holds layout v2: root `index.md` with `okf_version: "0.2"`, `schema.md` (Policy), `references/index.md`, `answers/index.md`, `.okf/config.yml`, fixed README, comment-only CODEOWNERS, no `sync-sources` text, no `decisions/`, no `.okf/scripts/` (D1, D17, D18).
- **FR-12** No `index.md` produced by init, by the template or by the vendored `reindex` lists `.github/`.
- **FR-13** `E_INIT_FAILED` and `E_UPGRADE_FAILED` are registered and documented command errors (D19).
- **FR-14** `init` has no `--bundle` option and the generated CLI reference says so (D16).
- **FR-15** Docs: README quickstart, `references/workflow.md` (layout v2, init, upgrade), SKILL.md init and upgrade-bundle sections and tables, `docs/USAGE.md`, `references/sections.md:5`, `references/conformance.md`, regenerated `docs/CLI.md`.

### Non-functional

- **NFR-1** Python 3.10+, stdlib + PyYAML only (`tests/test_imports.py` enforces it). No `packaging`, no `datetime.UTC`, no `fromisoformat("...Z")`.
- **NFR-2** Tests never run the real `gh` and never read the developer's git config: library tests inject a runner; CLI tests pass `env=git_env` (`tests/conftest.py`, `GIT_CONFIG_GLOBAL=os.devnull`, `GIT_CONFIG_NOSYSTEM=1`) and set repo-local `user.name`/`github.user` where an owner is expected.
- **NFR-3** Init never overwrites an existing file except the three idempotent cases in D6.
- **NFR-4** A bundle's vendored `okf.py` and shims run with the working directory at the bundle and no `PYTHONPATH` (Python puts the script's own directory on `sys.path`).
- **NFR-5** Every subprocess call has a timeout (git 30 s, gh 120 s) and never raises out of the library: a timeout or `OSError` becomes the command error for that step.

---

## Intersecting repo rules (restated)

- Commands are one module each in `scripts/okf/commands/` with `NAME`, `HELP`, `DESCRIPTION`, `add_arguments(parser)`, `run(args) -> int` (`scripts/okf/commands/__init__.py`). Module files are discovered by name; `upgrade-bundle` lives in `upgrade_bundle.py` with `NAME = "upgrade-bundle"`.
- Every file starts with a module docstring and `from __future__ import annotations`; records are frozen dataclasses; public functions have type hints.
- Command errors print `ERROR <CODE> <path>: <message>` on stderr via `okf.findings.command_error` and exit 2. Success summaries start `ok - `; advisory lines start `note - ` or `warning - `.
- No help string or description may contain `%` (`tests/test_cli_docs.py:34`).
- `docs/CLI.md` is generated: `PYTHONPATH=scripts python3 -m okf.clidoc > docs/CLI.md`; `tests/test_cli_docs.py:12` fails when it is stale.
- Fixture bundles are copied to `tmp_path` before a test writes. A new directory under `tests/fixtures/` is picked up by `_fixture_bundles()` in `tests/test_validate.py` and must have no `E_INDEX_*` finding.
- Python 3.10 compatibility; run tests on 3.12 and compile on 3.10 (the okf quality gates).
- No fake-timer concern: nothing in this issue sleeps or retries.
- Never `git stash`; commit per item with an `Item: <id>` trailer.

---

## Work items

### WI-1 `vendor-core`: `scripts/okf/upgrade.py` library (FR-8, FR-9, FR-10; NFR-1)

New file `scripts/okf/upgrade.py`:

```python
"""Vendoring okf into a bundle's .okf/scripts and comparing versions (OKF-4 D1, D2, D4, D7, D8).

The vendored set is defined once, by vendored_files(); init and upgrade-bundle both write it.
"""

VENDORED_SHIMS = ("validate.py", "reindex.py", "okf_common.py", "diff_lint.py")
VERSION_PATH = ".okf/VERSION"
README_PATH = ".okf/README"
SCRIPTS_PATH = ".okf/scripts"
VENDORED_README = """Vendored okf scripts: okf.py, the okf package, and the deprecated v0.1 script
names validate.py, reindex.py, okf_common.py and diff_lint.py as shims (removed in v0.3).
They let this bundle check itself with only Python 3.10+ and PyYAML.
.okf/VERSION names the okf version they came from. Do not edit these files.
Refresh them from an okf skill checkout:

    python3 <okf skill>/scripts/okf.py upgrade-bundle --bundle <this bundle>

Source: https://github.com/eltmon/okf
"""

def parse_version(text: str) -> tuple[int, ...] | None: ...          # D7
def read_vendored_version(bundle: Path) -> str | None: ...           # first line of .okf/VERSION, stripped; None if missing/empty/unreadable
def vendored_files(scripts_dir: Path) -> dict[str, Path]: ...        # D2: POSIX path under .okf/scripts -> source file, sorted
def version_warning(bundle: Path, current: str = okf.__version__) -> str | None: ...  # D8 messages, without the "warning - " prefix

@dataclass(frozen=True)
class VendorResult:
    changed: tuple[str, ...]   # bundle-relative POSIX paths written ("created"/"updated") or removed, each prefixed: "created ", "updated ", "removed "

def vendor_into(bundle: Path, scripts_dir: Path, version: str = okf.__version__) -> VendorResult: ...
```

`vendor_into` steps: for each `(rel, src)` in `vendored_files(scripts_dir)`: destination `bundle/.okf/scripts/rel`; write with `shutil.copy2` when missing ("created") or when bytes differ ("updated"). Then delete files under `bundle/.okf/scripts/okf/` that are not in the set and are not `*.pyc` or inside `__pycache__` ("removed"), then remove empty directories there (never `__pycache__`). Then `.okf/README` ← `VENDORED_README` and `.okf/VERSION` ← `version + "\n"`, each only when bytes differ. Create parent directories as needed. Never touch any other path.

Tests, new file `tests/test_upgrade.py` (library part):
- `test_parse_version_order`: the D7 chain sorts strictly increasing; `parse_version("x")`, `parse_version("")`, `parse_version("1")` are `None`; `parse_version(" 0.2.0\n")` parses.
- `test_vendored_files_set`: keys include `okf.py`, the four shims, `okf/__init__.py`, `okf/cli.py`, `okf/publish/assets/style.css`; no key contains `__pycache__` or ends in `.pyc` (create a `scripts/okf/__pycache__/x.pyc` in a tmp copy of `scripts/` to prove it).
- `test_vendor_into_fresh_then_noop`: vendor into an empty tmp bundle; every vendored file is byte-equal to its source; VERSION is `okf.__version__ + "\n"`; README equals `VENDORED_README`; second call returns `changed == ()`.
- `test_vendor_into_removes_stale_package_file`: put `.okf/scripts/okf/gone.py` and `.okf/scripts/custom.py` in the bundle; after vendoring, `gone.py` is removed and listed as `removed .okf/scripts/okf/gone.py`; `custom.py` still exists.
- `test_version_warning_cases`: no `.okf/scripts` → None; scripts dir without VERSION → the missing message; VERSION `banana` → the unparseable message; VERSION `0.1.0` with current `0.2.0.dev0` → the older message; VERSION equal or `0.2.0` → None.

### WI-2 `template-v2`: layout v2 in `templates/repo/` and the v0.1-era fixture (FR-11, FR-12)

The fixture is the real v0.1 template as it was before OKF-1 (`0b32247961^:templates/repo`; its `.okf/scripts/` files are byte-identical to today's `templates/repo/.okf/scripts/`). Build it first, then move the scripts so history follows them:
```bash
mkdir -p tests/fixtures/v01_era_bundle/.okf
git mv templates/repo/.okf/scripts tests/fixtures/v01_era_bundle/.okf/scripts
git mv templates/repo/.okf/README tests/fixtures/v01_era_bundle/.okf/README
git archive 0b32247961^ templates/repo | tar -x --strip-components=2 -C tests/fixtures/v01_era_bundle --exclude='templates/repo/.okf'
git add tests/fixtures/v01_era_bundle
git rm templates/repo/decisions/initial.md
```
Result: `tests/fixtures/v01_era_bundle/` holds `index.md` (lists `* [.github/](.github/) - Subdirectory` and `* [decisions/](decisions/) - Subdirectory`), `log.md` (`## 2026-07-07`), `overview.md`, `decisions/initial.md`, `README.md`, `CONTRIBUTING.md`, `CODEOWNERS`, `.gitignore`, `.github/workflows/conformance.yml` (runs `python3 .okf/scripts/validate.py --bundle . --strict` and `python3 .okf/scripts/diff_lint.py --base . --head .`), `.okf/README` and the four v0.1 scripts. Do not edit the fixture: it is what real v0.1 bundles look like. Its `.github/` listing line is a valid entry, so `tests/test_validate.py::_fixture_bundles()` (the only fixture enumerator in `tests/`; checked with `grep -rn iterdir tests/`) reports no `E_INDEX_*` finding for it.

New/changed template files (exact content; `templates/repo/.github/workflows/okf.yml` and `.gitignore` are unchanged):

`templates/repo/index.md`
```markdown
---
okf_version: "0.2"
---

# Knowledge Bundle

Start here. Each entry below is a concept or a directory of concepts. `schema.md` holds this bundle's conventions.

<!-- OKF:INDEX:BEGIN -->
* [Contributing](CONTRIBUTING.md) - Contribution rules for this OKF knowledge bundle.
* [Knowledge Repository](README.md) - How to use this OKF knowledge bundle.
* [Overview](overview.md) - Placeholder overview of the paired project; replace it.
* [Schema](schema.md) - Taxonomy, voice rule and coverage topics for this bundle.
<!-- OKF:INDEX:END -->
```
(The marker listing must be exactly what `okf.py reindex` writes; generate it with `python3 scripts/okf.py reindex --bundle templates/repo` after the other files exist, then confirm a second reindex prints `ok - reindexed 0 index file(s)`.)

`templates/repo/log.md`: `# Directory Update Log\n` (title only; init adds the dated entry, D14).

`templates/repo/schema.md`
```markdown
---
type: Policy
title: Schema
description: Taxonomy, voice rule and coverage topics for this bundle.
x_visibility_default: private
---

# Schema

The conventions this bundle follows. People and agents update this page together as the bundle grows.

## Taxonomy {#taxonomy}

- `references/` holds captured sources, one `type: Source` page each. Sources are verbatim and never edited.
- `answers/` holds answers filed back from questions, one `type: Answer` page each.
- Other directories hold compiled concepts, one idea per page. Name directories after the domain, for example `billing/` or `frontend/`.

## Voice rule {#voice-rule}

State facts as facts. Put attribution in `sources`, not in the prose. Hedge in plain words, and only where the evidence is weak.

## Coverage topics {#coverage-topics}

List the topics this bundle must cover, one per line. `okf.py lint` will use this list to report topics with no concept.

## Visibility {#visibility}

`x_visibility_default` above sets the default for `okf.py publish`: `private` keeps every concept off the public site unless the concept sets `x_visibility: public`.
```

`templates/repo/overview.md`
```markdown
---
type: Guide
title: Overview
description: Placeholder overview of the paired project; replace it.
tags: [overview]
status: draft
---

# Overview

Replace this page with the system's purpose, its major surfaces and its most important invariants. Cite the code or documents it comes from in `sources`.
```

`templates/repo/README.md`
````markdown
---
type: Guide
title: Knowledge Repository
description: How to use this OKF knowledge bundle.
tags: [okf, guide]
---

# Knowledge Repository

This repository is an [Open Knowledge Format](https://github.com/eltmon/okf) bundle: Markdown concepts with YAML frontmatter. Agents use the `/okf` skill to author, search and check it.

## Layout

- `index.md`: the entry point; its marked listing is generated by `okf.py reindex`.
- `log.md`: a dated log of changes, newest first.
- `schema.md`: this bundle's taxonomy, voice rule and coverage topics.
- `references/`: captured sources. `answers/`: answers filed back from questions.
- `.okf/config.yml`: lint gates, search and eval settings.
- `.okf/scripts/`: the okf tools, vendored so checks need only Python 3.10+ and PyYAML. `.okf/VERSION` names their version.

## Local checks

```bash
python3 .okf/scripts/okf.py validate
python3 .okf/scripts/okf.py lint --gate
python3 .okf/scripts/okf.py reindex
```

CI (`.github/workflows/okf.yml`) runs `validate` on every push and `lint --gate --base` on pull requests.

## Updating the vendored scripts

Run `upgrade-bundle` from an okf skill checkout, then commit the result:

```bash
python3 <okf skill>/scripts/okf.py upgrade-bundle --bundle .
```
````

`templates/repo/CONTRIBUTING.md`
```markdown
---
type: Guide
title: Contributing
description: Contribution rules for this OKF knowledge bundle.
tags: [okf, contributing]
---

# Contributing

- Keep one idea per concept.
- Preserve unknown frontmatter keys and existing section IDs.
- Pages an LLM writes start as `status: draft`; a person reviews them before they become `stable`.
- Run `python3 .okf/scripts/okf.py validate` and `python3 .okf/scripts/okf.py lint --gate` before you push.
- Do not commit `.okf-index/`.
- Commit shared embedding shards only when the profile has `share: true`.
```

`templates/repo/CODEOWNERS`
```
# Owners of this knowledge bundle. okf.py init replaces this file with "* @<github-user>"
# when git config names a GitHub user (github.user, or a user.name with no spaces).
# Otherwise add a line such as: * @your-github-user
```

`templates/repo/references/index.md`
```markdown
# References

Captured sources: one verbatim `type: Source` page per article, paper, transcript or URL. Concepts cite them in `sources`. Never edit a captured source.

<!-- OKF:INDEX:BEGIN -->
<!-- OKF:INDEX:END -->
```

`templates/repo/answers/index.md`
```markdown
# Answers

Answers filed back from questions: one `type: Answer` page each, citing the concepts it used.

<!-- OKF:INDEX:BEGIN -->
<!-- OKF:INDEX:END -->
```

`templates/repo/.okf/config.yml`
```yaml
# okf settings for this bundle. Every key is optional.
# write_mode: how okf write commands record changes (direct, branch or pr). Read by later okf versions.
write_mode: direct
lint:
  # okf.py lint --gate fails only on these codes. This list is the built-in default.
  gate: [L_INBOUND_INVALID, L_INBOUND_UNRESOLVED, L_SECTION_ID_DUPLICATE, L_SECTION_ID_INVALID]
search:
  backend: builtin   # or mnemos
eval:
  k: 3
  threshold: 1.0
  questions:
    # okf.py eval checks that each question finds the expected concept IDs in the top k.
    - q: "What is the voice rule and taxonomy of this bundle?"
      expect: [schema]
ignore: []
```

Empty-listing note: `okf.lint._check_index_stale` compares the text between the markers with `"\n" + listing_for_directory(...)`; a directory with no concepts lists `""`, so `<!-- OKF:INDEX:BEGIN -->\n<!-- OKF:INDEX:END -->` (nothing between) is fresh. Root listings show a child directory only when a concept exists under it, so `references/` and `answers/` stay out of the root listing until they hold concepts.

Test changes in this item:
- `tests/test_templates.py:66` `test_template_workflow_commands_pass_with_vendored_package`: add `vendored.mkdir(parents=True, exist_ok=True)` before the copies (the template no longer has `.okf/scripts/`). WI-9 rewrites this file.
- New `tests/test_template_layout.py`:
  - `test_template_v2_files_exist`: `schema.md`, `references/index.md`, `answers/index.md`, `.okf/config.yml` exist; `decisions/` and `.okf/scripts/` and `.okf/README` and `.okf/VERSION` do not.
  - `test_template_has_no_sync_sources_or_citations`: no file under `templates/repo/` contains `sync-sources` or `# Citations`.
  - `test_template_root_index_version`: root `index.md` frontmatter is `{"okf_version": "0.2"}`; no `index.md` under `templates/repo/` contains `.github/`.
  - `test_template_schema_is_policy`: `schema.md` frontmatter `type == "Policy"` and `x_visibility_default == "private"`; body has headings with `{#taxonomy}`, `{#voice-rule}`, `{#coverage-topics}`.
  - `test_template_config_keys`: `.okf/config.yml` loads; `write_mode == "direct"`; `set(lint.gate) == okf.lint.DEFAULT_GATE`; `search.backend == "builtin"`; `okf.eval.load_eval_config(copy)` returns a config with one question and no errors; `okf.lint.load_lint_settings(copy)` returns no errors.
  - `test_template_reindex_is_fixed_point`: copy the template; `okf.py reindex --bundle <copy>` prints `ok - reindexed 0 index file(s)`.
  - `test_template_codeowners_is_comment_only`: every non-empty line of `CODEOWNERS` starts with `#`.
  - `test_v01_era_fixture_shape`: `tests/fixtures/v01_era_bundle/.okf/scripts/` has exactly `diff_lint.py`, `okf_common.py`, `reindex.py`, `validate.py`; no `.okf/VERSION`; root `index.md` contains `* [.github/](.github/) - Subdirectory`.

Existing tests that copy the raw template must still pass unchanged: `tests/test_lint.py::test_template_passes_lint_gate`, `tests/test_validate.py::test_fixture_and_template_indexes_conform` (now also runs on `v01_era_bundle`), `tests/test_reindex.py::test_template_index_has_no_github_line_and_validates`, `tests/test_templates.py::test_template_validates_and_lints`.

### WI-3 `validate-version-warning`: validate warns on old vendored scripts (FR-10)

`scripts/okf/commands/validate.py`, inside `run`, after the existing loop:
```python
    for error in config.errors:
        print(f"warning - {error}", file=sys.stderr)
```
add:
```python
    warning = version_warning(resolution.bundle)
    if warning is not None:
        print(f"warning - {warning}", file=sys.stderr)
```
with `from okf.upgrade import version_warning`. Add one sentence to `DESCRIPTION`: "It warns on stderr when .okf/VERSION is missing, unparseable or older than this okf." `references/conformance.md`, after the line "Problems in `.okf/config.yml` do not stop validate: …" (line 35), add: "When the bundle has `.okf/scripts/`, validate also prints `warning - …` on stderr if `.okf/VERSION` is missing, is not a version, or is older than the running okf. The warning never changes the exit code. Run `okf.py upgrade-bundle` from the okf skill to fix it."

Tests in `tests/test_upgrade.py` (CLI part): run `scripts/okf.py validate --bundle <copy of tests/fixtures/v01_era_bundle>` → exit 0, stdout `ok - bundle is conformant\n`, stderr exactly `warning - .okf/scripts has no .okf/VERSION; run okf.py upgrade-bundle from the okf skill\n`; with `--json` stdout is `[]\n` and stderr has the same line; after writing `.okf/VERSION` = `0.1.0\n`, stderr is the "older" message; with VERSION = `okf.__version__` stderr is empty.

### WI-4 `upgrade-command`: `okf.py upgrade-bundle` (FR-9, FR-13)

New `scripts/okf/commands/upgrade_bundle.py`: `NAME = "upgrade-bundle"`, `HELP = "refresh the bundle's vendored okf scripts"`, `DESCRIPTION` states D2, D4 and D5 in two or three sentences. No extra arguments. `run`: `resolve_or_report(args)` (missing bundle ⇒ `E_BUNDLE_MISSING`, exit 2); self-run check (D5); downgrade check (D5); `vendor_into(bundle, skill_dir())`; print each changed path line (`created …`/`updated …`/`removed …`), then `ok - vendored okf <version> into .okf/scripts (<n> change(s))` followed by `next - run okf.py reindex --bundle <bundle>, then commit the result`, or `ok - .okf/scripts is already okf <version>; nothing changed` when nothing changed. An `OSError` while writing ⇒ `ERROR E_UPGRADE_FAILED <path>: <strerror>`, exit 2.

`scripts/okf/findings.py`: add `"E_UPGRADE_FAILED": "okf.py upgrade-bundle cannot vendor the scripts into the bundle"` to `COMMAND_CODES`; `tests/test_findings.py:56` set gains it; `references/conformance.md` "Command errors" table gains the row. `tests/test_cli_docs.py:21` asserts a sorted list: insert `"upgrade-bundle"` in sorted position (after `"reindex"`, before `"validate"`); regenerate `docs/CLI.md`.

Tests in `tests/test_upgrade.py`:
- `test_upgrade_v01_era_fixture`: copy `tests/fixtures/v01_era_bundle`; run `okf.py upgrade-bundle --bundle <copy>`; exit 0; every file of `vendored_files(scripts_dir)` is byte-equal in the copy (so the four v0.1 files were replaced by the shims); `.okf/VERSION` is `okf.__version__ + "\n"`; `.okf/README` equals `VENDORED_README` and contains no `sync-sources`.
- `test_upgrade_second_run_is_noop`: snapshot `{relative path: bytes}` of every file except `__pycache__`/`*.pyc` after the first run; second run prints `ok - .okf/scripts is already okf <version>; nothing changed` and the snapshot is equal.
- `test_upgraded_v01_ci_commands_pass_after_reindex`: after the upgrade, stdout contains `next - run okf.py reindex`. Parse the copy's `.github/workflows/conformance.yml` and take each `run:` step that names `.okf/scripts/`; run them with `cwd=copy`, `sys.executable` for `python3`, `PYTHONPATH` removed from env. Before reindex, the `validate.py --strict` step exits 2 and its stdout contains `LINT L_INDEX_STALE index.md`. Then run `.okf/scripts/okf.py reindex` the same way; now every step exits 0, and no `index.md` in the copy contains `.github/`.
- `test_upgrade_refuses_downgrade`: VERSION `99.0.0` ⇒ exit 2, stderr starts `ERROR E_UPGRADE_FAILED .okf/VERSION:`; no file changed.
- `test_upgrade_from_vendored_copy_is_noop`: vendor into a tmp bundle, then run `<bundle>/.okf/scripts/okf.py upgrade-bundle --bundle <bundle>` with `cwd=<bundle>`; exit 0; stdout starts `ok - running from this bundle's vendored copy`.
- `test_upgrade_missing_bundle`: `E_BUNDLE_MISSING`, exit 2.

### WI-5 `init-scaffold`: `scripts/okf/init.py` target planning, template copy, owner, log, vendoring, git init (FR-1, FR-4, FR-5, FR-8; NFR-2, NFR-3, NFR-5)

New `scripts/okf/init.py`:

```python
"""Scaffold an OKF bundle and connect it to its code repository (OKF-4 D6, D9-D15).

init_bundle() never overwrites an existing file except the idempotent cases in D6.
Subprocesses go through a Runner so tests never reach the real gh or the user's git config.
"""

class InitError(Exception):
    """A problem that stops init; .path is the path the command error names."""
    def __init__(self, path: str, message: str) -> None: ...

class Runner(Protocol):
    def which(self, name: str) -> str | None: ...
    def run(self, argv: list[str], cwd: Path, timeout: float) -> tuple[int, str]: ...   # (exit code, stdout+stderr); (127, reason) on OSError/timeout

@dataclass
class SubprocessRunner:
    env: Mapping[str, str] | None = None   # None = os.environ

@dataclass(frozen=True)
class InitResult:
    bundle: Path
    actions: tuple[str, ...]   # "created <path>", "updated <path>", "ran git init in <path>", "created GitHub repo <url>"
    notes: tuple[str, ...]     # lines printed as "note - …" / "next - …"

def find_code_repo(cwd: Path, ceiling: Path | None = None) -> Path | None: ...   # D21
def plan_target(code_repo: Path, cwd: Path, dir_arg: str | None, local_arg: str | None) -> tuple[Path, str, str]: ...  # (target, mode "peer"|"local", pointer value); raises InitError
def resolve_owner(code_repo: Path, runner: Runner) -> str | None: ...   # D12
def init_bundle(code_repo: Path, cwd: Path, *, dir_arg=None, local_arg=None, remote=False,
                today: str | None = None, runner: Runner | None = None,
                template_dir: Path | None = None, scripts_dir: Path | None = None) -> InitResult: ...
```

`init_bundle` order in this item (WI-6 and WI-7 add their steps at the marked places):
1. Checks, no writes: template dir exists (D9); `plan_target`; target not a file; *[WI-6: pointer conflict check]*; *[WI-7: --remote checks]*.
2. `target.mkdir(parents=True, exist_ok=True)`.
3. Copy template files: walk `template_dir` with `os.walk` (dot-directories included; skip `__pycache__`); in local mode skip `.github/` and `CODEOWNERS` (D13); for each file whose destination does not exist: CODEOWNERS with an owner ⇒ write `* @<owner>\n`; else `shutil.copyfile`. Record `created <bundle-relative path>`.
4. If init created root `index.md` ⇒ `reindex_directory(target, target)`.
5. If init created `log.md` ⇒ the D14 entry with `today`.
6. If `<target>/.okf/VERSION` does not exist ⇒ `vendor_into(target, scripts_dir)`; record its changes. Else, when `parse_version` says it is older ⇒ the D6 note.
7. Peer mode and no `<target>/.git` ⇒ `git init -q` (runner, cwd target); non-zero ⇒ `InitError`. Record action and the D14 `next -` note.
8. *[WI-7: remote]* *[WI-6: pointer write, discovery line]*.

Tests, new `tests/test_init.py` (library), each in a fresh `tmp_path/code` git repo made with `git_run`, runner `SubprocessRunner(env=git_env)` or a fake wrapping it:
- `test_peer_default_scaffold`: target `tmp_path/code-knowledge`; it has every template file, `.okf/VERSION`, `.okf/scripts/okf.py`, `.git/`; `log.md` has `## <today>` and `* **Init**: Created this knowledge bundle with okf <version>.`; `okf.validate.validate_bundle(target) == []`.
- `test_local_scaffold_skips_root_only_files`: `local_arg="knowledge"`; no `.github/`, no `CODEOWNERS`, no `.git` in `code/knowledge`; the D13 note is in `notes`.
- `test_dir_inside_repo_rejected` and `test_local_escaping_repo_rejected` (`../x`, absolute path): `InitError`, nothing written.
- `test_owner_rules`: repo-local `github.user=octo-cat` ⇒ CODEOWNERS `* @octo-cat\n`; only `user.name=Jane Doe` ⇒ template comment CODEOWNERS; `user.name=jdoe` ⇒ `* @jdoe\n`.
- `test_existing_files_never_overwritten`: pre-create target `README.md` with `custom\n` and a concept `notes/a.md`; after init, `README.md` is still `custom\n`, and the root `index.md` (created by init) lists `notes/`.
- `test_existing_version_left_alone`: pre-create `.okf/VERSION` = `0.1.0\n`; init does not write `.okf/scripts/`, and `notes` contains `.okf/scripts is okf 0.1.0; run okf.py upgrade-bundle to refresh it`.
- `test_missing_templates_rejected`: `template_dir=tmp_path/none` ⇒ `InitError`, target not created.

### WI-6 `init-pointer-discovery`: `.okf.yml` and the discovery line (FR-2, FR-3, FR-6)

In `scripts/okf/init.py` add `check_pointer(code_repo, target) -> dict | None` (D10, raises `InitError` on a conflicting or unparseable pointer; called in step 1), `write_pointer(code_repo, value, remote) -> str | None` (returns the action), `discovery_line(value) -> str`, `ensure_discovery_line(code_repo, value) -> str | None` (D11; returns `created AGENTS.md` / `updated <file>` / None). Wire them into step 8.

Tests in `tests/test_init.py`:
- `test_pointer_written_and_resolves`: `.okf.yml` is `bundle: ../code-knowledge\n`; `okf.resolve.resolve_bundle(None, cwd=code, environ={})` returns the target with `source == "okf.yml"`.
- `test_pointer_conflict_rejected`: `.okf.yml` with `bundle: ../other` ⇒ `InitError` whose message names `../other`; the default target directory was not created.
- `test_discovery_line_cases`: (a) neither file ⇒ `AGENTS.md` created with the line; (b) only `CLAUDE.md` ⇒ line appended there; (c) both, no marker ⇒ AGENTS.md; (d) marker already in `CLAUDE.md` with old text ⇒ replaced in place, AGENTS.md untouched. In every case, after two runs, `sum(text.count("<!-- okf:discovery -->") for both files) == 1`.
- `test_second_init_is_noop`: snapshot bytes of every file under `code/` and the target (ignoring `.git/`, `__pycache__`, `*.pyc`) after the first init; a second `init_bundle` with a later `today` returns `actions == ()` and the snapshot is equal.

### WI-7 `init-remote`: `--remote` through `gh` (FR-7; NFR-2)

In `scripts/okf/init.py`: step-1 checks of D15 (`which("gh")`, `gh auth status`; `--remote` with local mode ⇒ `InitError`); step 8 remote handling before the pointer write: `git remote get-url origin` → reuse; else `gh repo create <name> --private --source <target> --remote origin`, then `get-url`. In peer mode without `--remote`, still read `get-url origin` to record a pre-existing remote.

Tests in `tests/test_init.py` with a `FakeGhRunner` that answers `which("gh")`, `gh auth status`, `gh repo create …` (and, on create, runs a real `git remote add origin <url>` in the target so `get-url` works), and delegates other argv to `SubprocessRunner(env=git_env)`:
- `test_remote_created_and_recorded`: `.okf.yml` has `remote: https://github.com/example/code-knowledge.git`; the fake saw exactly one `gh repo create code-knowledge --private --source <target> --remote origin`.
- `test_remote_requires_auth`: `gh auth status` exit 1 ⇒ `InitError` (`--remote needs an authenticated gh`), target not created.
- `test_remote_missing_gh`: `which("gh") is None` ⇒ same error.
- `test_remote_with_local_rejected`.
- `test_existing_origin_reused`: target pre-made with `git init` and `origin`; no `gh repo create` call; `.okf.yml` records that URL.

### WI-8 `init-command`: `okf.py init` CLI (FR-13, FR-14)

- `scripts/okf/cli.py` `build_parsers`: replace `sub.add_argument("--bundle", help=BUNDLE_HELP)` with `if getattr(module, "TAKES_BUNDLE", True): sub.add_argument("--bundle", help=BUNDLE_HELP)`. `scripts/okf/commands/__init__.py` docstring: "A module may set TAKES_BUNDLE = False to get no --bundle option."
- `scripts/okf/clidoc.py` HEADER line 27: `Every command takes \`--bundle\`.` → `Every command except \`init\` takes \`--bundle\`.`
- New `scripts/okf/commands/init.py`: `NAME = "init"`, `TAKES_BUNDLE = False`, `HELP = "create or connect a knowledge bundle"`, `DESCRIPTION` summarising D9-D15 (no `%`). Arguments: mutually exclusive `--dir PATH` ("external bundle directory (default: ../<repo>-knowledge)") and `--local SUB` ("bundle in this subdirectory of the code repository"); `--remote` ("create a private GitHub repo for a peer bundle with gh repo create"). `run`: `find_code_repo(Path.cwd())`; call `init_bundle(..., today=date.today().isoformat())`; print each action, each note (`note - …` / `next - …` already prefixed), then `ok - initialized OKF bundle at <bundle>` or, with no actions, `ok - <bundle> is already initialized; nothing changed`; exit 0. `InitError` ⇒ `command_error("E_INIT_FAILED", e.path, e.message)` on stderr, exit 2.
- `scripts/okf/findings.py`: add `"E_INIT_FAILED": "okf.py init cannot scaffold the bundle or write the pointer"`; `tests/test_findings.py:56` set; `references/conformance.md` Command errors row.
- `tests/test_cli_docs.py:21` sorted list gains `"init"` in sorted position (after `"extract"`, before `"lint"`); regenerate `docs/CLI.md`.
- Tests in `tests/test_cli.py` (append): `test_init_has_no_bundle_option` (`by_name["init"]` has no `--bundle` option string; `by_name["validate"]` still has it); `test_init_cli_reports_e_init_failed` (inside a temp git repo created with `git_run`, run `okf.py init --local ../x` with `cwd` at that repo and `env=git_env` ⇒ exit 2, stderr starts `ERROR E_INIT_FAILED`, no `.okf.yml` written). The no-repository case is tested in the library: `find_code_repo(tmp_path / "a" / "b", ceiling=tmp_path)` returns `None` (D21) — add it to `tests/test_init.py`. Never run the real CLI `init` in a directory that is not a temp git repo the test created.

### WI-9 `init-e2e-tests`: rewrite `tests/test_templates.py` around scripted init (issue acceptance criteria)

Replace the copy-based `_scaffold` with `_init(tmp_path, git_run, git_env, *args)`: create `tmp_path/acme` with `git init`, run `[sys.executable, scripts_dir/"okf.py", "init", *args]` with `cwd=tmp_path/acme`, `env=git_env`, return the bundle path (`tmp_path/acme-knowledge`, or `tmp_path/acme/knowledge` for `--local knowledge`). Tests (parametrized over peer and local where marked):
- `test_init_bundle_validates_and_lints[peer|local]`: skill `okf.py validate --bundle <b>` exit 0; `lint --bundle <b> --gate` exit 0.
- `test_bundle_own_scripts_pass[peer|local]` (D3): with `cwd=<b>` and `PYTHONPATH` removed: `.okf/scripts/okf.py validate` exit 0; `.okf/scripts/okf.py lint --gate` exit 0; `.okf/scripts/validate.py --bundle . --strict` exit 0; `.okf/scripts/okf.py reindex` prints `ok - reindexed 0 index file(s)`; `.okf/scripts/okf.py eval` exit 0.
- `test_second_init_noop[peer|local]`: snapshot (ignoring `.git/`, `__pycache__`, `*.pyc`) of `acme/` and the bundle; second CLI init prints `ok - … is already initialized; nothing changed` and the snapshot is equal; `<!-- okf:discovery -->` occurs exactly once across `acme/AGENTS.md` and `acme/CLAUDE.md`.
- `test_generated_bundle_has_no_sync_sources[peer]` (grep test): no file under the bundle (excluding `.git/`) contains `sync-sources`; `README.md` contains `python3 .okf/scripts/okf.py validate`.
- `test_index_never_lists_github[peer]`: no `index.md` under the bundle contains `.github/`, before and after running the vendored `reindex`.
- `test_workflow_commands_pass[peer]`: keep the current body of `test_template_workflow_commands_pass_with_vendored_package` but on the init'd bundle with no manual copy (commit the scaffold with `git_run`, run both `okf.yml` steps with `HEAD` as the base, `cwd=<b>`).
- Keep `test_template_workflow_runs_okf_commands` (workflow shape) against the init'd bundle.
- Replace `test_template_embeddings_and_gitignore` with `test_init_has_no_embeddings_and_ignores_index`: no `okf-embeddings.yaml` in the bundle; `.gitignore` contains `.okf-index/` and `__pycache__/`.
- Update the module docstring: scaffolding is `okf.py init` (OKF-4).

### WI-10 `docs-workflow`: rewrite `references/workflow.md` around layout v2 (FR-15)

Rewrite lines 1-37 (title through "Branches And Gates"); keep "Loop Timing", "Sync Pass" (lines 39-60, OKF-6 rewrites it) and "Embeddings" unchanged. New sections:
- Opening paragraph: write modes arrive with OKF-6; until then knowledge changes are reviewed as ordinary commits or PRs in the bundle repo.
- `## Bundle Layout`: the v2 tree (index.md with `okf_version`, log.md, schema.md, concept directories, `answers/`, `references/` incl. `inbound.yaml`, optional `okf-embeddings.yaml` and `embeddings/`, `.okf/config.yml`, `.okf/VERSION`, `.okf/scripts/`, `.github/workflows/okf.yml`), one line per entry.
- `## Bundle Discovery`: the resolution order exactly as `scripts/okf/resolve.py` implements it (`--bundle`, `OKF_BUNDLE`, nearest `.okf.yml` up to the git root, current directory), and the minimal pointer example (keep the `bundle:`/`remote:` YAML).
- `## Init`: `python3 <okf skill>/scripts/okf.py init [--dir P | --local SUB] [--remote]`; default target `../<project>-knowledge`; what it writes (template, vendored scripts, `.okf/VERSION`, `.okf.yml`, one discovery line, dated log entry, CODEOWNERS owner rule); local mode skips `.github/` and CODEOWNERS; it never overwrites, never commits, and a second run changes nothing. Must contain the sentence: `CI: .github/workflows/okf.yml runs okf.py validate and, on pull requests, okf.py lint --gate --base origin/<base branch>.` (pinned row `tests/test_docs_contract.py:91`, pattern `okf\.py lint --gate --base`).
- `## Upgrading Vendored Scripts`: `okf.py upgrade-bundle --bundle <b>` from the skill checkout; what it replaces (D2/D4) and keeps; the v0.1 shims; that a v0.1-era bundle then needs one `okf.py reindex` (its old root index lists `.github/`, so `validate.py --strict` fails with `L_INDEX_STALE` until the listing is regenerated) and a commit; the downgrade refusal; and that `okf.py validate` warns when `.okf/VERSION` is older.
- `## Branches And Gates`: keep its four bullets, changing the last to "`okf.py reindex` regenerates the marker-delimited `index.md` sections."

Add `tests/test_docs_contract.py` rows: `("references/workflow.md", "^## Bundle Layout$", "workflow documents layout v2")`, `("references/workflow.md", r"okf\.py upgrade-bundle", "workflow documents upgrade-bundle")`, `("references/workflow.md", "schema.md", "workflow names schema.md")`. Rows at lines 65-67 (Sync Pass) and 91 must still match.

### WI-11 `docs-skill-readme`: SKILL.md, README, USAGE, sections.md, conformance intro (FR-15)

- `SKILL.md:3` description: add `upgrade-bundle` after `init`.
- `SKILL.md` Command Table: `/okf init` row Purpose → "Create or connect a project knowledge bundle (`okf.py init`)."; add after it `| \`/okf upgrade-bundle\` | Refresh a bundle's vendored okf scripts and \`.okf/VERSION\`. | \`references/workflow.md\` |`. Mirror both rows in `README.md` "Commands" (`tests/test_docs_contract.py::test_readme_command_table_matches_skill`).
- `SKILL.md:76-86` `## \`/okf init\``: rewrite as: run `python3 <okf-skill-dir>/scripts/okf.py init [--dir <path> | --local <subdir>] [--remote]` from the code repo; bullets keeping these pinned phrases verbatim: "Default target: a peer directory named `../<project>-knowledge`" (row 88), "Write `.okf.yml` at the code repo root" (row 89; start a bullet with exactly that text, capital W), "Add exactly one discovery line" (row 90), and `.github/workflows/okf.yml` (row 34). Remove the "first Decision concept" text; name `schema.md`, `references/`, `answers/`, `.okf/config.yml`, `.okf/VERSION`. Keep "Embeddings are off by default; run `/okf embed --init` to opt in." State: never overwrites, never commits, second run changes nothing, `--remote` needs authenticated `gh`.
- New `SKILL.md` section after init: `## \`/okf upgrade-bundle\`` with the command `python3 <okf-skill-dir>/scripts/okf.py upgrade-bundle [--bundle <path>]`, what it replaces, and "`okf.py validate` warns when `.okf/VERSION` is older than the skill."
- `tests/test_docs_contract.py:16` `COMMANDS` gains `"upgrade-bundle"` after `"init"`. Add rows: `("SKILL.md", r"scripts/okf\.py init", "SKILL.md runs okf.py init")`, `("README.md", r"scripts/okf\.py init", "README names okf.py init")`, `("README.md", r"okf\.py upgrade-bundle", "README names okf.py upgrade-bundle")`.
- `README.md` "5-Minute Quickstart" step 1: keep `/okf init`, add the CLI form `python3 scripts/okf.py init` and one sentence: it creates `../<project>-knowledge` with `schema.md`, `references/`, `answers/`, vendored `.okf/scripts/`, writes `.okf.yml` and one discovery line in `AGENTS.md` (or `CLAUDE.md`), and is safe to re-run.
- `README.md` "Command-line interface" block: add `python3 scripts/okf.py init                              # scaffold ../<repo>-knowledge and connect it` and `python3 scripts/okf.py upgrade-bundle --bundle ../acme-knowledge   # refresh vendored scripts`. Change "Each command finds the bundle from `--bundle`…" to start "Each command except `init` finds the bundle…".
- `docs/USAGE.md:5-17`: init section with `/okf init --remote`, the three target rules, and "never overwrites, never commits"; add a `## \`/okf upgrade-bundle\`` section after it.
- `references/sections.md:5`: replace "Refresh them with OKF-4's upgrade-bundle, which vendors the okf.py package," with "Refresh them with `okf.py upgrade-bundle`, which vendors the okf.py package,".

---

## Acceptance criteria (map 1:1 to work items)

- **AC-1 (WI-1)** `pytest tests/test_upgrade.py -k "parse_version or vendored_files or vendor_into or version_warning"` passes; the D7 order holds; vendoring twice returns no changes.
- **AC-2 (WI-2)** `pytest tests/test_template_layout.py tests/test_lint.py tests/test_validate.py tests/test_reindex.py tests/test_templates.py` passes; `grep -rn "sync-sources\|# Citations" templates/repo` prints nothing; `templates/repo/.okf/scripts` and `templates/repo/decisions` do not exist; `git log --follow tests/fixtures/v01_era_bundle/.okf/scripts/validate.py` shows the template history.
- **AC-3 (WI-3)** validate on the v0.1-era fixture copy exits 0 with the missing-VERSION warning on stderr and unchanged stdout/`--json` output; no existing validate test changes.
- **AC-4 (WI-4)** upgrade-bundle on the v0.1-era fixture replaces the scripts and writes VERSION; a second run prints the nothing-changed line with an identical tree; the fixture's old `conformance.yml` strict step exits 2 with `L_INDEX_STALE` after the upgrade and every step exits 0 after the vendored `reindex`; a newer VERSION is refused with `E_UPGRADE_FAILED`.
- **AC-5 (WI-5)** `pytest tests/test_init.py -k "scaffold or rejected or owner or overwritten or version_left or templates"` passes.
- **AC-6 (WI-6)** pointer, conflict, discovery-line and second-init-no-op tests pass; the marker appears exactly once after two runs.
- **AC-7 (WI-7)** remote tests pass with the fake gh runner; no test process executes the real `gh` (the fake asserts every `gh` argv it sees).
- **AC-8 (WI-8)** `okf.py init --help` lists `--dir`, `--local`, `--remote` and no `--bundle`; `docs/CLI.md` contains `## \`init\`` and `## \`upgrade-bundle\`` and "Every command except `init` takes `--bundle`"; `E_INIT_FAILED` and `E_UPGRADE_FAILED` are in `COMMAND_CODES` and the conformance table.
- **AC-9 (WI-9)** init into an empty temp git repo (peer and local) gives a bundle that passes `validate` and `lint --gate` with both the skill's and the bundle's own scripts; a second init is a no-op and the discovery line appears exactly once; no generated file contains `sync-sources`; no index lists `.github/`.
- **AC-10 (WI-10)** `references/workflow.md` has `## Bundle Layout`, `## Init`, `## Upgrading Vendored Scripts`, names `schema.md`, `okf.py init` and `okf.py upgrade-bundle`; all `tests/test_docs_contract.py` rows pass.
- **AC-11 (WI-11)** SKILL.md and README tables both list `/okf upgrade-bundle` and match; SKILL.md has `## \`/okf upgrade-bundle\``; `references/sections.md` no longer says "OKF-4's"; the full suite `bash scripts/selftest.sh` passes on Python 3.12 and `python -m compileall -q scripts tests` passes on 3.10.

---

## Non-goals

- No `.okf/config.yml` creation, CI workflow replacement or CODEOWNERS change by `upgrade-bundle` (PAN-C / OKF-9 `migrate`).
- No `write_mode` behaviour, commits by init, or `Okf-Op:` trailers (OKF-6).
- No `source add`, Source/Answer concept templates (`templates/source.md`, `templates/answer.md`) or `answers/` reindex sections (OKF-5, OKF-7).
- No change to `doctor` output or its snapshots.
- No `L_COVERAGE_QUIET` check (OKF-6); `schema.md` only states the coverage list.
- No public `--remote` visibility option; repos are created `--private`.
- No network call to discover the CODEOWNERS owner.
- No SKILL.md rewrite beyond the init/upgrade-bundle sections and table rows (OKF-9).
- No removal of the shims (`v0.3`).
- No version bump of `okf.__version__` (OKF-9 tags v0.2.0).

## Hazards

- **H1** `tests/test_validate.py::_fixture_bundles()` now includes `v01_era_bundle`; its `index.md` must have no `E_INDEX_*` finding.
- **H2** The raw template is copied unrendered by four existing tests; any placeholder token or stale listing breaks them (D17).
- **H3** CLI tests must pass `env=git_env`, or the developer's global `github.user`/`user.name` leaks into CODEOWNERS assertions.
- **H4** `vendored_files` must skip `__pycache__` created by earlier test runs inside `scripts/okf/`; otherwise byte-equality and no-op checks flap.
- **H5** OKF-5 may run next and also edit `tests/test_cli_docs.py:21`, `docs/CLI.md`, `SKILL.md`, `README.md`, `tests/test_docs_contract.py`, `scripts/okf/findings.py`. Run `pan sync-main` before `pan done`; on conflict take the union of command lists and regenerate `docs/CLI.md`.
- **H7** A real v0.1 bundle fails `validate.py --strict` after `upgrade-bundle` until `okf.py reindex` runs (D2 probe). Do not "fix" this by editing the fixture's index; the test asserts the failure and the recovery.
- **H6** `git mv` of the v0.1 scripts must happen in the same commit that removes them from the template, or `tests/test_templates.py:66` breaks between commits (WI-2 adds the `mkdir`).

## Planning Q&A

Auto mode (`pan plan --auto`): no questions were asked. Defaults chosen are recorded as decisions D1, D4, D12, D13 and in `plan.autoDecisions`.
