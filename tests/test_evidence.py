"""okf.evidence: evidence header, real body content, and a budget that holds (PRD OKF-3 WI-6, FR-6, FR-7).

Tests build SearchResult values directly; no bundle or index is involved.
"""

from __future__ import annotations

from okf.evidence import EVIDENCE_HEADER, NO_MATCH_LABEL, choose_excerpt, render_json, render_prompt, truncate_lines
from okf.lint import estimated_tokens
from okf.search import Hit, SearchResult


def _hit(concept_id: str, body: str, rank: int = 1, description: str = "A concept.") -> Hit:
    return Hit(
        concept_id=concept_id,
        path=f"{concept_id}.md",
        type="Concept",
        title=concept_id.title(),
        description=description,
        status="stable",
        trust_tier="unverified",
        body=body,
        source="bm25",
        rank=rank,
        score=-1.0,
    )


def _result(hits: list[Hit], query: str = "zebra", tier: str = "bm25-only", **kwargs) -> SearchResult:
    defaults = {
        "vectors": {"status": "off", "profile": None, "reason": None},
        "backend": {"configured": "builtin", "used": "builtin", "reason": None, "warnings": []},
    }
    defaults.update(kwargs)
    return SearchResult(query=query, tier=tier, hits=tuple(hits), **defaults)


