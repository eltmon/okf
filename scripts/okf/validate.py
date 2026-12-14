"""OKF v0.2 conformance checks for okf.py validate (OKF v0.2 §11).

Conformance means: every concept has parseable YAML frontmatter with a
non-empty `type`, and reserved files follow their structure rules. Broken
links, missing descriptions, missing indexes, unknown types and unknown keys
are not conformance problems; okf.py lint reports the house checks.

Every finding here is ERROR tier. The walker's per-file errors (E_FRONTMATTER_PARSE,
E_ENCODING, E_READ) pass through unchanged.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from okf.findings import ERROR, Finding, sort_findings
from okf.model import ConceptDocument
from okf.walk import walk_bundle

CODES: dict[str, str] = {
    "E_FRONTMATTER_PARSE": "a concept has no parseable YAML frontmatter mapping",
    "E_ENCODING": "a markdown file is not valid UTF-8",
    "E_READ": "a markdown file cannot be read",
    "E_TYPE_MISSING": "a concept's frontmatter has no type",
    "E_TYPE_EMPTY": "a concept's type is empty",
}


def _relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _is_empty_type(value: Any) -> bool:
    """D12: None, a blank string, or an empty list or mapping. Any other value is a type."""
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, dict)):
        return not value
    return False


def _check_type(concept: ConceptDocument, root: Path) -> list[Finding]:
    relative = _relative(root, concept.path)
    if "type" not in concept.frontmatter:
        return [Finding(ERROR, "E_TYPE_MISSING", relative, "missing required type frontmatter field")]
    if _is_empty_type(concept.frontmatter["type"]):
        return [Finding(ERROR, "E_TYPE_EMPTY", relative, "type frontmatter field is empty")]
    return []


def validate_bundle(bundle_root: Path, *, ignore_globs: Sequence[str] | None = None) -> list[Finding]:
    """Return the bundle's conformance findings, sorted by (path, code, message)."""
    walk = walk_bundle(bundle_root, ignore_globs=ignore_globs)
    findings = [Finding(ERROR, error.code, error.path, error.message) for error in walk.errors]
    for concept in walk.concepts:
        findings += _check_type(concept, walk.root)
    return sort_findings(findings)
