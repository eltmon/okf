"""okf.trust: instants, the OKF_NOW clock and trust settings (PRD OKF-6 WI-1)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from okf.config import BundleConfig
from okf.trust import (
    NowError,
    TrustSettings,
    format_instant,
    load_trust_settings,
    now_utc,
    parse_instant,
    stale_days_for,
)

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
