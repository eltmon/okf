import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

import okf
from okf.doctor import build_report, render_text, skill_dir
from okf.resolve import resolve_bundle

GUIDE = "---\ntype: Guide\ntitle: {title}\ndescription: {title} desc.\n---\n\n{title} body.\n"


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


class FakeProbes:
    def __init__(
        self,
        binaries: set[str] | None = None,
        runs: dict[tuple[str, ...], tuple[int, str] | None] | None = None,
        json_responses: dict[str, tuple[Any | None, str | None]] | None = None,
    ):
        self.binaries = binaries or set()
        self.runs = runs or {}
        self.json_responses = json_responses or {}
        self.run_calls: list[list[str]] = []
        self.get_calls: list[str] = []

    def which(self, name: str) -> str | None:
        return f"/fake/bin/{name}" if name in self.binaries else None

    def run(self, argv: list[str], cwd: Path | None = None) -> tuple[int, str] | None:
        self.run_calls.append(argv)
        key = tuple(arg for arg in argv if not arg.startswith("/"))
        return self.runs.get(key, (1, ""))

    def get_json(self, url: str) -> tuple[Any | None, str | None]:
        self.get_calls.append(url)
        return self.json_responses.get(url, (None, "connection refused"))


GIT_REPO = ("git", "-C", "rev-parse", "--is-inside-work-tree")
GIT_REMOTE = ("git", "-C", "remote", "get-url", "origin")
GH_AUTH = ("gh", "auth", "status")


def _report(bundle: Path, probes: FakeProbes) -> dict[str, Any]:
    return build_report(resolve_bundle(str(bundle), cwd=bundle, environ={}), probes)


def test_all_available(tmp_path: Path):
    _write(tmp_path / "a.md", GUIDE.format(title="A"))
    probes = FakeProbes(
        binaries={"git", "gh", "pan", "ok", "mnemos"},
        runs={GIT_REPO: (0, "true\n"), GIT_REMOTE: (0, "git@example.com:a/b.git\n"), GH_AUTH: (0, "")},
    )
    report = _report(tmp_path, probes)
    caps = report["capabilities"]
    assert caps["git"] == {"available": True, "repo": True, "remote": "git@example.com:a/b.git"}
    assert caps["gh"] == {"available": True, "authenticated": True}
    assert caps["pan"] == caps["ok"] == caps["mnemos"] == {"available": True}
    assert report["okf_doctor"] == 1
    assert report["skill"] == {"version": okf.__version__, "path": str(skill_dir())}
    assert report["bundle"]["concepts"] == 1
    assert report["bundle"]["source"] == "flag"


def test_gh_not_authenticated_and_timeout(tmp_path: Path):
    assert _report(tmp_path, FakeProbes(binaries={"gh"}, runs={GH_AUTH: (1, "")}))["capabilities"]["gh"] == {
        "available": True,
        "authenticated": False,
    }
    assert _report(tmp_path, FakeProbes(binaries={"gh"}, runs={GH_AUTH: None}))["capabilities"]["gh"] == {
        "available": True,
        "authenticated": None,
    }
    assert _report(tmp_path, FakeProbes())["capabilities"]["gh"] == {"available": False, "authenticated": None}


def test_git_outside_a_repo(tmp_path: Path):
    probes = FakeProbes(binaries={"git"}, runs={GIT_REPO: (128, "")})
    assert _report(tmp_path, probes)["capabilities"]["git"] == {"available": True, "repo": False, "remote": None}
    assert len(probes.run_calls) == 1


def test_missing_bundle_report(tmp_path: Path):
    probes = FakeProbes(binaries={"git"})
    report = _report(tmp_path / "missing", probes)
    bundle = report["bundle"]
    assert bundle["exists"] is False
    assert (bundle["concepts"], bundle["index_files"], bundle["log_files"]) == (0, 0, 0)
    assert report["capabilities"]["git"] == {"available": True, "repo": False, "remote": None}
    assert probes.run_calls == []


