import shutil
import subprocess
import sys
from pathlib import Path

from okf.reindex import NEW_INDEX_HEADERS, describe_directory, listing_for_directory, reindex_bundle

REPO_ROOT = Path(__file__).resolve().parents[1]
GUIDE = "---\ntype: Guide\ntitle: {title}\ndescription: {title} desc.\n---\n\n{title} body.\n"
ANSWER = "---\ntype: Answer\ntitle: {title}\ndescription: {description}\n---\n\n{title} body.\n"
SOURCE = "---\ntype: Source\ntitle: {title}\ndescription: {description}\n---\n\n{title} body.\n"


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _okf_reindex(scripts_dir: Path, bundle: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "reindex", "--bundle", str(bundle)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def _all_index_text(bundle: Path) -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in sorted(bundle.rglob("index.md")))


def test_dot_directories_and_node_modules_never_listed(tmp_path: Path, scripts_dir: Path):
    _write(tmp_path / "a.md", GUIDE.format(title="A"))
    _write(tmp_path / ".github" / "notes.md", GUIDE.format(title="Github"))
    _write(tmp_path / "node_modules" / "x.md", GUIDE.format(title="Dep"))
    _write(tmp_path / "docs" / "node_modules" / "y.md", GUIDE.format(title="Nested"))
    _write(tmp_path / "docs" / "guide.md", GUIDE.format(title="Guide"))
    proc = _okf_reindex(scripts_dir, tmp_path)
    assert proc.returncode == 0, proc.stderr
    text = _all_index_text(tmp_path)
    assert ".github/" not in text
    assert "node_modules" not in text
    assert "* [docs/](docs/) - Subdirectory" in (tmp_path / "index.md").read_text(encoding="utf-8")
    assert not (tmp_path / ".github" / "index.md").exists()
    assert not (tmp_path / "node_modules" / "index.md").exists()


def test_file_without_frontmatter_is_one_error(tmp_path: Path, scripts_dir: Path):
    _write(tmp_path / "good.md", GUIDE.format(title="Good"))
    _write(tmp_path / "notes" / "raw.md", "Just notes, no frontmatter.\n")
    proc = _okf_reindex(scripts_dir, tmp_path)
    assert proc.returncode == 0
    error_lines = [line for line in proc.stderr.splitlines() if line.startswith("ERROR ")]
    assert error_lines == ["ERROR E_FRONTMATTER_PARSE notes/raw.md: concept is missing YAML frontmatter"]
    assert "warning - skipped 1 file(s) that do not parse" in proc.stdout
    root_index = (tmp_path / "index.md").read_text(encoding="utf-8")
    assert "* [Good](good.md) - Good desc." in root_index
    assert "notes/" not in root_index
    assert not (tmp_path / "notes" / "index.md").exists()


def test_child_index_title_describes_directory(tmp_path: Path, scripts_dir: Path):
    _write(tmp_path / "frontend" / "index.md", "# Frontend Modules\n\n<!-- OKF:INDEX:BEGIN -->\n<!-- OKF:INDEX:END -->\n")
    _write(tmp_path / "frontend" / "button.md", GUIDE.format(title="Button"))
    _write(tmp_path / "backend" / "index.md", "# Index\n\nProse line.\n")
    _write(tmp_path / "backend" / "api.md", GUIDE.format(title="Api"))
    _write(tmp_path / "plain" / "p.md", GUIDE.format(title="P"))
    assert _okf_reindex(scripts_dir, tmp_path).returncode == 0
    root_index = (tmp_path / "index.md").read_text(encoding="utf-8")
    assert "* [frontend/](frontend/) - Frontend Modules" in root_index
    assert "* [backend/](backend/) - Prose line." in root_index
    assert "* [plain/](plain/) - Subdirectory" in root_index


def test_describe_directory_rules(tmp_path: Path):
    assert describe_directory(tmp_path / "missing") == "Subdirectory"
    _write(tmp_path / "fm" / "index.md", "---\nokf_version: '0.2'\n---\n\n# Payroll Knowledge\n")
    assert describe_directory(tmp_path / "fm") == "Payroll Knowledge"
    _write(tmp_path / "listing" / "index.md", "# Index\n\n<!-- OKF:INDEX:BEGIN -->\n* [A](a.md)\n- [B](b.md)\n<!-- OKF:INDEX:END -->\n")
    assert describe_directory(tmp_path / "listing") == "Subdirectory"
    _write(tmp_path / "bad" / "index.md", "")
    (tmp_path / "bad" / "index.md").write_bytes(b"\xff\xfe")
    assert describe_directory(tmp_path / "bad") == "Subdirectory"


def test_root_frontmatter_preserved_and_second_run_is_noop(tmp_path: Path, scripts_dir: Path):
    root_text = '---\nokf_version: "0.2"\n---\n\n# Knowledge\n\nIntro.\n'
    _write(tmp_path / "index.md", root_text)
    _write(tmp_path / "a.md", GUIDE.format(title="A"))
    _write(tmp_path / "sub" / "b.md", GUIDE.format(title="B"))
    first = _okf_reindex(scripts_dir, tmp_path)
    assert first.returncode == 0, first.stderr
    assert (tmp_path / "index.md").read_text(encoding="utf-8").startswith(root_text)
    second = _okf_reindex(scripts_dir, tmp_path)
    assert second.stdout == "ok - reindexed 0 index file(s)\n"
    assert second.stderr == ""


