from pathlib import Path
import shutil
import subprocess
import sys

from publish_render import first_heading
from publish_search import search_text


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
