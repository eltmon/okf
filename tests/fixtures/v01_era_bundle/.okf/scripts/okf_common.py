#!/usr/bin/env python3
"""Shared OKF parsing, linking, and hashing helpers."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path, PurePosixPath
import re
from typing import Any, Iterable

import yaml


RESERVED_FILENAMES = {"index.md", "log.md"}
FRONTMATTER_DELIMITER = "---"
LINK_PATTERN = re.compile(r"(?<!!)\[[^\]]+\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


class OkfError(ValueError):
    """Raised when an OKF document cannot be parsed."""


@dataclass(frozen=True)
class ConceptDocument:
    path: Path
    concept_id: str
    frontmatter: dict[str, Any]
    body: str


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def strip_trailing_space(text: str) -> str:
    return "\n".join(line.rstrip() for line in normalize_newlines(text).split("\n")).rstrip() + "\n"


def split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    normalized = normalize_newlines(text)
    lines = normalized.split("\n")
    if not lines or lines[0] != FRONTMATTER_DELIMITER:
        raise OkfError("concept is missing YAML frontmatter")

    closing_index = None
    for index, line in enumerate(lines[1:], start=1):
        if line == FRONTMATTER_DELIMITER:
            closing_index = index
            break

    if closing_index is None:
        raise OkfError("concept frontmatter is missing closing delimiter")

    raw_frontmatter = "\n".join(lines[1:closing_index])
    parsed = yaml.safe_load(raw_frontmatter) if raw_frontmatter.strip() else {}
    if not isinstance(parsed, dict):
        raise OkfError("concept frontmatter must be a mapping")

    body = "\n".join(lines[closing_index + 1 :])
    if body.startswith("\n"):
        body = body[1:]
    return parsed, body


def dump_frontmatter(frontmatter: dict[str, Any]) -> str:
    return yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True).strip()


def serialize_concept(frontmatter: dict[str, Any], body: str) -> str:
    return f"{FRONTMATTER_DELIMITER}\n{dump_frontmatter(frontmatter)}\n{FRONTMATTER_DELIMITER}\n\n{normalize_newlines(body).lstrip()}"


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


def _body_without_fenced_code(body: str) -> str:
    output: list[str] = []
    in_fence = False
    for line in normalize_newlines(body).split("\n"):
        if line.startswith("```") or line.startswith("~~~"):
            in_fence = not in_fence
            output.append("")
            continue
        output.append("" if in_fence else line)
    return "\n".join(output)


def markdown_links(body: str) -> list[str]:
    searchable = _body_without_fenced_code(body)
    return [match.group(1).split("#", 1)[0] for match in LINK_PATTERN.finditer(searchable)]


def _is_external_link(target: str) -> bool:
    lowered = target.lower()
    return (
        lowered.startswith("http://")
        or lowered.startswith("https://")
        or lowered.startswith("mailto:")
        or lowered.startswith("tel:")
        or target.startswith("#")
        or target == ""
    )


def resolve_concept_link(source_path: Path, target: str, bundle_root: Path) -> str | None:
    clean_target = target.split("#", 1)[0]
    if _is_external_link(clean_target):
        return None

    if clean_target.startswith("/"):
        candidate = PurePosixPath(clean_target[1:])
    else:
        source_relative = source_path.relative_to(bundle_root)
        candidate = PurePosixPath(source_relative.parent.as_posix()) / clean_target

    normalized_parts: list[str] = []
    for part in candidate.parts:
        if part in ("", "."):
            continue
        if part == "..":
            if normalized_parts:
                normalized_parts.pop()
            continue
        normalized_parts.append(part)

    normalized = PurePosixPath(*normalized_parts)
    if normalized.suffix != ".md":
        return None
    if normalized.name in RESERVED_FILENAMES:
        return None
    return normalized.with_suffix("").as_posix()


def resolved_concept_links(source_path: Path, body: str, bundle_root: Path) -> list[str]:
    return [
        concept_id
        for concept_id in (resolve_concept_link(source_path, link, bundle_root) for link in markdown_links(body))
        if concept_id is not None
    ]


def normalized_content(frontmatter: dict[str, Any], body: str) -> str:
    stable_frontmatter = {key: value for key, value in frontmatter.items() if key != "timestamp"}
    dumped = yaml.safe_dump(stable_frontmatter, sort_keys=True, allow_unicode=True).strip()
    return strip_trailing_space(f"{dumped}\n\n{body}")


def normalized_content_hash(frontmatter: dict[str, Any], body: str) -> str:
    digest = hashlib.sha256(normalized_content(frontmatter, body).encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def iter_concept_paths(bundle_root: Path) -> Iterable[Path]:
    for path in sorted(bundle_root.rglob("*.md")):
        if path.name not in RESERVED_FILENAMES:
            yield path


# Moved verbatim from publish_markdown.py lines 15, 17, 18, 38-39 and 99-101.
FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})\s*([^\s`]*)")
HEADING = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*$")
HEADING_CLOSE = re.compile(r"(?:^|[ \t]+)#+$")
SECTION_ATTRIBUTE = re.compile(r"(?:^|[ \t]+)\{#([^\s{}]*)\}$")
SECTION_ID = re.compile(r"^(?!fn-|fnref-)[a-z][a-z0-9-]*$")


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def closes_fence(line: str, fence: str) -> bool:
    stripped = line.strip()
    return len(stripped) >= len(fence) and set(stripped) == {fence[0]} and len(line) - len(line.lstrip(" ")) <= 3


def is_valid_section_id(value: str) -> bool:
    return SECTION_ID.match(value) is not None


def parse_heading_text(raw: str) -> tuple[str, str | None, str | None]:
    """Return (display text, section ID or None, invalid attribute content or None) for heading text."""
    text = HEADING_CLOSE.sub("", raw).strip()
    match = SECTION_ATTRIBUTE.search(text)
    if match is None:
        return text, None, None
    candidate = match.group(1)
    if not is_valid_section_id(candidate):
        return text, None, candidate
    return HEADING_CLOSE.sub("", text[: match.start()]).strip(), candidate, None


@dataclass(frozen=True)
class Section:
    level: int  # 1-6
    text: str  # display text, attribute block removed
    section_id: str | None  # valid explicit ID, else None
    invalid_id: str | None  # attribute content that failed the grammar, else None
    line: int  # 1-based body line of the heading
    end_line: int  # 1-based last body line of the section, inclusive


def body_sections(body: str) -> list[Section]:
    """Return every top-level ATX heading of ``body`` as a Section, in order."""
    lines = normalize_newlines(body).split("\n")
    headings: list[tuple[int, int, str, str | None, str | None]] = []
    fence: str | None = None
    for number, line in enumerate(lines, start=1):
        if fence is not None:
            if closes_fence(line, fence):
                fence = None
            continue
        fence_match = FENCE_OPEN.match(line)
        if fence_match:
            fence = fence_match.group(1)
            continue
        heading_match = HEADING.match(line)
        if heading_match:
            text, section_id, invalid_id = parse_heading_text(heading_match.group(2) or "")
            headings.append((len(heading_match.group(1)), number, text, section_id, invalid_id))

    sections: list[Section] = []
    for index, (level, number, text, section_id, invalid_id) in enumerate(headings):
        end = len(lines)
        for next_level, next_number, *_ in headings[index + 1 :]:
            if next_level <= level:
                end = next_number - 1
                break
        while end > number and not lines[end - 1].strip():
            end -= 1
        sections.append(Section(level, text, section_id, invalid_id, number, end))
    return sections


def section_text(body: str, section: Section) -> str:
    lines = normalize_newlines(body).split("\n")
    return "\n".join(lines[section.line - 1 : section.end_line]) + "\n"


ADDRESS_SEGMENT = re.compile(r"^[^\s#/\\]+$")


def parse_address(address: str) -> tuple[str, str | None] | None:
    """Split ``concept-id`` or ``concept-id#section-id``; return None when malformed."""
    concept_id, hash_sign, section_id = address.partition("#")
    segments = concept_id.split("/")
    if not concept_id or concept_id.endswith(".md"):
        return None
    if any(not ADDRESS_SEGMENT.match(s) or s in (".", "..") or s.startswith(".") for s in segments):
        return None
    if hash_sign and not is_valid_section_id(section_id):
        return None
    return concept_id, (section_id if hash_sign else None)


