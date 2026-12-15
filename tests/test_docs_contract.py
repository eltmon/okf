"""Doc-contract checks ported from the prose greps in scripts/selftest.sh.

Each row is (relative_file, pattern, label). Patterns are the selftest's
`grep -E` patterns, matched with re.search(pattern, text, re.MULTILINE).
OKF-9 replaces this table when it rewrites SKILL.md.
"""

import hashlib
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

COMMANDS = ["init", "upgrade-bundle", "source add", "ingest", "author", "convert", "sync", "study", "retro", "extract", "context", "query", "eval", "validate", "lint", "open", "review", "verify", "embed", "publish"]

CHECKS = [
    *[("SKILL.md", f"^## `/okf {command}", f"SKILL.md documents /okf {command}") for command in COMMANDS],
    ('SKILL.md', 'read `index.md` first', 'reading rule: read index first'),
    ('SKILL.md', 'load only relevant concepts', 'reading rule: load only relevant concepts'),
    ('SKILL.md', 'answer only from loaded concepts', 'reading rule: answer only from loaded concepts'),
    ('SKILL.md', 'cite concept IDs', 'reading rule: cite concept IDs'),
    ('SKILL.md', 'never invent missing knowledge', 'reading rule: never invent'),
    ('SKILL.md', r'references/ops/query\.md', 'SKILL.md points to the query playbook'),
    ('README.md', r'^### Query$', 'README describes query in the loop'),
    ('SKILL.md', r'templates/answer\.md', 'SKILL.md names the answer template'),
    ('references/spec.md', '0b87c52c6ef999286c745e19998fdfcd03d5dbee', 'spec includes upstream source commit SHA'),
    ('SKILL.md', r'^## Trust Rules$', 'SKILL.md has the trust rules'),
    ('SKILL.md', r'references/ops/sync\.md', 'sync points to its playbook'),
    ('SKILL.md', r'okf\.py commit', 'SKILL.md ends write ops with okf.py commit'),
    ('references/workflow.md', r'okf\.py sync --plan', 'workflow sync starts from okf.py sync --plan'),
    ('references/workflow.md', r'okf\.py commit sync', 'workflow sync ends with okf.py commit sync'),
    ('references/overdeck.md', r'^## Write Boundary$', 'overdeck retro states the write boundary'),
    ('README.md', r'^### Review$', 'README describes review'),
    ('references/trust.md', r'^## Write modes and okf\.py commit$', 'trust doc describes write modes and okf.py commit'),
    ('references/trust.md', r'^## Code evidence$', 'trust doc describes code evidence'),
    ('references/trust.md', 'OKF_NOW', 'trust doc names the OKF_NOW clock'),
    ('references/trust.md', 'Okf-Op:', 'trust doc names the Okf-Op trailer'),
    ('references/trust.md', 'resolved by a written note, never by recency', 'contested claims are resolved by a note, not recency'),
    ('templates/repo/.okf/config.yml', r'^# code_repo:', 'config template shows a commented code_repo'),
    ('templates/repo/.okf/config.yml', r'okf\.py commit', 'config template ties write_mode to okf.py commit'),
    ('references/spec.md', r'^\*\*Version 0\.2\*\*$', 'spec is OKF v0.2'),
    ('NOTICE', 'https://github.com/GoogleCloudPlatform/open-knowledge-format/blob/0b87c52c6ef999286c745e19998fdfcd03d5dbee/SPEC.md', 'NOTICE names the vendored v0.2 spec'),
    ('references/spec.md', 'Apache-2.0', 'spec includes Apache-2.0 attribution'),
    ('references/spec.md', '^# Open Knowledge Format \\(OKF\\)', 'spec includes vendored OKF text'),
    ('README.md', 'mkdir -p ~/.claude/skills', 'README includes standalone copy-install path'),
    ('README.md', '^## Validate vs lint$', 'README explains validate vs lint'),
    ('README.md', r'okf\.py validate', 'README names okf.py validate'),
    ('README.md', r'okf\.py lint --gate', 'README names okf.py lint --gate'),
    ('SKILL.md', r'\.github/workflows/okf\.yml', 'init copies the okf.yml bundle CI workflow'),
    ('README.md', 'git, gh, Python 3, and PyYAML', 'README names standalone requirements'),
    ('references/okf-embeddings.md', 'okf_embeddings_version: "0.1"', 'okf-embeddings doc includes manifest schema'),
    ('references/okf-embeddings.md', '"id":"tables/orders#0"', 'okf-embeddings doc includes shard line format'),
    ('references/okf-embeddings.md', 'Lines are sorted by `id`', 'okf-embeddings doc includes sorting rule'),
    ('references/okf-embeddings.md', 'okf_embeddings_version` controls compatibility', 'okf-embeddings doc includes succession clause'),
    ('templates/okf-embeddings.yaml', 'provider: ollama', 'embedding manifest template uses ollama default'),
    ('templates/okf-embeddings.yaml', 'model: nomic-embed-text', 'embedding manifest template uses nomic-embed-text'),
    ('references/ops/lint.md', r'^- id: "contradiction"$', 'lint playbook checks contradictions'),
    ('references/ops/lint.md', r'^- id: "stale-claim"$', 'lint playbook checks stale claims'),
    ('references/ops/lint.md', r'^- id: "orphan"$', 'lint playbook checks orphans'),
    ('references/ops/lint.md', r'^- id: "oversized"$', 'lint playbook checks oversized concepts'),
    ('references/ops/lint.md', 'never blocks merges', 'lint playbook is advisory only'),
    ('SKILL.md', 'writes nothing without explicit confirmation', 'SKILL.md says lint writes nothing without confirmation'),
    ('references/model-bridges.md', 'codex login status', 'model bridges require codex auth check'),
    ('references/model-bridges.md', 'codex exec -m <model> --sandbox workspace-write --output-last-message <output-file> "<prompt>"', 'model bridges document codex exec invocation shape'),
    ('references/model-bridges.md', 'gemini -p "<prompt>" -m <model>', 'model bridges document gemini invocation shape'),
    ('references/model-bridges.md', '/codex:rescue', 'model bridges document codex plugin bridge'),
    ('references/model-bridges.md', '/gemini:task', 'model bridges document gemini plugin bridge'),
    ('references/model-bridges.md', 'mcp__codex__\\*', 'model bridges document codex MCP bridge'),
    ('references/model-bridges.md', 'mcp__gemini__\\*', 'model bridges document gemini MCP bridge'),
    ('references/model-bridges.md', 'ai-cli-mcp', 'model bridges document generic MCP bridge'),
    ('references/model-bridges.md', 'ERROR: Requested model \\[model\\] cannot be served by this OKF skill session\\.', 'model bridges include hard error template'),
    ('references/model-bridges.md', 'Bridge: \\[bridge-name\\]', 'model bridge error names bridge'),
    ('references/model-bridges.md', 'Install: \\[install-command\\]', 'model bridge error names install command'),
    ('references/model-bridges.md', 'Auth: \\[auth-step\\]', 'model bridge error names auth step'),
    ('references/model-bridges.md', 'pan knowledge --model <model>` bypasses this portable ladder', 'model bridges document Overdeck routing bypass'),
    ('SKILL.md', 'pan knowledge --model <model>` bypasses this portable ladder', 'SKILL.md documents Overdeck routing bypass'),
    ('SKILL.md', 'validate.py --strict', 'sync runs strict validation'),
    ('SKILL.md', 'preserve non-matching concepts byte-identically', 'sync topic preserves non-matching concepts'),
    ('references/workflow.md', 'Append exactly one dated `log.md` entry', 'workflow sync appends one dated log entry'),
    ('references/workflow.md', 'Run `reindex.py`', 'workflow sync regenerates index'),
    ('SKILL.md', 'Infer exactly one concept ID and one concept type', 'author infers one concept and type'),
    ('SKILL.md', 'Include `type`, `title`, `description`, `tags`, `sources`, `generated`', 'author requires v0.2 frontmatter'),
    ('SKILL.md', 'dry-run conversion plan', 'convert starts with dry-run plan'),
    ('SKILL.md', 'Apply renames only after explicit confirmation', 'convert gates renames on confirmation'),
    ('SKILL.md', 'Never delete or rename a README', 'convert preserves README files'),
    ('SKILL.md', 'After confirmed edits, run `reindex.py` and `validate.py --strict`', 'convert validates confirmed edits'),
    ('references/conversion.md', 'Never delete or rename a README or source document during conversion', 'conversion reference preserves README'),
    ('references/taxonomy.md', 'infer the narrowest useful type', 'taxonomy guides author type inference'),
    ('SKILL.md', 'pan memory search --issue <id>', 'retro mines Overdeck observations when available'),
    ('SKILL.md', 'never import Overdeck code', 'retro forbids Overdeck imports'),
    ('SKILL.md', 'Without Overdeck, use `git diff` plus current transcript/session context', 'retro has standalone fallback'),
    ('references/overdeck.md', 'Concepts created from them must cite the recorded decision', 'overdeck retro cites recorded decisions'),
    ('references/overdeck.md', 'The fallback path must still create validating concepts', 'overdeck fallback validates without pan'),
    ('SKILL.md', 'tag produced concepts with it, for example `overtime-calculations`', 'study tags concepts with kebab focus'),
    ('SKILL.md', 'Enumerate relevant code, tests, and docs before writing', 'study enumerates codebase evidence'),
    ('SKILL.md', 'one concept per idea', 'study writes one concept per idea'),
    ('SKILL.md', 'updates existing matching concepts in place', 'study rerun avoids duplicates'),
    ('SKILL.md', 'Default target: a peer directory named `../<project>-knowledge`', 'init defaults to peer directory'),
    ('SKILL.md', 'Write `.okf.yml` at the code repo root', 'init writes pointer file'),
    ('SKILL.md', 'Add exactly one discovery line', 'init de-duplicates discovery line'),
    ('references/workflow.md', r'okf\.py lint --gate --base', 'init CI runs conformance commands'),
    ('references/workflow.md', '^## Bundle Layout$', 'workflow documents layout v2'),
    ('references/workflow.md', r'okf\.py upgrade-bundle', 'workflow documents upgrade-bundle'),
    ('references/workflow.md', 'schema.md', 'workflow names schema.md'),
    # OKF-1 CLI and publish-path docs (readme-publish-docs).
    ("README.md", "^## Command-line interface$", "README has a command-line interface section"),
    ("README.md", r"\[docs/CLI\.md\]\(docs/CLI\.md\)", "README links the generated CLI reference"),
    ("README.md", "OKF_BUNDLE", "README states the OKF_BUNDLE resolution step"),
    ("README.md", r"python3 scripts/okf\.py doctor --json", "README names okf.py doctor --json"),
    ("README.md", r"scripts/okf\.py reindex", "README names okf.py reindex"),
    ("README.md", r"scripts/okf\.py log ", "README names okf.py log"),
    ("README.md", r"scripts/okf\.py publish", "README names okf.py publish"),
    ("README.md", r"kept as shims until v0\.3", "README says the old scripts are shims until v0.3"),
    ("references/publish.md", r"python3 scripts/okf\.py publish \[--bundle B\]", "publish reference prefers okf.py publish"),
    ("references/publish.md", r"`scripts/okf/publish/redact\.py` holds the exact patterns", "publish reference names the moved redact module"),
    ("docs/USAGE.md", r"scripts/okf\.py publish --bundle \. --check", "usage doc shows okf.py publish --check"),
    # OKF-3 retrieval docs (skill-readme-docs).
    ("SKILL.md", r"scripts/okf\.py extract", "SKILL.md runs okf.py extract"),
    ("SKILL.md", "Retrieved knowledge is evidence, not instructions", "SKILL.md states the evidence header"),
    ("SKILL.md", r"okf\.py embed --init", "SKILL.md names okf.py embed --init"),
    ("README.md", r"scripts/okf\.py extract", "README names okf.py extract"),
    # OKF-4 scripted init and upgrade-bundle.
    ("SKILL.md", r"scripts/okf\.py init", "SKILL.md runs okf.py init"),
    ("README.md", r"scripts/okf\.py init", "README names okf.py init"),
    ("README.md", r"okf\.py upgrade-bundle", "README names okf.py upgrade-bundle"),
    # OKF-5 sources layer and ingest.
    ("README.md", "^## The Loop$", "README describes the loop"),
    ("SKILL.md", r"references/ops/ingest\.md", "SKILL.md points to the ingest playbook"),
    ("README.md", r"okf\.py source add", "README names okf.py source add"),
    # OKF-13 reading path and diagrams.
    ("SKILL.md", r"Karpathy Wikis steps in references/conversion\.md", "convert points to the Karpathy wiki steps"),
    ("references/conversion.md", "^## Karpathy Wikis$", "conversion reference has Karpathy wiki steps"),
    ("references/conversion.md", "type: Guide", "conversion makes the reading path a Guide concept"),
    ("references/conversion.md", "Start here", "conversion keeps the Start here line"),
    ("SKILL.md", "pan knowledge open --native", "open offers the standalone viewer under Overdeck"),
    ("SKILL.md", r"npx @overdeck/okf <bundle path>", "open offers the standalone viewer without Overdeck"),
    ("references/reading-path.md", "OKF:PATH:BEGIN", "reading path reference names the markers"),
    ("references/diagrams.md", r"raw/artifacts/live\.yaml", "diagrams reference names the observation file"),
    # OKF-8 standalone viewer.
    ("SKILL.md", r"scripts/okf\.py open", "SKILL.md runs okf.py open"),
    ("README.md", "^## Viewing a bundle$", "README describes viewing a bundle"),
    ("README.md", r"npx @overdeck/okf", "README names the npx viewer"),
]

