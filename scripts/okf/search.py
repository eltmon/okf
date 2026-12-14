"""Retrieval over a bundle: addresses, BM25, optional vectors (RRF) and optional mnemos.

search() never fails on retrieval problems; it degrades and says why in the
returned SearchResult (PRD OKF-3 §5.3, D7-D10):

- an address query (`concept-id#section-id`) returns that one section and never
  opens the index;
- a query with no BM25 hit returns tier `none` and the root index for navigation;
- Source concepts are excluded inside the ranked SQL unless include_sources;
- configuration problems come back as warning strings in backend["warnings"],
  which the command prints. The library prints nothing.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import sqlite3
from typing import Any

import yaml

from okf.config import BundleConfig, load_config
from okf.frontmatter import OkfError, split_frontmatter
from okf.index import concept_description, concept_title, open_index
from okf.model import _status, trust_tier
from okf.sections import parse_address, resolve_address, section_text

STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for", "from",
        "has", "have", "how", "i", "if", "in", "is", "it", "its", "of", "on", "or", "should", "that", "the",
        "this", "to", "was", "what", "when", "where", "which", "who", "why", "will", "with",
    }
)  # fmt: skip
RRF_K = 60
MNEMOS_TIMEOUT = 30
BACKENDS = ("builtin", "mnemos")
INDEX_BEGIN = "<!-- OKF:INDEX:BEGIN -->"
INDEX_END = "<!-- OKF:INDEX:END -->"
BM25_SQL = """
SELECT c.*, bm25(concepts_fts, 1.0, 2.0, 2.0, 1.0) AS score
FROM concepts_fts JOIN concepts c ON c.rowid = concepts_fts.rowid
WHERE concepts_fts MATCH ? AND (? OR c.is_source = 0)
ORDER BY score ASC, c.id ASC LIMIT ?
"""


@dataclass(frozen=True)
class Hit:
    concept_id: str  # for an address: the full address
    path: str
    type: str
    title: str
    description: str
    status: str
    trust_tier: str
    body: str  # full body; for an address, the section text
    source: str  # "bm25" | "vector" | "bm25+vector" | "mnemos" | "address"
    rank: int  # 1-based
    score: float | None
    section: str | None = None


@dataclass(frozen=True)
class SearchResult:
    query: str
    tier: str  # hybrid | bm25-only | mnemos | address | address-unresolved | none
    hits: tuple[Hit, ...]
    vectors: dict[str, Any]  # {"status": off|used|unavailable|skipped, "profile": str|None, "reason": str|None}
    backend: dict[str, Any]  # {"configured": builtin|mnemos, "used": builtin|mnemos, "reason": str|None, "warnings": [str]}
    navigation: str | None = None  # root index text for tier none
    error: str | None = None  # address-unresolved reason
    skipped_files: int = 0  # walk errors in the index


def fts_match(query: str) -> str | None:
    """Quote each word as an FTS5 string, drop stopwords unless that leaves none, join with OR (D8)."""
    terms = re.findall(r"\w+", query)
    if not terms:
        return None
    kept = [term for term in terms if term.lower() not in STOPWORDS] or terms
    return " OR ".join('"' + term.replace('"', '""') + '"' for term in kept)


def navigation_text(bundle_root: Path) -> str:
    """The root index.md marker section (or its whole body) for a query with no hit."""
    path = bundle_root / "index.md"
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return "(no root index.md)"
    try:
        _frontmatter, body = split_frontmatter(text)
    except (OkfError, yaml.YAMLError):  # a root index without usable frontmatter is still navigation text
        body = text
    if INDEX_BEGIN in body and INDEX_END in body.split(INDEX_BEGIN, 1)[1]:
        return body.split(INDEX_BEGIN, 1)[1].split(INDEX_END, 1)[0].strip("\n")
    return body.strip()


def _vectors(status: str, profile: str | None = None, reason: str | None = None) -> dict[str, Any]:
    return {"status": status, "profile": profile, "reason": reason}


def resolve_backend(config: BundleConfig, requested: str | None) -> dict[str, Any]:
    """Pick builtin or mnemos from the argument or .okf/config.yml `search.backend` (D9, D10)."""
    warnings = list(config.errors)
    configured = "builtin"
    if requested is not None:
        configured = requested if requested in BACKENDS else "builtin"
    else:
        section = config.data.get("search")
        if section is not None and not isinstance(section, dict):
            warnings.append("search must be a mapping; using builtin")
        elif isinstance(section, dict) and section.get("backend") is not None:
            if section["backend"] in BACKENDS:
                configured = section["backend"]
            else:
                warnings.append("search.backend must be builtin or mnemos; using builtin")
    return {"configured": configured, "used": "builtin", "reason": None, "warnings": warnings}


def _address_result(root: Path, query: str, backend: dict[str, Any]) -> SearchResult:
    resolution = resolve_address(root, query)
    if resolution.status != "ok" or resolution.concept is None or resolution.section is None:
        return SearchResult(query, "address-unresolved", (), _vectors("skipped"), backend, error=resolution.reason)
    frontmatter = resolution.concept.frontmatter
    hit = Hit(
        concept_id=query,
        path=f"{resolution.concept_id}.md",
        type=str(frontmatter.get("type") or ""),
        title=concept_title(frontmatter, resolution.concept_id),
        description=concept_description(frontmatter),
        status=_status(frontmatter.get("status")),
        trust_tier=trust_tier(frontmatter),
        body=section_text(resolution.concept.body, resolution.section),
        source="address",
        rank=1,
        score=None,
        section=resolution.section.section_id,
    )
    return SearchResult(query, "address", (hit,), _vectors("skipped"), backend)


def _row_hit(row: sqlite3.Row, source: str, rank: int, score: float | None) -> Hit:
    return Hit(
        concept_id=row["id"],
        path=row["path"],
        type=row["type"],
        title=row["title"],
        description=row["description"],
        status=row["status"],
        trust_tier=row["trust_tier"],
        body=row["body"],
        source=source,
        rank=rank,
        score=score,
    )


def bm25_hits(conn: sqlite3.Connection, match: str, limit: int, include_sources: bool) -> list[Hit]:
    rows = conn.execute(BM25_SQL, (match, int(include_sources), limit)).fetchall()
    return [_row_hit(row, "bm25", rank, float(row["score"])) for rank, row in enumerate(rows, start=1)]


def search(
    bundle_root: Path,
    query: str,
    *,
    limit: int = 10,
    include_sources: bool = False,
    profile: str | None = None,
    backend: str | None = None,
) -> SearchResult:
    root = bundle_root.resolve()
    config = load_config(root)
    backend_info = resolve_backend(config, backend)
    if "#" in query and parse_address(query) is not None:
        return _address_result(root, query, backend_info)

    conn, refresh = open_index(root, ignore_globs=config.ignore)
    try:
        skipped = len(refresh.errors)
        match = fts_match(query)
        hits = bm25_hits(conn, match, limit, include_sources) if match is not None else []
        if not hits:
            return SearchResult(
                query, "none", (), _vectors("skipped"), backend_info, navigation=navigation_text(root), skipped_files=skipped
            )
        return SearchResult(query, "bm25-only", tuple(hits), _vectors("off"), backend_info, skipped_files=skipped)
    finally:
        conn.close()
