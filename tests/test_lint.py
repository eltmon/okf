"""okf.py lint: deterministic house checks, the gate and lint settings (PRD OKF-2 WI-5..WI-7)."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from okf import lint as okf_lint
from okf.lint import DEFAULT_GATE, DEFAULT_OVERSIZED_TOKENS, LintSettings, lint_bundle, load_lint_settings

# okf.py runs git for L_EVIDENCE_CHANGED; keep it off the developer's git config (NFR-3).
ISOLATED_GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

A = "---\ntype: Note\ndescription: A.\n---\n# A\n\nSee [B](/b.md).\n"
B = "---\ntype: Note\ndescription: B.\n---\n# B\n\nSee [A](/a.md).\n"
INDEX_FRESH = "# Index\n\n<!-- OKF:INDEX:BEGIN -->\n* [a](a.md) - A.\n* [b](b.md) - B.\n<!-- OKF:INDEX:END -->\n"
PATH_A = "---\ntype: Note\ntitle: A\ndescription: A desc.\n---\n# A\n"
PATH_B = "---\ntype: Note\ntitle: B\ndescription: B desc.\n---\n# B\n"
PATH_ORDER_A = "parts:\n  - title: Guide\n    concepts:\n      - wiki/a\n"
PATH_ORDER_AB = "parts:\n  - title: Guide\n    concepts:\n      - wiki/a\n      - wiki/b\n"


def _toc(entries: str) -> str:
    return (
        "---\ntype: Guide\ntitle: Reading path\ndescription: The order to read this bundle in.\n---\n\n"
        "# Reading path\n\n<!-- OKF:PATH:BEGIN -->\n## Guide\n\n" + entries + "<!-- OKF:PATH:END -->\n"
    )


DIAGRAM_SVG = '<svg xmlns="http://www.w3.org/2000/svg"/>'
DIAGRAM_MANIFEST = (
    "version: 1\ndiagrams:\n  - id: demo-01\n    file: diagrams/demo/demo-01.svg\n    status: current\n"
    "    source_slug: demo\n    source_version: v1\n    alt: Demo diagram\n"
)
DIAGRAM_CAPTION = "*Figure: Something. Source: [T](https://example.com), version v1.*\n"
DIAGRAM_PAGE_OK = (
    "---\ntype: Note\ntitle: A\ndescription: A desc.\n---\n# A\n\n"
    "![Demo diagram](assets/diagrams/demo/demo-01.svg)\n" + DIAGRAM_CAPTION
)
DIAGRAM_PAGE_NO_EMBED = "---\ntype: Note\ntitle: A\ndescription: A desc.\n---\n# A\n"
DIAGRAM_PAGE_NO_ALT = (
    "---\ntype: Note\ntitle: A\ndescription: A desc.\n---\n# A\n\n![](assets/diagrams/demo/demo-01.svg)\n" + DIAGRAM_CAPTION
)
DIAGRAM_PAGE_NO_CAPTION = (
    "---\ntype: Note\ntitle: A\ndescription: A desc.\n---\n# A\n\n"
    "![Demo diagram](assets/diagrams/demo/demo-01.svg)\nNo caption here.\n"
)
INBOUND = 'okf_inbound_version: "0.1"\ndocuments:\n  - title: Roadmap deck\n    cites:\n      - {cite}\n'
DUPLICATE_IDS = "---\ntype: Note\ndescription: X.\n---\n# X\n\n## Two layers {#two-layers}\n\n## Again {#two-layers}\n"
BROKEN = "---\ntype: Note\ndescription: A.\n---\n# A\n\nSee [missing](/missing.md).\n"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _source(body: str, sha: str, outcome: str = "ok", reason: str | None = None) -> str:
    """Return a Source file whose captured block holds sha, outcome and an optional reason."""
    reason_line = f"  reason: {reason}\n" if reason is not None else ""
    return (
        "---\ntype: Source\ntitle: S\ndescription: Captured S.\nresource: https://example.com/s.html\n"
        f"captured:\n  sha256: {sha}\n  outcome: {outcome}\n  via: url\n  bytes: {len(body.encode())}\n{reason_line}"
        f"---\n\n{body}"
    )


GOOD_SOURCE = "Good answers can be filed back.\n"
GENERATED = "description: A.\ngenerated: {{by: {by}, at: '2026-12-14T00:00:00Z'}}\n"


def _citing(footnote: str, resource: str = "/references/s.md", label: str = "s") -> str:
    """Return a concept a.md that cites one source entry and ends with the footnote [^<label>]: <footnote>."""
    return (
        f"---\ntype: Note\ndescription: A.\nsources:\n  - id: s\n    resource: {resource}\n---\n"
        f"# A\n\nA claim.[^{label}]\n\n[^{label}]: {footnote}\n"
    )


DRAFT_GENERATED = "generated: {by: claude-code/x, at: '2020-01-01T00:00:00Z'}\nsources: [{resource: https://example.com}]\n"
CONTESTED = (
    "contested:\n  - claim: X is true.\n    sides:\n      - {source: s1, says: yes}\n"
    "      - {source: s2, says: no}\n    noted: 2020-01-01T00:00:00Z\n"
)


COVERAGE_SCHEMA = "---\ntype: Policy\ndescription: S.\n---\n# Schema\n\n## Coverage topics\n\n- billing\n"


EVIDENCE_FILES = {
    "a.md": A.replace("description: A.\n", "description: A.\nsources:\n  - {id: c, resource: 'repo:main.txt@{SHA}'}\n"),
    "b.md": B,
    ".okf/config.yml": "code_repo: code\n",
}


# code -> (positive files: the code is reported, negative files: the code is absent)
CASES: dict[str, tuple[dict[str, str], dict[str, str]]] = {
    "L_DESCRIPTION_MISSING": (
        {"a.md": "---\ntype: Note\ndescription: '  '\n---\n# A\n"},
        {"a.md": A, "b.md": B},
    ),
    "L_LINK_TARGET_MISSING": (
        {"a.md": BROKEN},
        {"a.md": A, "b.md": B},
    ),
    "L_ORPHAN": (
        {"a.md": A, "b.md": B, "c.md": "---\ntype: Note\ndescription: C.\n---\n[A](/a.md)\n"},
        {"a.md": A, "b.md": B},
    ),
    "L_OVERSIZED": (
        {"a.md": A + "x" * 16001, "b.md": B},
        {"a.md": A, "b.md": B},
    ),
    "L_INDEX_STALE": (
        {"a.md": A, "b.md": B, "index.md": INDEX_FRESH.replace(" - B.", " - old text")},
        {"a.md": A, "b.md": B, "index.md": INDEX_FRESH},
    ),
    "L_SECTION_ID_DUPLICATE": (
        {"a.md": A, "b.md": B, "x.md": DUPLICATE_IDS},
        {"a.md": A, "b.md": B},
    ),
    "L_SECTION_ID_INVALID": (
        {"a.md": A.replace("# A\n", "# A\n\n## Bad {#Bad_ID}\n")},
        {"a.md": A.replace("# A\n", "# A\n\n## Good {#good}\n"), "b.md": B},
    ),
    "L_INBOUND_INVALID": (
        {"a.md": A, "b.md": B, "references/inbound.yaml": INBOUND.format(cite="a").replace('"0.1"', "1")},
        {"a.md": A, "b.md": B, "references/inbound.yaml": INBOUND.format(cite="a")},
    ),
    "L_INBOUND_UNRESOLVED": (
        {"a.md": A, "b.md": B, "references/inbound.yaml": INBOUND.format(cite="gone")},
        {"a.md": A, "b.md": B, "references/inbound.yaml": INBOUND.format(cite="a")},
    ),
    "L_QUOTE_NOT_IN_SOURCE": (
        {"references/s.md": _source(GOOD_SOURCE, _sha(GOOD_SOURCE)), "a.md": _citing('"Bad answers are deleted."')},
        {"references/s.md": _source(GOOD_SOURCE, _sha(GOOD_SOURCE)), "a.md": _citing('"Good answers can be  filed back."')},
    ),
    "L_UNSOURCED": (
        {"a.md": A.replace("description: A.\n", GENERATED.format(by="claude-code/x")), "b.md": B},
        {"a.md": A.replace("description: A.\n", GENERATED.format(by="human:x")), "b.md": B},
    ),
    "L_SOURCE_MUTATED": (
        {"a.md": A, "b.md": B, "references/s.md": _source("Edited text.\n", _sha("Original text.\n"))},
        {"a.md": A, "b.md": B, "references/s.md": _source("Original text.\n", _sha("Original text.\n"))},
    ),
    "L_SOURCE_OUTCOME": (
        {"a.md": A, "b.md": B, "references/s.md": _source("", _sha(""), "unreadable", "HTTP 404 Not Found")},
        {"a.md": A, "b.md": B, "references/s.md": _source("Original text.\n", _sha("Original text.\n"))},
    ),
    "L_PATH_MISSING": (
        {"wiki/toc.md": _toc("1. [A](a.md)\n"), "wiki/a.md": PATH_A, "wiki/b.md": PATH_B},
        {"wiki/toc.md": _toc("1. [A](a.md)\n2. [B](b.md)\n"), "wiki/a.md": PATH_A, "wiki/b.md": PATH_B},
    ),
    "L_PATH_DUPLICATE": (
        {"wiki/toc.md": _toc("1. [A](a.md)\n2. [A](a.md)\n"), "wiki/a.md": PATH_A},
        {"wiki/toc.md": _toc("1. [A](a.md)\n"), "wiki/a.md": PATH_A},
    ),
    "L_PATH_STALE": (
        {".okf/reading-path.yml": PATH_ORDER_A, "wiki/toc.md": _toc("1. [Old](old.md)\n"), "wiki/a.md": PATH_A},
        {"wiki/a.md": PATH_A},
    ),
    "L_PATH_ORDER_INVALID": (
        {".okf/reading-path.yml": "parts: []\n", "wiki/a.md": PATH_A},
        {"wiki/a.md": PATH_A},
    ),
    "L_DIAGRAM_MANIFEST_INVALID": (
        {"wiki/assets/diagrams.yaml": "version: 2\ndiagrams: []\n", "wiki/a.md": PATH_A},
        {"wiki/a.md": PATH_A},
    ),
    "L_DIAGRAM_FILE_MISSING": (
        {"wiki/assets/diagrams.yaml": DIAGRAM_MANIFEST, "wiki/a.md": DIAGRAM_PAGE_OK},
        {
            "wiki/assets/diagrams.yaml": DIAGRAM_MANIFEST,
            "wiki/assets/diagrams/demo/demo-01.svg": DIAGRAM_SVG,
            "wiki/a.md": DIAGRAM_PAGE_OK,
        },
    ),
    "L_DIAGRAM_UNUSED": (
        {
            "wiki/assets/diagrams.yaml": DIAGRAM_MANIFEST,
            "wiki/assets/diagrams/demo/demo-01.svg": DIAGRAM_SVG,
            "wiki/a.md": DIAGRAM_PAGE_NO_EMBED,
        },
        {
            "wiki/assets/diagrams.yaml": DIAGRAM_MANIFEST,
            "wiki/assets/diagrams/demo/demo-01.svg": DIAGRAM_SVG,
            "wiki/a.md": DIAGRAM_PAGE_OK,
        },
    ),
    "L_DIAGRAM_NO_ALT": (
        {
            "wiki/assets/diagrams.yaml": DIAGRAM_MANIFEST,
            "wiki/assets/diagrams/demo/demo-01.svg": DIAGRAM_SVG,
            "wiki/a.md": DIAGRAM_PAGE_NO_ALT,
        },
        {
            "wiki/assets/diagrams.yaml": DIAGRAM_MANIFEST,
            "wiki/assets/diagrams/demo/demo-01.svg": DIAGRAM_SVG,
            "wiki/a.md": DIAGRAM_PAGE_OK,
        },
    ),
    "L_DIAGRAM_NO_CAPTION": (
        {
            "wiki/assets/diagrams.yaml": DIAGRAM_MANIFEST,
            "wiki/assets/diagrams/demo/demo-01.svg": DIAGRAM_SVG,
            "wiki/a.md": DIAGRAM_PAGE_NO_CAPTION,
        },
        {
            "wiki/assets/diagrams.yaml": DIAGRAM_MANIFEST,
            "wiki/assets/diagrams/demo/demo-01.svg": DIAGRAM_SVG,
            "wiki/a.md": DIAGRAM_PAGE_OK,
        },
    ),
    "L_STALE": (
        {"a.md": A.replace("description: A.\n", "description: A.\nstale_after: 2020-01-01T00:00:00Z\n"), "b.md": B},
        {"a.md": A.replace("description: A.\n", "description: A.\nstale_after: 2999-01-01T00:00:00Z\n"), "b.md": B},
    ),
    "L_DRAFT_AGE": (
        {"a.md": A.replace("description: A.\n", "description: A.\nstatus: draft\n" + DRAFT_GENERATED), "b.md": B},
        {"a.md": A.replace("description: A.\n", "description: A.\nstatus: stable\n" + DRAFT_GENERATED), "b.md": B},
    ),
    "L_CONTESTED": (
        {"a.md": A.replace("description: A.\n", "description: A.\n" + CONTESTED), "b.md": B},
        {"a.md": A, "b.md": B},
    ),
    "L_COVERAGE_QUIET": (
        {"a.md": A, "b.md": B, "schema.md": COVERAGE_SCHEMA},
        {
            "a.md": A.replace("See [B](/b.md).", "See [B](/b.md) and [X](/billing/x.md)."),
            "b.md": B,
            "schema.md": COVERAGE_SCHEMA,
            "billing/x.md": "---\ntype: Note\ndescription: X.\n---\n# X\n\n[A](/a.md)\n",
        },
    ),
    "L_EVIDENCE_CHANGED": (dict(EVIDENCE_FILES), dict(EVIDENCE_FILES)),  # see _prepare
    "L_DIAGRAM_STALE": (
        {
            "wiki/assets/diagrams.yaml": DIAGRAM_MANIFEST,
            "wiki/assets/diagrams/demo/demo-01.svg": DIAGRAM_SVG,
            "wiki/a.md": DIAGRAM_PAGE_OK,
            "raw/artifacts/live.yaml": "artifacts:\n  demo: {version: v2}\n",
        },
        {
            "wiki/assets/diagrams.yaml": DIAGRAM_MANIFEST,
            "wiki/assets/diagrams/demo/demo-01.svg": DIAGRAM_SVG,
            "wiki/a.md": DIAGRAM_PAGE_OK,
        },
    ),
}


def _write(bundle: Path, files: dict[str, str]) -> None:
    for relative, content in files.items():
        path = bundle / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def _bundle(tmp_path: Path, files: dict[str, str]) -> Path:
    bundle = tmp_path / "bundle"
    bundle.mkdir(exist_ok=True)
    _write(bundle, files)
    return bundle


def _prepare(code: str, bundle: Path, git_run, positive: bool) -> None:
    """Give the L_EVIDENCE_CHANGED bundles a code repo at bundle/code; a no-op for every other code."""
    if code != "L_EVIDENCE_CHANGED":
        return
    repo = bundle / "code"
    repo.mkdir()
    git = git_run(repo)
    git("init", "-q")
    (repo / "main.txt").write_text("one\n", encoding="utf-8")
    git("add", "main.txt")
    git("commit", "-q", "-m", "one")
    sha = git("rev-parse", "HEAD").stdout.strip()
    concept = bundle / "a.md"
    concept.write_text(concept.read_text(encoding="utf-8").replace("{SHA}", sha), encoding="utf-8")
    if positive:
        (repo / "main.txt").write_text("two\n", encoding="utf-8")
        git("commit", "-q", "-am", "two")


def _okf(scripts_dir: Path, command: str, bundle: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), command, "--bundle", str(bundle), *args],
        env=ISOLATED_GIT_ENV,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def _codes(bundle: Path, settings: LintSettings | None = None) -> list[str]:
    return [finding.code for finding in lint_bundle(bundle, settings or LintSettings()).findings]


def test_cases_cover_registry():
    assert set(CASES) == set(okf_lint.CODES)


@pytest.mark.parametrize("code", sorted(CASES))
def test_code_is_reported(code, tmp_path, scripts_dir, git_run):
    positive, _negative = CASES[code]
    bundle = _bundle(tmp_path, positive)
    _prepare(code, bundle, git_run, positive=True)
    result = _okf(scripts_dir, "lint", bundle)
    assert result.returncode == 1, result.stdout + result.stderr
    assert any(line.startswith(f"LINT {code} ") for line in result.stdout.splitlines()), result.stdout


@pytest.mark.parametrize("code", sorted(CASES))
def test_code_is_absent(code, tmp_path, scripts_dir, git_run):
    _positive, negative = CASES[code]
    bundle = _bundle(tmp_path, negative)
    _prepare(code, bundle, git_run, positive=False)
    result = _okf(scripts_dir, "lint", bundle)
    assert result.returncode in (0, 1), result.stdout + result.stderr
    assert not any(line.startswith(f"LINT {code} ") for line in result.stdout.splitlines()), result.stdout


def test_broken_link_is_advisory_by_default(tmp_path, scripts_dir):
    bundle = _bundle(tmp_path, {"a.md": BROKEN})
    validate = _okf(scripts_dir, "validate", bundle)
    assert validate.returncode == 0, validate.stdout
    result = _okf(scripts_dir, "lint", bundle, "--gate")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "LINT L_LINK_TARGET_MISSING a.md: link target missing.md does not exist; write the concept or fix the link" in (
        result.stdout.splitlines()
    )
    assert result.stdout.splitlines()[-1].startswith("ok - ")
    assert result.stdout.splitlines()[-1].endswith(" advisory finding(s); none has a gated code")


def test_configured_gate_fails_on_broken_link(tmp_path, scripts_dir):
    bundle = _bundle(tmp_path, {"a.md": BROKEN, ".okf/config.yml": "lint: {gate: [L_LINK_TARGET_MISSING]}\n"})
    result = _okf(scripts_dir, "lint", bundle, "--gate")
    assert result.returncode == 2, result.stdout + result.stderr
    assert result.stdout.splitlines()[-1] == "gate - 1 finding(s) have gated codes: L_LINK_TARGET_MISSING"


def test_description_gate_and_empty_gate(tmp_path, scripts_dir):
    files = {"a.md": "---\ntype: Note\n---\n# A\n"}
    bundle = _bundle(tmp_path, {**files, ".okf/config.yml": "lint: {gate: [L_DESCRIPTION_MISSING]}\n"})
    assert _okf(scripts_dir, "lint", bundle, "--gate").returncode == 2
    (bundle / ".okf" / "config.yml").write_text("lint: {gate: []}\n", encoding="utf-8")
    result = _okf(scripts_dir, "lint", bundle, "--gate")
    assert result.returncode == 0
    assert result.stdout.splitlines()[-1] == "ok - 2 advisory finding(s); none has a gated code"  # + L_ORPHAN


def test_lint_without_gate_exit_codes(tmp_path, scripts_dir):
    bundle = _bundle(tmp_path, {"a.md": BROKEN})
    assert _okf(scripts_dir, "lint", bundle).returncode == 1
    clean = tmp_path / "clean"
    _write(clean, {"a.md": A, "b.md": B})
    result = _okf(scripts_dir, "lint", clean)
    assert result.returncode == 0, result.stdout
    assert result.stdout == "ok - no lint findings\n"


@pytest.mark.parametrize(
    ("config", "message"),
    [
        ("lint: [x]\n", "lint must be a mapping"),
        ("lint: {gate: L_X}\n", "lint.gate must be a list of lint codes"),
        ("lint: {gate: [L_BROKEN_LINK]}\n", "lint.gate has unknown code L_BROKEN_LINK"),
        ("lint: {oversized_tokens: 0}\n", "lint.oversized_tokens must be a positive integer"),
        ("lint: {oversized_tokens: true}\n", "lint.oversized_tokens must be a positive integer"),
        ("lint: {oversized_tokens: '10'}\n", "lint.oversized_tokens must be a positive integer"),
        ("ignore: 3\n", "ignore must be a list of strings"),
        ("- a list\n", "must be a mapping"),
    ],
)
def test_config_errors(config, message, tmp_path, scripts_dir):
    bundle = _bundle(tmp_path, {"a.md": A, "b.md": B, ".okf/config.yml": config})
    result = _okf(scripts_dir, "lint", bundle)
    assert result.returncode == 2
    assert result.stderr == f"ERROR E_CONFIG_INVALID .okf/config.yml: {message}\n"
    assert result.stdout == ""


def test_unparseable_config(tmp_path, scripts_dir):
    bundle = _bundle(tmp_path, {"a.md": A, ".okf/config.yml": "lint: [unclosed\n"})
    result = _okf(scripts_dir, "lint", bundle)
    assert result.returncode == 2
    assert result.stderr.startswith("ERROR E_CONFIG_INVALID .okf/config.yml: does not parse: ")


def test_each_unknown_gate_code_is_reported_once_in_order(tmp_path):
    bundle = _bundle(tmp_path, {".okf/config.yml": "lint: {gate: [L_Z, L_DESCRIPTION_MISSING, L_A, L_Z]}\n"})
    settings, errors = load_lint_settings(bundle)
    assert errors == ["lint.gate has unknown code L_Z", "lint.gate has unknown code L_A"]
    assert settings.gate == DEFAULT_GATE


def test_settings_defaults_and_overrides(tmp_path):
    bundle = _bundle(tmp_path, {})
    assert load_lint_settings(bundle) == (LintSettings(), [])
    assert LintSettings().gate == DEFAULT_GATE and LintSettings().oversized_tokens == DEFAULT_OVERSIZED_TOKENS
    _write(bundle, {".okf/config.yml": "ignore: [drafts]\nlint:\n  gate: []\n  oversized_tokens: 10\n"})
    assert load_lint_settings(bundle) == (LintSettings(gate=frozenset(), oversized_tokens=10, ignore=("drafts",)), [])
    _write(bundle, {".okf/config.yml": "lint:\n"})
    assert load_lint_settings(bundle) == (LintSettings(), [])


def test_duplicate_links_to_one_missing_target_give_one_finding(tmp_path):
    bundle = _bundle(
        tmp_path,
        {"a.md": "---\ntype: Note\ndescription: A.\n---\n[x](/missing.md) [y](missing.md) [z](/missing.md#part) [w](/other.md)\n"},
    )
    findings = lint_bundle(bundle, LintSettings()).findings
    assert [finding.message for finding in findings if finding.code == "L_LINK_TARGET_MISSING"] == [
        "link target missing.md does not exist; write the concept or fix the link",
        "link target other.md does not exist; write the concept or fix the link",
    ]


def test_link_target_in_ignored_directory_is_present(tmp_path):
    bundle = _bundle(tmp_path, {"a.md": "---\ntype: Note\ndescription: A.\n---\n[d](/drafts/d.md)\n", "drafts/d.md": "x"})
    assert "L_LINK_TARGET_MISSING" not in _codes(bundle, LintSettings(ignore=("drafts",)))


def test_json_has_gated_key(tmp_path, scripts_dir):
    bundle = _bundle(tmp_path, {"a.md": BROKEN, ".okf/config.yml": "lint: {gate: [L_LINK_TARGET_MISSING]}\n"})
    result = _okf(scripts_dir, "lint", bundle, "--json", "--gate")
    assert result.returncode == 2
    data = json.loads(result.stdout)
    assert {item["code"]: item["gated"] for item in data} == {"L_LINK_TARGET_MISSING": True, "L_ORPHAN": False}
    assert [item for item in data if item["code"] == "L_LINK_TARGET_MISSING"] == [
        {
            "code": "L_LINK_TARGET_MISSING",
            "gated": True,
            "message": "link target missing.md does not exist; write the concept or fix the link",
            "path": "a.md",
            "tier": "LINT",
        }
    ]


def test_unparseable_files_are_skipped_with_a_note(tmp_path, scripts_dir):
    bundle = _bundle(tmp_path, {"a.md": A, "b.md": B, "c.md": "# no frontmatter\n"})
    result = _okf(scripts_dir, "lint", bundle)
    assert result.stderr == "note - 1 file(s) do not parse and were skipped; run okf.py validate\n"
    assert lint_bundle(bundle, LintSettings()).skipped == 1


def test_missing_bundle(tmp_path, scripts_dir):
    missing = tmp_path / "nope"
    result = _okf(scripts_dir, "lint", missing)
    assert result.returncode == 2
    assert result.stderr == f"ERROR E_BUNDLE_MISSING {missing}: bundle directory not found\n"


def test_fresh_reindex_is_not_stale_until_a_description_changes(tmp_path, scripts_dir):
    bundle = _bundle(tmp_path, {"a.md": A, "b.md": B, "sub/c.md": "---\ntype: Note\ndescription: C.\n---\n[a](/a.md)\n"})
    reindex = _okf(scripts_dir, "reindex", bundle)
    assert reindex.returncode == 0, reindex.stderr
    assert "L_INDEX_STALE" not in _okf(scripts_dir, "lint", bundle).stdout
    _write(bundle, {"sub/c.md": "---\ntype: Note\ndescription: Changed.\n---\n[a](/a.md)\n"})
    stale = [line for line in _okf(scripts_dir, "lint", bundle).stdout.splitlines() if "L_INDEX_STALE" in line]
    assert stale == ["LINT L_INDEX_STALE sub/index.md: marker-delimited index section is stale; run okf.py reindex"]


def test_index_without_markers_is_never_stale(tmp_path, scripts_dir):
    bundle = _bundle(tmp_path, {"a.md": A, "b.md": B, "index.md": "# Index\n\n* [Something else](a.md)\n"})
    assert "L_INDEX_STALE" not in _okf(scripts_dir, "lint", bundle).stdout


def test_duplicate_section_id_message(tmp_path, scripts_dir):
    bundle = _bundle(tmp_path, {"x.md": DUPLICATE_IDS})
    result = _okf(scripts_dir, "lint", bundle)
    assert "LINT L_SECTION_ID_DUPLICATE x.md: section ID two-layers is used by 2 headings" in result.stdout.splitlines()


def test_invalid_section_id_message(tmp_path):
    bundle = _bundle(tmp_path, {"x.md": "---\ntype: Note\ndescription: X.\n---\n# X\n\n## Empty {#}\n"})
    messages = [f.message for f in lint_bundle(bundle, LintSettings()).findings if f.code == "L_SECTION_ID_INVALID"]
    assert messages == [
        'heading "Empty {#}" has invalid section ID ""; use a lowercase letter, '
        "then lowercase letters, digits or hyphens, and do not start with fn- or fnref-"
    ]


def test_inbound_unresolved_message(tmp_path):
    bundle = _bundle(tmp_path, {"references/inbound.yaml": INBOUND.format(cite="gone")})
    lines = [f.line() for f in lint_bundle(bundle, LintSettings()).findings]
    assert lines == [
        'LINT L_INBOUND_UNRESOLVED references/inbound.yaml: "Roadmap deck" cites gone, '
        "which does not resolve: concept gone does not exist"
    ]


def test_unresolved_inbound_fails_default_gate(tmp_path, scripts_dir):
    bundle = _bundle(tmp_path, {"a.md": A, "b.md": B, "references/inbound.yaml": INBOUND.format(cite="gone")})
    result = _okf(scripts_dir, "lint", bundle, "--gate")
    assert result.returncode == 2, result.stdout + result.stderr
    assert result.stdout.splitlines()[-1] == "gate - 1 finding(s) have gated codes: L_INBOUND_UNRESOLVED"
    _write(bundle, {".okf/config.yml": "lint: {gate: []}\n"})
    assert _okf(scripts_dir, "lint", bundle, "--gate").returncode == 0


def test_gate_accepts_only_registered_codes(tmp_path):
    for code in sorted(okf_lint.CODES):
        bundle = _bundle(tmp_path, {".okf/config.yml": f"lint: {{gate: [{code}]}}\n"})
        assert load_lint_settings(bundle) == (LintSettings(gate=frozenset({code})), [])
    assert DEFAULT_GATE <= set(okf_lint.CODES)


def _orphans(bundle: Path) -> list[str]:
    return [f.line() for f in lint_bundle(bundle, LintSettings()).findings if f.code == "L_ORPHAN"]


C_ONLY_IN_INDEX = "---\ntype: Note\ndescription: C.\n---\n# C\n\nSee [myself](/c.md).\n"


def test_concept_linked_only_from_index_is_orphan(tmp_path, scripts_dir):
    bundle = _bundle(tmp_path, {"a.md": A, "b.md": B, "c.md": C_ONLY_IN_INDEX, "index.md": "# Index\n\n* [C](c.md)\n"})
    result = _okf(scripts_dir, "lint", bundle)
    assert "LINT L_ORPHAN c.md: no other concept links to this concept" in result.stdout.splitlines()
    assert _orphans(bundle) == ["LINT L_ORPHAN c.md: no other concept links to this concept"]


def test_body_link_from_another_concept_clears_orphan(tmp_path):
    bundle = _bundle(tmp_path, {"a.md": A.replace("[B](/b.md)", "[B](/b.md) and [C](c.md)"), "b.md": B, "c.md": C_ONLY_IN_INDEX})
    assert _orphans(bundle) == []


def test_sources_resource_clears_orphan(tmp_path):
    a = A.replace("description: A.\n", "description: A.\nsources:\n  - resource: /c.md\n  - resource: https://example.com/x\n")
    bundle = _bundle(tmp_path, {"a.md": a, "b.md": B, "c.md": C_ONLY_IN_INDEX})
    assert _orphans(bundle) == []


def test_log_link_does_not_clear_orphan(tmp_path):
    bundle = _bundle(tmp_path, {"a.md": A, "b.md": B, "c.md": C_ONLY_IN_INDEX, "log.md": "## 2026-12-14\n* [C](c.md)\n"})
    assert _orphans(bundle) == ["LINT L_ORPHAN c.md: no other concept links to this concept"]


def test_reading_path_concept_is_not_an_orphan(tmp_path):
    bundle = _bundle(
        tmp_path,
        {
            "wiki/toc.md": _toc("1. [A](a.md)\n"),
            "wiki/a.md": PATH_A,
            "index.md": "# Index\n\n**Start here:** [the reading path](wiki/toc.md).\n",
        },
    )
    assert _orphans(bundle) == []


def test_answer_is_never_an_orphan(tmp_path):
    a = "---\ntype: Note\ndescription: A.\n---\n# A\n\nNothing links here.\n"
    answer = (
        "---\ntype: Answer\ntitle: What is A?\ndescription: A is A.\n"
        "sources:\n  - id: a\n    resource: /a.md\n    title: A\n---\n"
        "# What is A?\n\n[A](/a.md) answers it.\n"
    )
    bundle = _bundle(tmp_path, {"a.md": a, "answers/q.md": answer})
    assert _orphans(bundle) == []


def test_type_answer_check_is_case_insensitive(tmp_path):
    answer = "---\ntype: ' answer '\ntitle: What is A?\ndescription: A is A.\n---\n# What is A?\n\nNothing links here.\n"
    concept = "---\ntype: Concept\ndescription: C.\n---\n# C\n\nNothing links here.\n"
    bundle = _bundle(tmp_path, {"answers/q.md": answer, "c.md": concept})
    assert _orphans(bundle) == ["LINT L_ORPHAN c.md: no other concept links to this concept"]


def test_path_codes_are_not_gated_by_default(tmp_path, scripts_dir):
    bundle = _bundle(tmp_path, {"wiki/toc.md": _toc("1. [A](a.md)\n"), "wiki/a.md": PATH_A, "wiki/b.md": PATH_B})
    result = _okf(scripts_dir, "lint", bundle, "--gate")
    assert result.returncode == 0, result.stdout + result.stderr
    assert any(line.startswith("LINT L_PATH_MISSING ") for line in result.stdout.splitlines())


def test_oversized_boundary(tmp_path, scripts_dir):
    header = "---\ntype: Note\ndescription: A.\n---\n"
    bundle = _bundle(tmp_path, {"a.md": header + "x" * 16001, "b.md": B.replace("[A](/a.md)", "[A](/a.md)")})
    result = _okf(scripts_dir, "lint", bundle)
    assert (
        "LINT L_OVERSIZED a.md: body is about 4001 tokens, over the 4000-token limit; split it into smaller concepts"
        in result.stdout.splitlines()
    )
    _write(bundle, {"a.md": header + "x" * 16000})
    assert "L_OVERSIZED" not in _okf(scripts_dir, "lint", bundle).stdout


def test_oversized_limit_from_config(tmp_path, scripts_dir):
    bundle = _bundle(tmp_path, {"a.md": A + "x" * 50, "b.md": B, ".okf/config.yml": "lint: {oversized_tokens: 10}\n"})
    lines = [line for line in _okf(scripts_dir, "lint", bundle).stdout.splitlines() if "L_OVERSIZED" in line]
    assert lines == [
        "LINT L_OVERSIZED a.md: body is about 18 tokens, over the 10-token limit; split it into smaller concepts"
    ]


TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "repo"


def test_template_passes_lint_gate(tmp_path, scripts_dir):
    copy = tmp_path / "bundle"
    shutil.copytree(TEMPLATE, copy)
    result = _okf(scripts_dir, "lint", copy, "--gate")
    assert result.returncode == 0, result.stdout + result.stderr


SOURCE_BODY_NOISE = "---\ntype: Source\ndescription: Captured page.\n---\n# Page\n\nSee [x](/missing.md).\n\n## Bad {#Bad_ID}\n\n"


def test_source_body_is_exempt_from_body_checks(tmp_path, scripts_dir):
    bundle = _bundle(tmp_path, {"references/s.md": SOURCE_BODY_NOISE + "x" * 16001 + "\n"})
    result = _okf(scripts_dir, "lint", bundle)
    for code in ("L_LINK_TARGET_MISSING", "L_SECTION_ID_INVALID", "L_SECTION_ID_DUPLICATE", "L_OVERSIZED"):
        assert f"LINT {code} references/s.md" not in result.stdout, result.stdout
    assert "LINT L_ORPHAN references/s.md: no other concept links to this concept" in result.stdout.splitlines()
    assert _okf(scripts_dir, "lint", bundle, "--gate").returncode == 0


def test_source_body_link_does_not_clear_orphan(tmp_path, scripts_dir):
    source = "---\ntype: source\ndescription: Captured.\n---\nThe page links [C](/c.md).\n"
    files = {"a.md": A, "b.md": B, "c.md": "---\ntype: Note\ndescription: C.\n---\n# C\n", "references/s.md": source}
    result = _okf(scripts_dir, "lint", _bundle(tmp_path, files))
    assert "LINT L_ORPHAN c.md: no other concept links to this concept" in result.stdout.splitlines()


def _lines(result: subprocess.CompletedProcess, code: str) -> list[str]:
    return [line for line in result.stdout.splitlines() if line.startswith(f"LINT {code} ")]


def _copy_fixture(fixtures_dir: Path, tmp_path: Path, name: str) -> Path:
    target = tmp_path / name
    shutil.copytree(fixtures_dir / name, target)
    return target


def test_edited_source_body_is_mutated(tmp_path, scripts_dir):
    bundle = _bundle(tmp_path, {})
    page = tmp_path / "page.html"
    page.write_text("<html><body><article><p>Captured words.</p></article></body></html>", encoding="utf-8")
    capture = subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "source", "add", str(page), "--bundle", str(bundle)],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=False,
    )
    assert capture.returncode == 0, capture.stdout + capture.stderr
    assert _lines(_okf(scripts_dir, "lint", bundle), "L_SOURCE_MUTATED") == []
    source = bundle / "references" / "page.md"
    source.write_text(source.read_text(encoding="utf-8") + "An added sentence.\n", encoding="utf-8")
    assert _lines(_okf(scripts_dir, "lint", bundle), "L_SOURCE_MUTATED") == [
        "LINT L_SOURCE_MUTATED references/page.md: body does not match captured.sha256; "
        "restore it from git or re-capture it with okf.py source add"
    ]


def test_source_without_captured_block_reports_outcome(tmp_path, scripts_dir, fixtures_dir):
    bundle = _copy_fixture(fixtures_dir, tmp_path, "karpathy_demo")
    result = _okf(scripts_dir, "lint", bundle)
    assert _lines(result, "L_SOURCE_OUTCOME") == [
        "LINT L_SOURCE_OUTCOME references/karpathy-llm-wiki-gist.md: Source has no captured block, so its text "
        "cannot be verified; re-capture it with okf.py source add"
    ]
    assert _lines(result, "L_SOURCE_MUTATED") == []


def test_v02_full_source_is_clean(tmp_path, scripts_dir, fixtures_dir):
    result = _okf(scripts_dir, "lint", _copy_fixture(fixtures_dir, tmp_path, "v02_full"))
    assert _lines(result, "L_SOURCE_MUTATED") + _lines(result, "L_SOURCE_OUTCOME") == []


def test_invalid_outcome_value(tmp_path):
    text = _source("Text.\n", "not-a-digest", "failed")
    bundle = _bundle(tmp_path, {"references/s.md": text, "references/t.md": text.replace("  outcome: failed\n", "")})
    messages = [(f.path, f.code, f.message) for f in lint_bundle(bundle, LintSettings()).findings if f.code.startswith("L_SOURCE")]
    invalid = "captured.outcome is missing or not one of ok, silent, unreadable, skipped:<reason>"
    no_digest = "captured.sha256 is missing or not a SHA-256 hex digest, so the body cannot be checked"
    assert messages == [
        ("references/s.md", "L_SOURCE_MUTATED", no_digest),
        ("references/s.md", "L_SOURCE_OUTCOME", invalid),
        ("references/t.md", "L_SOURCE_MUTATED", no_digest),
        ("references/t.md", "L_SOURCE_OUTCOME", invalid),
    ]


def test_skipped_outcome_without_resource(tmp_path):
    bundle = _bundle(tmp_path, {"references/s.md": _source("", _sha(""), "skipped:too-large").replace(
        "resource: https://example.com/s.html\n", "")})
    [finding] = [f for f in lint_bundle(bundle, LintSettings()).findings if f.code.startswith("L_SOURCE")]
    assert finding.message == "capture outcome is skipped:too-large; retry with okf.py source add"


def test_source_codes_are_advisory(tmp_path, scripts_dir):
    files = {
        "a.md": A.replace("See [B](/b.md).", "See [B](/b.md) and [S](/references/s.md) and [T](/references/t.md)."),
        "b.md": B,
        "references/s.md": _source("Edited.\n", _sha("Original.\n")),
        "references/t.md": _source("", _sha(""), "unreadable", "HTTP 404 Not Found"),
    }
    bundle = _bundle(tmp_path, files)
    plain = _okf(scripts_dir, "lint", bundle)
    assert {line.split()[1] for line in plain.stdout.splitlines() if line.startswith("LINT ")} == {
        "L_SOURCE_MUTATED",
        "L_SOURCE_OUTCOME",
    }
    assert _okf(scripts_dir, "lint", bundle, "--gate").returncode == 0


def test_404_capture_is_listed_for_retry(tmp_path, scripts_dir):
    from http_stub import GetStubServer

    bundle = _bundle(tmp_path, {})
    with GetStubServer({}) as server:
        url = f"{server.url}/gone.html"
        capture = subprocess.run(
            [sys.executable, str(scripts_dir / "okf.py"), "source", "add", url, "--bundle", str(bundle)],
            text=True,
            capture_output=True,
            check=False,
        )
    assert capture.returncode == 1, capture.stdout + capture.stderr
    assert _lines(_okf(scripts_dir, "lint", bundle), "L_SOURCE_OUTCOME") == [
        f"LINT L_SOURCE_OUTCOME references/gone.md: capture outcome is unreadable: HTTP 404 Not Found; "
        f"retry with okf.py source add {url}"
    ]


def _quote_lines(tmp_path, scripts_dir, files):
    tmp_path.mkdir(parents=True, exist_ok=True)
    return _lines(_okf(scripts_dir, "lint", _bundle(tmp_path, files)), "L_QUOTE_NOT_IN_SOURCE")


def test_fabricated_quote_is_reported_and_real_quote_passes(tmp_path, scripts_dir):
    source = {"references/s.md": _source(GOOD_SOURCE, _sha(GOOD_SOURCE))}
    assert _quote_lines(tmp_path / "bad", scripts_dir, {**source, "a.md": _citing('"Bad answers are deleted." (p. 3)')}) == [
        'LINT L_QUOTE_NOT_IN_SOURCE a.md: footnote [^s] quotes text that is not in references/s: "Bad answers are deleted."'
    ]
    real = {**source, "a.md": _citing("\u201cGood answers can be\tfiled back.\u201d")}
    assert _quote_lines(tmp_path / "good", scripts_dir, real) == []


def test_long_quote_is_cut_and_reported_once(tmp_path):
    long_quote = "word " * 30
    body = _citing(f'"{long_quote}"').replace("A claim.[^s]", "A claim.[^s] Again.[^s]")
    body += f'[^s]: "{long_quote}"\n'
    bundle = _bundle(tmp_path, {"references/s.md": _source(GOOD_SOURCE, _sha(GOOD_SOURCE)), "a.md": body})
    [finding] = [f for f in lint_bundle(bundle, LintSettings()).findings if f.code == "L_QUOTE_NOT_IN_SOURCE"]
    assert finding.message.endswith('"' + ("word " * 16)[:80] + "\u2026" + '"')


def test_external_resource_quote_is_not_checked(tmp_path, scripts_dir):
    files = {"references/s.md": _source(GOOD_SOURCE, _sha(GOOD_SOURCE)), "a.md": _citing('"Invented."', "https://example.com/s")}
    assert _quote_lines(tmp_path, scripts_dir, files) == []


def test_label_without_source_id_is_not_checked(tmp_path, scripts_dir):
    files = {"references/s.md": _source(GOOD_SOURCE, _sha(GOOD_SOURCE)), "a.md": _citing('"Invented."', label="other")}
    assert _quote_lines(tmp_path, scripts_dir, files) == []


def test_non_source_and_missing_targets_are_not_checked(tmp_path, scripts_dir):
    files = {"b.md": B, "a.md": _citing('"Invented."', "/b.md")}
    assert _quote_lines(tmp_path / "note", scripts_dir, files) == []
    assert _quote_lines(tmp_path / "missing", scripts_dir, {"a.md": _citing('"Invented."')}) == []


def test_v02_full_and_karpathy_quotes_pass(tmp_path, scripts_dir, fixtures_dir):
    for name in ("v02_full", "karpathy_demo"):
        result = _okf(scripts_dir, "lint", _copy_fixture(fixtures_dir, tmp_path, name))
        assert _lines(result, "L_QUOTE_NOT_IN_SOURCE") == [], name


def test_unsourced_rules(tmp_path):
    def generated(by: str) -> str:
        return A.replace("description: A.\n", GENERATED.format(by=by))

    citations = generated("claude-code/x") + "\n# Citations\n\n[1] [Gist](https://example.com/gist)\n"
    with_sources = generated("claude-code/x").replace("generated:", "sources:\n  - {id: g, resource: https://example.com/g}\ngenerated:")
    files = {
        "a.md": generated("claude-code/x"),
        "b.md": B,
        "human.md": generated("human:x"),
        "process.md": generated("process:okf-capture"),
        "plain.md": "---\ntype: Note\ndescription: P.\ntimestamp: 2026-01-01T00:00:00Z\n---\n# P\n",
        "legacy.md": citations,
        "cited.md": with_sources,
        "references/s.md": _source("Text.\n", _sha("Text.\n")).replace(
            "captured:", "generated: {by: claude-code/x, at: '2026-12-14T00:00:00Z'}\ncaptured:"
        ),
    }
    findings = [f for f in lint_bundle(_bundle(tmp_path, files), LintSettings()).findings if f.code == "L_UNSOURCED"]
    assert [(f.path, f.message) for f in findings] == [
        ("a.md", "generated by claude-code/x but has no sources; cite the sources it was written from")
    ]


def test_unsourced_line(tmp_path, scripts_dir):
    files = {"a.md": A.replace("description: A.\n", GENERATED.format(by="claude-code/x")), "b.md": B}
    assert _lines(_okf(scripts_dir, "lint", _bundle(tmp_path, files)), "L_UNSOURCED") == [
        "LINT L_UNSOURCED a.md: generated by claude-code/x but has no sources; cite the sources it was written from"
    ]


def test_template_has_no_unsourced(tmp_path, scripts_dir):
    bundle = tmp_path / "repo"
    shutil.copytree(Path(__file__).resolve().parents[1] / "templates" / "repo", bundle)
    result = _okf(scripts_dir, "lint", bundle)
    assert result.returncode in (0, 1), result.stderr
    assert _lines(result, "L_UNSOURCED") == []


def test_bundle_without_manifest_has_no_diagram_findings(tmp_path, scripts_dir, fixtures_dir):
    bundle = tmp_path / "bundle"
    shutil.copytree(fixtures_dir / "v02_full", bundle)
    result = _okf(scripts_dir, "lint", bundle)
    assert not any(line.startswith("LINT L_DIAGRAM_") for line in result.stdout.splitlines()), result.stdout


def test_unchecked_evidence_note_keeps_json_a_list(tmp_path, scripts_dir):
    files = dict(EVIDENCE_FILES)
    files["a.md"] = files["a.md"].replace("{SHA}", "abcdef1")
    del files[".okf/config.yml"]
    result = _okf(scripts_dir, "lint", _bundle(tmp_path, files), "--json")
    assert isinstance(json.loads(result.stdout), list)
    assert "note - L_EVIDENCE_CHANGED not checked: no code_repo in .okf/config.yml" in result.stderr.splitlines()
