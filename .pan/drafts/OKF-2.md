# OKF-2: Split `validate` (v0.2 conformance) from `lint` (house checks); fix the CI template; vendor the v0.2 spec

Issue: https://github.com/eltmon/okf/issues/2. Parent plan: `.pan/drafts/okf-v0.2-redesign.md` §6 "OKF-2" (operator-accepted 2026-09-29) and §4.3 (command set, deterministic lint checks). Depends on OKF-1 (#1, merged as `0b32247961`) and OKF-14 (#15, merged as `d6417e7a4f`). Blocks OKF-3, OKF-4, OKF-5.

Planning ran with `pan plan --auto` on 2026-12-14 against `main` at `0b32247961`. Every decision a normal session would have asked about is in §3 and in `plan.autoDecisions`.

---

## 1. Glossary

- **Bundle** — a directory tree of UTF-8 `.md` files (OKF v0.2 §3). Concept ID = bundle-relative POSIX path minus `.md`.
- **Reserved file** — `index.md` or `log.md` at any level (v0.2 §3.1). Not a concept.
- **Conformance** — OKF v0.2 §11: (1) every non-reserved `.md` has parseable YAML frontmatter, (2) every frontmatter block has a non-empty `type`, (3) every reserved file follows §8 (index) and §9 (log). Consumers MUST NOT reject a bundle for missing optional fields, unknown types/keys, broken links or missing `index.md`.
- **`okf validate`** — new command `python3 scripts/okf.py validate`. Checks conformance only. Exit 0 (conformant) or 2.
- **`okf lint`** — new command `python3 scripts/okf.py lint`. Deterministic house checks (`L_*` codes). Advisory unless a code is *gated*.
- **Finding** — one problem: tier (`ERROR` or `LINT`), code, bundle-relative path, message. Printed as `<TIER> <CODE> <path>: <message>`.
- **Gate / gated code** — a lint code listed in the effective `lint.gate` set. `okf lint --gate` exits 2 only when a reported finding has a gated code.
- **Default gate** — the gate set used when `.okf/config.yml` has no `lint.gate` key (§3 D6).
- **Base / `--base <ref>`** — `okf lint --base <ref>` reports only findings that are not already present in the bundle at the merge base of `<ref>` and `HEAD`.
- **Walker** — `scripts/okf/walk.py` `walk_bundle` (OKF-1). Lists `.md` files, skips dot-paths, `node_modules` and config `ignore` globs, and collects per-file parse errors (`E_FRONTMATTER_PARSE`, `E_ENCODING`, `E_READ`) instead of raising.
- **Shim** — an old script name kept for one release that forwards to the package (OKF-1 D4). Removed in v0.3.
- **Command error** — a problem that stops a command before it produces findings (`E_BUNDLE_MISSING`, `E_CONFIG_INVALID`, `E_BASE_REF`). Printed to stderr, exit 2.
- **Marker section** — the text between `<!-- OKF:INDEX:BEGIN -->` and `<!-- OKF:INDEX:END -->` in an `index.md`, which `okf reindex` regenerates.
- **Template** — `templates/repo/`, the bundle scaffold. Owned by OKF-4 except for the CI workflow file this issue replaces.

---

## 2. Verified current state (checked 2026-12-14 at `0b32247961`)

| Fact | Evidence |
| --- | --- |
| `scripts/validate.py` is the old single-file validator: its own `rglob` walk, tiers `ERROR`/`LINT`, exit 0/1/2, `--strict` promotes lints | `scripts/validate.py:119` `def validate_bundle(bundle_root: Path)`; `:121` `for path in sorted(bundle_root.rglob("*.md")):`; `:150` `def exit_code(findings, strict)` |
| It imports through the `okf_common` and `reindex` shims | `scripts/validate.py:11` `from okf_common import (`; `:22` `from reindex import BEGIN, END, listing_for_directory` |
| Broken links are `L_BROKEN_LINK`, one finding per link occurrence | `scripts/validate.py:92` `Finding(LINT, "L_BROKEN_LINK", relative, f"broken link to {target}")` |
| Reserved frontmatter is `E_RESERVED_FRONTMATTER`; log dates and index structure are not checked | `scripts/validate.py:51-67` `def validate_reserved` |
| OKF-14 codes live in validate.py as LINT tier | `scripts/validate.py:102` `L_SECTION_ID_DUPLICATE`, `:109` `L_SECTION_ID_INVALID`, `:134` `L_INBOUND_INVALID`, `:143` `L_INBOUND_UNRESOLVED` |
| OKF-14 chose on purpose that these fail bundle CI | `.pan/drafts/OKF-14.md:301` "a stale inbound address fails bundle CI until the bundle or the inbound file is fixed" |
| `diff_lint.py` compares two directories' validate findings | `scripts/diff_lint.py:9` `from validate import ERROR, Finding, validate_bundle` |
| Template CI runs strict validate and a no-op self-comparison | `templates/repo/.github/workflows/conformance.yml:19` `validate.py --bundle . --strict`; `:20` `diff_lint.py --base . --head .` |
| `conformance.md` documents codes that are never emitted | `references/conformance.md:19` `E_RESERVED_AS_CONCEPT`, `:26` `L_LOG_STALE`, `:27` `L_CONCEPT_OVERSIZED`, `:28` `L_CITATION_MISSING` (grep shows no emitter) |
| `references/spec.md` is v0.1 from the frozen repo | `references/spec.md:3` `Source: https://github.com/GoogleCloudPlatform/knowledge-catalog/blob/ee67a5ca…/okf/SPEC.md`; `:15` `**Version 0.1 — Draft**` |
| Commands are discovered by file in `scripts/okf/commands/` | `scripts/okf/commands/__init__.py` `def iter_commands()` (OKF-1 D16) |
| `docs/CLI.md` must equal the generated reference; the command list is pinned | `tests/test_cli_docs.py:21` `assert sorted(by_name) == ["doctor", "log", "publish", "reindex"]` |
| Template's vendored scripts must be byte-identical to `scripts/validate.py` and `scripts/diff_lint.py` | `tests/test_sections.py:242` `@pytest.mark.parametrize("name", ["validate.py", "diff_lint.py"])` |
| README and SKILL.md command tables must list the same command cells | `tests/test_docs_contract.py:115` `def test_readme_command_table_matches_skill` |
| Doc contract pins the old spec SHA and the old workflow wording | `tests/test_docs_contract.py:24` `ee67a5ca27044ebe7c38385f5b6cffc2305a9c1a`; `:84` `'validate.py --strict` and `diff_lint.py'` |
| Config loader keeps unknown keys in `data` | `scripts/okf/config.py` `BundleConfig(path, data, ignore, errors)`; `load_config` never raises |
| Fence helpers exist | `scripts/okf/sections.py:20` `FENCE_OPEN = re.compile(...)`; `def closes_fence(line, fence)` |
| Baseline test suite | `uv run --no-project --python 3.12 --with pyyaml --with pytest python -m pytest -q tests` → `405 passed, 1 skipped` |

**Upstream spec (checked 2026-12-14 with `gh api`).**
- `GoogleCloudPlatform/open-knowledge-format` `SPEC.md` history: `0b87c52c6ef999286c745e19998fdfcd03d5dbee` (2026-08-21, "drop the timestamp conformance bullet from SPEC 11") is the last v0.2 text. HEAD `8a8ff87bfd3847c34c9ddd4fbfd9296be2aee4a3` (2026-11-18) only adds a deprecation banner: "OKF development has moved to open-knowledge-format/open-knowledge-format, which has the latest spec (v0.3)".
- SHA-256 of `SPEC.md` at `0b87c52c…`: `26aa5da029278939f914e578107242d9607d4f2dc5fe153272b82f9ed1030101` (1006 lines). License Apache-2.0.
- The new repo `open-knowledge-format/open-knowledge-format` carries the same history and published v0.3 on 2026-10-23 (`9506f310ed`). v0.3 §11 relaxes conformance: a `.md` without frontmatter or `type` is "not a concept" and does not break conformance, and the root `index.md` may carry `title`, `description`, `license` and extension keys. v0.3 is out of scope (§8).

