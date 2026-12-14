"""okf.trust: instants, the OKF_NOW clock and trust settings (PRD OKF-6 WI-1)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

import pytest

from okf.config import BundleConfig
from okf.findings import Finding
from okf.trust import (
    NowError,
    TrustSettings,
    format_instant,
    load_trust_settings,
    now_utc,
    parse_instant,
    stale_days_for,
    trust_findings,
)
from okf.walk import walk_bundle

UTC = timezone.utc


def _config(data: dict[str, Any]) -> BundleConfig:
    return BundleConfig(path=Path(".okf/config.yml"), data=data, ignore=(), errors=())


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (datetime(2026, 9, 29, 14, 5, tzinfo=UTC), datetime(2026, 9, 29, 14, 5, tzinfo=UTC)),
        (datetime(2026, 9, 29, 14, 5), datetime(2026, 9, 29, 14, 5, tzinfo=UTC)),
        (
            datetime(2026, 9, 29, 14, 5, tzinfo=timezone(timedelta(hours=2))),
            datetime(2026, 9, 29, 12, 5, tzinfo=UTC),
        ),
        (date(2026, 9, 29), datetime(2026, 9, 29, tzinfo=UTC)),
        ("2026-09-29T14:05:00Z", datetime(2026, 9, 29, 14, 5, tzinfo=UTC)),
        ("2026-09-29T14:05:00z", datetime(2026, 9, 29, 14, 5, tzinfo=UTC)),
        (" 2026-09-29T14:05:00Z ", datetime(2026, 9, 29, 14, 5, tzinfo=UTC)),
        ("2026-09-29T14:05:00+02:00", datetime(2026, 9, 29, 12, 5, tzinfo=UTC)),
        ("2026-09-29T14:05:00", datetime(2026, 9, 29, 14, 5, tzinfo=UTC)),
        ("2026-09-29", datetime(2026, 9, 29, tzinfo=UTC)),
        ("nope", None),
        ("", None),
        (None, None),
        (20260929, None),
    ],
)
def test_parse_instant(value: Any, expected: datetime | None) -> None:
    result = parse_instant(value)
    assert result == expected
    if result is not None:
        assert result.tzinfo is UTC


def test_format_instant_round_trip() -> None:
    moment = datetime(2026, 9, 29, 14, 5, 7, 123456, tzinfo=UTC)
    text = format_instant(moment)
    assert text == "2026-09-29T14:05:07Z"
    assert parse_instant(text) == moment.replace(microsecond=0)
    assert format_instant(datetime(2026, 9, 29, 16, 5, tzinfo=timezone(timedelta(hours=2)))) == "2026-09-29T14:05:00Z"


def test_now_utc_reads_okf_now() -> None:
    assert now_utc({"OKF_NOW": "2027-04-01T00:00:00Z"}) == datetime(2027, 4, 1, tzinfo=UTC)
    assert format_instant(now_utc({"OKF_NOW": "2027-04-01T00:00:00Z"})) == "2027-04-01T00:00:00Z"


def test_now_utc_rejects_bad_okf_now() -> None:
    with pytest.raises(NowError) as raised:
        now_utc({"OKF_NOW": "x"})
    assert str(raised.value) == "x is not an ISO 8601 instant"


@pytest.mark.parametrize("environ", [{}, {"OKF_NOW": ""}])
def test_now_utc_without_okf_now_is_the_real_clock(environ: dict[str, str]) -> None:
    result = now_utc(environ)
    assert result.tzinfo is not None
    assert abs(result - datetime.now(UTC)) < timedelta(seconds=60)


def test_now_utc_defaults_to_os_environ(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OKF_NOW", "2027-04-01T00:00:00Z")
    assert now_utc() == datetime(2027, 4, 1, tzinfo=UTC)


def test_load_trust_settings_defaults() -> None:
    settings, errors = load_trust_settings(_config({}))
    assert errors == []
    assert settings == TrustSettings()
    assert (settings.draft_age_days, settings.coverage_quiet_days) == (30, 90)


def test_load_trust_settings_reads_every_key() -> None:
    settings, errors = load_trust_settings(
        _config(
            {
                "trust": {"draft_age_days": 14, "stale_after_days": {"Module": 90, "default": 365}},
                "coverage": {"topics": ["billing", "auth"], "quiet_days": 60},
                "code_repo": "../example",
            }
        )
    )
    assert errors == []
    assert settings == TrustSettings(
        draft_age_days=14,
        stale_after_days=(("Module", 90), ("default", 365)),
        coverage_topics=("billing", "auth"),
        coverage_quiet_days=60,
    )


def test_load_trust_settings_null_sections_are_absent() -> None:
    settings, errors = load_trust_settings(_config({"trust": None, "coverage": None, "code_repo": None}))
    assert (settings, errors) == (TrustSettings(), [])


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"trust": ["x"]}, "trust must be a mapping"),
        ({"trust": {"draft_age_days": 0}}, "trust.draft_age_days must be a positive integer"),
        ({"trust": {"draft_age_days": True}}, "trust.draft_age_days must be a positive integer"),
        ({"trust": {"draft_age_days": "30"}}, "trust.draft_age_days must be a positive integer"),
        ({"trust": {"stale_after_days": [90]}}, "trust.stale_after_days must map concept types to positive integers"),
        ({"trust": {"stale_after_days": {"Module": 0}}}, "trust.stale_after_days must map concept types to positive integers"),
        ({"trust": {"stale_after_days": {"Module": False}}}, "trust.stale_after_days must map concept types to positive integers"),
        ({"trust": {"stale_after_days": {1: 90}}}, "trust.stale_after_days must map concept types to positive integers"),
        ({"coverage": "billing"}, "coverage must be a mapping"),
        ({"coverage": {"topics": "billing"}}, "coverage.topics must be a list of strings"),
        ({"coverage": {"topics": ["billing", 3]}}, "coverage.topics must be a list of strings"),
        ({"coverage": {"quiet_days": -1}}, "coverage.quiet_days must be a positive integer"),
        ({"coverage": {"quiet_days": 1.5}}, "coverage.quiet_days must be a positive integer"),
        ({"code_repo": ""}, "code_repo must be a non-empty string"),
        ({"code_repo": "   "}, "code_repo must be a non-empty string"),
        ({"code_repo": 7}, "code_repo must be a non-empty string"),
    ],
)
def test_load_trust_settings_errors(data: dict[str, Any], message: str) -> None:
    settings, errors = load_trust_settings(_config(data))
    assert errors == [message]
    assert settings == TrustSettings()


def test_load_trust_settings_reports_every_error_and_returns_defaults() -> None:
    settings, errors = load_trust_settings(
        _config({"trust": {"draft_age_days": 10, "stale_after_days": "x"}, "coverage": {"quiet_days": 0}, "code_repo": ""})
    )
    assert errors == [
        "trust.stale_after_days must map concept types to positive integers",
        "coverage.quiet_days must be a positive integer",
        "code_repo must be a non-empty string",
    ]
    assert settings == TrustSettings()


def test_stale_days_for() -> None:
    settings = TrustSettings(stale_after_days=(("Module", 90), ("default", 365)))
    assert stale_days_for(settings, "Module") == 90
    assert stale_days_for(settings, "Concept") == 365
    assert stale_days_for(settings, None) == 365
    only_module = TrustSettings(stale_after_days=(("Module", 90),))
    assert stale_days_for(only_module, "Concept") is None
    assert stale_days_for(TrustSettings(), "Module") is None


NOW = datetime(2027, 4, 1, tzinfo=UTC)
TRUST_CODES = ("L_STALE", "L_DRAFT_AGE", "L_CONTESTED")


def _v02(fixtures_dir: Path, tmp_path: Path) -> Path:
    target = tmp_path / "v02_full"
    shutil.copytree(fixtures_dir / "v02_full", target)
    return target


def _findings(bundle: Path, now: datetime = NOW, settings: TrustSettings = TrustSettings()) -> list[Finding]:
    walk = walk_bundle(bundle, ignore_globs=("drafts/scratch-*",))
    return sorted(trust_findings(walk, settings, now), key=lambda f: (f.path, f.code))


def _page(bundle: Path, relative: str, frontmatter: str) -> None:
    path = bundle / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\ntype: Concept\ndescription: X.\n{frontmatter}---\n# X\n", encoding="utf-8")


def test_trust_findings_on_v02_full(fixtures_dir: Path, tmp_path: Path) -> None:
    assert [f.line() for f in _findings(_v02(fixtures_dir, tmp_path))] == [
        "LINT L_STALE llm/lifecycle.md: stale since 2027-03-29T00:00:00Z; "
        "re-check it against its sources and rewrite it, or ask a person to review it",
        'LINT L_CONTESTED llm/old-pattern.md: 1 contested claim(s), first: "A wiki of this size needs '
        'embedding-based retrieval."; resolve it with a written note (references/trust.md)',
        "LINT L_DRAFT_AGE llm/schema-layer.md: draft for 181 days (since 2026-10-02T00:00:00Z), "
        "over the 30-day limit; ask a person to review it (okf.py review)",
    ]


def test_not_stale_before_stale_after(fixtures_dir: Path, tmp_path: Path) -> None:
    findings = _findings(_v02(fixtures_dir, tmp_path), now=datetime(2027, 3, 28, tzinfo=UTC))
    assert [f.code for f in findings if f.code == "L_STALE"] == []


def test_deprecated_page_is_never_stale(tmp_path: Path) -> None:
    _page(tmp_path, "old.md", "status: deprecated\nstale_after: 2020-01-01T00:00:00Z\n")
    assert _findings(tmp_path) == []


def test_sources_are_exempt(tmp_path: Path) -> None:
    _page(
        tmp_path,
        "references/s.md",
        "resource: https://example.com\ncaptured: {outcome: ok}\nstatus: draft\n"
        "generated: {by: process:okf-capture, at: 2020-01-01T00:00:00Z}\nstale_after: 2020-01-01T00:00:00Z\n",
    )
    (tmp_path / "references/s.md").write_text(
        (tmp_path / "references/s.md").read_text(encoding="utf-8").replace("type: Concept", "type: Source"),
        encoding="utf-8",
    )
    assert _findings(tmp_path) == []


def test_default_stale_after_uses_the_later_anchor(tmp_path: Path) -> None:
    settings = TrustSettings(stale_after_days=(("Concept", 10),))
    _page(tmp_path, "a.md", "generated: {by: codex/x, at: 2027-03-01T00:00:00Z}\n")
    _page(
        tmp_path,
        "b.md",
        "generated: {by: codex/x, at: 2027-03-01T00:00:00Z}\nverified:\n"
        "  - {by: process:ci, at: 2027-03-10T00:00:00Z}\n  - {by: human:x, at: 2027-03-25T00:00:00Z}\n",
    )
    assert [f.line() for f in _findings(tmp_path, settings=settings)] == [
        "LINT L_STALE a.md: stale since 2027-03-11T00:00:00Z (10 days after 2027-03-01T00:00:00Z, "
        "trust.stale_after_days for Concept); re-check it against its sources and rewrite it, "
        "or ask a person to review it",
    ]
    later = _findings(tmp_path, now=datetime(2027, 4, 4, tzinfo=UTC), settings=settings)
    assert [f.path for f in later] == ["a.md", "b.md"]
    assert "stale since 2027-04-04T00:00:00Z (10 days after 2027-03-25T00:00:00Z" in later[1].message


def test_default_key_applies_to_other_types(tmp_path: Path) -> None:
    _page(tmp_path, "a.md", "generated: {by: codex/x, at: 2027-03-01T00:00:00Z}\n")
    settings = TrustSettings(stale_after_days=(("Module", 1), ("default", 20)))
    [finding] = _findings(tmp_path, settings=settings)
    assert "(20 days after 2027-03-01T00:00:00Z, trust.stale_after_days for default)" in finding.message


def test_no_anchor_means_no_default_staleness(tmp_path: Path) -> None:
    _page(tmp_path, "a.md", "")
    assert _findings(tmp_path, settings=TrustSettings(stale_after_days=(("default", 1),))) == []


def test_unparseable_stale_after(tmp_path: Path) -> None:
    _page(tmp_path, "a.md", "stale_after: next spring\n")
    assert [f.line() for f in _findings(tmp_path)] == [
        "LINT L_STALE a.md: stale_after next spring is not an ISO 8601 instant, so staleness cannot be checked"
    ]


def test_draft_age_limit_and_unparseable_generated(tmp_path: Path) -> None:
    _page(tmp_path, "young.md", "status: draft\ngenerated: {by: codex/x, at: 2027-03-02T00:00:00Z}\n")
    _page(tmp_path, "nodate.md", "status: draft\ngenerated: codex/x\n")
    assert _findings(tmp_path) == []
    [finding] = _findings(tmp_path, settings=TrustSettings(draft_age_days=29))
    assert finding.line() == (
        "LINT L_DRAFT_AGE young.md: draft for 30 days (since 2027-03-02T00:00:00Z), over the 29-day limit; "
        "ask a person to review it (okf.py review)"
    )


@pytest.mark.parametrize(
    "contested",
    [
        "contested: yes\n",
        "contested: {claim: X, sides: [{source: a}, {source: b}]}\n",
        "contested:\n  - claim: X\n    sides: [{source: a}]\n",
        "contested:\n  - claim: ''\n    sides: [{source: a}, {source: b}]\n",
        "contested:\n  - claim: X\n    sides: [{source: a}, {says: b}]\n",
        "contested:\n  - X\n",
    ],
)
def test_malformed_contested(tmp_path: Path, contested: str) -> None:
    _page(tmp_path, "a.md", contested)
    assert [f.line() for f in _findings(tmp_path)] == [
        "LINT L_CONTESTED a.md: contested must be a list of {claim, sides, noted} with at least two sides each"
    ]


def test_contested_claim_preview_is_normalised_and_cut(tmp_path: Path) -> None:
    claim = "A  claim " + "word " * 30
    _page(
        tmp_path,
        "a.md",
        f"contested:\n  - claim: '{claim}'\n    sides: [{{source: a}}, {{source: b}}]\n"
        "  - claim: Second.\n    sides: [{source: a}, {source: b}]\n",
    )
    [finding] = _findings(tmp_path)
    expected = " ".join(claim.split())[:79] + "\u2026"
    assert finding.message == (
        f'2 contested claim(s), first: "{expected}"; resolve it with a written note (references/trust.md)'
    )


def test_empty_contested_is_ignored(tmp_path: Path) -> None:
    _page(tmp_path, "a.md", "contested: []\n")
    assert _findings(tmp_path) == []


def _lint(scripts_dir: Path, bundle: Path, now: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "lint", "--bundle", str(bundle)],
        env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "OKF_NOW": now},
        text=True,
        capture_output=True,
        check=False,
    )


def test_lint_cli_reads_okf_now(scripts_dir: Path, fixtures_dir: Path, tmp_path: Path) -> None:
    bundle = _v02(fixtures_dir, tmp_path)
    result = _lint(scripts_dir, bundle, "2027-04-01T00:00:00Z")
    assert result.returncode == 1, result.stderr
    lines = result.stdout.splitlines()
    assert any(line.startswith("LINT L_STALE llm/lifecycle.md: stale since 2027-03-29T00:00:00Z;") for line in lines)
    assert any(line.startswith("LINT L_CONTESTED llm/old-pattern.md:") for line in lines)
    assert any(line.startswith("LINT L_DRAFT_AGE llm/schema-layer.md: draft for 181 days") for line in lines)
    earlier = _lint(scripts_dir, bundle, "2027-03-28T00:00:00Z")
    assert not any(line.startswith("LINT L_STALE ") for line in earlier.stdout.splitlines()), earlier.stdout


def test_lint_cli_rejects_bad_okf_now(scripts_dir: Path, fixtures_dir: Path, tmp_path: Path) -> None:
    result = _lint(scripts_dir, _v02(fixtures_dir, tmp_path), "bad")
    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr.strip() == "ERROR E_NOW_INVALID OKF_NOW: bad is not an ISO 8601 instant"


def test_legacy_shim_rejects_bad_okf_now(scripts_dir: Path, fixtures_dir: Path, tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, str(scripts_dir / "validate.py"), "--bundle", str(_v02(fixtures_dir, tmp_path))],
        env={**os.environ, "OKF_NOW": "bad"},
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 2
    assert "Traceback" not in result.stderr
    assert "ERROR E_NOW_INVALID OKF_NOW: bad is not an ISO 8601 instant" in result.stderr.splitlines()


def test_invalid_trust_config_refuses_lint(scripts_dir: Path, tmp_path: Path) -> None:
    _page(tmp_path, "a.md", "")
    (tmp_path / ".okf").mkdir()
    (tmp_path / ".okf/config.yml").write_text("trust:\n  draft_age_days: 0\n", encoding="utf-8")
    result = _lint(scripts_dir, tmp_path, "2027-04-01T00:00:00Z")
    assert result.returncode == 2
    assert result.stderr.strip() == (
        "ERROR E_CONFIG_INVALID .okf/config.yml: trust.draft_age_days must be a positive integer"
    )