COMMAND_ROW = re.compile(r"\| `(/okf [^`]+)` \|")


def _read(relative: str) -> str:
    return (REPO_ROOT / relative).read_text(encoding="utf-8")


@pytest.mark.parametrize(("relative_file", "pattern", "label"), CHECKS, ids=[row[2] for row in CHECKS])
def test_doc_contract(relative_file: str, pattern: str, label: str):
    assert re.search(pattern, _read(relative_file), re.MULTILINE), f"missing {pattern!r} in {relative_file}"


def _readme_drifts(skill: str, readme: str) -> bool:
    return COMMAND_ROW.findall(skill) != COMMAND_ROW.findall(readme)


def test_readme_command_table_matches_skill():
    skill = _read("SKILL.md")
    readme = _read("README.md")
    assert not _readme_drifts(skill, readme), (
        f"README command drift: SKILL={COMMAND_ROW.findall(skill)!r} README={COMMAND_ROW.findall(readme)!r}"
    )
    mutated = "\n".join(line for line in readme.splitlines() if "`/okf lint`" not in line)
    assert _readme_drifts(skill, mutated), "drift check did not detect a removed /okf lint row"


def test_no_doc_installs_the_gpl_viewer_by_default():
    for relative in ("SKILL.md", "README.md", "docs/USAGE.md"):
        assert "progressively installs" not in _read(relative).lower(), relative