**Calibration of the structure rules (D9, D10).** A read-only prototype of the exact rules in §5.3 ran on 2026-12-14 against every `tests/fixtures/*` bundle, `templates/repo`, `~/Projects/overdeck-knowledge` (at `3757e09`) and `~/Projects/myn-knowledge` (at `78a792f`):

| Files | Result |
| --- | --- |
| 17 fixture `index.md`/`log.md` files (prose lines, HTML markers, `okf_version` frontmatter, a blank line after a date heading in `publish_bundle/log.md`) | all pass |
| `templates/repo/index.md`, `templates/repo/log.md` | pass |
| overdeck-knowledge: 4 `index.md`, `log.md` (unbolded entries, a stray `2026-08-07: * Convert…` line) | all pass |
| myn-knowledge: 3 `index.md` pass; `log.md` | **fails** `E_LOG_STRUCTURE`: `## 2026-09-29` comes after `## 2026-08-06` — a real newest-first violation |

Both knowledge checkouts have no concept without `type` and no walk errors.

---

## 3. Decisions (auto mode; mirrored in `plan.autoDecisions`)

- **D1 Spec pin.** Vendor `SPEC.md` from `GoogleCloudPlatform/open-knowledge-format` at `0b87c52c6ef999286c745e19998fdfcd03d5dbee`, not HEAD. HEAD adds only a deprecation banner, and the issue and the redesign PRD both target v0.2. The header records the deprecation and the v0.3 successor. The upstream bytes are kept verbatim after a marker line, and a test checks their SHA-256.
- **D2 Module layout.** New package modules: `scripts/okf/findings.py` (Finding record, rendering, command codes), `scripts/okf/validate.py` (conformance), `scripts/okf/lint.py` (house checks and lint settings), `scripts/okf/gitbase.py` (materialise the base tree for `--base`). New command modules: `scripts/okf/commands/validate.py`, `scripts/okf/commands/lint.py`. Package-internal imports are absolute (`from okf.walk import walk_bundle`), as OKF-1 D1 requires.
- **D3 Walker codes are validate codes.** `okf validate` runs on `walk_bundle`. The walker's `E_FRONTMATTER_PARSE`, `E_ENCODING` and `E_READ` pass through unchanged. `E_ENCODING` and `E_READ` are documented validate codes, because a file that is not UTF-8 or cannot be read cannot have parseable frontmatter (v0.2 §4: "Every concept is a UTF-8 markdown file"). So validate emits eight codes: the six the issue lists plus these two.
- **D4 Command errors.** `E_BUNDLE_MISSING` (exists, `scripts/okf/cli.py`), `E_CONFIG_INVALID` (lint only) and `E_BASE_REF` (lint `--base` only) go to stderr as `ERROR <CODE> <path>: <message>` and exit 2. They are documented in their own table in `conformance.md`.
- **D5 OKF-14 codes move to lint.** `L_SECTION_ID_DUPLICATE`, `L_SECTION_ID_INVALID`, `L_INBOUND_INVALID` and `L_INBOUND_UNRESOLVED` are house checks, not v0.2 §11 rules, so `okf lint` emits them with unchanged messages. The issue's lint list predates OKF-14; these codes are added to it, not dropped.
- **D6 Default gate.** With no `lint.gate` key in `.okf/config.yml`, the gate is `L_INBOUND_INVALID`, `L_INBOUND_UNRESOLVED`, `L_SECTION_ID_DUPLICATE`, `L_SECTION_ID_INVALID`. This keeps OKF-14's chosen consequence (a stale inbound address fails bundle CI) and leaves `L_LINK_TARGET_MISSING` advisory, as the issue requires. A `lint.gate` key, even an empty list, replaces the default entirely. The default lives in code (`okf.lint.DEFAULT_GATE`) because OKF-4 owns the template `.okf/config.yml`.
- **D7 Config validation.** `okf lint` refuses to run (`E_CONFIG_INVALID`, exit 2) when `.okf/config.yml` has any loader error, when `lint` is not a mapping, when `lint.gate` is not a list of strings, when `lint.gate` names a code that is not a lint code (so an old `L_BROKEN_LINK` entry cannot silently gate nothing), or when `lint.oversized_tokens` is not a positive integer (`bool` excluded). `okf validate` does not gate on config: it prints `warning - <error>` to stderr for each loader error and continues.
- **D8 Exit codes.** `validate`: 0 when no finding, 2 when any finding (all validate findings are `ERROR`). `lint` without `--gate`: 0 when no finding is reported, 1 when any is. `lint --gate`: 2 when a reported finding has a gated code, otherwise 0. Every command error: 2.
- **D9 `E_INDEX_STRUCTURE` rule (calibrated, §2).** Scan the `index.md` body (after frontmatter), skipping fenced code blocks and HTML comment lines. An *entry line* is a line that starts with `* [` or `- [` at column 0. Errors: (a) no ATX heading (`#` to `######`) at all; (b) an entry line before the first heading; (c) an entry line that does not start with a complete inline link `[text](target)`. Prose lines, indented sub-items, the description separator and an empty listing are not checked: §8 shows `* [Title](url) - description` as an example, not a MUST.
- **D10 `E_LOG_STRUCTURE` rule (calibrated, §2).** (a) `log.md` must not start with a frontmatter block (the old validator flagged this as `E_RESERVED_FRONTMATTER`; §9's structure has none). (b) Every level-2 ATX heading outside fenced code must be exactly `## YYYY-MM-DD` (trailing spaces ignored) and a real calendar date. (c) Date headings must be newest first: each date must be on or before the previous one; equal dates are allowed. Entry lines are not checked (§9: "Log entries are prose").
- **D11 Index frontmatter.** `E_INDEX_FRONTMATTER` when an `index.md` that starts with a closed frontmatter block is not at the bundle root, or is at the root and its keys are not exactly `{okf_version}`, or its frontmatter does not parse as a YAML mapping. A first line `---` without a closing `---` is not frontmatter. The `okf_version` value is not checked (§12: best-effort consumption).
- **D12 `E_TYPE_EMPTY`.** `type` is empty when it is `None`, a string that is empty after `strip()`, or an empty list or mapping. Any other value (including a non-string such as `3`) is non-empty; §11 forbids rejecting unknown types.
- **D13 `L_LINK_TARGET_MISSING`.** Replaces `L_BROKEN_LINK`. One finding per concept per distinct missing target (the old code repeated per occurrence), so `--base` keys stay stable. A target counts as present when `<bundle>/<target>.md` is a file, even inside an ignored directory.
- **D14 `L_ORPHAN`.** A walked concept is an orphan when no *other* walked concept links to it, counting body links and string `sources[].resource` values that resolve to it. Links from `index.md` and `log.md` do not count; otherwise every reindexed concept would have an inbound link and the check would duplicate `L_INDEX_STALE`.
- **D15 `L_OVERSIZED`.** Unit: estimated tokens = `(len(body) + 3) // 4` (characters ÷ 4, rounded up, frontmatter excluded), the same estimator OKF-3 uses. A concept is oversized when the estimate is greater than `lint.oversized_tokens`, default `4000`.
- **D16 `L_INDEX_STALE` semantics unchanged.** Only an existing `index.md` that contains both markers is checked, and it is stale when its marker section differs from `"\n" + listing_for_directory(root, directory, walk)`, as `scripts/validate.py:61-66` does today. A missing `index.md` or an index without markers is not flagged (v0.2 §11 allows missing indexes, and the shim's strict mode would otherwise fail the template, which has no `decisions/index.md`).
- **D17 `--base` semantics.** The head side is the bundle's working tree. The base side is the bundle's directory at `git merge-base <ref> HEAD` (redesign §4.3: "compares against the merge base"); if there is no merge base, use `<ref>` itself and print a note. The base tree comes from `git archive --format=tar <base> -- <prefix>` read with the stdlib `tarfile` into a temporary directory (only regular files and directories; members with absolute paths or `..` are skipped). `<prefix>` comes from `git rev-parse --show-prefix`, so a bundle in a subdirectory works. A bundle that does not exist at the base has no base findings, so every head finding is new. Both trees are linted with the **head's** settings and ignore globs. Finding identity is `Finding.key()` = `tier:code:path:message` (messages carry no line numbers since OKF-14). `--gate` applies to the reported (new) findings.
- **D18 Output.** Findings are sorted by `(path, code, message)`. Clean output lines: validate `ok - bundle is conformant`; lint `ok - no lint findings`; lint with `--base` `ok - no new lint findings since <ref>`; lint `--gate` with findings but none gated `ok - <n> advisory finding(s); none has a gated code`; lint `--gate` with gated findings `gate - <n> finding(s) have gated codes: <sorted codes, comma-separated>`. `--json` prints `json.dumps(list_of_dicts, sort_keys=True)`; validate dicts have `code`, `message`, `path`, `tier`; lint dicts add `gated` (bool). Lint prints `note - <n> file(s) do not parse and were skipped; run okf.py validate` to stderr when the walk has errors.
- **D19 Shims.** `scripts/validate.py` keeps its CLI (`--bundle` default `.`, `--strict`, `--json`), its names `ERROR`, `LINT`, `Finding`, `validate_bundle`, `exit_code`, `main`, and its exit semantics (0/1/2, `--strict` promotes lints). It returns `okf.validate` findings plus `okf.lint` findings whose codes are in `LEGACY_LINT_CODES` = the codes the old script emitted under their new names: `L_DESCRIPTION_MISSING`, `L_LINK_TARGET_MISSING`, `L_INDEX_STALE`, `L_SECTION_ID_DUPLICATE`, `L_SECTION_ID_INVALID`, `L_INBOUND_INVALID`, `L_INBOUND_UNRESOLVED`. It never adds `L_ORPHAN` or `L_OVERSIZED`, so existing `--strict` callers do not start failing. It uses default lint settings when the config is invalid. `scripts/diff_lint.py` keeps `--base DIR --head DIR` over the shim's findings. Both print a one-line `note - … deprecated …` to stderr. Both are deleted in v0.3, not now (issue: "Delete `diff_lint.py` after one release as a shim").
- **D20 Template boundary.** This issue deletes `templates/repo/.github/workflows/conformance.yml` and adds `templates/repo/.github/workflows/okf.yml`, which calls `python3 .okf/scripts/okf.py`. The template does not vendor the package until OKF-4 (`upgrade-bundle`), and no release ships between OKF-2 and OKF-4, so the workflow points at the future path. A test proves the workflow's commands pass once the package is copied into `.okf/scripts/`. The v0.1 copies in `templates/repo/.okf/scripts/` stay as they are, and `tests/test_sections.py::test_vendored_scripts_match` is deleted (OKF-1 removed `okf_common.py` and `reindex.py` from it for the same reason).
- **D21 Workflow triggers.** `pull_request` and `push` to `main`. `okf validate` runs on both. `okf lint --gate --base "origin/${{ github.base_ref }}"` runs only when `github.event_name == 'pull_request'`, because push events have no `base_ref`.
- **D22 Code registry.** `okf.validate.CODES`, `okf.lint.CODES` and `okf.findings.COMMAND_CODES` are `dict[str, str]` (code → one-line meaning). Each per-code test table must have exactly the keys of its registry, and `conformance.md` must document exactly their union. A source scan checks that every `E_*`/`L_*` string literal in the validate and lint modules is registered.
- **D23 Docs scope.** Change only the lines that describe validate, lint and the CI template: `SKILL.md`, `README.md`, `docs/USAGE.md`, `references/conformance.md`, `references/sections.md`, `references/workflow.md`, `references/lint-prompt.md` line 3. Leave agent-workflow prose that says "run `validate.py --strict`" (`SKILL.md:105,116,126,139,151`, `references/conversion.md:14`, `references/overdeck.md:66`): the shim keeps it working, and OKF-9 rewrites SKILL.md and the host notes. `templates/repo/README.md:17` and `templates/repo/.okf/README` belong to OKF-4 (its PRD fixes the template README). The full sweep `grep -rnE 'conformance\.yml|diff_lint|validate\.py|--strict|L_BROKEN_LINK|E_RESERVED' README.md SKILL.md docs references templates` was run on 2026-12-14 and every hit is assigned here or to WI-12..WI-14.
- **D24 Size.** The plan touches 29 files (10 code and template, 10 docs, 9 tests), above the 25-file finalize metric. The work is one issue in an operator-filed nine-issue chain, and the real subsystems are three: the `scripts/okf` package, `tests/`, and docs plus the template. Recorded as `plan.metadata.sizeJustification`.

---

## 4. Requirements

**Functional**
- **FR-1** `okf validate` reports exactly OKF v0.2 §11 non-conformance, through the codes `E_FRONTMATTER_PARSE`, `E_ENCODING`, `E_READ`, `E_TYPE_MISSING`, `E_TYPE_EMPTY`, `E_INDEX_FRONTMATTER`, `E_INDEX_STRUCTURE`, `E_LOG_STRUCTURE`, and exits 0 or 2.
- **FR-2** `okf validate` never reports broken links, missing descriptions, missing indexes, unknown types or unknown keys.
- **FR-3** `okf lint` reports `L_DESCRIPTION_MISSING`, `L_LINK_TARGET_MISSING`, `L_ORPHAN`, `L_INDEX_STALE`, `L_OVERSIZED`, `L_SECTION_ID_DUPLICATE`, `L_SECTION_ID_INVALID`, `L_INBOUND_INVALID`, `L_INBOUND_UNRESOLVED`.
- **FR-4** `okf lint --gate` exits 2 only for reported findings whose code is in the effective gate (config `lint.gate`, else the default gate of D6).
- **FR-5** `okf lint --base <ref>` reports only findings absent from the bundle at the merge base (D17).
- **FR-6** Invalid lint config stops `okf lint` with `E_CONFIG_INVALID` (D7).
- **FR-7** `scripts/validate.py` and `scripts/diff_lint.py` keep working as deprecated shims (D19).
- **FR-8** The template CI workflow `okf.yml` runs `okf validate` and, on pull requests, `okf lint --gate --base origin/<base>` with full history.
- **FR-9** `references/spec.md` is the verbatim v0.2 `SPEC.md` at a pinned SHA under a header block.
- **FR-10** `references/conformance.md` documents exactly the emitted codes.
- **FR-11** README has a "Validate vs lint" section; SKILL.md, USAGE.md, sections.md, workflow.md and `docs/CLI.md` describe the new commands.

**Non-functional**
- **NFR-1** Runtime imports stay stdlib + PyYAML (`tests/test_imports.py` passes); Python 3.10 compatible (no `tarfile` `filter=` argument, no `datetime.fromisoformat` on `Z`, no `datetime.UTC`).
- **NFR-2** Output is deterministic: sorted findings, no line numbers, no timestamps.
- **NFR-3** No network access in tests; git tests use a temporary repository and never touch the developer's git config.
- **NFR-4** The full suite (`bash scripts/selftest.sh`) passes on Python 3.10 and 3.12.

---

## 5. Design

### 5.1 Layout after OKF-2

```
scripts/
  validate.py      # shim (CLI + names) over okf.validate + okf.lint      (D19)
  diff_lint.py     # shim (CLI) over the validate.py shim                  (D19)
  okf/
    findings.py    # Finding, ERROR, LINT, sort_findings, finding_dicts, COMMAND_CODES, command_error()
    validate.py    # CODES, validate_bundle(root, *, ignore_globs=None) -> list[Finding]
    lint.py        # CODES, DEFAULT_GATE, LintSettings, load_lint_settings(root), lint_bundle(root, settings) -> LintResult
    gitbase.py     # BaseRefError, materialize_base(bundle_root, ref) (context manager)
    commands/validate.py  commands/lint.py
templates/repo/.github/workflows/okf.yml       # replaces conformance.yml
```

### 5.2 `okf/findings.py`

```python
"""Findings shared by okf.py validate and okf.py lint."""
ERROR = "ERROR"
LINT = "LINT"

COMMAND_CODES: dict[str, str] = {
    "E_BUNDLE_MISSING": "the bundle directory does not exist",
    "E_CONFIG_INVALID": ".okf/config.yml cannot be used by okf.py lint",
    "E_BASE_REF": "okf.py lint --base cannot read the base tree",
}

@dataclass(frozen=True)
class Finding:
    tier: str
    code: str
    path: str
    message: str
    def key(self) -> str: return f"{self.tier}:{self.code}:{self.path}:{self.message}"
    def line(self) -> str: return f"{self.tier} {self.code} {self.path}: {self.message}"

def sort_findings(findings: Iterable[Finding]) -> list[Finding]: ...  # key (path, code, message)
def finding_dicts(findings, extra=None) -> list[dict]: ...           # {"code","message","path","tier"} (+ extra(f) keys)
def command_error(code: str, path: str, message: str) -> str: ...    # "ERROR <code> <path>: <message>"
```

`Finding` keeps the field order and `key()`/`line()` of `scripts/validate.py:29-40`, so shim output is unchanged.

### 5.3 `okf/validate.py`

```python
CODES: dict[str, str] = {
    "E_FRONTMATTER_PARSE": "a concept has no parseable YAML frontmatter mapping",
    "E_ENCODING": "a markdown file is not valid UTF-8",
    "E_READ": "a markdown file cannot be read",
    "E_TYPE_MISSING": "a concept's frontmatter has no type",
    "E_TYPE_EMPTY": "a concept's type is empty",
    "E_INDEX_FRONTMATTER": "an index.md has frontmatter other than okf_version at the bundle root",
    "E_INDEX_STRUCTURE": "an index.md does not group its entries under headings",
    "E_LOG_STRUCTURE": "a log.md has frontmatter, a non-YYYY-MM-DD date heading, or dates out of newest-first order",
}

def validate_bundle(bundle_root: Path, *, ignore_globs: Sequence[str] | None = None) -> list[Finding]:
    walk = walk_bundle(bundle_root, ignore_globs=ignore_globs)
    findings = [Finding(ERROR, e.code, e.path, e.message) for e in walk.errors]
    for concept in walk.concepts: findings += _check_type(concept, walk.root)
    for path in walk.index_files: findings += _check_index(path, walk.root)
    for path in walk.log_files: findings += _check_log(path, walk.root)
    return sort_findings(findings)
```

Reserved files are read with `path.read_text(encoding="utf-8")`. `UnicodeDecodeError` → `E_ENCODING` with message `file is not valid UTF-8: <reason> at byte <start>`; `OSError` → `E_READ` with `error.strerror or str(error)` (the walker's wording, `scripts/okf/walk.py:131-138`).

**Exact messages** (the path is the bundle-relative POSIX path of the file):

| Code | Message |
| --- | --- |
| `E_TYPE_MISSING` | `missing required type frontmatter field` |
| `E_TYPE_EMPTY` | `type frontmatter field is empty` |
| `E_INDEX_FRONTMATTER` | non-root: `index.md frontmatter is allowed only at the bundle root, and only for okf_version`; root, other keys: `root index.md frontmatter may hold only okf_version; found: <sorted keys, ", "-joined>`; not a mapping or bad YAML: `index.md frontmatter does not parse as a YAML mapping` |
| `E_INDEX_STRUCTURE` | `index.md has no section heading; group entries under a # heading (OKF v0.2 §8)`; `index entry comes before the first heading: <line>`; `index entry does not start with a [title](link): <line>` (`<line>` = the stripped line, cut to 80 characters) |
| `E_LOG_STRUCTURE` | `log.md must not have frontmatter`; `date heading "<stripped heading line>" is not YYYY-MM-DD (OKF v0.2 §9)`; `date heading "<stripped heading line>" is not a calendar date`; `date heading <date> comes after <previous date>; log.md must be newest first` |

Frontmatter detection for reserved files: the first line (after `\r\n` → `\n`) is exactly `---` and a later line is exactly `---`. Use `okf.frontmatter.split_frontmatter` inside `try`: `OkfError` whose message is `concept frontmatter is missing closing delimiter` or `concept is missing YAML frontmatter` means "no frontmatter"; `OkfError("concept frontmatter must be a mapping")` or `yaml.YAMLError` means "frontmatter that does not parse".

Body scanning for index and log (shared helper `_content_lines(lines) -> list[str]`): skip fenced blocks using `okf.sections.FENCE_OPEN` and `okf.sections.closes_fence`; skip a line whose stripped text starts with `<!--` (and, if it has no `-->`, every line up to the one containing `-->`).

Regexes:

```python
ATX_HEADING = re.compile(r"^ {0,3}#{1,6}(?:[ \t]+|$)")
INDEX_ENTRY = re.compile(r"^[*-] \[")
INDEX_ENTRY_LINK = re.compile(r'^[*-] \[[^\]\n]+\]\([^)\s]+(?:\s+"[^"]*")?\)')
LOG_H2 = re.compile(r"^ {0,3}##(?:[ \t]+(.*?))?[ \t]*$")
LOG_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
```

`LOG_H2` matches `## x` but not `### x` (the character after `##` must be space, tab or end of line). Calendar check: `date.fromisoformat(value)` raises `ValueError` → "not a calendar date". "Comes after" compares `date` objects.

**Before/after for a bundle with a broken link** (`a.md` links to `/missing.md`):

```
# before: python3 scripts/validate.py --bundle B --strict      → LINT L_BROKEN_LINK a.md: broken link to missing   (exit 2)
# after:  python3 scripts/okf.py validate --bundle B           → ok - bundle is conformant                          (exit 0)
#         python3 scripts/okf.py lint --bundle B --gate        → LINT L_LINK_TARGET_MISSING a.md: …
#                                                              → ok - 2 advisory finding(s); none has a gated code  (exit 0)
```

(The second advisory finding is `L_ORPHAN` for whichever concept nothing links to.)

### 5.4 `okf/lint.py`

```python
CODES: dict[str, str] = {
    "L_DESCRIPTION_MISSING": "a concept has no description",
    "L_LINK_TARGET_MISSING": "a concept links to a concept that does not exist yet",
    "L_ORPHAN": "no other concept links to a concept",
    "L_INDEX_STALE": "an index.md marker section differs from what okf.py reindex would write",
    "L_OVERSIZED": "a concept body is over lint.oversized_tokens estimated tokens",
    "L_SECTION_ID_DUPLICATE": "two headings in a concept use the same section ID",
    "L_SECTION_ID_INVALID": "a heading's {#…} block does not match the section ID grammar",
    "L_INBOUND_INVALID": "references/inbound.yaml does not match its schema",
    "L_INBOUND_UNRESOLVED": "an address in references/inbound.yaml does not resolve",
}
DEFAULT_GATE = frozenset({"L_INBOUND_INVALID", "L_INBOUND_UNRESOLVED", "L_SECTION_ID_DUPLICATE", "L_SECTION_ID_INVALID"})
DEFAULT_OVERSIZED_TOKENS = 4000

@dataclass(frozen=True)
class LintSettings:
    gate: frozenset[str] = DEFAULT_GATE
    oversized_tokens: int = DEFAULT_OVERSIZED_TOKENS
    ignore: tuple[str, ...] = ()

@dataclass(frozen=True)
class LintResult:
    findings: list[Finding]
    skipped: int          # walk errors (files that do not parse)

def load_lint_settings(bundle_root: Path) -> tuple[LintSettings, list[str]]: ...  # errors are messages without the ".okf/config.yml " prefix
def lint_bundle(bundle_root: Path, settings: LintSettings) -> LintResult: ...
```

`lint_bundle` walks once with `walk_bundle(root, ignore_globs=settings.ignore)` and runs, per concept: description, link targets, section IDs, oversized; then orphans over all concepts; then `L_INDEX_STALE` over `walk.index_files`; then inbound (`load_inbound`, `resolve_address` from `okf.sections`). Findings are `Finding(LINT, …)`, sorted.

**Exact messages:**

| Code | Path | Message |
| --- | --- | --- |
| `L_DESCRIPTION_MISSING` | concept | `missing recommended description` (when `description` is not a string with non-whitespace text) |
| `L_LINK_TARGET_MISSING` | concept | `link target <target>.md does not exist; write the concept or fix the link` |
| `L_ORPHAN` | concept | `no other concept links to this concept` |
| `L_INDEX_STALE` | index.md | `marker-delimited index section is stale; run okf.py reindex` |
| `L_OVERSIZED` | concept | `body is about <n> tokens, over the <limit>-token limit; split it into smaller concepts` |
| `L_SECTION_ID_DUPLICATE`, `L_SECTION_ID_INVALID`, `L_INBOUND_INVALID`, `L_INBOUND_UNRESOLVED` | as today | exactly the strings at `scripts/validate.py:102`, `:111-112`, `:134`, `:144` |

**Config errors** (each becomes `ERROR E_CONFIG_INVALID .okf/config.yml: <message>`): every `BundleConfig.errors` string with its leading `.okf/config.yml ` removed (`str.removeprefix`), then `lint must be a mapping`, `lint.gate must be a list of lint codes`, `lint.gate has unknown code <code>` (one per unknown code, in list order), `lint.oversized_tokens must be a positive integer`.

### 5.5 `okf/gitbase.py`

```python
class BaseRefError(Exception):
    def __init__(self, path: str, message: str): ...

@contextmanager
def materialize_base(bundle_root: Path, ref: str) -> Iterator[tuple[Path | None, str]]:
    """Yield (base_bundle_dir or None when the bundle is absent at the base, note or "")."""
```

Steps, each `subprocess.run([...], capture_output=True, check=False)` with `cwd=bundle_root`:
1. `git rev-parse --show-toplevel --show-prefix`. `FileNotFoundError` → `BaseRefError(str(bundle_root), "git is not available")`. Non-zero exit → `BaseRefError(str(bundle_root), "is not inside a git repository")`. Line 1 = toplevel, line 2 = prefix (may be empty; strip the trailing `/`).
2. `git rev-parse --verify --quiet <ref>^{commit}` → non-zero → `BaseRefError(ref, "is not a commit")`.
3. `git merge-base <ref> HEAD` → zero exit → base = its stdout; otherwise base = the commit from step 2 and note = `note - no merge base between <ref> and HEAD; comparing with <ref> itself`.
4. Prefix non-empty and `git cat-file -e <base>:<prefix>` non-zero → yield `(None, note)`.
5. `git archive --format=tar <base>` plus `-- <prefix>` when the prefix is non-empty; run in the toplevel. Non-zero → `BaseRefError(ref, "git archive failed: <first stderr line>")`.
6. `tarfile.open(fileobj=io.BytesIO(stdout))`; for each member that `isdir()` or `isfile()`, skip names that are absolute or contain a `..` part, and write files with `extractfile(member).read()` under a `tempfile.TemporaryDirectory()`. Yield `(tmp / prefix, note)`; the directory is removed on exit. Never pass `filter=` (not on every 3.10 patch).

### 5.6 Commands

`commands/validate.py`: `NAME = "validate"`, `HELP = "check OKF v0.2 conformance"`, `DESCRIPTION = "Check the bundle against OKF v0.2 §11: parseable frontmatter with a non-empty type in every concept, and index.md and log.md structure. Broken links and other house checks are okf.py lint. Exits 0 when the bundle conforms and 2 when it does not."`; argument `--json`. `run`: `resolve_or_report` (E_BUNDLE_MISSING) → `load_config` (print `warning - <error>` to stderr per error) → `validate_bundle(bundle, ignore_globs=config.ignore)` → print lines or JSON → exit.

`commands/lint.py`: `NAME = "lint"`, `HELP = "run deterministic house checks"`, `DESCRIPTION = "Run the deterministic L_* checks (descriptions, link targets, orphans, stale indexes, oversized concepts, section IDs, inbound references). Findings are advisory; --gate exits 2 only for codes in .okf/config.yml lint.gate (default: the section ID and inbound codes). --base reports only findings that are new since the merge base with a git ref."`; arguments `--json`, `--gate`, `--base REF` (help: `report only findings that are not in the bundle at the merge base of REF and HEAD`). Help strings contain no `%` (`tests/test_cli_docs.py`).

### 5.7 Template workflow `templates/repo/.github/workflows/okf.yml`

```yaml
name: OKF

on:
  pull_request:
  push:
    branches: [main]

permissions:
  contents: read

jobs:
  okf:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: actions/setup-python@v5
        with:
          python-version: "3.x"
      - run: python3 -m pip install PyYAML
      # okf.py and its package are vendored into the bundle (.okf/scripts), so CI needs only Python 3 and PyYAML.
      - run: python3 .okf/scripts/okf.py validate --bundle .
      - if: github.event_name == 'pull_request'
        run: python3 .okf/scripts/okf.py lint --bundle . --gate --base "origin/${{ github.base_ref }}"
```

`yaml.safe_load` reads the `on:` key as the boolean `True` (YAML 1.1). Tests must read it as `workflow.get("on", workflow.get(True))`.

### 5.8 Vendored spec header (`references/spec.md`)

```markdown
# Vendored Open Knowledge Format Specification

Source: https://github.com/GoogleCloudPlatform/open-knowledge-format/blob/0b87c52c6ef999286c745e19998fdfcd03d5dbee/SPEC.md

Upstream commit SHA: `0b87c52c6ef999286c745e19998fdfcd03d5dbee`

Upstream file SHA-256: `26aa5da029278939f914e578107242d9607d4f2dc5fe153272b82f9ed1030101`

Version: OKF v0.2, the last v0.2 text. On 2026-11-18 the upstream repository was marked deprecated; OKF development continues at https://github.com/open-knowledge-format/open-knowledge-format, which publishes v0.3. This skill targets v0.2.

Attribution: Open Knowledge Format specification by the GoogleCloudPlatform/open-knowledge-format contributors, licensed under Apache-2.0.

Local extension: this skill adds optional section IDs (`## Heading {#section-id}`), the `concept-id#section-id` address format and `references/inbound.yaml`. They are not part of OKF v0.2. See [sections.md](sections.md).

Everything after the next line is the upstream file, byte for byte.

<!-- BEGIN VENDORED SPEC.md -->
```

Fetch: `gh api 'repos/GoogleCloudPlatform/open-knowledge-format/contents/SPEC.md?ref=0b87c52c6ef999286c745e19998fdfcd03d5dbee' --jq .content | base64 -d`. Fallback: `curl -fsSL https://raw.githubusercontent.com/GoogleCloudPlatform/open-knowledge-format/0b87c52c6ef999286c745e19998fdfcd03d5dbee/SPEC.md`. Append the bytes after the marker line; check `sha256sum` of the appended part equals the recorded value before committing.

---

## 6. Work items

Each item lands as its own commit with an `Item: <id>` trailer and leaves `bash scripts/selftest.sh` green. Test commands below use `VC` = `uv run --no-project --python 3.12 --with pyyaml --with pytest python -m pytest -q`.

### WI-1 `findings-module` — shared Finding record and command codes (FR-1, FR-3, NFR-2)
Files: `scripts/okf/findings.py`, `tests/test_findings.py`.
Steps: write §5.2. `sort_findings` sorts by `(path, code, message)`. `finding_dicts(findings, extra=None)` returns `[{"code", "message", "path", "tier"} | extra(f)]`. Tests: `line()` and `key()` formats; sort order on three findings given out of order; `finding_dicts` keys; `command_error("E_BASE_REF", "nope", "is not a commit") == "ERROR E_BASE_REF nope: is not a commit"`.

### WI-2 `validate-concepts` — `okf validate` command with concept and walker checks (FR-1, FR-2)
Files: `scripts/okf/validate.py`, `scripts/okf/commands/validate.py`, `tests/test_validate.py`, `tests/test_cli_docs.py`, `docs/CLI.md`.
Steps: `CODES` with the five concept-level codes (`E_FRONTMATTER_PARSE`, `E_ENCODING`, `E_READ`, `E_TYPE_MISSING`, `E_TYPE_EMPTY`); `validate_bundle` for walker errors and the type check (D12); the command (§5.6). Add `"validate"` to the list at `tests/test_cli_docs.py:21`; regenerate `docs/CLI.md` with `PYTHONPATH=scripts python3 -m okf.clidoc > docs/CLI.md`. In `tests/test_validate.py`, define `CASES: dict[code, (positive_files, negative_files)]` and parametrize one positive test (code is reported, exit 2) and one negative test (code is absent, exit 0) over it; `test_cases_cover_registry` asserts `set(CASES) == set(okf.validate.CODES)`. Also: a broken link, a missing description, an unknown type and an unknown key give `ok - bundle is conformant` and exit 0; `--json` output parses and has the four keys; `--bundle <missing>` prints `ERROR E_BUNDLE_MISSING …` on stderr and exits 2; `E_READ` uses `chmod 000` and is skipped when `os.geteuid() == 0`.

### WI-3 `validate-index` — `E_INDEX_FRONTMATTER` and `E_INDEX_STRUCTURE` (FR-1)
Files: `scripts/okf/validate.py`, `tests/test_validate.py`.
Steps: add both codes to `CODES` and `CASES`; implement D9 and D11 with the §5.3 messages and the shared `_content_lines`. Tests beyond the cases: root `okf_version` frontmatter passes; root with `title` fails naming `title`; non-root `okf_version` fails; an entry inside a fenced block or HTML comment before the heading is ignored; `* [Broken(x.md)` under a heading fails; prose and an empty listing under `# Index` pass; every `tests/fixtures/*` bundle and `templates/repo` give no index finding.

### WI-4 `validate-log` — `E_LOG_STRUCTURE` (FR-1)
Files: `scripts/okf/validate.py`, `tests/test_validate.py`.
Steps: add the code to `CODES` and `CASES`; implement D10. Tests: `## 29-09-2026` fails with the "is not YYYY-MM-DD" message (issue AC); `## 2026-02-30` fails with "not a calendar date"; `## 2026-08-06` then `## 2026-09-29` fails with "comes after"; two equal dates pass; a blank line after a heading passes; frontmatter fails; `### Notes` passes; `## 2026-09-29` inside a fence is ignored; every fixture `log.md` and `templates/repo/log.md` pass.

### WI-5 `lint-command-gate` — `okf lint`, settings, gate, descriptions and link targets (FR-3, FR-4, FR-6)
Files: `scripts/okf/lint.py`, `scripts/okf/commands/lint.py`, `tests/test_lint.py`, `tests/test_cli_docs.py`, `docs/CLI.md`.
Steps: `CODES` with `L_DESCRIPTION_MISSING` and `L_LINK_TARGET_MISSING`; `DEFAULT_GATE`, `LintSettings`, `LintResult`, `load_lint_settings` (D7; parse `lint.oversized_tokens` here too), `lint_bundle`; the command with `--json` and `--gate` (no `--base` yet); the stderr `note -` for skipped files; exit codes per D8 and summary lines per D18. Because `DEFAULT_GATE` names codes that WI-6 adds, `load_lint_settings` validates `lint.gate` entries against `CODES | DEFAULT_GATE`, and WI-6 makes that union equal to `CODES`. Add `"lint"` to `tests/test_cli_docs.py:21`; regenerate `docs/CLI.md`. `tests/test_lint.py` gets a `CASES` table and `test_cases_cover_registry` like WI-2. Tests: issue AC — a bundle with a broken link: `validate` exits 0 and `lint --gate` exits 0 with no config; a config with `lint: {gate: [L_LINK_TARGET_MISSING]}` makes the same bundle exit 2 with the `gate -` line; on a bundle whose only finding is `L_DESCRIPTION_MISSING`, `lint: {gate: [L_DESCRIPTION_MISSING]}` exits 2 and `lint: {gate: []}` exits 0 (the default-gate case is tested in WI-6, when those codes exist); `lint` without `--gate` exits 1 on findings and 0 on a clean bundle; each D7 config error exits 2 with its exact `E_CONFIG_INVALID` line (`lint: [x]`, `lint: {gate: L_X}`, `lint: {gate: [L_BROKEN_LINK]}`, `lint: {oversized_tokens: 0}`, `lint: {oversized_tokens: true}`, unparseable YAML); duplicate links to one missing target give one finding; `--json` has a `gated` key.

### WI-6 `lint-ported-checks` — `L_INDEX_STALE`, section IDs and inbound in lint (FR-3)
Files: `scripts/okf/lint.py`, `tests/test_lint.py`.
Steps: add the five codes to `CODES` and `CASES`; port the logic of `scripts/validate.py:61-66` (D16) and `:94-114`, `:132-147` with unchanged messages except the `L_INDEX_STALE` hint. Narrow the `lint.gate` check to `CODES`. Tests: each code positive/negative; a fresh `okf.py reindex` output gives no `L_INDEX_STALE`; editing a concept description makes its directory index stale; an index without markers is not flagged; a bundle with an unresolved inbound address exits 2 under `--gate` with no config (default gate) and 0 with `lint: {gate: []}`.

### WI-7 `lint-orphan-oversized` — `L_ORPHAN` and `L_OVERSIZED` (FR-3)
Files: `scripts/okf/lint.py`, `tests/test_lint.py`.
Steps: add both codes to `CODES` and `CASES`; implement D14 and D15. Tests: a concept linked only from `index.md` is an orphan; a body link from another concept clears it; a `sources: [{resource: /b.md}]` entry clears it; a self-link does not; a body of 16001 characters with the default limit is oversized (estimate 4001) and one of 16000 characters is not; `lint: {oversized_tokens: 10}` lowers the limit; `templates/repo` copied to `tmp_path` gives `lint --gate` exit 0.

### WI-8 `lint-base` — `okf lint --base <ref>` (FR-5)
Files: `scripts/okf/gitbase.py`, `scripts/okf/commands/lint.py`, `tests/test_lint_base.py`, `tests/conftest.py`, `docs/CLI.md`.
Steps: §5.5 and D17; add `--base` to the command; print the note to stderr; summary per D18; regenerate `docs/CLI.md`. Put the git helper in `tests/conftest.py` as a fixture `git_run(repo: Path)` returning a callable `run(*args) -> CompletedProcess` (WI-10 reuses it). It runs git as `["git", "-c", "user.name=okf-test", "-c", "user.email=okf-test@example.invalid", "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main", …]` with `env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}`. Two-commit fixture (issue AC): commit 1 has `a.md` and `b.md` (descriptions, linking each other and `c.md`), `c.md` without a description, and an `index.md` produced by `okf.py reindex`; commit 2 adds `[gone](/missing.md)` to `a.md`'s body. `lint --base HEAD~1` stdout is exactly `LINT L_LINK_TARGET_MISSING a.md: link target missing.md does not exist; write the concept or fix the link\n` and exit 1; without `--base` the output also has `L_DESCRIPTION_MISSING c.md`. More tests: bundle in a subdirectory `kb/` of the repo; bundle absent at the base (all findings new); `--base nope` → `ERROR E_BASE_REF nope: is not a commit`, exit 2; a non-git directory → `E_BASE_REF`, exit 2; `--gate --base` exits 0 when the only new finding is ungated; an orphan branch with no merge base prints the note.

### WI-9 `legacy-shims` — `scripts/validate.py` and `scripts/diff_lint.py` as shims (FR-7)
Files: `scripts/validate.py`, `scripts/diff_lint.py`, `tests/test_sections.py`.
Steps: D19. `scripts/validate.py` imports `ERROR`, `LINT`, `Finding` from `okf.findings`, defines `LEGACY_LINT_CODES`, `validate_bundle(bundle_root)` (sorted union), `exit_code` (unchanged), `main` (unchanged arguments and output, plus the stderr note `note - validate.py is deprecated; use okf.py validate and okf.py lint (removed in v0.3)`). `scripts/diff_lint.py` keeps its body and adds `note - diff_lint.py is deprecated; use okf.py lint --base <ref> (removed in v0.3)` on stderr. Delete `test_vendored_scripts_match` and its comment block at `tests/test_sections.py:239-246`, leaving one comment: `# templates/repo/.okf/scripts holds v0.1 single-file copies; OKF-4 vendors the okf package there.` Unchanged and still passing: `tests/test_legacy_validate.py`, `tests/test_validate_sections.py`, `tests/test_reindex.py::test_template_index_has_no_github_line_and_validates`.

### WI-10 `ci-template` — replace `conformance.yml` with `okf.yml` (FR-8)
Files: `templates/repo/.github/workflows/okf.yml` (new), `templates/repo/.github/workflows/conformance.yml` (delete), `tests/test_templates.py`.
Steps: §5.7. In `tests/test_templates.py`: retarget `test_template_validates_strict` to run `okf.py validate --bundle <scaffold>` (exit 0) and `okf.py lint --bundle <scaffold> --gate` (exit 0), renamed `test_template_validates_and_lints`; replace `test_template_workflow_runs_conformance_commands` with `test_template_workflow_runs_okf_commands` (no `conformance.yml`; checkout `fetch-depth` is `0`; the `on` mapping has `pull_request` and `push`; run steps contain the exact validate and lint lines; the lint step's `if` is `github.event_name == 'pull_request'`); add `test_template_workflow_commands_pass_with_vendored_package`: copy `scripts/okf.py` and `scripts/okf/` (ignoring `__pycache__`) into the scaffold's `.okf/scripts/`, `git init` and commit the scaffold with the `git_run` fixture from `tests/conftest.py` (WI-8), then run every workflow `run` line that names `.okf/scripts/okf.py` with `cwd=` the scaffold, `python3` replaced by `sys.executable`, and `"origin/${{ github.base_ref }}"` replaced by `HEAD`; each exits 0.

### WI-11 `vendor-spec-v02` — vendor OKF v0.2 `SPEC.md` at a pinned SHA (FR-9)
Files: `references/spec.md`, `NOTICE`, `tests/test_docs_contract.py`.
Steps: replace the whole file with the §5.8 header plus the fetched bytes. `NOTICE` lines 6-9 name `https://github.com/GoogleCloudPlatform/open-knowledge-format/blob/0b87c52c6ef999286c745e19998fdfcd03d5dbee/SPEC.md` and "the GoogleCloudPlatform/open-knowledge-format contributors". In `tests/test_docs_contract.py`: row at line 24 uses `0b87c52c6ef999286c745e19998fdfcd03d5dbee`; add row `('references/spec.md', r'^\*\*Version 0\.2\*\*$', 'spec is OKF v0.2')`; add `test_vendored_spec_matches_upstream_hash` (read the file with `read_bytes()`, split on `b"<!-- BEGIN VENDORED SPEC.md -->\n"`, SHA-256 of the second part equals the header's recorded hash and `26aa5da029278939f914e578107242d9607d4f2dc5fe153272b82f9ed1030101`; never use `read_text`, which can change newlines); add a `NOTICE` row for the new URL.

### WI-12 `conformance-doc` — rewrite `references/conformance.md` from the registries (FR-10)
Files: `references/conformance.md`, `tests/test_docs_contract.py`.
Steps: sections in order: intro (validate = v0.2 §11 only; lint = house checks; both deterministic); `## okf.py validate` (exit codes 0/2, code table `| Code | Meaning |` with the eight codes, each row's meaning = `CODES` value, plus the exact rules of D9-D12 in prose); `## okf.py lint` (exit codes per D8, code table `| Code | Meaning | Gated by default |`, the D14-D16 rules); `## Gates and config` (`lint.gate`, `lint.oversized_tokens`, the default gate, an example `.okf/config.yml`); `## New findings only: --base` (D17 in prose); `## Command errors` (table of the three `COMMAND_CODES`); `## Deprecated scripts` (D19; renamed codes in plain words without backticks: L_BROKEN_LINK is now L_LINK_TARGET_MISSING, E_RESERVED_FRONTMATTER is now E_INDEX_FRONTMATTER or E_LOG_STRUCTURE). The test covers the codes that `okf.py validate` and `okf.py lint` emit; `E_LOG_ARGS` (`okf.py log`) and the publish `P_*` codes are outside it. Test `test_conformance_doc_lists_exactly_emitted_codes`: documented = every match of `^\| \`([EL]_[A-Z0-9_]+)\` \|` (multiline); assert documented == `set(okf.validate.CODES) | set(okf.lint.CODES) | set(okf.findings.COMMAND_CODES)`; and a source scan of `scripts/okf/{findings,validate,lint,gitbase,walk,cli}.py` and `scripts/okf/commands/{validate,lint}.py` for `["']([EL]_[A-Z][A-Z0-9_]*)["']` whose matches are all in that union.

### WI-13 `docs-readme-skill-usage` — "Validate vs lint" and the command docs (FR-11) — documentation work item, part 1
Files: `README.md`, `SKILL.md`, `docs/USAGE.md`, `tests/test_docs_contract.py`.
Steps:
- `README.md`: new `## Validate vs lint` section after `## Command-line interface`: `okf.py validate` checks only OKF v0.2 conformance and exits 0 or 2; `okf.py lint` runs house checks, which are advisory; broken links are lint findings (`L_LINK_TARGET_MISSING`) because the spec allows not-yet-written knowledge; `lint --gate` fails only on `lint.gate` codes (default: the section ID and inbound codes); `lint --base origin/main` reports only new findings; bundle CI (`.github/workflows/okf.yml`) runs both; a three-line `.okf/config.yml` example; link to `references/conformance.md`. Command table rows: the cell `` `/okf validate` `` → "Check OKF v0.2 conformance (exit 0 or 2)."; the cell stays exactly `` `/okf lint` `` (`test_readme_command_table_matches_skill` removes README lines containing `` `/okf lint` `` to prove drift detection) → "Run deterministic house checks (`--gate`, `--base <ref>`), then the optional semantic patrol." Quickstart step 5 (lines 65-69) shows `/okf validate` and `/okf lint --gate`. Add `python3 scripts/okf.py validate` and `python3 scripts/okf.py lint --gate` lines to the CLI code block; the shim sentence becomes "`scripts/reindex.py`, `scripts/publish.py`, `scripts/okf_common.py`, `scripts/validate.py` and `scripts/diff_lint.py` still work as before. They are kept as shims until v0.3."
- `SKILL.md`: the same two table rows (lines 36-37; the command cells must equal README's); line 80 names `.github/workflows/okf.yml`; replace the `## \`/okf validate [--strict]\`` section (lines 166-174) with `## \`/okf validate\`` (exit 0/2, v0.2 §11 only, `references/conformance.md`) and the `## \`/okf lint\`` section (lines 176-182) with the deterministic pass first (`python3 scripts/okf.py lint [--gate] [--base <ref>]`, advisory unless gated) and then the existing semantic-patrol bullets unchanged (keep "writes nothing without explicit confirmation" and the `references/lint-prompt.md` line).
- `docs/USAGE.md`: same changes to the `/okf validate` and `/okf lint` sections (lines 118-140).
- `tests/test_docs_contract.py`: rows for `^## Validate vs lint$`, `okf\.py validate` and `okf\.py lint --gate` in README, and `\.github/workflows/okf\.yml` in SKILL.md.

### WI-14 `docs-sections-workflow` — sections, workflow and lint-prompt references (FR-11) — documentation work item, part 2
Files: `references/sections.md`, `references/workflow.md`, `references/lint-prompt.md`, `tests/test_docs_contract.py`.
Steps: `references/sections.md` lines 5, 21, 23, 51, 97, 111 name `okf.py lint` instead of `validate.py`; line 97 says the four codes are lint codes that `okf.py lint --gate` fails on by default (`lint.gate` can change that), and that OKF v0.2 §11 does not cover them. Line 5 says older bundles need the vendored scripts refreshed (OKF-4's `upgrade-bundle`). `references/workflow.md` line 29: `CI: .github/workflows/okf.yml runs okf.py validate and, on pull requests, okf.py lint --gate --base origin/<base branch>.`; line 35: `Run okf.py validate and okf.py lint --gate in CI.`; line 57: `Run okf.py validate and okf.py lint --gate.` `references/lint-prompt.md` line 3 ends "…never blocks merges, and never replaces `okf.py validate` or `okf.py lint`." (keep "never blocks merges", a contract row). Update the contract row at `tests/test_docs_contract.py:84` to `okf\.py lint --gate --base`.

---

## 7. Acceptance criteria (issue-level, mechanically checkable)

1. `tests/test_validate.py` and `tests/test_lint.py` each have a `CASES` table whose keys equal their registry, with one positive and one negative test per code (issue: "a pytest per code, both positive and negative").
2. A bundle with a broken link: `okf.py validate` exits 0 and `okf.py lint --gate` exits 0 with no `.okf/config.yml` (`tests/test_lint.py`).
3. `log.md` with `## 29-09-2026` makes `okf.py validate` exit 2 with `E_LOG_STRUCTURE` (`tests/test_validate.py`).
4. On the two-commit repo, `okf.py lint --base HEAD~1` prints only the `L_LINK_TARGET_MISSING a.md` line (`tests/test_lint_base.py`).
5. `test_conformance_doc_lists_exactly_emitted_codes` passes.
6. `references/spec.md` body SHA-256 equals `26aa5da0…1030101`, and its header names `0b87c52c6ef999286c745e19998fdfcd03d5dbee`.
7. `templates/repo/.github/workflows/conformance.yml` is gone; `okf.yml` has `fetch-depth: 0` and the two `okf.py` commands, which pass on the scaffold with the package copied in.
8. `README.md` has `## Validate vs lint`; `docs/CLI.md` documents `validate` and `lint` (generated; `tests/test_cli_docs.py`).
9. `bash scripts/selftest.sh` exits 0 on Python 3.10 and 3.12; `tests/test_imports.py` passes.

---

## 8. Non-goals

- OKF v0.3 (relaxed conformance, root index metadata keys, `superseded_by`). The skill targets v0.2 until a new issue says otherwise.
- `L_SOURCE_*`, `L_QUOTE_NOT_IN_SOURCE`, `L_UNSOURCED` (OKF-5); `L_STALE`, `L_EVIDENCE_CHANGED`, `L_CONTESTED`, `L_DRAFT_AGE` (OKF-6); `L_COVERAGE_QUIET`; the semantic lint pass (OKF-7).
- Vendoring the okf package into `templates/repo/.okf/scripts/`, template `.okf/config.yml`, `.okf/VERSION`, `upgrade-bundle`, and the "VERSION is older" warning (OKF-4).
- Rewriting SKILL.md workflow prose that says `validate.py --strict` (OKF-9), and deleting the shims (v0.3).
- Flagging a missing `index.md`, an index without markers, or non-bullet lines in `log.md`.
- Fixing the out-of-order `log.md` in `myn-knowledge` or any bundle outside this repo.
- `templates/repo/README.md` and `templates/repo/.okf/README` (OKF-4); `references/conversion.md:14` and `references/overdeck.md:66` (OKF-9 host notes; the shim keeps them working).
- Changing `scripts/okf/walk.py`, `scripts/okf/reindex.py`, `scripts/okf/config.py` or `scripts/okf/sections.py` behaviour.
- Any Overdeck change.

---

## 9. Repo rules restated for the executor

- Python 3.10 floor: no `datetime.fromisoformat` on `Z`, no `tomllib`, no `datetime.UTC`, no `typing.Self`, no `tarfile` `filter=`; `str.removeprefix` is fine (3.9+).
- Runtime imports: stdlib and `yaml` only; never import Overdeck code.
- Package-internal imports are absolute (`from okf.findings import Finding`).
- Every new file has a module docstring and `from __future__ import annotations`; records are frozen dataclasses.
- Tests copy fixtures to `tmp_path`; never write into `tests/fixtures/`. No sleeps and no network.
- Help and description strings contain no `%`. After any parser change, regenerate `docs/CLI.md` in the same commit.
- No `git stash`; no `git checkout` of other branches in the workspace; never `git add -A`.
- Push over SSH if HTTPS is refused: `git push git@github.com:eltmon/okf.git HEAD:feature/okf-2`. The new workflow is under `templates/`, not the repo's own `.github/workflows/`, so HTTPS should work; SSH is the fallback.

---

## 10. Planning Q&A

Planning ran with `pan plan --auto`, so no questions were asked. Every decision a normal session would have asked about is in §3 and in `plan.autoDecisions`.
