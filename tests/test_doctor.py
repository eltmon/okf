import http.server
import json
import os
import socket
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import pytest

import okf
from okf.doctor import SystemProbes, build_report, render_text, skill_dir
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


# --- embeddings (doctor-embeddings) -------------------------------------------



MANIFEST_TEMPLATE = """okf_embeddings_version: "0.1"
default_profile: main
profiles:
  main:
{profile}
chunking: {{strategy: concept, max_tokens: 512}}
hash: sha256
vectors_dir: embeddings
"""


def _manifest(bundle: Path, **profile: str) -> None:
    lines = "\n".join(f"    {key}: {value}" for key, value in profile.items())
    _write(bundle / "okf-embeddings.yaml", MANIFEST_TEMPLATE.format(profile=lines))


def _embeddings(bundle: Path, probes, environ: dict[str, str] | None = None) -> dict[str, Any]:
    resolution = resolve_bundle(str(bundle), cwd=bundle, environ={})
    return build_report(resolution, probes, environ or {})["capabilities"]["embeddings"]


class NoNetworkProbes(FakeProbes):
    def get_json(self, url: str):
        raise AssertionError(f"get_json must not be called, got {url}")


def test_fake_provider(tmp_path: Path):
    _manifest(tmp_path, provider="fake", model="fake-embed", dim="4")
    assert _embeddings(tmp_path, NoNetworkProbes()) == {
        "configured": True,
        "profile": "main",
        "provider": "fake",
        "model": "fake-embed",
        "reachable": True,
        "model_present": True,
        "detail": "fake provider (no network)",
    }


def test_ollama_non_localhost_is_not_contacted(tmp_path: Path):
    _manifest(tmp_path, provider="ollama", model="nomic-embed-text", dim="768", endpoint="http://example.com:11434")
    result = _embeddings(tmp_path, NoNetworkProbes())
    assert (result["reachable"], result["model_present"], result["detail"]) == (
        False,
        None,
        "ollama endpoint must be localhost",
    )


class _TagsHandler(http.server.BaseHTTPRequestHandler):
    models: list[str] = []

    def do_GET(self):  # noqa: N802 - http.server API
        if self.path != "/api/tags":
            self.send_error(404)
            return
        body = json.dumps({"models": [{"name": name} for name in self.models]}).encode("utf-8")
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        return None


@pytest.fixture
def tags_server():
    servers = []

    def start(models: list[str]) -> str:
        handler = type("Handler", (_TagsHandler,), {"models": models})
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        servers.append((server, thread))
        return f"http://127.0.0.1:{server.server_address[1]}"

    yield start
    for server, thread in servers:
        server.shutdown()
        server.server_close()
        thread.join()


def test_ollama_reachable_with_and_without_model(tmp_path: Path, tags_server):
    endpoint = tags_server(["nomic-embed-text:latest", "llama3:8b"])
    _manifest(tmp_path, provider="ollama", model="nomic-embed-text", dim="768", endpoint=endpoint)
    result = _embeddings(tmp_path, SystemProbes())
    assert (result["reachable"], result["model_present"], result["detail"]) == (
        True,
        True,
        "ollama reachable; model present",
    )

    endpoint = tags_server(["llama3:8b"])
    _manifest(tmp_path, provider="ollama", model="nomic-embed-text", dim="768", endpoint=endpoint)
    result = _embeddings(tmp_path, SystemProbes())
    assert (result["reachable"], result["model_present"], result["detail"]) == (
        True,
        False,
        "ollama reachable; model not pulled",
    )


def test_ollama_closed_port_is_unreachable(tmp_path: Path):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    _manifest(tmp_path, provider="ollama", model="nomic-embed-text", dim="768", endpoint=f"http://127.0.0.1:{port}")
    result = _embeddings(tmp_path, SystemProbes())
    assert result["reachable"] is False
    assert result["model_present"] is None
    assert result["detail"].startswith("ollama unreachable:")


@pytest.mark.parametrize(
    ("environ", "suffix"),
    [({"OPENAI_API_KEY": "sk-test"}, "OPENAI_API_KEY set"), ({}, "OPENAI_API_KEY missing")],
)
def test_openai_is_not_probed(tmp_path: Path, environ: dict[str, str], suffix: str):
    _manifest(tmp_path, provider="openai", model="text-embedding-3-small", dim="1536")
    result = _embeddings(tmp_path, NoNetworkProbes(), environ)
    assert result["reachable"] is None
    assert result["model_present"] is None
    assert result["detail"] == f"openai: not probed (remote provider); {suffix}"


def test_openai_default_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _manifest(tmp_path, provider="openai", model="m", dim="8")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    report = build_report(resolve_bundle(str(tmp_path), cwd=tmp_path, environ={}), NoNetworkProbes())
    assert report["capabilities"]["embeddings"]["detail"].endswith("OPENAI_API_KEY set")


def test_voyage_custom_and_unsupported(tmp_path: Path):
    _manifest(tmp_path, provider="voyage", model="v", dim="8", api_key_env="MY_KEY")
    assert _embeddings(tmp_path, NoNetworkProbes(), {"MY_KEY": "x"})["detail"] == (
        "voyage: not probed (remote provider); MY_KEY set"
    )
    _manifest(tmp_path, provider="custom", model="c", dim="8", endpoint="https://e")
    assert _embeddings(tmp_path, NoNetworkProbes())["detail"] == "custom: not probed (remote provider); no api_key_env"
    _manifest(tmp_path, provider="weird", model="w", dim="8")
    assert _embeddings(tmp_path, NoNetworkProbes())["detail"] == "unsupported provider: weird"


