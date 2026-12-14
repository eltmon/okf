"""Regenerate the marker-delimited listing sections of a bundle's index.md files."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from okf.model import parse_concept
from okf.walk import WalkError, iter_concept_paths

BEGIN = "<!-- OKF:INDEX:BEGIN -->"
END = "<!-- OKF:INDEX:END -->"


@dataclass(frozen=True)
class ReindexResult:
    changed: int
    errors: tuple[WalkError, ...]


def relative_link(from_dir: Path, target: Path) -> str:
    return target.relative_to(from_dir).as_posix() if target.is_relative_to(from_dir) else target.as_posix()


def listing_for_directory(bundle_root: Path, directory: Path) -> str:
    lines: list[str] = []
    child_dirs = sorted(path for path in directory.iterdir() if path.is_dir() and path.name not in {".okf-index", ".git", ".okf"})
    child_concepts = sorted(path for path in directory.glob("*.md") if path.name not in {"index.md", "log.md"})

    for child in child_dirs:
        lines.append(f"* [{child.name}/]({child.name}/) - Subdirectory")

    for concept_path in child_concepts:
        concept = parse_concept(concept_path, bundle_root)
        title = str(concept.frontmatter.get("title") or concept.concept_id.rsplit("/", 1)[-1])
        description = str(concept.frontmatter.get("description") or "")
        suffix = f" - {description}" if description else ""
        lines.append(f"* [{title}]({concept_path.name}){suffix}")

    return "\n".join(lines) + ("\n" if lines else "")


def replace_marked_section(existing: str, generated: str) -> str:
    if BEGIN in existing and END in existing:
        before, rest = existing.split(BEGIN, 1)
        _old, after = rest.split(END, 1)
        return f"{before}{BEGIN}\n{generated}{END}{after}"
    if existing and not existing.endswith("\n"):
        existing += "\n"
    return f"{existing}{BEGIN}\n{generated}{END}\n"


def reindex_directory(bundle_root: Path, directory: Path) -> bool:
    index_path = directory / "index.md"
    existing = index_path.read_text(encoding="utf-8") if index_path.exists() else "# Index\n\n"
    generated = listing_for_directory(bundle_root, directory)
    updated = replace_marked_section(existing, generated)
    if updated != existing:
        index_path.write_text(updated, encoding="utf-8")
        return True
    return False


def directories_to_index(bundle_root: Path) -> list[Path]:
    directories = {bundle_root}
    for concept_path in iter_concept_paths(bundle_root):
        directories.add(concept_path.parent)
    return sorted(directories)


def reindex_bundle(bundle_root: Path) -> ReindexResult:
    """Regenerate every index.md listing in the bundle and return how many changed."""
    changed = 0
    for directory in directories_to_index(bundle_root):
        changed += 1 if reindex_directory(bundle_root, directory) else 0
    return ReindexResult(changed=changed, errors=())