def _sectioned_body(sections: int, filler_chars: int, marker_section: int | None = None) -> str:
    parts = ["Intro paragraph.\n"]
    for number in range(sections):
        word = "zebra stripes" if number == marker_section else "filler"
        text = (f"{word} text line.\n" * (filler_chars // 18 + 1))[:filler_chars]
        parts.append(f"## Section {number} {{#s{number}}}\n\n{text}\n")
    return "\n".join(parts)


def _hit_ids(output: str) -> list[str]:
    return [line[3:] for line in output.splitlines() if line.startswith("## ") and not line.startswith("## Section")]


def test_prompt_has_header_and_full_body():
    output = render_prompt(_result([_hit("llm/lifecycle", "# Lifecycle\n\nIngest adds sources.\n")]), 2000)
    lines = output.splitlines()
    assert lines[0] == "tier: bm25-only"
    assert lines[1] == EVIDENCE_HEADER
    assert lines[2] == ""
    assert lines[3:9] == [
        "## llm/lifecycle",
        "type: Concept | trust: unverified | status: stable",
        "description: A concept.",
        "citation: llm/lifecycle.md",
        "body: full",
        "",
    ]
    assert "Ingest adds sources." in output
    assert output.endswith("Ingest adds sources.\n")


def test_description_line_omitted_when_empty():
    output = render_prompt(_result([_hit("a", "Body.\n", description="")]), 2000)
    assert not any(line.startswith("description:") for line in output.splitlines())


def test_budget_is_respected_for_every_budget():
    hits = [_hit(f"concept-{rank}", _sectioned_body(6, 500, marker_section=rank), rank=rank) for rank in range(1, 4)]
    assert all(len(hit.body) >= 3000 for hit in hits)
    result = _result(hits)
    for budget in range(200, 2001, 37):
        output = render_prompt(result, budget)
        assert estimated_tokens(output) <= budget, budget
        assert "## concept-1" in output, budget


def test_budget_holds_with_long_reasons_and_tier_none():
    reason = "x" * 160
    hits = [_hit(f"c{rank}", "word " * 4000, rank=rank) for rank in range(1, 11)]
    result = _result(
        hits,
        vectors={"status": "unavailable", "profile": "local", "reason": reason},
        backend={"configured": "mnemos", "used": "builtin", "reason": reason, "warnings": []},
    )
    none = _result([], tier="none", navigation="* [a](a.md) - " + "y" * 90 + "\n" * 1 + ("* [b](b.md)\n" * 400))
    for budget in range(200, 1200, 13):
        assert estimated_tokens(render_prompt(result, budget)) <= budget, budget
        assert estimated_tokens(render_prompt(none, budget)) <= budget, budget


def test_top_hit_gets_excerpt_not_skipped():
    body = _sectioned_body(20, 1000, marker_section=13)
    assert len(body) >= 20000
    output = render_prompt(_result([_hit("big", body)]), 400)
    assert "body: excerpt (best matching sections; full text at big.md)" in output
    assert "## Section 13 {#s13}" in output
    assert "zebra stripes" in output
    assert estimated_tokens(output) <= 400


def test_omitted_line():
    first = _hit("first", "Short body.\n", rank=1)
    second = _hit("second", "Other body.\n", rank=2, description="d" * 700)
    output = render_prompt(_result([first, second]), 200)
    assert "## first" in output and "## second" not in output
    assert output.splitlines()[-1] == "1 more hit(s) not shown for budget; raise --budget"
    assert estimated_tokens(output) <= 200


def test_body_omitted_when_no_excerpt_fits():
    """Some description length leaves room for the metadata but not for even a truncated excerpt."""
    omitted = []
    for length in range(300, 700):
        output = render_prompt(_result([_hit("big", "word " * 4000, description="d" * length)]), 200)
        assert estimated_tokens(output) <= 200, length
        if "body: omitted for budget (read big.md)" in output:
            omitted.append(length)
            assert "## big" in output
    assert omitted


def test_tier_none_prints_navigation_label():
    result = _result([], tier="none", navigation="* [llm/](llm/) - Subdirectory")
    output = render_prompt(result, 2000)
    lines = output.splitlines()
    assert lines[:4] == ["tier: none", EVIDENCE_HEADER, "", NO_MATCH_LABEL]
    assert "* [llm/](llm/) - Subdirectory" in lines
    assert not any(line.startswith("## ") for line in lines)


def test_unavailable_reason_in_tier_line():
    reason = 'ollama returned HTTP 404: model "nomic-embed-text" not found, try pulling it first'
    result = _result([_hit("a", "Body.\n")], vectors={"status": "unavailable", "profile": "local", "reason": reason})
    assert render_prompt(result, 2000).splitlines()[0] == f"tier: bm25-only (vectors unavailable: {reason})"


def test_backend_line_when_mnemos_failed():
    result = _result(
        [_hit("a", "Body.\n")],
        backend={"configured": "mnemos", "used": "builtin", "reason": "mnemos not found on PATH", "warnings": []},
    )
    lines = render_prompt(result, 2000).splitlines()
    assert lines[1] == "backend: mnemos unavailable (mnemos not found on PATH); used builtin"
    assert lines[2] == EVIDENCE_HEADER


def test_address_unresolved_exact_lines():
    result = _result([], tier="address-unresolved", error="concept a has no section ID b")
    assert render_prompt(result, 2000).splitlines() == ["tier: address-unresolved", "error: concept a has no section ID b"]


def test_json_results_match_prompt():
    hits = [_hit(f"concept-{rank}", _sectioned_body(6, 500, marker_section=rank), rank=rank) for rank in range(1, 4)]
    result = _result(hits)
    for budget in (200, 600, 1500, None):
        payload = render_json(result, budget)
        assert [item["id"] for item in payload["results"]] == _hit_ids(render_prompt(result, budget))
        for item in payload["results"]:
            assert item["tokens"] == estimated_tokens(item["body"])
            assert item["body_mode"] in {"full", "excerpt", "omitted"}
        assert payload["omitted"] + len(payload["results"]) == 3
        assert payload["budget"] == budget


def test_unlimited_budget_prints_every_body_in_full():
    hits = [_hit(f"c{rank}", "word " * 3000, rank=rank) for rank in range(1, 4)]
    output = render_prompt(_result(hits), None)
    assert output.count("body: full") == 3


def test_truncate_lines_and_excerpt_rules():
    text = "line one\nline two\nline three\n"
    assert truncate_lines(text, 100) == text
    cut = truncate_lines("a" * 100 + "\n", 10)
    assert cut.endswith("[…truncated]\n") and estimated_tokens(cut) <= 10
    assert truncate_lines("a" * 100, 3) == ""
    body = "# Title\n\n## One\n\nalpha\n\n## Two\n\nbeta zebra\n"
    assert choose_excerpt(body, ["zebra"], 1000) == "## One\n\nalpha\n[…]\n## Two\n\nbeta zebra\n"
    assert choose_excerpt(body, ["zebra"], 5) == "## Two\n\nbeta zebra\n"


def test_excerpt_scores_a_section_by_its_own_text():
    """Under a `# Title` wrapper the matching `##` section wins, even when it must be truncated."""
    body = "# Title\n\nIntro.\n\n## Other\n\n" + "filler line\n" * 200 + "\n## Match\n\n" + "zebra line\n" * 200
    excerpt = choose_excerpt(body, ["zebra"], 30)
    assert excerpt.startswith("## Match\n")
    assert "zebra line" in excerpt and "filler line" not in excerpt
    assert excerpt.endswith("[…truncated]\n") and estimated_tokens(excerpt) <= 30


def test_multiline_description_stays_on_one_line():
    output = render_prompt(_result([_hit("a", "Body.\n", description="First line\nsecond line.")]), 2000)
    assert "description: First line second line." in output.splitlines()
