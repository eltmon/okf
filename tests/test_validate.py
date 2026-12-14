"""okf.py validate: OKF v0.2 conformance only (PRD OKF-2 WI-2..WI-4)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from okf import validate as okf_validate
from okf.validate import CODES, validate_bundle


class Unreadable:
    """File content that the test writes and then makes unreadable (chmod 000)."""

    def __init__(self, text: str) -> None:
        self.text = text


GOOD = "---\ntype: Note\ndescription: A note.\n---\n# Good\n"

# code -> (positive files: the code is reported, negative files: the code is absent and the bundle conforms)
CASES: dict[str, tuple[dict[str, object], dict[str, object]]] = {
    "E_FRONTMATTER_PARSE": (
        {"a.md": "# No frontmatter\n"},
        {"a.md": GOOD},
    ),
    "E_ENCODING": (
        {"a.md": b"---\ntype: Note\n---\n\xff\xfe broken\n"},
        {"a.md": "---\ntype: Note\n---\nCafé is UTF-8.\n"},
    ),
    "E_READ": (
        {"a.md": Unreadable(GOOD)},
        {"a.md": GOOD},
    ),
    "E_TYPE_MISSING": (
        {"a.md": "---\ndescription: No type.\n---\n# A\n"},
        {"a.md": "---\ntype: Note\n---\n# A\n"},
    ),
    "E_TYPE_EMPTY": (
        {"a.md": '---\ntype: "  "\n---\n# A\n'},
        {"a.md": "---\ntype: 3\n---\n# A\n"},
    ),
    "E_INDEX_FRONTMATTER": (
        {"a.md": GOOD, "sub/index.md": "---\nokf_version: 0.2\n---\n# Sub\n"},
        {"a.md": GOOD, "index.md": "---\nokf_version: 0.2\n---\n# Index\n\n* [A](a.md)\n"},
    ),
    "E_INDEX_STRUCTURE": (
        {"a.md": GOOD, "index.md": "* [A](a.md)\n\n# Index\n"},
        {"a.md": GOOD, "index.md": "# Index\n\n* [A](a.md) - a note\n"},
    ),
    "E_LOG_STRUCTURE": (
        {"a.md": GOOD, "log.md": "# Directory Update Log\n\n## 29-09-2026\n\n* entry\n"},
        {"a.md": GOOD, "log.md": "# Directory Update Log\n\n## 2026-09-29\n\n* newer\n\n## 2026-08-06\n* older\n"},
    ),
}


def _write(bundle: Path, files: dict[str, object]) -> None:
    for relative, content in files.items():
        path = bundle / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        elif isinstance(content, Unreadable):
            path.write_text(content.text, encoding="utf-8")
            path.chmod(0)
        else:
            path.write_text(str(content), encoding="utf-8")


def _needs_unreadable(files: dict[str, object]) -> bool:
    return any(isinstance(content, Unreadable) for content in files.values())


def _skip_if_root(files: dict[str, object]) -> None:
    if _needs_unreadable(files) and hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("root can read a chmod 000 file")


def _restore_modes(bundle: Path) -> None:
    for path in bundle.rglob("*"):
        if path.is_file():
            path.chmod(0o644)


def _okf_validate(scripts_dir: Path, bundle: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "validate", "--bundle", str(bundle), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def test_cases_cover_registry():
    assert set(CASES) == set(okf_validate.CODES)


@pytest.mark.parametrize("code", sorted(CASES))
def test_code_is_reported(code, tmp_path, scripts_dir):
    positive, _negative = CASES[code]
    _skip_if_root(positive)
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    _write(bundle, positive)
    try:
        result = _okf_validate(scripts_dir, bundle)
    finally:
        _restore_modes(bundle)
    assert result.returncode == 2, result.stdout + result.stderr
    assert any(line.startswith(f"ERROR {code} ") for line in result.stdout.splitlines()), result.stdout


@pytest.mark.parametrize("code", sorted(CASES))
def test_code_is_absent(code, tmp_path, scripts_dir):
    _positive, negative = CASES[code]
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    _write(bundle, negative)
    result = _okf_validate(scripts_dir, bundle)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == "ok - bundle is conformant\n"


def test_house_problems_are_not_conformance_problems(tmp_path, scripts_dir):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    _write(
        bundle,
        {"a.md": "---\ntype: Unknown\nunknown_key: 1\n---\n# A\n\nSee [missing](/missing.md).\n"},
    )
    result = _okf_validate(scripts_dir, bundle)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == "ok - bundle is conformant\n"


def test_type_empty_message(tmp_path, scripts_dir):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    _write(bundle, {"dir/a.md": '---\ntype: "  "\n---\n# A\n'})
    result = _okf_validate(scripts_dir, bundle)
    assert result.returncode == 2
    assert result.stdout == "ERROR E_TYPE_EMPTY dir/a.md: type frontmatter field is empty\n"


@pytest.mark.parametrize(
    ("value", "empty"),
    [
        ("", True),
        ('""', True),
        ("[]", True),
        ("{}", True),
        ("3", False),
        ("false", False),
        ("0", False),
        ("[Note]", False),
    ],
)
def test_type_empty_rule(value, empty, tmp_path):
    (tmp_path / "a.md").write_text(f"---\ntype: {value}\n---\n# A\n", encoding="utf-8")
    codes = [finding.code for finding in validate_bundle(tmp_path)]
    assert codes == (["E_TYPE_EMPTY"] if empty else [])


def test_json_output(tmp_path, scripts_dir):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    _write(bundle, {"b.md": "---\ndescription: x\n---\n", "a.md": "# none\n"})
    result = _okf_validate(scripts_dir, bundle, "--json")
    assert result.returncode == 2
    data = json.loads(result.stdout)
    assert [item["path"] for item in data] == ["a.md", "b.md"]
    for item in data:
        assert set(item) == {"code", "message", "path", "tier"}
        assert item["tier"] == "ERROR"


def test_json_output_clean(tmp_path, scripts_dir):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    _write(bundle, {"a.md": GOOD})
    result = _okf_validate(scripts_dir, bundle, "--json")
    assert result.returncode == 0
    assert json.loads(result.stdout) == []


def test_missing_bundle(tmp_path, scripts_dir):
    missing = tmp_path / "nope"
    result = _okf_validate(scripts_dir, missing)
    assert result.returncode == 2
    assert result.stderr == f"ERROR E_BUNDLE_MISSING {missing}: bundle directory not found\n"
    assert result.stdout == ""


def test_config_errors_warn_and_continue(tmp_path, scripts_dir):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    _write(bundle, {"a.md": GOOD, ".okf/config.yml": "ignore: 3\n"})
    result = _okf_validate(scripts_dir, bundle)
    assert result.returncode == 0
    assert result.stderr == "warning - .okf/config.yml ignore must be a list of strings\n"
    assert result.stdout == "ok - bundle is conformant\n"


def test_config_ignore_globs_apply(tmp_path, scripts_dir):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    _write(bundle, {"a.md": GOOD, "drafts/b.md": "# none\n", ".okf/config.yml": "ignore:\n  - drafts\n"})
    result = _okf_validate(scripts_dir, bundle)
    assert result.returncode == 0, result.stdout


def test_findings_are_sorted(tmp_path):
    _write(tmp_path, {"b.md": "# none\n", "a.md": "---\ndescription: x\n---\n"})
    findings = validate_bundle(tmp_path)
    assert [(f.path, f.code) for f in findings] == [("a.md", "E_TYPE_MISSING"), ("b.md", "E_FRONTMATTER_PARSE")]
    assert set(CODES) >= {f.code for f in findings}


def _index_findings(tmp_path: Path, files: dict[str, object]) -> list[str]:
    _write(tmp_path, files)
    return [finding.line() for finding in validate_bundle(tmp_path) if finding.code.startswith("E_INDEX_")]


def test_root_index_okf_version_passes(tmp_path):
    assert _index_findings(tmp_path, {"index.md": "---\nokf_version: '0.2'\n---\n# Index\n"}) == []


def test_root_index_extra_key_fails_naming_it(tmp_path):
    assert _index_findings(tmp_path, {"index.md": "---\nokf_version: '0.2'\ntitle: X\n---\n# Index\n"}) == [
        "ERROR E_INDEX_FRONTMATTER index.md: root index.md frontmatter may hold only okf_version; found: okf_version, title"
    ]


def test_root_index_frontmatter_that_does_not_parse(tmp_path):
    assert _index_findings(tmp_path, {"index.md": "---\n- a list\n---\n# Index\n"}) == [
        "ERROR E_INDEX_FRONTMATTER index.md: index.md frontmatter does not parse as a YAML mapping"
    ]
    assert _index_findings(tmp_path, {"index.md": "---\nkey: [unclosed\n---\n# Index\n"}) == [
        "ERROR E_INDEX_FRONTMATTER index.md: index.md frontmatter does not parse as a YAML mapping"
    ]


def test_subdirectory_index_frontmatter_fails(tmp_path):
    assert _index_findings(tmp_path, {"sub/index.md": "---\nokf_version: '0.2'\n---\n# Sub\n"}) == [
        "ERROR E_INDEX_FRONTMATTER sub/index.md: index.md frontmatter is allowed only at the bundle root, and only for okf_version"
    ]


def test_unclosed_dashes_are_not_frontmatter(tmp_path):
    assert _index_findings(tmp_path, {"sub/index.md": "---\n# Sub\n"}) == []


def test_index_without_heading_fails(tmp_path):
    assert _index_findings(tmp_path, {"index.md": "Just prose.\n* [A](a.md)\n"}) == [
        "ERROR E_INDEX_STRUCTURE index.md: index.md has no section heading; group entries under a # heading (OKF v0.2 §8)"
    ]


def test_entry_before_first_heading_fails(tmp_path):
    assert _index_findings(tmp_path, {"index.md": "- [A](a.md)\n# Index\n"}) == [
        "ERROR E_INDEX_STRUCTURE index.md: index entry comes before the first heading: - [A](a.md)"
    ]


def test_entries_in_fences_and_comments_before_heading_are_ignored(tmp_path):
    text = (
        "```\n* [A](a.md)\n```\n"
        "<!-- * [B](b.md) -->\n"
        "<!--\n* [C](c.md)\n-->\n"
        "<!-- OKF:INDEX:BEGIN -->\n"
        "# Index\n\n* [A](a.md)\n"
    )
    assert _index_findings(tmp_path, {"index.md": text}) == []


def test_broken_entry_link_under_heading_fails(tmp_path):
    assert _index_findings(tmp_path, {"index.md": "# Index\n\n* [Broken(x.md)\n"}) == [
        "ERROR E_INDEX_STRUCTURE index.md: index entry does not start with a [title](link): * [Broken(x.md)"
    ]


def test_long_entry_line_is_cut(tmp_path):
    line = "* [" + "x" * 100
    findings = _index_findings(tmp_path, {"index.md": f"# Index\n{line}\n"})
    assert findings == [f"ERROR E_INDEX_STRUCTURE index.md: index entry does not start with a [title](link): {line[:80]}"]


def test_prose_indented_items_and_empty_listing_pass(tmp_path):
    text = (
        "# Index\n\nSome prose about the bundle.\n\n"
        "## Empty section\n\n"
        "## Concepts\n\n* [A](a.md) - a note\n  * [nested broken(x\n* [B](b.md \"Title\")\n"
    )
    assert _index_findings(tmp_path, {"index.md": text}) == []
    assert _index_findings(tmp_path, {"index.md": "# Index\n"}) == []


def test_unreadable_index_is_reported(tmp_path):
    (tmp_path / "index.md").write_bytes(b"# Index\n\xff\n")
    findings = validate_bundle(tmp_path)
    assert [(f.code, f.path) for f in findings] == [("E_ENCODING", "index.md")]


def _fixture_bundles() -> list[Path]:
    root = Path(__file__).parent / "fixtures"
    return sorted(path for path in root.iterdir() if path.is_dir())


TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "repo"


@pytest.mark.parametrize("bundle", [*_fixture_bundles(), TEMPLATE], ids=lambda path: path.name)
def test_fixture_and_template_indexes_conform(bundle, tmp_path, scripts_dir):
    copy = tmp_path / "bundle"
    shutil.copytree(bundle, copy)
    result = _okf_validate(scripts_dir, copy)
    index_lines = [line for line in result.stdout.splitlines() if " E_INDEX_" in line]
    assert index_lines == []


def _log_findings(tmp_path: Path, text: str) -> list[str]:
    (tmp_path / "log.md").write_text(text, encoding="utf-8")
    return [finding.message for finding in validate_bundle(tmp_path) if finding.code == "E_LOG_STRUCTURE"]


def test_log_heading_not_yyyy_mm_dd(tmp_path, scripts_dir):
    (tmp_path / "log.md").write_text("# Log\n\n## 29-09-2026\n* entry\n", encoding="utf-8")
    result = _okf_validate(scripts_dir, tmp_path)
    assert result.returncode == 2
    assert result.stdout == 'ERROR E_LOG_STRUCTURE log.md: date heading "## 29-09-2026" is not YYYY-MM-DD (OKF v0.2 §9)\n'


def test_log_heading_with_extra_text_is_not_a_date(tmp_path):
    assert _log_findings(tmp_path, "## 2026-07-07 extra\n") == [
        'date heading "## 2026-07-07 extra" is not YYYY-MM-DD (OKF v0.2 §9)'
    ]
    assert _log_findings(tmp_path, "##\n") == ['date heading "##" is not YYYY-MM-DD (OKF v0.2 §9)']


def test_log_heading_not_a_calendar_date(tmp_path):
    assert _log_findings(tmp_path, "## 2026-02-30\n") == ['date heading "## 2026-02-30" is not a calendar date']


def test_log_dates_out_of_order(tmp_path):
    assert _log_findings(tmp_path, "## 2026-08-06\n* a\n\n## 2026-09-29\n* b\n") == [
        "date heading 2026-09-29 comes after 2026-08-06; log.md must be newest first"
    ]


def test_log_equal_dates_h3_and_blank_lines_pass(tmp_path):
    text = "# Log\n\n## 2026-09-29  \n\n* a\n\n### Notes\n\nprose\n\n## 2026-09-29\n* b\n## 2026-01-01\n"
    assert _log_findings(tmp_path, text) == []


def test_log_frontmatter_fails(tmp_path):
    assert _log_findings(tmp_path, "---\ntitle: x\n---\n## 2026-09-29\n") == ["log.md must not have frontmatter"]


def test_log_heading_inside_fence_is_ignored(tmp_path):
    assert _log_findings(tmp_path, "## 2026-08-06\n\n```\n## 2026-09-29\n## not a date\n```\n") == []


def test_subdirectory_log_is_checked(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "log.md").write_text("## yesterday\n", encoding="utf-8")
    assert [(f.code, f.path) for f in validate_bundle(tmp_path)] == [("E_LOG_STRUCTURE", "sub/log.md")]


@pytest.mark.parametrize("bundle", [*_fixture_bundles(), TEMPLATE], ids=lambda path: path.name)
def test_fixture_and_template_logs_conform(bundle, tmp_path, scripts_dir):
    copy = tmp_path / "bundle"
    shutil.copytree(bundle, copy)
    result = _okf_validate(scripts_dir, copy)
    assert [line for line in result.stdout.splitlines() if " E_LOG_STRUCTURE " in line] == []
