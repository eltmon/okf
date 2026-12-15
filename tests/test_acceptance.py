"""scripts/acceptance.sh passes: the whole /okf loop and migrate, offline, with stub agent steps (PRD OKF-9 WI-8)."""

import os
from pathlib import Path
import subprocess
import sys

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "acceptance.sh"


def test_acceptance_script_passes():
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        env={**os.environ, "PYTHON": sys.executable},
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.endswith("ok - acceptance loop passed\n")