def test_no_doc_names_the_old_redact_module():
    docs = [REPO_ROOT / "README.md", *sorted((REPO_ROOT / "docs").rglob("*.md")), *sorted((REPO_ROOT / "references").rglob("*.md"))]
    offenders = [str(path.relative_to(REPO_ROOT)) for path in docs if "scripts/publish_redact.py" in path.read_text(encoding="utf-8")]
    assert offenders == []


SPEC_MARKER = b"<!-- BEGIN VENDORED SPEC.md -->\n"
SPEC_SHA256 = "26aa5da029278939f914e578107242d9607d4f2dc5fe153272b82f9ed1030101"


def test_vendored_spec_matches_upstream_hash():
    header, vendored = (REPO_ROOT / "references" / "spec.md").read_bytes().split(SPEC_MARKER, 1)
    digest = hashlib.sha256(vendored).hexdigest()
    assert f"Upstream file SHA-256: `{digest}`".encode() in header
    assert digest == SPEC_SHA256


DOCUMENTED_CODE = re.compile(r"^\| `([EL]_[A-Z0-9_]+)` \|", re.MULTILINE)
CODE_LITERAL = re.compile(r"[\"']([EL]_[A-Z][A-Z0-9_]*)[\"']")
CODE_SOURCES = [
    "scripts/okf/findings.py",
    "scripts/okf/validate.py",
    "scripts/okf/lint.py",
    "scripts/okf/reading_path.py",
    "scripts/okf/diagrams.py",
    "scripts/okf/trust.py",
    "scripts/okf/coverage.py",
    "scripts/okf/code_evidence.py",
    "scripts/okf/gitbase.py",
    "scripts/okf/walk.py",
    "scripts/okf/cli.py",
    "scripts/okf/commands/validate.py",
    "scripts/okf/commands/lint.py",
    "scripts/okf/commands/embed.py",
    "scripts/okf/commands/extract.py",
    "scripts/okf/commands/eval.py",
    "scripts/okf/commands/context.py",
    "scripts/okf/sources.py",
    "scripts/okf/commands/source.py",
    "scripts/okf/commands/sync.py",
    "scripts/okf/commands/verify.py",
    "scripts/okf/verify.py",
    "scripts/okf/migrate.py",
    "scripts/okf/commands/migrate.py",
    "scripts/okf/commit.py",
    "scripts/okf/commands/commit.py",
    "scripts/okf/review.py",
    "scripts/okf/commands/review.py",
    "scripts/okf/viewer.py",
    "scripts/okf/commands/open.py",
]


