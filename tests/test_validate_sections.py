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


CONCEPT = "---\ntype: note\ndescription: Capture log\n---\n\n# Kafka capture log\n\n## Two layers {#two-layers}\n\nText.\n"
INBOUND = (
    'okf_inbound_version: "0.1"\n'
    "documents:\n"
    "  - title: Q3 platform roadmap deck\n"
    "    cites:\n"
    "      - {cite}\n"
)


def write_inbound_bundle(root: Path, cite: str = "capture/kafka-capture-log#two-layers", concept: str = CONCEPT) -> Path:
    bundle = root / "bundle"
    (bundle / "capture").mkdir(parents=True)
    (bundle / "capture" / "kafka-capture-log.md").write_text(concept, encoding="utf-8")
    (bundle / "references").mkdir()
    (bundle / "references" / "inbound.yaml").write_text(INBOUND.format(cite=cite), encoding="utf-8")
    return bundle


def test_inbound_unresolved_names_document_and_address(scripts_dir, tmp_path):
    concept = CONCEPT.replace("## Two layers {#two-layers}", "## Layers {#layers}")
    bundle = write_inbound_bundle(tmp_path, concept=concept)
    result = run_validate(scripts_dir, bundle)
    assert result.returncode == 1
    assert (
        'LINT L_INBOUND_UNRESOLVED references/inbound.yaml: "Q3 platform roadmap deck" cites '
        "capture/kafka-capture-log#two-layers, which does not resolve: "
        "concept capture/kafka-capture-log has no section ID two-layers"
    ) in result.stdout.splitlines()


def test_inbound_unresolved_hint(scripts_dir, tmp_path):
    concept = CONCEPT.replace("## Two layers {#two-layers}", "## Two layers")
    bundle = write_inbound_bundle(tmp_path, concept=concept)
    result = run_validate(scripts_dir, bundle)
    assert result.returncode == 1
    assert result.stdout.rstrip("\n").endswith('; heading "Two layers" could take {#two-layers}')


def test_inbound_resolves(scripts_dir, tmp_path):
    concept = CONCEPT.replace("## Two layers {#two-layers}", "## Layers {#two-layers}")
    bundle = write_inbound_bundle(tmp_path, concept=concept)
    result = run_validate(scripts_dir, bundle)
    assert result.returncode == 0, result.stdout
    assert result.stdout.strip() == "ok - bundle is conformant"


def test_inbound_missing_concept(scripts_dir, tmp_path):
    bundle = write_inbound_bundle(tmp_path, cite="capture/gone")
    result = run_validate(scripts_dir, bundle)
    assert result.returncode == 1
    assert (
        'LINT L_INBOUND_UNRESOLVED references/inbound.yaml: "Q3 platform roadmap deck" cites capture/gone, '
        "which does not resolve: concept capture/gone does not exist"
    ) in result.stdout.splitlines()


def test_inbound_malformed_address(scripts_dir, tmp_path):
    bundle = write_inbound_bundle(tmp_path, cite="capture/kafka-capture-log.md#x")
    result = run_validate(scripts_dir, bundle)
    assert result.returncode == 1
    assert (
        'LINT L_INBOUND_UNRESOLVED references/inbound.yaml: "Q3 platform roadmap deck" cites '
        "capture/kafka-capture-log.md#x, which does not resolve: "
        "the address is malformed; use concept-id or concept-id#section-id"
    ) in result.stdout.splitlines()


def test_inbound_invalid(scripts_dir, tmp_path):
    bundle = write_inbound_bundle(tmp_path)
    path = bundle / "references" / "inbound.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace('"0.1"', "1"), encoding="utf-8")
    result = run_validate(scripts_dir, bundle)
    assert result.returncode == 1
    assert (
        'LINT L_INBOUND_INVALID references/inbound.yaml: okf_inbound_version must be the string "0.1"'
        in result.stdout.splitlines()
    )


def test_no_inbound_file_no_findings(scripts_dir, tmp_path):
    bundle = write_inbound_bundle(tmp_path)
    (bundle / "references" / "inbound.yaml").unlink()
    result = run_validate(scripts_dir, bundle)
    assert result.returncode == 0
    assert result.stdout.strip() == "ok - bundle is conformant"
