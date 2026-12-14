"""Bundle walking: list the markdown files of an OKF bundle."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

from okf.model import RESERVED_FILENAMES


def iter_concept_paths(bundle_root: Path) -> Iterable[Path]:
    for path in sorted(bundle_root.rglob("*.md")):
        if path.name not in RESERVED_FILENAMES:
            yield path