def test_invalid_manifest(tmp_path: Path):
    _write(tmp_path / "okf-embeddings.yaml", "profiles: [unclosed\n")
    result = _embeddings(tmp_path, NoNetworkProbes())
    assert result["configured"] is True
    assert result["detail"].startswith("manifest invalid: ")
    assert (result["profile"], result["provider"], result["reachable"]) == (None, None, None)
    _write(tmp_path / "okf-embeddings.yaml", "default_profile: missing\nprofiles: {}\n")
    assert _embeddings(tmp_path, NoNetworkProbes())["detail"] == "manifest invalid: profile not found: missing"


# Trust section (PRD OKF-6 WI-12, D8)

PROTECTED_RUNS = {
    GIT_REPO: (0, "true\n"),
    GIT_REMOTE: (0, "git@github.com:o/r.git\n"),
    ("git", "-C", "symbolic-ref", "--short", "refs/remotes/origin/HEAD"): (0, "origin/main\n"),
    ("gh", "api", "repos/o/r/branches/main", "--jq", ".protected"): (0, "true\n"),
    GH_AUTH: (0, ""),
}


def _trust_bundle(tmp_path: Path, config: str | None) -> Path:
    _write(tmp_path / "a.md", GUIDE.format(title="A"))
    if config is not None:
        _write(tmp_path / ".okf" / "config.yml", config)
    return tmp_path


def test_trust_advice_for_direct_on_a_protected_branch(tmp_path: Path):
    bundle = _trust_bundle(tmp_path, "write_mode: direct\n")
    report = _report(bundle, FakeProbes(binaries={"git", "gh"}, runs=PROTECTED_RUNS))
    trust = report["trust"]
    advice = "write_mode is direct but main is protected; set write_mode: branch or pr in .okf/config.yml"
    assert (trust["write_mode"], trust["write_mode_valid"], trust["default_branch"], trust["protected"]) == (
        "direct",
        True,
        "main",
        True,
    )
    assert trust["advice"] == advice
    text = render_text(report)
    assert "trust:\n  write_mode: direct; default branch: main; protected: yes (main has branch protection)\n" in text
    assert f"  advice: {advice}\n" in text
    assert "  code_repo: - (no code_repo in .okf/config.yml)\n" in text


def test_trust_pr_mode_has_no_advice(tmp_path: Path):
    bundle = _trust_bundle(tmp_path, "write_mode: pr\n")
    trust = _report(bundle, FakeProbes(binaries={"git", "gh"}, runs=PROTECTED_RUNS))["trust"]
    assert (trust["write_mode"], trust["protected"], trust["advice"]) == ("pr", True, None)


def test_trust_invalid_write_mode(tmp_path: Path):
    bundle = _trust_bundle(tmp_path, "write_mode: merge\n")
    report = _report(bundle, FakeProbes())
    assert (report["trust"]["write_mode"], report["trust"]["write_mode_valid"]) == ("merge", False)
    assert "  write_mode: merge (invalid: must be direct, branch or pr);" in render_text(report)


def test_trust_outside_a_repo_and_missing_bundle(tmp_path: Path):
    bundle = _trust_bundle(tmp_path / "kb", None)
    trust = _report(bundle, FakeProbes(binaries={"git"}, runs={GIT_REPO: (128, "")}))["trust"]
    assert (trust["write_mode"], trust["protected"], trust["protection_detail"]) == (
        "direct",
        None,
        "the bundle is not in a git repository",
    )
    missing = _report(tmp_path / "missing", FakeProbes())["trust"]
    assert missing["write_mode_valid"] is False
    assert missing["code_repo"]["detail"] == "bundle missing"
    assert [key for key, value in missing.items() if value is not None] == ["write_mode_valid", "code_repo"]
    assert "  code_repo: - (bundle missing)\n" in render_text(_report(tmp_path / "missing", FakeProbes()))


class GitOnlyProbes(FakeProbes):
    """Real git with the isolated test config; no gh or other binaries (NFR-3: never the real gh)."""

    def __init__(self, git_env: dict[str, str]):
        super().__init__(binaries={"git"})
        self.git_env = git_env

    def run(self, argv: list[str], cwd: Path | None = None) -> tuple[int, str] | None:
        assert argv[0] == "git", argv
        proc = subprocess.run(argv, cwd=cwd, env=self.git_env, capture_output=True, text=True, check=False)
        return proc.returncode, proc.stdout


def test_trust_code_repo_reachable(tmp_path: Path, git_run, git_env):
    code = tmp_path / "code"
    code.mkdir()
    git = git_run(code)
    git("init", "-q")
    git("commit", "-q", "--allow-empty", "-m", "one")
    bundle = _trust_bundle(tmp_path / "kb", "code_repo: ../code\n")
    report = build_report(resolve_bundle(str(bundle), cwd=bundle, environ={}), GitOnlyProbes(git_env), environ={})
    code_repo = report["trust"]["code_repo"]
    assert (code_repo["configured"], code_repo["value"], code_repo["reachable"]) == (True, "../code", True)
    assert code_repo["path"] == str(code.resolve())
    assert f"  code_repo: ../code -> {code.resolve()} (reachable)\n" in render_text(report)
