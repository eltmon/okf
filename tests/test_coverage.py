"""okf.coverage: schema.md coverage topics and L_COVERAGE_QUIET (PRD OKF-6 WI-3)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import subprocess
import sys

from okf.coverage import coverage_findings, schema_topics, topic_slug
from okf.findings import Finding
from okf.trust import TrustSettings
from okf.walk import walk_bundle

UTC = timezone.utc
REPO = Path(__file__).resolve().parents[1]
GENERATED = datetime(2027, 1, 1, tzinfo=UTC)


def _write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _schema(root: Path, bullets: str) -> None:
    _write(root, "schema.md", f"---\ntype: Policy\ndescription: S.\n---\n# Schema\n\n## Coverage topics\n\n{bullets}")


def _concept(root: Path, relative: str, extra: str = "", at: str = "2027-01-01T00:00:00Z") -> None:
    generated = f"generated: {{by: codex/x, at: '{at}'}}\n" if at else ""
    _write(root, relative, f"---\ntype: Concept\ndescription: X.\n{generated}{extra}---\n# X\n")


def _findings(root: Path, now: datetime = GENERATED, settings: TrustSettings = TrustSettings()) -> list[Finding]:
    return coverage_findings(walk_bundle(root), settings, now)


def test_schema_topics_reads_only_the_coverage_bullets(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "schema.md",
        "---\ntype: Policy\ndescription: S.\n---\n# Schema\n\n- not a topic\n\n"
        "## Coverage topics {#coverage-topics}\n\nThe topics we must cover.\n\n"
        "- billing\n* auth - sign-in and tokens\n- [Billing](/billing.md): invoices\n- `okf` tooling\n"
        "  - nested, not a topic\n-   \n\n## Other\n\n- not a topic either\n",
    )
    assert schema_topics(tmp_path) == ["billing", "auth", "Billing", "okf tooling"]


def test_schema_topics_of_the_template_is_empty() -> None:
    assert schema_topics(REPO / "templates" / "repo") == []


def test_schema_topics_without_schema(tmp_path: Path) -> None:
    assert schema_topics(tmp_path) == []


def test_topic_slug() -> None:
    assert topic_slug("  Billing & Invoices!") == "billing-invoices"
    assert topic_slug("llm-wiki") == "llm-wiki"


def test_matches_by_tag_id_segment_and_title(tmp_path: Path) -> None:
    _schema(tmp_path, "- Billing\n- Auth flow\n- Search\n- Missing\n")
    _concept(tmp_path, "money/invoices.md", "tags: [billing]\n")
    _concept(tmp_path, "auth-flow/login.md")
    _concept(tmp_path, "x.md", "title: Search\n")
    assert [f.line() for f in _findings(tmp_path)] == [
        'LINT L_COVERAGE_QUIET schema.md: coverage topic "Missing" has no concept; write one or remove the topic'
    ]


def test_sources_deprecated_and_schema_do_not_cover(tmp_path: Path) -> None:
    _schema(tmp_path, "- schema\n- billing\n- auth\n")
    _concept(tmp_path, "billing.md", "status: deprecated\n")
    _write(
        tmp_path,
        "auth.md",
        "---\ntype: Source\ndescription: S.\nresource: https://example.com\ncaptured: {outcome: ok}\n---\nText.\n",
    )
    assert [f.message for f in _findings(tmp_path)] == [
        'coverage topic "schema" has no concept; write one or remove the topic',
        'coverage topic "billing" has no concept; write one or remove the topic',
        'coverage topic "auth" has no concept; write one or remove the topic',
    ]


def test_config_topics_report_at_the_config(tmp_path: Path) -> None:
    _concept(tmp_path, "a.md")
    settings = TrustSettings(coverage_topics=("billing",))
    assert [f.line() for f in _findings(tmp_path, settings=settings)] == [
        'LINT L_COVERAGE_QUIET .okf/config.yml: coverage topic "billing" has no concept; write one or remove the topic'
    ]


def test_quiet_topic(tmp_path: Path) -> None:
    _schema(tmp_path, "- billing\n")
    _concept(tmp_path, "billing/old.md", at="2026-12-01T00:00:00Z")
    _concept(tmp_path, "billing/new.md")
    assert [f.line() for f in _findings(tmp_path, now=GENERATED + timedelta(days=100))] == [
        'LINT L_COVERAGE_QUIET schema.md: coverage topic "billing" has had no update for 100 days '
        "(newest: billing/new at 2027-01-01T00:00:00Z); the limit is 90 days"
    ]
    assert _findings(tmp_path, now=GENERATED + timedelta(days=80)) == []
    assert _findings(tmp_path, now=GENERATED + timedelta(days=100), settings=TrustSettings(coverage_quiet_days=120)) == []


def test_covered_topic_without_dates_is_not_reported(tmp_path: Path) -> None:
    _schema(tmp_path, "- billing\n")
    _concept(tmp_path, "billing.md", at="")
    assert _findings(tmp_path, now=GENERATED + timedelta(days=1000)) == []


def test_topic_in_both_places_is_reported_once_at_schema(tmp_path: Path) -> None:
    _schema(tmp_path, "- Billing\n")
    _concept(tmp_path, "a.md")
    findings = _findings(tmp_path, settings=TrustSettings(coverage_topics=("billing",)))
    assert [(f.path, f.code) for f in findings] == [("schema.md", "L_COVERAGE_QUIET")]
    assert '"Billing"' in findings[0].message


def test_lint_cli_reports_uncovered_topic(tmp_path: Path, scripts_dir: Path) -> None:
    _schema(tmp_path, "- billing\n")
    _concept(tmp_path, "a.md")
    result = subprocess.run(
        [sys.executable, str(scripts_dir / "okf.py"), "lint", "--bundle", str(tmp_path)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert (
        'LINT L_COVERAGE_QUIET schema.md: coverage topic "billing" has no concept; write one or remove the topic'
    ) in result.stdout.splitlines()