@dataclass(frozen=True)
class AddressResolution:
    status: str  # "ok" | "malformed" | "concept-missing" | "section-missing"
    concept_id: str  # "" when malformed
    section_id: str | None
    reason: str  # "" when ok
    concept: ConceptDocument | None  # set when the concept parsed
    section: Section | None  # set when ok and a section was asked for


def resolve_address(bundle_root: Path, address: str) -> AddressResolution:
    """Resolve ``address`` against the bundle at ``bundle_root``."""
    parsed = parse_address(address)
    if parsed is None:
        return AddressResolution(
            "malformed",
            "",
            None,
            "the address is malformed; use concept-id or concept-id#section-id",
            None,
            None,
        )
    concept_id, section_id = parsed
    path = bundle_root / f"{concept_id}.md"
    if f"{concept_id.rsplit('/', 1)[-1]}.md" in RESERVED_FILENAMES or not path.is_file():
        return AddressResolution(
            "concept-missing", concept_id, section_id, f"concept {concept_id} does not exist", None, None
        )
    try:
        concept = parse_concept(path, bundle_root)
    except (OkfError, yaml.YAMLError, UnicodeDecodeError):
        return AddressResolution(
            "concept-missing", concept_id, section_id, f"concept {concept_id} does not parse", None, None
        )
    if section_id is None:
        return AddressResolution("ok", concept_id, None, "", concept, None)
    sections = body_sections(concept.body)
    for section in sections:
        if section.section_id == section_id:
            return AddressResolution("ok", concept_id, section_id, "", concept, section)
    reason = f"concept {concept_id} has no section ID {section_id}"
    for section in sections:
        if section.section_id is None and slugify(section.text) == section_id:
            reason += f'; heading "{section.text}" could take {{#{section_id}}}'
            break
    return AddressResolution("section-missing", concept_id, section_id, reason, concept, None)