def test_versions_config_and_walk_errors(tmp_path: Path):
    _write(tmp_path / "index.md", '---\nokf_version: "0.2"\n---\n\n# Knowledge\n')
    _write(tmp_path / "log.md", "# Directory Update Log\n")
    _write(tmp_path / ".okf" / "VERSION", "0.2.0\nextra\n")
    _write(tmp_path / ".okf" / "config.yml", "ignore: x\n")
    _write(tmp_path / "good.md", GUIDE.format(title="Good"))
    _write(tmp_path / "notes" / "raw.md", "no frontmatter\n")
    bundle = _report(tmp_path, FakeProbes())["bundle"]
    assert bundle["okf_version"] == "0.2"
    assert bundle["vendored_version"] == "0.2.0"
    assert bundle["config"] == ".okf/config.yml"
    assert bundle["config_errors"] == [".okf/config.yml ignore must be a list of strings"]
    assert (bundle["concepts"], bundle["index_files"], bundle["log_files"]) == (1, 1, 1)
    assert bundle["walk_errors"] == [
        {"code": "E_FRONTMATTER_PARSE", "path": "notes/raw.md", "message": "concept is missing YAML frontmatter"}
    ]


def test_unreadable_versions_are_null(tmp_path: Path):
    _write(tmp_path / "index.md", "---\nokf_version: [unclosed\n---\n")
    _write(tmp_path / ".okf" / "VERSION", "\n")
    bundle = _report(tmp_path, FakeProbes())["bundle"]
    assert bundle["okf_version"] is None
    assert bundle["vendored_version"] is None


def test_embeddings_absent_shape(tmp_path: Path):
    assert _report(tmp_path, FakeProbes())["capabilities"]["embeddings"] == {
        "configured": False,
        "profile": None,
        "provider": None,
        "model": None,
        "reachable": None,
        "model_present": None,
        "detail": "no okf-embeddings.yaml",
    }


def test_text_output_names_bundle_and_capabilities(tmp_path: Path):
    text = render_text(_report(tmp_path, FakeProbes()))
    assert str(tmp_path.resolve()) in text
    for name in ("git", "gh", "pan", "ok", "mnemos", "embeddings"):
        assert f"  {name}:" in text


def _stub(directory: Path, name: str, body: str) -> None:
    path = directory / name
    path.write_text(f"#!{sys.executable}\nimport sys\n{body}", encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture
def stub_env(tmp_path: Path) -> dict[str, str]:
    stub_dir = tmp_path / "stub-bin"
    stub_dir.mkdir()
    _stub(
        stub_dir,
        "git",
        "args = sys.argv[1:]\n"
        "if 'rev-parse' in args:\n    print('true')\nelif 'get-url' in args:\n    print('https://example.com/kb.git')\n"
        "else:\n    sys.exit(1)\n",
    )
    _stub(stub_dir, "gh", "sys.exit(0 if sys.argv[1:] == ['auth', 'status'] else 1)\n")
    env = dict(os.environ)
    env["PATH"] = str(stub_dir)
    env.pop("OKF_BUNDLE", None)
    return env


def test_subprocess_with_stub_binaries(tmp_path: Path, scripts_dir: Path, stub_env: dict[str, str]):
    bundle = tmp_path / "bundle"
    _write(bundle / "a.md", GUIDE.format(title="A"))
    proc = subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "doctor", "--json", "--bundle", str(bundle)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=stub_env,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    caps = report["capabilities"]
    assert caps["git"] == {"available": True, "repo": True, "remote": "https://example.com/kb.git"}
    assert caps["gh"] == {"available": True, "authenticated": True}
    assert caps["pan"] == {"available": False}


def test_subprocess_missing_bundle_exits_2(tmp_path: Path, scripts_dir: Path, stub_env: dict[str, str]):
    proc = subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "doctor", "--json", "--bundle", str(tmp_path / "missing")],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=stub_env,
        check=False,
    )
    assert proc.returncode == 2
    report = json.loads(proc.stdout)
    assert report["bundle"]["exists"] is False
    assert report["bundle"]["concepts"] == 0


def test_subprocess_text_output(tmp_path: Path, scripts_dir: Path, stub_env: dict[str, str]):
    proc = subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "doctor", "--bundle", str(tmp_path)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=stub_env,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert str(tmp_path.resolve()) in proc.stdout
