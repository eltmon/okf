"""Trust and lifecycle helpers: instants, the injectable clock, trust settings (PRD OKF-6 D9-D11).

Every time-dependent check reads `now` from `now_utc`, so tests and operators
pin the clock with the `OKF_NOW` environment variable instead of a flag.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
import os
from typing import Any, Mapping

from okf.config import BundleConfig

NOW_VARIABLE = "OKF_NOW"
DEFAULT_DRAFT_AGE_DAYS = 30
DEFAULT_COVERAGE_QUIET_DAYS = 90
DEFAULT_TYPE_KEY = "default"


class NowError(ValueError):
    """`OKF_NOW` is set but is not an ISO 8601 instant."""


def parse_instant(value: Any) -> datetime | None:
    """Return `value` as a timezone-aware UTC datetime, or None when it is not an instant (D9).

    A naive datetime or string is taken as UTC, and a date is midnight UTC.
    Python 3.10's `fromisoformat` cannot read a trailing `Z`, so it becomes `+00:00` first.
    """
    if isinstance(value, datetime):
        moment = value
    elif isinstance(value, date):
        moment = datetime(value.year, value.month, value.day)
    elif isinstance(value, str):
        text = value.strip()
        if text[-1:] in ("Z", "z"):
            text = text[:-1] + "+00:00"
        try:
            moment = datetime.fromisoformat(text)
        except ValueError:
            return None
    else:
        return None
    if moment.tzinfo is None or moment.utcoffset() is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def format_instant(value: datetime) -> str:
    """Render `value` as `YYYY-MM-DDTHH:MM:SSZ` in UTC with whole seconds."""
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def now_utc(environ: Mapping[str, str] | None = None) -> datetime:
    """Return `OKF_NOW` when it is set and not empty, otherwise the current UTC time (D10).

    Raises NowError when `OKF_NOW` is set but does not parse; its message is the
    `E_NOW_INVALID OKF_NOW: <message>` text a command reports.
    """
    env = os.environ if environ is None else environ
    raw = env.get(NOW_VARIABLE, "")
    if raw:
        moment = parse_instant(raw)
        if moment is None:
            raise NowError(f"{raw} is not an ISO 8601 instant")
        return moment
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class TrustSettings:
    """The `trust:`, `coverage:` settings of `.okf/config.yml` (D11)."""

    draft_age_days: int = DEFAULT_DRAFT_AGE_DAYS
    stale_after_days: tuple[tuple[str, int], ...] = ()
    coverage_topics: tuple[str, ...] = ()
    coverage_quiet_days: int = DEFAULT_COVERAGE_QUIET_DAYS


def _positive_int(value: Any) -> bool:
    return not isinstance(value, bool) and isinstance(value, int) and value > 0


def load_trust_settings(config: BundleConfig) -> tuple[TrustSettings, list[str]]:
    """Return the trust settings and their problems (messages without the `.okf/config.yml ` prefix).

    When there is any problem the settings are the defaults. `code_repo` is validated
    here too, so `okf.py lint` refuses a bad value; it is resolved by `okf.code_evidence`.
    """
    data = config.data
    errors: list[str] = []
    draft_age_days = DEFAULT_DRAFT_AGE_DAYS
    stale_after_days: tuple[tuple[str, int], ...] = ()
    coverage_topics: tuple[str, ...] = ()
    coverage_quiet_days = DEFAULT_COVERAGE_QUIET_DAYS

    raw_trust = data.get("trust")
    if raw_trust is not None and not isinstance(raw_trust, dict):
        errors.append("trust must be a mapping")
    elif raw_trust is not None:
        if "draft_age_days" in raw_trust:
            if _positive_int(raw_trust["draft_age_days"]):
                draft_age_days = raw_trust["draft_age_days"]
            else:
                errors.append("trust.draft_age_days must be a positive integer")
        if "stale_after_days" in raw_trust:
            raw_stale = raw_trust["stale_after_days"]
            if isinstance(raw_stale, dict) and all(
                isinstance(key, str) and key and _positive_int(days) for key, days in raw_stale.items()
            ):
                stale_after_days = tuple(raw_stale.items())
            else:
                errors.append("trust.stale_after_days must map concept types to positive integers")

    raw_coverage = data.get("coverage")
    if raw_coverage is not None and not isinstance(raw_coverage, dict):
        errors.append("coverage must be a mapping")
    elif raw_coverage is not None:
        if "topics" in raw_coverage:
            raw_topics = raw_coverage["topics"]
            if isinstance(raw_topics, list) and all(isinstance(topic, str) for topic in raw_topics):
                coverage_topics = tuple(raw_topics)
            else:
                errors.append("coverage.topics must be a list of strings")
        if "quiet_days" in raw_coverage:
            if _positive_int(raw_coverage["quiet_days"]):
                coverage_quiet_days = raw_coverage["quiet_days"]
            else:
                errors.append("coverage.quiet_days must be a positive integer")

    raw_repo = data.get("code_repo")
    if raw_repo is not None:
        if not isinstance(raw_repo, str) or not raw_repo.strip():
            errors.append("code_repo must be a non-empty string")

    if errors:
        return TrustSettings(), errors
    return (
        TrustSettings(
            draft_age_days=draft_age_days,
            stale_after_days=stale_after_days,
            coverage_topics=coverage_topics,
            coverage_quiet_days=coverage_quiet_days,
        ),
        errors,
    )


def stale_days_for(settings: TrustSettings, concept_type: str | None) -> int | None:
    """Return the configured `stale_after_days` for `concept_type`, else its `default`, else None."""
    table = dict(settings.stale_after_days)
    if concept_type is not None and concept_type in table:
        return table[concept_type]
    return table.get(DEFAULT_TYPE_KEY)
