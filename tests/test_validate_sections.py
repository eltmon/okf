from pathlib import Path
import re
import subprocess
import sys

INVALID_HINT = "use a lowercase letter, then lowercase letters, digits or hyphens, and do not start with fn- or fnref-"


def write_bundle(root: Path, body: str) -> Path:
    bundle = root / "bundle"
    bundle.mkdir()
    (bundle / "x.md").write_text(f"---\ntype: note\ndescription: X\n---\n\n{body}", encoding="utf-8")
    return bundle


def run_validate(scripts_dir: Path, bundle: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "validate.py"), "--bundle", str(bundle), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_duplicate_section_id(scripts_dir, tmp_path):
    bundle = write_bundle(tmp_path, "# X\n\n## Two layers {#two-layers}\n\n## Again {#two-layers}\n")
    result = run_validate(scripts_dir, bundle)
    assert result.returncode == 1
    assert "LINT L_SECTION_ID_DUPLICATE x.md: section ID two-layers is used by 2 headings" in result.stdout.splitlines()
    assert run_validate(scripts_dir, bundle, "--strict").returncode == 2


def test_invalid_section_id(scripts_dir, tmp_path):
    bundle = write_bundle(tmp_path, "# X\n\n## Bad {#Bad_ID}\n\n## Empty {#}\n")
    result = run_validate(scripts_dir, bundle)
    assert result.returncode == 1
    lines = result.stdout.splitlines()
    assert f'LINT L_SECTION_ID_INVALID x.md: heading "Bad {{#Bad_ID}}" has invalid section ID "Bad_ID"; {INVALID_HINT}' in lines
    assert f'LINT L_SECTION_ID_INVALID x.md: heading "Empty {{#}}" has invalid section ID ""; {INVALID_HINT}' in lines


def test_sections_in_fences_ignored(scripts_dir, tmp_path):
    bundle = write_bundle(tmp_path, "# X\n\n```\n## A {#dup}\n## B {#dup}\n## C {#Bad}\n```\n")
    result = run_validate(scripts_dir, bundle)
    assert result.returncode == 0
    assert result.stdout.strip() == "ok - bundle is conformant"


def test_no_line_numbers_in_messages(scripts_dir, tmp_path):
    bundle = write_bundle(tmp_path, "# X\n\n## A {#dup}\n\n## B {#dup}\n\n## C {#Bad}\n\n## D {#fn-x}\n")
    result = run_validate(scripts_dir, bundle)
    lines = [line for line in result.stdout.splitlines() if "L_SECTION_ID_" in line]
    assert len(lines) == 3
    for line in lines:
        assert not re.search(r":\d+", line), line
