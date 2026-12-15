"""Tests for templates/answer.md, the Answer page template (PRD OKF-7 WI-1)."""

from pathlib import Path

from okf.frontmatter import split_frontmatter

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def test_answer_template_frontmatter() -> None:
    text = (TEMPLATES / "answer.md").read_text(encoding="utf-8")
    frontmatter, _ = split_frontmatter(text)
    assert frontmatter["type"] == "Answer"
    assert frontmatter["status"] == "draft"
    assert list(frontmatter) == [
        "type", "title", "description", "tags", "sources", "generated", "status",
    ]
    assert frontmatter["sources"][0]["resource"] == "/<concept-id>.md"
    assert set(frontmatter["generated"]) == {"by", "at"}
    assert "verified" not in frontmatter


def test_answer_template_body() -> None:
    text = (TEMPLATES / "answer.md").read_text(encoding="utf-8")
    _, body = split_frontmatter(text)
    assert "# <The question, as the user asked it>" in body
    assert "## Not in the wiki" in body
    assert "(/<concept-id>.md)" in body
    assert "[^" not in body