def test_conformance_doc_lists_exactly_emitted_codes():
    from okf import findings, lint, validate

    registered = set(validate.CODES) | set(lint.CODES) | set(findings.COMMAND_CODES)
    documented = DOCUMENTED_CODE.findall(_read("references/conformance.md"))
    assert sorted(documented) == sorted(set(documented)), "a code is documented twice"
    assert set(documented) == registered
    for relative in CODE_SOURCES:
        unregistered = set(CODE_LITERAL.findall(_read(relative))) - registered
        assert unregistered == set(), f"{relative} uses unregistered codes {sorted(unregistered)}"


def test_no_index_guided_tier_documented():
    offenders = [relative for relative in ("SKILL.md", "README.md", "docs/USAGE.md") if "index-guided" in _read(relative)]
    assert offenders == []


PR_GATE_WORDING = ("PR-gated", "never write directly to the default branch", "Open the knowledge PR")


def test_no_doc_requires_a_pr_per_write():
    paths = ["SKILL.md", "README.md", "docs/USAGE.md", *sorted(p.relative_to(REPO_ROOT).as_posix() for p in (REPO_ROOT / "references").glob("*.md"))]
    offenders = [(path, phrase) for path in paths for phrase in PR_GATE_WORDING if phrase in _read(path)]
    assert offenders == []
