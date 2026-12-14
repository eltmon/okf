"""okf.py lint: run the deterministic L_* house checks.

Exit codes (PRD OKF-2 D8): without --gate, 0 when nothing is reported and 1
when anything is; with --gate, 2 when a reported finding has a gated code and
0 otherwise; 2 on a command error (missing bundle, invalid lint config).
"""

from __future__ import annotations

import argparse
import json
import sys

from okf.cli import resolve_or_report
from okf.config import CONFIG_PATH
from okf.findings import command_error, finding_dicts
from okf.lint import lint_bundle, load_lint_settings

NAME = "lint"
HELP = "run deterministic house checks"
DESCRIPTION = (
    "Run the deterministic L_* checks (descriptions, link targets, orphans, stale indexes, oversized "
    "concepts, section IDs, inbound references). Findings are advisory; --gate exits 2 only for codes in "
    ".okf/config.yml lint.gate (default: the section ID and inbound codes). --base reports only findings "
    "that are new since the merge base with a git ref."
)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", action="store_true", help="print findings as a JSON list; each has a gated flag")
    parser.add_argument("--gate", action="store_true", help="exit 2 only when a reported finding has a gated code")


def run(args: argparse.Namespace) -> int:
    resolution = resolve_or_report(args)
    if resolution is None:
        return 2
    settings, errors = load_lint_settings(resolution.bundle)
    if errors:
        for error in errors:
            print(command_error("E_CONFIG_INVALID", CONFIG_PATH, error), file=sys.stderr)
        return 2
    result = lint_bundle(resolution.bundle, settings)
    if result.skipped:
        print(f"note - {result.skipped} file(s) do not parse and were skipped; run okf.py validate", file=sys.stderr)
    findings = result.findings
    gated = [finding for finding in findings if finding.code in settings.gate]

    if args.json:
        print(json.dumps(finding_dicts(findings, extra=lambda f: {"gated": f.code in settings.gate}), sort_keys=True))
    else:
        for finding in findings:
            print(finding.line())
        if not findings:
            print("ok - no lint findings")
        elif args.gate and gated:
            codes = ", ".join(sorted({finding.code for finding in gated}))
            print(f"gate - {len(gated)} finding(s) have gated codes: {codes}")
        elif args.gate:
            print(f"ok - {len(findings)} advisory finding(s); none has a gated code")

    if args.gate:
        return 2 if gated else 0
    return 1 if findings else 0
