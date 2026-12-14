from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml"


def test_ci_matrix_runs_selftest_on_310_and_312():
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    job = workflow["jobs"]["test"]
    assert job["strategy"]["fail-fast"] is False
    assert job["strategy"]["matrix"]["python-version"] == ["3.10", "3.12"]
    runs = [step["run"] for step in job["steps"] if "run" in step]
    assert runs == ["python -m pip install pyyaml pytest", "bash scripts/selftest.sh"]
