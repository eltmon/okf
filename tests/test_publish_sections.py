from pathlib import Path
import shutil
import subprocess
import sys

from okf.publish.render import first_heading
from okf.publish.search import search_text


def run_publish(scripts_dir: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "publish.py"), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_search_text_strips_attribute():
    text = search_text("## Two layers {#two-layers}\n\nBody.")
    assert "Two layers" in text
    assert "{#" not in text


def test_first_heading_strips_attribute():
    assert first_heading("# Ops wiki {#top}\n") == "Ops wiki"


def test_published_anchor_survives_rename(scripts_dir, fixture_bundle, tmp_path):
    bundle = tmp_path / "bundle"
    shutil.copytree(fixture_bundle, bundle)
    concept = bundle / "rules" / "no-spoilers.md"
    concept.write_text(
        concept.read_text(encoding="utf-8") + "\n## Two layers {#two-layers}\n\nText.\n", encoding="utf-8"
    )

    out = tmp_path / "site"
    result = run_publish(scripts_dir, "--bundle", str(bundle), "--out", str(out))
    assert result.returncode == 0, result.stdout + result.stderr
    assert '<h2 id="two-layers">Two layers</h2>' in (out / "rules" / "no-spoilers.html").read_text(encoding="utf-8")
    assert "{#" not in (out / "search-index.json").read_text(encoding="utf-8")

    concept.write_text(
        concept.read_text(encoding="utf-8").replace("## Two layers {#two-layers}", "## Layers {#two-layers}"),
        encoding="utf-8",
    )
    renamed = tmp_path / "renamed"
    result = run_publish(scripts_dir, "--bundle", str(bundle), "--out", str(renamed))
    assert result.returncode == 0, result.stdout + result.stderr
    page = (renamed / "rules" / "no-spoilers.html").read_text(encoding="utf-8")
    assert '<h2 id="two-layers">Layers</h2>' in page
    assert "{#" not in (renamed / "search-index.json").read_text(encoding="utf-8")


def inbound_bundle(fixture_bundle: Path, tmp_path: Path, documents: str, section: bool = False) -> Path:
    bundle = tmp_path / "bundle"
    shutil.copytree(fixture_bundle, bundle)
    if section:
        concept = bundle / "rules" / "no-spoilers.md"
        concept.write_text(
            concept.read_text(encoding="utf-8") + "\n## Two layers {#two-layers}\n\nText.\n", encoding="utf-8"
        )
    (bundle / "references").mkdir()
    (bundle / "references" / "inbound.yaml").write_text(
        'okf_inbound_version: "0.1"\ndocuments:\n' + documents, encoding="utf-8"
    )
    return bundle


def site_files(out: Path) -> dict[str, bytes]:
    return {path.relative_to(out).as_posix(): path.read_bytes() for path in sorted(out.rglob("*")) if path.is_file()}


def test_referenced_from_rendered(scripts_dir, fixture_bundle, tmp_path):
    bundle = inbound_bundle(
        fixture_bundle,
        tmp_path,
        "  - title: Q3 platform roadmap deck\n"
        "    url: https://example.com/deck\n"
        "    visibility: public\n"
        "    cites: ['rules/no-spoilers#two-layers']\n",
        section=True,
    )
    out = tmp_path / "site"
    result = run_publish(scripts_dir, "--bundle", str(bundle), "--out", str(out))
    assert result.returncode == 0, result.stdout
    page = (out / "rules" / "no-spoilers.html").read_text(encoding="utf-8")
    assert '<section class="referenced-from"><h2>Referenced from</h2>' in page
    assert '<a href="https://example.com/deck">Q3 platform roadmap deck</a>' in page
    assert '<a href="#two-layers">two-layers</a>' in page
    assert ".referenced-from" in (out / "assets" / "style.css").read_text(encoding="utf-8")
    assert "Q3 platform" not in (out / "search-index.json").read_text(encoding="utf-8")


def test_private_document_never_published(scripts_dir, fixture_bundle, tmp_path):
    bundle = inbound_bundle(
        fixture_bundle, tmp_path, "  - {title: Secret board memo, cites: [rules/no-spoilers]}\n"
    )
    out = tmp_path / "site"
    assert run_publish(scripts_dir, "--bundle", str(bundle), "--out", str(out)).returncode == 0
    for name, data in site_files(out).items():
        assert b"Secret board memo" not in data, name


def test_unsafe_url_renders_text(scripts_dir, fixture_bundle, tmp_path):
    bundle = inbound_bundle(
        fixture_bundle,
        tmp_path,
        "  - {title: Script deck, url: 'javascript:alert(1)', visibility: public, cites: [rules/no-spoilers]}\n"
        "  - {title: Relative deck, url: /relative, visibility: public, cites: [rules/no-spoilers]}\n",
    )
    out = tmp_path / "site"
    assert run_publish(scripts_dir, "--bundle", str(bundle), "--out", str(out)).returncode == 0
    page = (out / "rules" / "no-spoilers.html").read_text(encoding="utf-8")
    assert "<li>Relative deck</li><li>Script deck</li>" in page
    assert "javascript:" not in page
    assert 'href="/relative"' not in page


def test_inbound_redaction(scripts_dir, fixture_bundle, tmp_path):
    bundle = inbound_bundle(
        fixture_bundle,
        tmp_path,
        "  - {title: Notes from /home/alice, visibility: public, cites: [rules/no-spoilers]}\n",
    )
    check = run_publish(scripts_dir, "--bundle", str(bundle), "--check")
    assert check.returncode == 2
    assert (
        "ERROR P_REDACTION references/inbound.yaml: rule home-path-unix matches published text (field inbound.title)"
        in check.stdout.splitlines()
    )
    assert "alice" not in check.stdout
    out = tmp_path / "site"
    assert run_publish(scripts_dir, "--bundle", str(bundle), "--out", str(out)).returncode == 0
    page = (out / "rules" / "no-spoilers.html").read_text(encoding="utf-8")
    assert "<li>Notes from ~</li>" in page
    assert "alice" not in page


def test_inbound_invalid_stops_publish(scripts_dir, fixture_bundle, tmp_path):
    bundle = inbound_bundle(fixture_bundle, tmp_path, "  []\n")
    path = bundle / "references" / "inbound.yaml"
    path.write_text("okf_inbound_version: 2\ndocuments: []\n", encoding="utf-8")
    check = run_publish(scripts_dir, "--bundle", str(bundle), "--check")
    assert check.returncode == 2
    assert "ERROR P_INBOUND_INVALID references/inbound.yaml" in check.stdout
    out = tmp_path / "site"
    result = run_publish(scripts_dir, "--bundle", str(bundle), "--out", str(out))
    assert result.returncode == 2
    assert "ERROR P_INBOUND_INVALID references/inbound.yaml" in result.stdout
    assert not out.exists()


def test_referenced_from_deterministic(scripts_dir, fixture_bundle, tmp_path):
    bundle = inbound_bundle(
        fixture_bundle,
        tmp_path,
        "  - {title: B deck, url: 'https://example.com/b', visibility: public, cites: ['rules/no-spoilers#two-layers']}\n"
        "  - {title: A deck, url: 'https://example.com/a', visibility: public, cites: [rules/no-spoilers]}\n",
        section=True,
    )
    first, second = tmp_path / "first", tmp_path / "second"
    assert run_publish(scripts_dir, "--bundle", str(bundle), "--out", str(first)).returncode == 0
    assert run_publish(scripts_dir, "--bundle", str(bundle), "--out", str(second)).returncode == 0
    assert site_files(first) == site_files(second)
