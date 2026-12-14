"""OKF concept documents and concept IDs."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from okf.frontmatter import OkfError, read_text, split_frontmatter

RESERVED_FILENAMES = {"index.md", "log.md"}


@dataclass(frozen=True)
class ConceptDocument:
    path: Path
    concept_id: str
    frontmatter: dict[str, Any]
    body: str


def concept_id_for_path(path: Path, bundle_root: Path | None = None) -> str:
    relative = path if bundle_root is None else path.relative_to(bundle_root)
    if relative.name in RESERVED_FILENAMES:
        raise OkfError(f"{relative.as_posix()} is a reserved OKF filename")
    if relative.suffix != ".md":
        raise OkfError(f"{relative.as_posix()} is not a markdown concept")
    return relative.with_suffix("").as_posix()


def parse_concept(path: Path, bundle_root: Path | None = None) -> ConceptDocument:
    frontmatter, body = split_frontmatter(read_text(path))
    return ConceptDocument(
        path=path,
        concept_id=concept_id_for_path(path, bundle_root),
        frontmatter=frontmatter,
        body=body,
    )
