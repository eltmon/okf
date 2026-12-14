"""okf.py reindex: regenerate the bundle's index.md listings."""

from __future__ import annotations

import argparse
import sys

from okf.cli import resolve_or_report
from okf.reindex import reindex_bundle

NAME = "reindex"
HELP = "regenerate index.md listings"
DESCRIPTION = (
    "Regenerate the marker-delimited listing in the root index.md and in every directory "
    "that holds a concept. Files that do not parse are reported on stderr and skipped."
)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    return None


def run(args: argparse.Namespace) -> int:
    resolution = resolve_or_report(args)
    if resolution is None:
        return 2
    result = reindex_bundle(resolution.bundle)
    for error in result.errors:
        print(error.line(), file=sys.stderr)
    print(f"ok - reindexed {result.changed} index file(s)")
    if result.errors:
        print(f"warning - skipped {len(result.errors)} file(s) that do not parse")
    return 0
