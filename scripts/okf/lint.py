"""Deterministic house checks for okf.py lint (L_* codes).

These checks are not OKF v0.2 conformance rules; okf.py validate covers
conformance. Every finding is LINT tier and advisory, except that
`okf.py lint --gate` fails on a finding whose code is in the effective gate:
`.okf/config.yml` `lint.gate` when that key is present (even an empty list),
otherwise DEFAULT_GATE.

Settings come from the optional `lint` mapping in `.okf/config.yml`:
`gate` (a list of lint codes) and `oversized_tokens` (a positive integer).
A `lint:` key with no value counts as absent. load_lint_settings never raises;
it returns the default settings together with the problems it found, and
okf.py lint refuses to run while there are any.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from okf.config import CONFIG_PATH, load_config
from okf.findings import LINT, Finding, sort_findings
from okf.links import markdown_links, resolve_concept_link
from okf.model import ConceptDocument
from okf.walk import walk_bundle

CODES: dict[str, str] = {
    "L_DESCRIPTION_MISSING": "a concept has no description",
    "L_LINK_TARGET_MISSING": "a concept links to a concept that does not exist yet",
}
DEFAULT_GATE = frozenset({"L_INBOUND_INVALID", "L_INBOUND_UNRESOLVED", "L_SECTION_ID_DUPLICATE", "L_SECTION_ID_INVALID"})
DEFAULT_OVERSIZED_TOKENS = 4000


@dataclass(frozen=True)
class LintSettings:
    gate: frozenset[str] = DEFAULT_GATE
    oversized_tokens: int = DEFAULT_OVERSIZED_TOKENS
    ignore: tuple[str, ...] = ()


@dataclass(frozen=True)
class LintResult:
    findings: list[Finding] = field(default_factory=list)
    skipped: int = 0  # walked files that do not parse (okf.py validate reports them)


def _known_codes() -> frozenset[str]:
    return frozenset(CODES) | DEFAULT_GATE


def _parse_gate(raw: Any, errors: list[str]) -> frozenset[str] | None:
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        errors.append("lint.gate must be a list of lint codes")
        return None
    known = _known_codes()
    unknown = [code for code in dict.fromkeys(raw) if code not in known]
    errors.extend(f"lint.gate has unknown code {code}" for code in unknown)
    return None if unknown else frozenset(raw)


def _parse_oversized(raw: Any, errors: list[str]) -> int | None:
    if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0:
        errors.append("lint.oversized_tokens must be a positive integer")
        return None
    return raw


def load_lint_settings(bundle_root: Path) -> tuple[LintSettings, list[str]]:
    """Return the bundle's lint settings and its config problems (messages without the `.okf/config.yml ` prefix).

    When there is any problem the settings are the defaults with the config's ignore globs.
    """
    config = load_config(bundle_root)
    errors = [error.removeprefix(f"{CONFIG_PATH} ") for error in config.errors]
    raw_lint = config.data.get("lint")
    gate: frozenset[str] | None = DEFAULT_GATE
    oversized: int | None = DEFAULT_OVERSIZED_TOKENS
    if raw_lint is not None and not isinstance(raw_lint, dict):
        errors.append("lint must be a mapping")
    elif raw_lint is not None:
        if "gate" in raw_lint:
            gate = _parse_gate(raw_lint["gate"], errors)
        if "oversized_tokens" in raw_lint:
            oversized = _parse_oversized(raw_lint["oversized_tokens"], errors)
    if errors or gate is None or oversized is None:
        return LintSettings(ignore=config.ignore), errors
    return LintSettings(gate=gate, oversized_tokens=oversized, ignore=config.ignore), errors


def _relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _check_description(concept: ConceptDocument, relative: str) -> list[Finding]:
    description = concept.frontmatter.get("description")
    if isinstance(description, str) and description.strip():
        return []
    return [Finding(LINT, "L_DESCRIPTION_MISSING", relative, "missing recommended description")]


def _check_link_targets(concept: ConceptDocument, relative: str, root: Path) -> list[Finding]:
    """D13: one finding per distinct missing target; a target is present when <bundle>/<target>.md is a file."""
    missing: dict[str, None] = {}
    for link in markdown_links(concept.body):
        target = resolve_concept_link(concept.path, link, root)
        if target is not None and not (root / f"{target}.md").is_file():
            missing[target] = None
    return [
        Finding(
            LINT,
            "L_LINK_TARGET_MISSING",
            relative,
            f"link target {target}.md does not exist; write the concept or fix the link",
        )
        for target in missing
    ]


def lint_bundle(bundle_root: Path, settings: LintSettings) -> LintResult:
    """Walk the bundle once and return its sorted lint findings."""
    walk = walk_bundle(bundle_root, ignore_globs=settings.ignore)
    findings: list[Finding] = []
    for concept in walk.concepts:
        relative = _relative(walk.root, concept.path)
        findings += _check_description(concept, relative)
        findings += _check_link_targets(concept, relative, walk.root)
    return LintResult(findings=sort_findings(findings), skipped=len(walk.errors))
