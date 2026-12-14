import subprocess
import sys
from pathlib import Path

import pytest

from okf.walk import WalkError, is_ignored, iter_concept_paths, iter_markdown, walk_bundle

GUIDE = "---\ntype: Guide\ntitle: {title}\ndescription: {title} desc.\n---\n\n{title} body.\n"


def _write(path: Path, content: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")


def _relative(root: Path, paths: list[Path]) -> list[str]:
    return [path.relative_to(root.resolve()).as_posix() for path in paths]


def test_dot_components_and_node_modules_are_not_walked(tmp_path: Path):
    _write(tmp_path / "good.md", GUIDE.format(title="Good"))
    _write(tmp_path / ".github" / "x.md", GUIDE.format(title="Github"))
    _write(tmp_path / ".ok" / "x.md", GUIDE.format(title="Ok"))
    _write(tmp_path / "node_modules" / "p" / "x.md", GUIDE.format(title="Dep"))
    _write(tmp_path / "docs" / "node_modules" / "x.md", GUIDE.format(title="Nested dep"))
    _write(tmp_path / ".hidden.md", GUIDE.format(title="Hidden"))
    _write(tmp_path / "notes.txt", "not markdown")
    assert _relative(tmp_path, iter_markdown(tmp_path)) == ["good.md"]


def test_bundle_root_named_with_a_dot_is_walked(tmp_path: Path):
    root = tmp_path / ".kb"
    _write(root / "a.md", GUIDE.format(title="A"))
    _write(root / "sub" / "b.md", GUIDE.format(title="B"))
    assert _relative(root, iter_markdown(root)) == ["a.md", "sub/b.md"]


def test_missing_frontmatter_is_one_error_and_valid_concepts_remain(tmp_path: Path):
    _write(tmp_path / "good.md", GUIDE.format(title="Good"))
    _write(tmp_path / "notes" / "raw.md", "Just notes, no frontmatter.\n")
    walk = walk_bundle(tmp_path)
    assert walk.errors == (WalkError("E_FRONTMATTER_PARSE", "notes/raw.md", "concept is missing YAML frontmatter"),)
    assert [concept.concept_id for concept in walk.concepts] == ["good"]


def test_each_parse_failure_mode_records_one_error(tmp_path: Path):
    _write(tmp_path / "bad-yaml.md", "---\ntype: [unclosed\n---\n\nBody.\n")
    _write(tmp_path / "list-frontmatter.md", "---\n- a\n- b\n---\n\nBody.\n")
    _write(tmp_path / "unclosed.md", "---\ntype: Guide\ntitle: Unclosed\n")
    _write(tmp_path / "latin1.md", b"---\ntype: Guide\n---\n\xe9\n")
    walk = walk_bundle(tmp_path)
    assert walk.concepts == ()
    by_path = {error.path: error for error in walk.errors}
    assert [error.path for error in walk.errors] == ["bad-yaml.md", "latin1.md", "list-frontmatter.md", "unclosed.md"]
    assert by_path["bad-yaml.md"].code == "E_FRONTMATTER_PARSE"
    assert by_path["bad-yaml.md"].message.startswith("frontmatter does not parse:")
    assert by_path["list-frontmatter.md"] == WalkError(
        "E_FRONTMATTER_PARSE", "list-frontmatter.md", "concept frontmatter must be a mapping"
    )
    assert by_path["unclosed.md"] == WalkError(
        "E_FRONTMATTER_PARSE", "unclosed.md", "concept frontmatter is missing closing delimiter"
    )
    assert by_path["latin1.md"].code == "E_ENCODING"


def test_unreadable_file_is_a_read_error(tmp_path: Path):
    target = tmp_path / "locked.md"
    _write(target, GUIDE.format(title="Locked"))
    target.chmod(0)
    try:
        if target.is_file() and _readable(target):
            pytest.skip("running with permissions that can read a mode-0 file")
        walk = walk_bundle(tmp_path)
    finally:
        target.chmod(0o644)
    assert [(error.code, error.path) for error in walk.errors] == [("E_READ", "locked.md")]


def _readable(path: Path) -> bool:
    try:
        path.read_bytes()
    except OSError:
        return False
    return True


def test_walk_error_line_format():
    assert WalkError("E_READ", "a.md", "nope").line() == "ERROR E_READ a.md: nope"


@pytest.mark.parametrize("globs", [["drafts"], ["drafts/"], ["drafts/*"]])
def test_config_ignore_excludes_a_directory(tmp_path: Path, globs: list[str]):
    _write(tmp_path / "keep.md", GUIDE.format(title="Keep"))
    _write(tmp_path / "drafts" / "one.md", GUIDE.format(title="One"))
    _write(tmp_path / ".okf" / "config.yml", "ignore: " + repr(globs) + "\n")
    assert _relative(tmp_path, iter_concept_paths(tmp_path)) == ["keep.md"]


def test_config_ignore_glob_excludes_files(tmp_path: Path):
    _write(tmp_path / "keep.md", GUIDE.format(title="Keep"))
    _write(tmp_path / "scratch.tmp.md", GUIDE.format(title="Scratch"))
    _write(tmp_path / "sub" / "deep.tmp.md", GUIDE.format(title="Deep"))
    _write(tmp_path / ".okf" / "config.yml", "ignore: ['*.tmp.md']\n")
    assert _relative(tmp_path, iter_markdown(tmp_path)) == ["keep.md"]


def test_explicit_ignore_globs_override_config(tmp_path: Path):
    _write(tmp_path / "keep.md", GUIDE.format(title="Keep"))
    _write(tmp_path / "drafts" / "one.md", GUIDE.format(title="One"))
    _write(tmp_path / ".okf" / "config.yml", "ignore: [drafts]\n")
    assert _relative(tmp_path, iter_markdown(tmp_path, ignore_globs=())) == ["drafts/one.md", "keep.md"]


def test_exclude_prunes_a_directory(tmp_path: Path):
    _write(tmp_path / "keep.md", GUIDE.format(title="Keep"))
    _write(tmp_path / "site" / "page.md", GUIDE.format(title="Page"))
    assert _relative(tmp_path, iter_markdown(tmp_path, exclude=tmp_path / "site")) == ["keep.md"]
    assert _relative(tmp_path, iter_markdown(tmp_path, exclude=tmp_path)) == ["keep.md", "site/page.md"]


def test_results_are_sorted_by_relative_posix_path(tmp_path: Path):
    for name in ["b.md", "a/z.md", "a-b.md", "a/index.md", "index.md", "log.md"]:
        _write(tmp_path / name, GUIDE.format(title="X"))
    assert _relative(tmp_path, iter_markdown(tmp_path)) == ["a-b.md", "a/index.md", "a/z.md", "b.md", "index.md", "log.md"]
    assert _relative(tmp_path, iter_concept_paths(tmp_path)) == ["a-b.md", "a/z.md", "b.md"]
    walk = walk_bundle(tmp_path)
    assert _relative(tmp_path, list(walk.index_files)) == ["a/index.md", "index.md"]
    assert _relative(tmp_path, list(walk.log_files)) == ["log.md"]


def test_symlinked_directory_is_not_followed_but_symlinked_file_is(tmp_path: Path):
    outside = tmp_path / "outside"
    _write(outside / "o.md", GUIDE.format(title="Outside"))
    bundle = tmp_path / "bundle"
    _write(bundle / "a.md", GUIDE.format(title="A"))
    (bundle / "linked").symlink_to(outside, target_is_directory=True)
    (bundle / "alias.md").symlink_to(outside / "o.md")
    assert _relative(bundle, iter_markdown(bundle)) == ["a.md", "alias.md"]


def test_relative_root_gives_absolute_paths_and_same_ids(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _write(tmp_path / "a.md", GUIDE.format(title="A"))
    _write(tmp_path / "sub" / "b.md", GUIDE.format(title="B"))
    absolute = walk_bundle(tmp_path)
    monkeypatch.chdir(tmp_path)
    relative = walk_bundle(Path("."))
    assert relative.root == tmp_path.resolve()
    assert all(concept.path.is_absolute() for concept in relative.concepts)
    assert all(tmp_path.resolve() in concept.path.parents for concept in relative.concepts)
    assert [c.concept_id for c in relative.concepts] == [c.concept_id for c in absolute.concepts] == ["a", "sub/b"]


def test_is_ignored_matches_ancestor_directories():
    assert is_ignored("a/.cache/x.md", [])
    assert is_ignored("ops/incident/x.md", ["ops"])
    assert is_ignored("drafts/scratch-1.md", ["drafts/scratch-*"])
    assert not is_ignored("docs/x.md", ["ops"])


def test_legacy_scripts_accept_a_relative_bundle(tmp_path: Path, scripts_dir: Path):
    _write(tmp_path / "index.md", "# Knowledge\n")
    _write(tmp_path / "a.md", GUIDE.format(title="A"))
    _write(tmp_path / ".github" / "x.md", "no frontmatter\n")
    for script in ("reindex.py", "build_index.py"):
        proc = subprocess.run(
            [sys.executable, str(scripts_dir / script), "--bundle", "."],
            cwd=tmp_path,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        assert proc.returncode == 0, f"{script}: {proc.stderr}"
    assert "* [A](a.md) - A desc." in (tmp_path / "index.md").read_text(encoding="utf-8")
