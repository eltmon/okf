import subprocess
import sys
from pathlib import Path

import pytest

from okf.log import append_log_entry, format_op_entry


def _okf_log(scripts_dir: Path, bundle: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "log", *args, "--bundle", str(bundle)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def _log(bundle: Path) -> str:
    return (bundle / "log.md").read_text(encoding="utf-8")


def test_new_log_file_layout(tmp_path: Path, scripts_dir: Path):
    proc = _okf_log(scripts_dir, tmp_path, "ingest", "Added X", "--date", "2026-09-29")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == "ok - logged under ## 2026-09-29: * **Ingest**: Added X\n"
    assert _log(tmp_path) == "# Directory Update Log\n\n## 2026-09-29\n* **Ingest**: Added X\n"


def test_same_day_entry_lands_on_top(tmp_path: Path):
    append_log_entry(tmp_path, "**Ingest**: first", "2026-09-29")
    append_log_entry(tmp_path, "**Update**: second", "2026-09-29")
    assert _log(tmp_path) == "# Directory Update Log\n\n## 2026-09-29\n* **Update**: second\n* **Ingest**: first\n"


def test_newer_date_goes_above_older(tmp_path: Path):
    append_log_entry(tmp_path, "old", "2026-07-07")
    append_log_entry(tmp_path, "new", "2026-09-29")
    assert _log(tmp_path) == "# Directory Update Log\n\n## 2026-09-29\n* new\n\n## 2026-07-07\n* old\n"


def test_back_dated_entry_lands_between_newer_and_older(tmp_path: Path):
    append_log_entry(tmp_path, "oldest", "2026-01-01")
    append_log_entry(tmp_path, "newest", "2026-12-01")
    append_log_entry(tmp_path, "middle", "2026-06-15")
    assert _log(tmp_path) == (
        "# Directory Update Log\n\n## 2026-12-01\n* newest\n\n## 2026-06-15\n* middle\n\n## 2026-01-01\n* oldest\n"
    )


def test_oldest_date_goes_at_the_end(tmp_path: Path):
    append_log_entry(tmp_path, "newer", "2026-09-29")
    append_log_entry(tmp_path, "older", "2026-01-01")
    assert _log(tmp_path).endswith("## 2026-09-29\n* newer\n\n## 2026-01-01\n* older\n")


def test_log_without_title(tmp_path: Path):
    (tmp_path / "log.md").write_text("## 2026-01-01\n* old entry\n", encoding="utf-8")
    append_log_entry(tmp_path, "new entry", "2026-09-29")
    assert _log(tmp_path) == "## 2026-09-29\n* new entry\n\n## 2026-01-01\n* old entry\n"


def test_log_with_title_and_no_headings(tmp_path: Path):
    (tmp_path / "log.md").write_text("# Directory Update Log\n", encoding="utf-8")
    append_log_entry(tmp_path, "entry", "2026-07-07")
    assert _log(tmp_path).splitlines()[2] == "## 2026-07-07"


def test_heading_with_suffix_is_not_the_day(tmp_path: Path):
    original = "# Directory Update Log\n\n## 2026-07-07 extra\n* kept\n"
    (tmp_path / "log.md").write_text(original, encoding="utf-8")
    append_log_entry(tmp_path, "entry", "2026-07-07")
    text = _log(tmp_path)
    assert text.count("## 2026-07-07\n") == 1
    assert "## 2026-07-07 extra\n* kept\n" in text
    assert text == original + "\n## 2026-07-07\n* entry\n"


def test_format_op_entry():
    assert format_op_entry("ingest", "Added X") == "**Ingest**: Added X"
    for op, text in [("", "x"), ("  ", "x"), ("a\nb", "x"), ("op", ""), ("op", "two\nlines")]:
        with pytest.raises(ValueError):
            format_op_entry(op, text)


@pytest.mark.parametrize(
    "args",
    [
        ("", "text", "--date", "2026-09-29"),
        ("ingest", "two\nlines", "--date", "2026-09-29"),
        ("ingest", "text", "--date", "29-09-2026"),
        ("ingest", "text", "--date", "2026-02-30"),
    ],
)
def test_bad_input_exits_2_and_leaves_log_unchanged(tmp_path: Path, scripts_dir: Path, args):
    original = "# Directory Update Log\n\n## 2026-01-01\n* old\n"
    (tmp_path / "log.md").write_text(original, encoding="utf-8")
    proc = _okf_log(scripts_dir, tmp_path, *args)
    assert proc.returncode == 2
    assert proc.stderr.startswith("ERROR E_LOG_ARGS: ")
    assert _log(tmp_path) == original


def test_missing_bundle_exits_2(tmp_path: Path, scripts_dir: Path):
    proc = _okf_log(scripts_dir, tmp_path / "missing", "ingest", "x", "--date", "2026-09-29")
    assert proc.returncode == 2
    assert "E_BUNDLE_MISSING" in proc.stderr