INBOUND_FILE = "references/inbound.yaml"
INBOUND_VERSION = "0.1"
INBOUND_KEYS = {"okf_inbound_version", "documents"}
INBOUND_DOCUMENT_KEYS = {"title", "url", "visibility", "cites"}


@dataclass(frozen=True)
class InboundDocument:
    title: str
    url: str  # "" when absent
    visibility: str  # "public" | "private"
    cites: tuple[str, ...]


def load_inbound(bundle_root: Path) -> tuple[tuple[InboundDocument, ...], list[str]]:
    """Return (documents, errors). An absent file gives ((), []). Any error gives ((), errors)."""
    path = bundle_root / INBOUND_FILE
    if not path.is_file():
        return (), []
    try:
        data = yaml.safe_load(read_text(path))
    except (yaml.YAMLError, UnicodeDecodeError):
        return (), ["does not parse as YAML"]
    if not isinstance(data, dict):
        return (), ["top level must be a mapping"]

    errors = [f"unknown key {key}" for key in sorted(str(key) for key in data if key not in INBOUND_KEYS)]
    if data.get("okf_inbound_version") != INBOUND_VERSION:
        errors.append(f'okf_inbound_version must be the string "{INBOUND_VERSION}"')
    entries = data.get("documents")
    if not isinstance(entries, list):
        errors.append("documents must be a list")
        entries = []

    documents: list[InboundDocument] = []
    for index, entry in enumerate(entries):
        where = f"documents[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{where} must be a mapping")
            continue
        errors.extend(
            f"{where} has unknown key {key}"
            for key in sorted(str(key) for key in entry if key not in INBOUND_DOCUMENT_KEYS)
        )
        title = entry.get("title")
        if not isinstance(title, str) or not title:
            errors.append(f"{where}.title must be a non-empty string")
        url = entry.get("url", "")
        if not isinstance(url, str):
            errors.append(f"{where}.url must be a string")
        visibility = entry.get("visibility", "private")
        if visibility not in ("public", "private"):
            errors.append(f"{where}.visibility must be public or private")
        cites = entry.get("cites")
        if not isinstance(cites, list) or not cites or not all(isinstance(cite, str) for cite in cites):
            errors.append(f"{where}.cites must be a non-empty list of strings")
        if not errors:
            documents.append(InboundDocument(title, url, visibility, tuple(cites)))
    if errors:
        return (), errors
    return tuple(documents), []
