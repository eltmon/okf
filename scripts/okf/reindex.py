"""Regenerate the marker-delimited listing sections of a bundle's index.md files (PRD D9).

Only the root and directories that directly hold a valid concept get an
index.md. A child directory is listed only when a valid concept exists
beneath it; its description comes from its own index.md. Directories are
processed deepest first, and files that do not parse are returned as errors.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

from okf.walk import BundleWalk, WalkError, walk_bundle

BEGIN = "<!-- OKF:INDEX:BEGIN -->"
END = "<!-- OKF:INDEX:END -->"
TITLE_LINE = re.compile(r"^#\s+(.+?)\s*$")
PROSE_SKIP_PREFIXES = ("#", "<!--", "* [", "- [")


@dataclass(frozen=True)
class ReindexResult:
    changed: int
    errors: tuple[WalkError, ...]


def relative_link(from_dir: Path, target: Path) -> str:
    return target.relative_to(from_dir).as_posix() if target.is_relative_to(from_dir) else target.as_posix()


def describe_directory(directory: Path) -> str:
    """Describe a child directory for its parent's listing (PRD §4.9).

    A level-1 heading in directory/index.md other than `Index` wins; then the
    first prose line; then `Subdirectory`.
    """
    try:
        text = (directory / "index.md").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return "Subdirectory"
    lines = text.replace("\r\n", "\n").split("\n")
    if lines and lines[0] == "---":
        closing = next((index for index in range(1, len(lines)) if lines[index] == "---"), None)
        if closing is not None:
            lines = lines[closing + 1 :]
    title = next((match.group(1) for match in map(TITLE_LINE.match, lines) if match), None)
    if title is not None and title.lower() != "index":
        return title
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith(PROSE_SKIP_PREFIXES):
            return stripped
    return "Subdirectory"


def listing_for_directory(bundle_root: Path, directory: Path, walk: BundleWalk | None = None) -> str:
    root = bundle_root.resolve()
    directory = directory.resolve()
    if walk is None:
        walk = walk_bundle(root)
    lines: list[str] = []
    child_dirs = sorted(
        {
            concept.path.parent.relative_to(directory).parts[0]
            for concept in walk.concepts
            if directory in concept.path.parents and concept.path.parent != directory
        }
    )
    for name in child_dirs:
        lines.append(f"* [{name}/]({name}/) - {describe_directory(directory / name)}")

    for concept in sorted((c for c in walk.concepts if c.path.parent == directory), key=lambda c: c.path.name):
        title = str(concept.frontmatter.get("title") or concept.concept_id.rsplit("/", 1)[-1])
        description = str(concept.frontmatter.get("description") or "")
        suffix = f" - {description}" if description else ""
        lines.append(f"* [{title}]({concept.path.name}){suffix}")

    return "\n".join(lines) + ("\n" if lines else "")


def replace_marked_section(existing: str, generated: str) -> str:
    if BEGIN in existing and END in existing:
        before, rest = existing.split(BEGIN, 1)
        _old, after = rest.split(END, 1)
        return f"{before}{BEGIN}\n{generated}{END}{after}"
    if existing and not existing.endswith("\n"):
        existing += "\n"
    return f"{existing}{BEGIN}\n{generated}{END}\n"


def reindex_directory(bundle_root: Path, directory: Path, walk: BundleWalk | None = None) -> bool:
    index_path = directory / "index.md"
    existing = index_path.read_text(encoding="utf-8") if index_path.exists() else "# Index\n\n"
    generated = listing_for_directory(bundle_root, directory, walk)
    updated = replace_marked_section(existing, generated)
    if updated != existing:
        index_path.write_text(updated, encoding="utf-8")
        return True
    return False


def directories_to_index(bundle_root: Path, walk: BundleWalk | None = None) -> list[Path]:
    """Return the root plus every directory that directly holds a valid concept, deepest first."""
    root = bundle_root.resolve()
    if walk is None:
        walk = walk_bundle(root)
    directories = {root} | {concept.path.parent for concept in walk.concepts}
    return sorted(directories, key=lambda path: (-len(path.parts), path.as_posix()))


def reindex_bundle(bundle_root: Path) -> ReindexResult:
    """Regenerate every index.md listing in the bundle; files that do not parse become errors."""
    root = bundle_root.resolve()
    walk = walk_bundle(root)
    changed = 0
    for directory in directories_to_index(root, walk):
        changed += 1 if reindex_directory(root, directory, walk) else 0
    return ReindexResult(changed=changed, errors=walk.errors)
