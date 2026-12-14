"""Import guard: scripts import only the standard library, yaml and their own modules.

Files are enumerated at test time, so scripts/okf.py and the scripts/okf/
package are covered as soon as they exist.
"""

import ast
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"

OVERDECK_IMPORT = re.compile(r"""from +(overdeck|pan)|import +(overdeck|pan)|require\(["'](overdeck|pan)""")


def _python_sources() -> list[Path]:
    files = sorted(SCRIPTS_DIR.glob("*.py"))
    package = SCRIPTS_DIR / "okf"
    if package.is_dir():
        files += sorted(package.rglob("*.py"))
    return files


def _allowed_modules() -> set[str]:
    return set(sys.stdlib_module_names) | {"yaml", "okf"} | {path.stem for path in SCRIPTS_DIR.glob("*.py")}


def import_violations(source: str, allowed: set[str]) -> list[str]:
    """Return the top-level module names that `source` imports and `allowed` does not contain."""
    names: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.extend(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.append(node.module.split(".")[0])
    return sorted({name for name in names if name not in allowed})


def test_scripts_import_only_stdlib_yaml_and_okf():
    allowed = _allowed_modules()
    violations = {
        str(path.relative_to(REPO_ROOT)): bad
        for path in _python_sources()
        if (bad := import_violations(path.read_text(encoding="utf-8"), allowed))
    }
    assert violations == {}


def test_helper_flags_third_party_and_overdeck_imports():
    allowed = _allowed_modules()
    assert import_violations("import requests\n", allowed) == ["requests"]
    assert import_violations("from overdeck import x\n", allowed) == ["overdeck"]


def test_no_overdeck_code_dependency_under_scripts():
    offenders = [
        f"{path.relative_to(REPO_ROOT)}:{number}: {line}"
        for path in sorted(SCRIPTS_DIR.rglob("*"))
        if path.suffix in {".py", ".js", ".sh"} and path.is_file()
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if OVERDECK_IMPORT.search(line)
    ]
    assert offenders == []
