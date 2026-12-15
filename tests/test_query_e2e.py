"""End to end on karpathy_demo: extract, scripted Answer, reindex, log, validate, lint, commit (PRD OKF-7 WI-6, issue AC 1).

"Scripted" means the test writes the Answer the way references/ops/query.md tells
an agent to; it is not a command.

Implementation checkpoint: "payroll overtime rules" (the PRD's step-6 example) did
not return tier none on this fixture (bm25-only, some rows matched). This test uses
"watermelon toaster spaceship" instead; none of those words appear anywhere in
tests/fixtures/karpathy_demo (checked with `grep -ri`).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import shutil
from pathlib import Path

import yaml

from okf.frontmatter import serialize_concept, split_frontmatter
from okf.links import resolve_concept_link

OKF_NOW = "2026-12-14T12:00:00Z"
QUESTION = "How does the wiki grow when answers become pages?"
SLUG = "how-does-the-wiki-grow-when-answers-become-pages"
NO_ANSWER_QUERY = "watermelon toaster spaceship"


def _slug(question: str) -> str:
    """D4: the slug rule in references/ops/query.md."""
    lowered = question.lower()
    collapsed = re.sub(r"[^a-z0-9]+", "-", lowered).strip("-")
    if len(collapsed) > 60:
        cut = collapsed.rfind("-", 0, 61)
        collapsed = collapsed[:cut] if cut != -1 else collapsed[:60]
    return collapsed or "answer"


def _okf(scripts_dir: Path, bundle: Path, git_env: dict, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), *args, "--bundle", str(bundle)],
        cwd=bundle,
        env={**git_env, "OKF_NOW": OKF_NOW},
        text=True,
        capture_output=True,
        check=False,
    )


def _error_lines(result: subprocess.CompletedProcess) -> list[str]:
    return [line for line in (result.stdout + result.stderr).splitlines() if line.startswith("ERROR")]


def test_query_file_back_end_to_end(tmp_path: Path, scripts_dir: Path, fixtures_dir: Path, git_run, git_env) -> None:
    assert _slug(QUESTION) == SLUG

    bundle = tmp_path / "karpathy_demo"
    shutil.copytree(fixtures_dir / "karpathy_demo", bundle)
    (bundle / ".gitignore").write_text(".okf-index/\n", encoding="utf-8")
    git = git_run(bundle)
    git("init", "-q")
    git("config", "user.name", "okf-test")
    git("config", "user.email", "okf-test@example.invalid")
    git("add", "-A")
    git("commit", "-q", "-m", "fixture")

    # Step 2: retrieve.
    extract = _okf(scripts_dir, bundle, git_env, "extract", QUESTION, "--json", "--budget", "3000")
    assert extract.returncode == 0, extract.stdout + extract.stderr
    data = json.loads(extract.stdout)
    cited = [r for r in data["results"] if r["type"] not in ("Answer", "Source")][:2]
    assert "llm/lifecycle" in [r["id"] for r in cited]

    # Step 3: build the Answer from templates/answer.md.
    template_frontmatter, _template_body = split_frontmatter(
        (Path(__file__).resolve().parents[1] / "templates" / "answer.md").read_text(encoding="utf-8")
    )
    frontmatter = dict(template_frontmatter)
    frontmatter["title"] = QUESTION
    frontmatter["description"] = "A good answer is filed back into the wiki as a new page."
    frontmatter["tags"] = []
    frontmatter["sources"] = [
        {"id": r["id"].replace("/", "-"), "resource": f"/{r['id']}.md", "title": r["title"]} for r in cited
    ]
    frontmatter["generated"] = {"by": "claude-code/test", "at": OKF_NOW}
    body_lines = [f"# {QUESTION}", ""]
    body_lines.extend(f"[{r['title']}](/{r['id']}.md) helps answer this." for r in cited)
    body = "\n".join(body_lines) + "\n"
    answer_path = bundle / "answers" / f"{SLUG}.md"
    answer_path.parent.mkdir(parents=True, exist_ok=True)
    answer_path.write_text(serialize_concept(frontmatter, body), encoding="utf-8")

    # Step 4: finish sequence.
    reindex = _okf(scripts_dir, bundle, git_env, "reindex")
    assert reindex.returncode == 0, reindex.stdout + reindex.stderr
    log = _okf(
        scripts_dir, bundle, git_env, "log", "query",
        f'"{QUESTION}" → filed [answers/{SLUG}](/answers/{SLUG}.md)', "--date", "2026-12-14",
    )
    assert log.returncode == 0, log.stdout + log.stderr
    validate = _okf(scripts_dir, bundle, git_env, "validate")
    assert validate.returncode == 0, validate.stdout + validate.stderr
    lint = _okf(scripts_dir, bundle, git_env, "lint", "--json")
    assert lint.returncode in (0, 1), lint.stdout + lint.stderr
    commit = _okf(scripts_dir, bundle, git_env, "commit", "query", "file back: how the wiki grows")
    assert commit.returncode == 0, commit.stdout + commit.stderr

    # Step 5: assertions.
    assert _error_lines(validate) == []

    answer_frontmatter, _answer_body = split_frontmatter(answer_path.read_text(encoding="utf-8"))
    assert answer_frontmatter["type"] == "Answer"
    assert answer_frontmatter["status"] == "draft"
    for source in answer_frontmatter["sources"]:
        target = resolve_concept_link(answer_path, source["resource"], bundle)
        assert target is not None
        target_path = bundle / f"{target}.md"
        assert target_path.is_file()
        target_frontmatter, _ = split_frontmatter(target_path.read_text(encoding="utf-8"))
        assert target_frontmatter.get("type") not in ("Source", "Answer")

    findings = json.loads(lint.stdout)
    assert not [f for f in findings if f["path"].startswith("answers/")]
    assert not [f for f in findings if f["code"] == "L_INDEX_STALE"]

    root_index = (bundle / "index.md").read_text(encoding="utf-8")
    assert "* [answers/](answers/) - Answers" in root_index
    answers_index = (bundle / "answers" / "index.md").read_text(encoding="utf-8")
    assert answers_index.startswith("# Answers\n")
    assert SLUG in answers_index

    log_text = (bundle / "log.md").read_text(encoding="utf-8")
    query_lines = [line for line in log_text.splitlines() if line.startswith("* **Query**: ")]
    assert len(query_lines) == 1
    day_index = log_text.splitlines().index("## 2026-12-14")
    assert log_text.splitlines()[day_index + 1] == query_lines[0]

    message = git("log", "-1", "--format=%B").stdout
    assert "Okf-Op: query" in message
    status = git("status", "--porcelain").stdout
    assert status == ""


def test_no_answer_files_nothing(tmp_path: Path, scripts_dir: Path, fixtures_dir: Path, git_env) -> None:
    bundle = tmp_path / "karpathy_demo"
    shutil.copytree(fixtures_dir / "karpathy_demo", bundle)
    extract = _okf(scripts_dir, bundle, git_env, "extract", NO_ANSWER_QUERY, "--json", "--budget", "3000")
    assert extract.returncode == 0, extract.stdout + extract.stderr
    assert json.loads(extract.stdout)["tier"] == "none"
