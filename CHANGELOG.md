# Changelog

Releases are git tags `vX.Y.Z` on `main`.

## v0.2.0 (2026-12-14)

OKF v0.2: one command-line tool, a raw-source layer, drafts that a person promotes, and search that stays fresh.

### Added

- `scripts/okf.py`, one command-line tool for every mechanical step, with `docs/CLI.md` generated from it. Python 3.10+ and PyYAML only.
- The loop: `/okf source add` and `/okf ingest` capture sources verbatim and compile them into pages; `/okf query` answers with citations and files good answers in `answers/`; `/okf lint` adds a semantic pass.
- Trust: pages agents write are `status: draft`; `/okf review` lists what awaits a person and `/okf verify` records their review. `contested`, `stale_after`, coverage topics and `repo:<path>@<sha>` code evidence have lint checks.
- `okf.py commit` with `write_mode: direct`, `branch` or `pr`.
- Scripted `/okf init`, `/okf upgrade-bundle`, `/okf doctor`, `/okf context`, `/okf eval` and `/okf migrate`.
- `/okf open` serves a bundle without Overdeck. `/okf publish` (v0.1.1) is now also `okf.py publish`.
- Section IDs and citeable addresses (`concept-id#section-id`), reading paths and a diagram convention.
- Host notes for Claude Code, Codex, Pi and Overdeck in `references/hosts/`.

### Changed

- The bundle format is OKF v0.2: `generated`, `verified`, `status` and `sources` replace `timestamp` and `# Citations`. v0.1 pages are still read.
- `okf.py validate` checks only OKF v0.2 conformance. House checks, broken links included, moved to `okf.py lint`, which fails a build only with `--gate`.
- `/okf extract` refreshes its index itself, prints page text within the budget, and returns `tier: none` instead of unrelated pages. Embeddings are off by default, and mnemos is used only when configured.
- SKILL.md has only `name` and `description` in its frontmatter. Without `allowed-tools`, Claude Code asks before it runs `okf.py`; `references/hosts/claude-code.md` has the rule that allows it.
- `--model` is a hint. The skill no longer stops when a model is unavailable.

### Removed

- `references/model-bridges.md`, `references/lint-prompt.md`, and `references/overdeck.md` (now `references/hosts/overdeck.md`).
- Lint code `L_BROKEN_LINK` is now `L_LINK_TARGET_MISSING`. `E_RESERVED_FRONTMATTER` is now `E_INDEX_FRONTMATTER` or `E_LOG_STRUCTURE`.

### Deprecated

- `scripts/validate.py`, `reindex.py`, `search.py`, `embed.py`, `build_index.py`, `diff_lint.py`, `publish.py` and `okf_common.py` still work and are removed in v0.3.

### Migrating from v0.1

v0.2 tools read v0.1 bundles, so you can migrate when it suits you. The steps, with commands, are in [README.md](README.md#migrating-from-v01):

1. `okf.py upgrade-bundle`, then `okf.py init --dir <bundle>` to add the files a v0.2 bundle has.
2. Set `code_repo` in `.okf/config.yml` and delete the old `.github/workflows/conformance.yml`.
3. `okf.py migrate --dry-run`, then `okf.py migrate`. `timestamp` becomes `generated.at` in UTC, and `# Citations` becomes `sources` with footnotes.
4. `okf.py reindex`, `validate`, `lint`, and `okf.py commit migrate "<summary>"`.

## v0.1.1 (2026-11-15)

- `/okf publish`: a public static site from a bundle, with per-concept visibility and a redaction check.

## v0.1.0 (2026-09-29)

- First release from `eltmon/okf`: LICENSE, NOTICE, CI and install docs.