def test_deepest_directories_are_indexed_first(tmp_path: Path, scripts_dir: Path):
    _write(tmp_path / "a" / "x.md", GUIDE.format(title="X"))
    _write(tmp_path / "a" / "b" / "y.md", GUIDE.format(title="Y"))
    first = _okf_reindex(scripts_dir, tmp_path)
    assert first.stdout.startswith("ok - reindexed 3 index file(s)")
    assert "* [b/](b/) - Subdirectory" in (tmp_path / "a" / "index.md").read_text(encoding="utf-8")
    assert _okf_reindex(scripts_dir, tmp_path).stdout == "ok - reindexed 0 index file(s)\n"


def test_listing_accepts_relative_paths(tmp_path: Path, monkeypatch):
    _write(tmp_path / "a.md", GUIDE.format(title="A"))
    _write(tmp_path / "sub" / "b.md", GUIDE.format(title="B"))
    expected = listing_for_directory(tmp_path, tmp_path)
    monkeypatch.chdir(tmp_path)
    assert listing_for_directory(Path("."), Path(".")) == expected
    assert expected == "* [sub/](sub/) - Subdirectory\n* [A](a.md) - A desc.\n"


def test_legacy_shim_reports_errors_on_stderr(tmp_path: Path, scripts_dir: Path):
    _write(tmp_path / "good.md", GUIDE.format(title="Good"))
    _write(tmp_path / "notes" / "raw.md", "no frontmatter\n")
    proc = subprocess.run(
        [sys.executable, str(scripts_dir / "reindex.py"), "--bundle", str(tmp_path)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert proc.returncode == 0
    assert proc.stdout == "ok - reindexed 1 index file(s)\n"
    assert proc.stderr.startswith("ERROR E_FRONTMATTER_PARSE notes/raw.md:")


def test_template_index_has_no_github_line_and_validates(tmp_path: Path, scripts_dir: Path):
    assert ".github/" not in (REPO_ROOT / "templates" / "repo" / "index.md").read_text(encoding="utf-8")
    copy = tmp_path / "repo"
    shutil.copytree(REPO_ROOT / "templates" / "repo", copy)
    proc = subprocess.run(
        [sys.executable, str(scripts_dir / "validate.py"), "--bundle", str(copy), "--strict"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_new_answers_index_uses_template_heading(tmp_path: Path):
    _write(tmp_path / "index.md", "# Root\n")
    _write(tmp_path / "a.md", GUIDE.format(title="A"))
    _write(tmp_path / "answers" / "q.md", ANSWER.format(title="Q?", description="D."))
    reindex_bundle(tmp_path)
    assert (tmp_path / "answers" / "index.md").read_text(encoding="utf-8") == (
        NEW_INDEX_HEADERS["answers"] + "<!-- OKF:INDEX:BEGIN -->\n* [Q?](q.md) - D.\n<!-- OKF:INDEX:END -->\n"
    )
    assert "* [answers/](answers/) - Answers" in (tmp_path / "index.md").read_text(encoding="utf-8")


def test_new_references_index_uses_template_heading(tmp_path: Path):
    _write(tmp_path / "index.md", "# Root\n")
    _write(tmp_path / "a.md", GUIDE.format(title="A"))
    _write(tmp_path / "references" / "s.md", SOURCE.format(title="S", description="D."))
    reindex_bundle(tmp_path)
    assert (tmp_path / "references" / "index.md").read_text(encoding="utf-8") == (
        NEW_INDEX_HEADERS["references"] + "<!-- OKF:INDEX:BEGIN -->\n* [S](s.md) - D.\n<!-- OKF:INDEX:END -->\n"
    )
    assert "* [references/](references/) - References" in (tmp_path / "index.md").read_text(encoding="utf-8")


def test_nested_answers_directory_gets_default_heading(tmp_path: Path):
    _write(tmp_path / "llm" / "answers" / "q.md", ANSWER.format(title="Q?", description="D."))
    reindex_bundle(tmp_path)
    assert (tmp_path / "llm" / "answers" / "index.md").read_text(encoding="utf-8").startswith("# Index\n\n")


def test_existing_answers_index_keeps_its_text(tmp_path: Path):
    _write(tmp_path / "answers" / "index.md", "# My answers\n\nOwn words.\n")
    _write(tmp_path / "answers" / "q.md", ANSWER.format(title="Q?", description="D."))
    reindex_bundle(tmp_path)
    text = (tmp_path / "answers" / "index.md").read_text(encoding="utf-8")
    assert "# My answers" in text
    assert "Own words." in text
    assert "<!-- OKF:INDEX:BEGIN -->\n* [Q?](q.md) - D.\n<!-- OKF:INDEX:END -->\n" in text


def test_new_index_headers_match_templates():
    for name in ("answers", "references"):
        template = (REPO_ROOT / "templates" / "repo" / name / "index.md").read_text(encoding="utf-8")
        before, _ = template.split("<!-- OKF:INDEX:BEGIN -->", 1)
        assert NEW_INDEX_HEADERS[name] == before
