"""okf.py lint: deterministic house checks, the gate and lint settings (PRD OKF-2 WI-5..WI-7)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from okf import lint as okf_lint
from okf.lint import DEFAULT_GATE, DEFAULT_OVERSIZED_TOKENS, LintSettings, lint_bundle, load_lint_settings

A = "---\ntype: Note\ndescription: A.\n---\n# A\n\nSee [B](/b.md).\n"
B = "---\ntype: Note\ndescription: B.\n---\n# B\n\nSee [A](/a.md).\n"
BROKEN = "---\ntype: Note\ndescription: A.\n---\n# A\n\nSee [missing](/missing.md).\n"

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


def _okf(scripts_dir: Path, command: str, bundle: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), command, "--bundle", str(bundle), *args],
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
def test_code_is_reported(code, tmp_path, scripts_dir):
    positive, _negative = CASES[code]
    bundle = _bundle(tmp_path, positive)
    result = _okf(scripts_dir, "lint", bundle)
    assert result.returncode == 1, result.stdout + result.stderr
    assert any(line.startswith(f"LINT {code} ") for line in result.stdout.splitlines()), result.stdout


@pytest.mark.parametrize("code", sorted(CASES))
def test_code_is_absent(code, tmp_path, scripts_dir):
    _positive, negative = CASES[code]
    bundle = _bundle(tmp_path, negative)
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
    assert result.stdout.splitlines()[-1] == "ok - 1 advisory finding(s); none has a gated code"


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
    assert [finding.message for finding in findings] == [
        "link target missing.md does not exist; write the concept or fix the link",
        "link target other.md does not exist; write the concept or fix the link",
    ]


def test_link_target_in_ignored_directory_is_present(tmp_path):
    bundle = _bundle(tmp_path, {"a.md": "---\ntype: Note\ndescription: A.\n---\n[d](/drafts/d.md)\n", "drafts/d.md": "x"})
    assert _codes(bundle, LintSettings(ignore=("drafts",))) == []


def test_json_has_gated_key(tmp_path, scripts_dir):
    bundle = _bundle(tmp_path, {"a.md": BROKEN, ".okf/config.yml": "lint: {gate: [L_LINK_TARGET_MISSING]}\n"})
    result = _okf(scripts_dir, "lint", bundle, "--json", "--gate")
    assert result.returncode == 2
    assert json.loads(result.stdout) == [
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
