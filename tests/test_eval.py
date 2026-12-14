"""okf.py eval: golden questions and recall@k on karpathy_demo (PRD OKF-3 WI-10, FR-11, AC-6).

The fixture is copied to tmp_path and .okf/config.yml is written there; the
fixture itself has no config (D17).
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil

import pytest
import yaml

from okf.cli import main

FIXTURES = Path(__file__).parent / "fixtures"
QUESTIONS = [
    {"q": "How does the wiki grow when answers become pages?", "expect": ["llm/lifecycle"]},
    {"q": "Which document states structure and conventions?", "expect": ["llm/schema-layer"]},
    {"q": "Should I read the index before any page?", "expect": ["llm/index-first-reading"]},
]


@pytest.fixture
def karpathy(tmp_path: Path) -> Path:
    bundle = tmp_path / "karpathy_demo"
    shutil.copytree(FIXTURES / "karpathy_demo", bundle)
    return bundle


def _configure(bundle: Path, data: object) -> None:
    (bundle / ".okf").mkdir(exist_ok=True)
    (bundle / ".okf" / "config.yml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def _eval(capsys, bundle: Path, *args: str) -> tuple[int, str, str]:
    code = main(["eval", *args, "--bundle", str(bundle)])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_eval_karpathy_recall_at_3_is_one(karpathy: Path, capsys):
    _configure(karpathy, {"eval": {"k": 3, "questions": QUESTIONS}})
    code, out, err = _eval(capsys, karpathy)
    assert code == 0, err
    lines = out.splitlines()
    assert lines[0] == "ok   recall@3 1.00  How does the wiki grow when answers become pages?"
    assert lines[-1] == "recall 1.00 over 3 question(s); threshold 1.00 - ok"


def test_eval_wrong_expectation_exits_1(karpathy: Path, capsys):
    questions = [dict(QUESTIONS[0], expect=["llm/schema-layer"]), *QUESTIONS[1:]]
    _configure(karpathy, {"eval": {"k": 1, "questions": questions}})
    code, out, _err = _eval(capsys, karpathy)
    assert code == 1
    lines = out.splitlines()
    assert lines[0] == (
        "miss recall@1 0.00  How does the wiki grow when answers become pages?"
        "  (expected llm/schema-layer; got llm/lifecycle)"
    )
    assert lines[-1].endswith("- below threshold")
    assert lines[-1] == "recall 0.67 over 3 question(s); threshold 1.00 - below threshold"


def test_eval_threshold_allows_partial_recall(karpathy: Path, capsys):
    questions = [dict(QUESTIONS[0], expect=["llm/schema-layer"]), *QUESTIONS[1:]]
    _configure(karpathy, {"eval": {"k": 1, "threshold": 0.5, "questions": questions}})
    code, out, _err = _eval(capsys, karpathy)
    assert code == 0
    assert out.splitlines()[-1] == "recall 0.67 over 3 question(s); threshold 0.50 - ok"


def test_eval_bare_list_form(karpathy: Path, capsys):
    _configure(karpathy, {"eval": QUESTIONS})
    code, out, err = _eval(capsys, karpathy)
    assert code == 0, err
    assert out.splitlines()[0].startswith("ok   recall@5 1.00")


def test_eval_unknown_expected_id_is_noted(karpathy: Path, capsys):
    _configure(karpathy, {"eval": [{"q": "wiki", "expect": ["llm/nowhere"]}]})
    code, _out, err = _eval(capsys, karpathy)
    assert code == 1
    assert "note - expected id llm/nowhere is not a concept in the bundle" in err.splitlines()


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"search": {"backend": "builtin"}}, "eval has no questions"),
        ({"eval": {"k": 0, "questions": QUESTIONS}}, "eval.k must be a positive integer"),
        ({"eval": [{"q": "wiki", "expect": ["a"], "k": 0}]}, "eval question 1 k must be a positive integer"),
        ({"eval": [{"q": "wiki", "expect": ["a"], "k": True}]}, "eval question 1 k must be a positive integer"),
        ({"eval": {"questions": []}}, "eval has no questions"),
        ({"eval": "wiki"}, "eval must be a list of questions or a mapping with questions"),
        ({"eval": ["wiki"]}, "eval question 1 must be a mapping"),
        ({"eval": [{"q": "", "expect": ["a"]}]}, "eval question 1 q must be a non-empty string"),
        ({"eval": [{"q": "wiki", "expect": []}]}, "eval question 1 expect must be a non-empty list of concept IDs"),
        ({"eval": {"threshold": 2, "questions": QUESTIONS}}, "eval.threshold must be a number from 0 to 1"),
    ],
)
def test_eval_missing_or_invalid_config_exits_2(karpathy: Path, capsys, data, message):
    _configure(karpathy, data)
    code, out, err = _eval(capsys, karpathy)
    assert code == 2
    assert out == ""
    assert f"ERROR E_CONFIG_INVALID .okf/config.yml: {message}" in err.splitlines()


def test_eval_without_config_file_exits_2(karpathy: Path, capsys):
    code, _out, err = _eval(capsys, karpathy)
    assert code == 2
    assert err == "ERROR E_CONFIG_INVALID .okf/config.yml: eval has no questions\n"


def test_eval_json(karpathy: Path, capsys):
    _configure(karpathy, {"eval": {"k": 3, "questions": QUESTIONS}})
    code, out, _err = _eval(capsys, karpathy, "--json")
    assert code == 0
    payload = json.loads(out)
    assert payload["passed"] is True
    assert payload["recall"] == 1.0 and payload["threshold"] == 1.0
    assert [question["top"][0] for question in payload["questions"]] == [
        "llm/lifecycle",
        "llm/schema-layer",
        "llm/index-first-reading",
    ]
    assert all(len(question["top"]) <= 3 and question["k"] == 3 for question in payload["questions"])
    assert not any(concept_id.startswith("references/") for question in payload["questions"] for concept_id in question["top"])
