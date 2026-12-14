"""The reading path: grammar, order file and renderer (PRD OKF-13 WI-1).

A reading path lists every page once, in reading order, grouped into parts.
Overdeck's `/wiki` skill looks for it at `wiki/toc.md`, else `toc.md` at the
bundle root (CANDIDATES), and parses it with the grammar `parse_reading_path`
implements: a line matching FENCE toggles a fenced block (skipped), and a
non-fenced line matching ENTRY is a numbered link entry.

`okf.py reindex` (WI-2) and `okf.py lint` (WI-3) build on this module; it
holds no reindex or lint wiring itself, and it does not import okf.lint.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import posixpath
import re
from typing import Mapping, Sequence

import yaml

from okf.frontmatter import normalize_newlines
from okf.index import is_source
from okf.model import ConceptDocument
from okf.walk import BundleWalk

PATH_BEGIN = "<!-- OKF:PATH:BEGIN -->"
PATH_END = "<!-- OKF:PATH:END -->"
ORDER_FILE = ".okf/reading-path.yml"
CANDIDATES = ("wiki/toc.md", "toc.md")
ROOT_EXEMPT = frozenset({"README", "CONTRIBUTING", "CLAUDE", "AGENTS", "schema"})

FENCE = re.compile(r"^\s*```")
ENTRY = re.compile(r"^\s*(\d+)\.\s+\[(.+?)\]\(([^)\s#]+)\)(.*)$")

_ORDER_TOP_KEYS = {"parts"}
_ORDER_PART_KEYS = {"title", "intro", "concepts"}


@dataclass(frozen=True)
class PathEntry:
    number: int
    title: str
    href: str
    line: int  # 1-based line in the text passed to parse_reading_path


@dataclass(frozen=True)
class PathPart:
    title: str
    intro: str
    concepts: tuple[str, ...]  # concept IDs, normalized (no leading "/", no ".md")


def parse_reading_path(text: str) -> list[PathEntry]:
    """Parse a reading path's entries, skipping fenced lines (fact 17)."""
    entries: list[PathEntry] = []
    in_fence = False
    for index, line in enumerate(normalize_newlines(text).split("\n")):
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = ENTRY.match(line)
        if match is None:
            continue
        entries.append(PathEntry(number=int(match.group(1)), title=match.group(2), href=match.group(3), line=index + 1))
    return entries


def _normalize_concept_id(value: str) -> str:
    stripped = value.removeprefix("/")
    if stripped.endswith(".md"):
        stripped = stripped[: -len(".md")]
    return stripped


def load_order(bundle_root: Path) -> tuple[list[PathPart] | None, list[str]]:
    """Load and validate .okf/reading-path.yml (D3). Returns (None, []) when absent."""
    path = bundle_root / ORDER_FILE
    if not path.is_file():
        return None, []
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        return None, [f"does not parse: {' '.join(str(error).split())}"]

    if not isinstance(raw, dict):
        return None, ["must be a mapping"]

    problems: list[str] = [f"unknown key {key} at top level" for key in raw if key not in _ORDER_TOP_KEYS]

    parts_raw = raw.get("parts")
    if not isinstance(parts_raw, list) or not parts_raw:
        problems.append("parts must be a non-empty list")
        return None, problems

    parts: list[PathPart] = []
    for index, part_raw in enumerate(parts_raw):
        if not isinstance(part_raw, dict):
            problems.append(f"parts[{index}] must be a mapping")
            continue
        problems.extend(f"unknown key {key} in parts[{index}]" for key in part_raw if key not in _ORDER_PART_KEYS)

        title = part_raw.get("title")
        if not isinstance(title, str) or not title.strip():
            problems.append(f"parts[{index}].title must be a non-empty string")
            title = None

        intro_raw = part_raw.get("intro", "")
        if intro_raw is None:
            intro_raw = ""
        if not isinstance(intro_raw, str):
            problems.append(f"parts[{index}].intro must be a string")
            intro_raw = ""

        concepts_raw = part_raw.get("concepts")
        if not isinstance(concepts_raw, list) or not concepts_raw:
            problems.append(f"parts[{index}].concepts must be a non-empty list of concept IDs")
            concepts_raw = []
        concept_ids: list[str] = []
        for concept in concepts_raw:
            if not isinstance(concept, str) or not concept:
                problems.append(f"parts[{index}].concepts must be a non-empty list of concept IDs")
                continue
            concept_ids.append(_normalize_concept_id(concept))

        if title is not None:
            parts.append(PathPart(title=title, intro=intro_raw.strip(), concepts=tuple(concept_ids)))

    if problems:
        return None, problems
    return parts, []


def reading_path_file(bundle_root: Path) -> str | None:
    """The first CANDIDATES name that is a file under the bundle, else None (D2)."""
    for candidate in CANDIDATES:
        if (bundle_root / candidate).is_file():
            return candidate
    return None


def target_file(bundle_root: Path) -> str:
    """Where the reading path lives or would be created (D2)."""
    existing = reading_path_file(bundle_root)
    if existing is not None:
        return existing
    return CANDIDATES[0] if (bundle_root / "wiki").is_dir() else CANDIDATES[1]


def render_section(
    toc_rel: str,
    parts: Sequence[PathPart],
    concepts: Mapping[str, ConceptDocument],
) -> tuple[str, list[str]]:
    """Build D5's generated text (between the PATH markers, without them)."""
    toc_dir = posixpath.dirname(toc_rel)
    warnings: list[str] = []
    part_blocks: list[str] = []
    number = 0
    for part in parts:
        entry_lines: list[str] = []
        for concept_id in part.concepts:
            number += 1
            href = posixpath.relpath(f"{concept_id}.md", toc_dir or ".")
            concept = concepts.get(concept_id)
            if concept is None:
                warnings.append(f"{ORDER_FILE} lists {concept_id}, which is not a concept")
                title = concept_id.rsplit("/", 1)[-1]
                description = ""
            else:
                title = str(concept.frontmatter.get("title") or concept_id.rsplit("/", 1)[-1])
                description = " ".join(str(concept.frontmatter.get("description") or "").split())
            suffix = f" — {description}" if description else ""
            entry_lines.append(f"{number}. [{title}]({href}){suffix}")

        pieces = [f"## {part.title}"]
        intro = " ".join(part.intro.split())
        if intro:
            pieces.append(intro)
        pieces.append("\n".join(entry_lines))
        part_blocks.append("\n\n".join(pieces))

    section = "\n\n".join(part_blocks) + "\n"
    return section, warnings


def required_ids(walk: BundleWalk, toc_rel: str) -> list[str]:
    """Every concept D7 requires the reading path at toc_rel to list."""
    toc_id = toc_rel[: -len(".md")]
    prefix = posixpath.dirname(toc_rel)
    ids: list[str] = []
    for concept in walk.concepts:
        concept_id = concept.concept_id
        if prefix and not concept_id.startswith(prefix + "/"):
            continue
        if concept_id == toc_id:
            continue
        if is_source(concept.frontmatter):
            continue
        if "/" not in concept_id and concept_id in ROOT_EXEMPT:
            continue
        ids.append(concept_id)
    return sorted(ids)
