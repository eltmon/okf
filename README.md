# OKF Skill

`/okf` maintains a project knowledge wiki in Open Knowledge Format (OKF): Markdown concepts with YAML frontmatter, deterministic validation, and optional shareable embedding shards.

## Requirements

- git
- gh
- Python 3
- PyYAML

Embedding commands also need Ollama or an API key for the selected provider.

## Install

[eltmon/okf](https://github.com/eltmon/okf) is the canonical home of this skill. Releases are git tags named `vX.Y.Z`.

**With Overdeck.** Overdeck vendors one release tag (recorded in its `sync-sources/skills/okf/.okf-skill-version`), and `pan sync` installs it into `~/.claude/skills/okf` (Claude Code) and `~/.agents/skills/okf` (Codex, Pi). Do not edit those copies: `pan sync` replaces local edits, and `pan doctor` warns when an installed copy's version differs from the vendored one. Change the skill here, tag a release, and re-vendor it in Overdeck.

**Standalone Claude Code.** Clone the repo and symlink it so `git pull` updates it in place:

```bash
git clone https://github.com/eltmon/okf.git ~/Projects/okf
mkdir -p ~/.claude/skills
ln -s ~/Projects/okf ~/.claude/skills/okf
```

**Standalone Codex or Pi.** Both read the shared Agent Skills directory:

```bash
mkdir -p ~/.agents/skills
ln -s ~/Projects/okf ~/.agents/skills/okf
```

To pin a release, run `git -C ~/Projects/okf checkout vX.Y.Z`. If you also run Overdeck on the same machine, skip the symlinks and let `pan sync` manage the copies.

The skill remains portable. Its core scripts do not import Overdeck and require only git, gh, Python 3, and PyYAML for non-embedding workflows.

## 5-Minute Quickstart

1. Create or connect a bundle:

   ```bash
   /okf init
   python3 scripts/okf.py init    # the same, from the code repository
   ```

   It creates `../<project>-knowledge` with `schema.md`, `references/`, `answers/` and vendored `.okf/scripts/`, writes `.okf.yml` and one discovery line in `AGENTS.md` (or `CLAUDE.md`), and is safe to re-run.

2. Document the area you are about to change:

   ```bash
   /okf study "overtime calculations"
   ```

3. Pull focused prompt context before implementation:

   ```bash
   /okf extract "overtime calculations" --budget 1200
   ```

4. After implementation, capture what the session learned:

   ```bash
   /okf retro
   ```

5. Check conformance and run the gated house checks before committing with `okf.py commit`:

   ```bash
   /okf validate
   /okf lint --gate
   ```

## Commands

| Command | Summary |
| --- | --- |
| `/okf init` | Create or connect the knowledge bundle and pointer file (`okf.py init`). |
| `/okf upgrade-bundle` | Refresh a bundle's vendored okf scripts and `.okf/VERSION`. |
| `/okf source add <url\|file\|->` | Capture a source verbatim into `references/` with its outcome (`okf.py source add`). |
| `/okf ingest <source…> [--batch]` | Capture sources, then compile the wiki pages they touch (Karpathy ingest). |
| `/okf open [--viewer ok] [--no-install] [--no-browser]` | Open the bundle in a local viewer: Overdeck's read-only viewer by default, the OpenKnowledge editor only with `--viewer ok`. |
| `/okf author "<topic>"` | Write or update one concept for one idea. |
| `/okf convert <path>` | Convert existing docs into OKF without destructive edits. |
| `/okf sync [--topic "<focus>"]` | Rewrite the concepts whose cited code or sources changed. |
| `/okf study "<focus>"` | Pre-feature pass that documents current behavior. |
| `/okf retro` | Post-implementation pass that captures rediscovered knowledge. |
| `/okf extract "<query>" [--budget <tokens>]` | Return ranked concepts as cited evidence within a token budget. |
| `/okf context [--budget <tokens>]` | Print a budgeted bundle digest for automatic agent context. |
| `/okf query "<question>" [--file]` | Answer from the wiki with concept citations; `--file` files the answer back into `answers/`. |
| `/okf eval` | Measure retrieval recall@k on golden questions from `.okf/config.yml`. |
| `/okf validate` | Check OKF v0.2 conformance (exit 0 or 2). |
| `/okf lint` | Run deterministic house checks (`--gate`, `--base <ref>`), then the optional semantic patrol. |
| `/okf review` | List what awaits a person: drafts, contested, stale, failed sources, changed evidence. |
| `/okf verify <concept…> --by human:<id>` | Record a person's review of pages; only a person runs it. |
| `/okf embed [--profile <name>] [--init]` | Opt in to embeddings and update the shareable shards. |
| `/okf publish --out <dir> [--check]` | Build a public static site from public concepts, with redaction. |

## Command-line interface

The scripts behind the commands are also one command-line tool, `scripts/okf.py`. It needs only Python 3.10+ and PyYAML:

```bash
python3 scripts/okf.py init                              # scaffold ../<repo>-knowledge and connect it
python3 scripts/okf.py upgrade-bundle --bundle ../acme-knowledge   # refresh vendored scripts
python3 scripts/okf.py doctor --json                     # bundle facts and available tools
python3 scripts/okf.py source add https://example.com/post   # capture a source verbatim into references/
python3 scripts/okf.py validate                          # OKF v0.2 conformance (exit 0 or 2)
python3 scripts/okf.py lint --gate                       # house checks; fails only on gated codes
python3 scripts/okf.py reindex                           # regenerate index.md listings
python3 scripts/okf.py log ingest "Added the payroll rules"   # dated log.md entry
python3 scripts/okf.py publish --check                   # or: publish --out _site
python3 scripts/okf.py extract "billing retry policy"    # cited evidence within --budget (default 2000)
python3 scripts/okf.py context --budget 1500             # bundle digest for session start
python3 scripts/okf.py eval                              # recall@k on .okf/config.yml eval questions
python3 scripts/okf.py embed --init                      # opt in to embeddings, then: okf.py embed
python3 scripts/okf.py open --no-browser                # read-only viewer: pan, overdeck-okf or npx @overdeck/okf
```

Each command except `init` finds the bundle from `--bundle`, then the `OKF_BUNDLE` environment variable, then the `bundle:` key of the nearest `.okf.yml` (up to the git root), then the current directory. [docs/CLI.md](docs/CLI.md) lists every command and argument; it is generated from the code.

`scripts/reindex.py`, `scripts/publish.py`, `scripts/okf_common.py`, `scripts/validate.py`, `scripts/diff_lint.py`, `scripts/search.py`, `scripts/build_index.py` and `scripts/embed.py` still work as before. They are kept as shims until v0.3.

## Validate vs lint

`okf.py validate` checks only OKF v0.2 conformance: every concept has parseable frontmatter with a non-empty `type`, and `index.md` and `log.md` follow the spec's structure. It exits 0 when the bundle conforms and 2 when it does not.

`okf.py lint` runs house checks: descriptions, link targets, orphans, stale indexes, oversized concepts, section IDs, inbound references, the source checks (captured Sources, footnote quotes, unsourced concepts), the reading path and diagrams. Its findings are advisory. A broken link is a lint finding (`L_LINK_TARGET_MISSING`), not a conformance error, because the spec allows links to knowledge that is not written yet. So a broken link never fails `okf.py validate`.

`okf.py lint --gate` fails (exit 2) only on findings whose code is in `lint.gate` in `.okf/config.yml`. Without that key, the gate is the section ID and inbound reference codes. `okf.py lint --base origin/main` reports only the findings that are new since the merge base, so old problems do not block a pull request. Bundle CI (`.github/workflows/okf.yml`) runs `validate` on every push and pull request, and `lint --gate --base` on pull requests.

```yaml
# .okf/config.yml: also fail the gate on stale indexes
lint:
  gate: [L_INBOUND_INVALID, L_INBOUND_UNRESOLVED, L_SECTION_ID_DUPLICATE, L_SECTION_ID_INVALID, L_INDEX_STALE]
```

[references/conformance.md](references/conformance.md) lists every code, its rule and its default gate.

## The Loop

Knowledge enters the bundle, is compiled into concepts, answers questions, and is checked.

### Ingest

Run `/okf ingest <url|file>`. `okf.py source add` stores the source verbatim in `references/` with its outcome (`ok`, `silent`, `unreadable` or `skipped:<reason>`); a failed capture is recorded, never dropped. The agent then discusses the takeaways with you and rewrites the concepts the source touches, quoting it only with exact words in footnotes. `okf.py lint` checks every quote against the stored text.

### Study, sync and retro

Code is the other raw layer. Run `/okf study "<focus>"` before work to document current behavior, `/okf sync [--topic "<focus>"]` after code or docs change, and `/okf retro` after implementation to file what would have helped. Study cites code as `repo:<path>@<sha>`, so `okf.py lint` reports `L_EVIDENCE_CHANGED` when that file changes and `okf.py sync --plan` lists the concepts to rewrite.

### Query

Run `/okf query "<question>"`. The agent reads `index.md` first, retrieves with `okf.py extract`, and answers with concept IDs; when the wiki has no answer it says so. With `--file`, or when you agree, it files the answer as `answers/<slug>.md` (`type: Answer`, `status: draft`), citing the concepts it used, and logs a `**Query**` entry. Filed answers are searchable, so the wiki grows with every good answer.

### Check

Every pass ends with `okf.py reindex`, a dated `log.md` entry, `okf.py validate`, `okf.py lint` and one commit made by `okf.py commit <op> "<summary>"`. `/okf lint` then runs the semantic pass in `references/ops/lint.md`, which starts from `okf.py lint --json` and reports what no check covers: contradictions, missing pages and cross-references, data gaps, suggested questions and sources, and voice-rule breaks.

### Review

Agents write every page as a draft (`status: draft`, with `generated.by` naming the harness and model). `okf.py review` lists what awaits a person: drafts, contested claims, stale pages, failed sources and changed code evidence. A person reads a page and promotes it with `okf.py verify <concept> --by human:<id>`; agents never run it on their own. `.okf/config.yml` `write_mode` decides where `okf.py commit` puts each write op: `direct` commits on the current branch, `branch` commits on a new `okf/<op>-<date>` branch, and `pr` also pushes it and opens a pull request. `okf.py doctor` warns when `direct` would hit a protected branch. See [references/trust.md](references/trust.md).

## Viewing a bundle

`/okf open` (`python3 scripts/okf.py open`) serves the bundle in Overdeck's read-only viewer on `127.0.0.1` until you press Ctrl-C. It uses the first of `pan knowledge open --native` (when Overdeck is installed and the bundle comes from `.okf.yml`), an installed `overdeck-okf`, or `npx @overdeck/okf <bundle>` (Node.js 22 or newer; npm downloads it on first use, and `--no-install` skips this). Nothing else is installed. `--dry-run` prints which viewer it would start.

The OpenKnowledge editor (`ok`, from `@inkeep/open-knowledge`, GPL-3.0, Node.js 24) runs only when you ask for it with `--viewer ok`. okf copies the bundle to a temporary directory without `.git`, starts `ok` there and deletes the copy when `ok` stops, so edits never reach the bundle.

## Publishing a bundle

`/okf publish` builds a read-only static site from the bundle's public concepts. The site has one page per public concept, an index page per published directory, and a client-side search page. It is plain HTML, CSS, one script and a JSON index, with no server code and no CDN, so any static host works. Deploying the site is outside the skill.

```bash
python3 <okf-skill-dir>/scripts/publish.py --bundle . --check
python3 <okf-skill-dir>/scripts/publish.py --bundle . --out _site
```

**Visibility.** A concept is published only when its frontmatter says `x_visibility: public`, or when it has no `x_visibility` and the root `schema.md` sets `x_visibility_default: public`. Without `schema.md` or that key, every concept is private. Any value other than `public` or `private` stops the run with an error.

```yaml
# schema.md frontmatter
x_visibility_default: public
# a concept that must stay off the site
x_visibility: private
```

A private concept has no page, no index line, no search record and no backlink. A link to it renders as plain text, and the link text stays, so do not put secrets in link text. `log.md`, non-Markdown files and dot-directories are never published.

**Redaction profile.** Before rendering, `publish.py` rewrites every published string with regex rules. Built-in rules always apply unless you disable them: `home-path-unix`, `home-path-windows`, `ipv4`, `github-token`, `openai-style-key`, `aws-access-key`, `slack-token` and `private-key-block`. Add your own rules in `okf-publish.yaml` at the bundle root (start from `templates/okf-publish.yaml`):

```yaml
okf_publish_version: "0.1"
disable_default_rules: []        # for example [ipv4] when version numbers trip it
rules:
  - id: stream-box-host
    pattern: '\bstream-box\.lan\b'
    replace: '[internal-host]'
private_strings:                 # literal, case-insensitive, matches across line breaks
  - Alice Example
```

Use `publish.py --bundle . --check` as the CI gate. It exits 2 when any rule matches text in a public concept or a published index page. It names the rule and the file line, never the matched text, because CI logs of public repos are public. Fix the source text, then rerun. A rule that matches a public concept ID or directory name is always an error, because URLs cannot be redacted.

**Sample Cloudflare Pages setup.** This workflow checks the bundle and deploys `_site` on every push to `main`:

```yaml
name: Publish knowledge site
on:
  push:
    branches: [main]
jobs:
  publish:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      deployments: write
    steps:
      - uses: actions/checkout@v4
      - uses: actions/checkout@v4
        with:
          repository: eltmon/okf
          ref: vX.Y.Z            # a release that includes scripts/publish.py
          path: .okf-skill        # dot-directory: the publisher skips it
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: python3 -m pip install PyYAML
      - run: python3 .okf-skill/scripts/publish.py --bundle . --check
      - run: python3 .okf-skill/scripts/publish.py --bundle . --out _site
      - uses: cloudflare/wrangler-action@v3
        with:
          apiToken: ${{ secrets.CLOUDFLARE_API_TOKEN }}
          accountId: ${{ secrets.CLOUDFLARE_ACCOUNT_ID }}
          command: pages deploy _site --project-name=<your-pages-project>
```

For GitHub Pages, upload `_site` with `actions/upload-pages-artifact` and deploy it with `actions/deploy-pages`; every link is page-relative, so the site works under a project subpath. Search fetches `search-index.json`, so preview the site with `python3 -m http.server --directory _site` rather than opening the files directly. See [references/publish.md](references/publish.md) for the full rules.

## Reading Rules

When using a bundle for answers or prompt context:

1. read `index.md` first.
2. load only relevant concepts.
3. answer only from loaded concepts.
4. cite concept IDs.
5. never invent missing knowledge.
