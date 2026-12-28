#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Export observed dEQP results using the matching VK-GL-CTS scripts/log parser."""

import argparse
from collections import Counter
import csv
from pathlib import Path
import sys


def results(path, parser):
    parser.init(str(path))
    active = complete = False
    seen = 0
    with path.open("rb") as stream:
        for line in stream:
            tag = line.rstrip() if line.startswith(b"#") else None
            if tag == b"#beginSession":
                if active:
                    yield "", "INCOMPLETE", "previous session did not end"
                active = True
                seen = 0
            elif tag == b"#endSession":
                if not active:
                    yield "", "ERROR", "unexpected end of session"
                elif not seen and parser.curCaseName is None:
                    yield "", "NOT_RUN", "empty session"
                active, complete = False, True
            # The full Vulkan list contains millions of cases. Keep one
            # case at a time instead of parseFile()'s full XML history.
            if parser.parseLine(line):
                result = parser.testCaseResults.pop()
                if not active:
                    yield result.name, "ERROR", "result outside session"
                else:
                    seen += 1
                    yield result.name, result.statusCode, result.statusDetails
            parser.curLine += 1
    if parser.curCaseName is not None:
        yield parser.curCaseName, "INCOMPLETE", "missing end of test case"
    elif active or not complete:
        yield "", "INCOMPLETE", "missing end of session"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("logs", nargs="+", type=Path)
    args = cli.parse_args()
    try:
        from log_parser import BatchResultParser, ParseError
    except ImportError:
        cli.error("set PYTHONPATH to the VK-GL-CTS scripts/log directory")

    writer = csv.writer(sys.stdout)
    writer.writerow(("log", "case", "status", "details"))
    failed = False
    for path in args.logs:
        counts = Counter()
        try:
            for name, status, detail in results(path, BatchResultParser()):
                writer.writerow((path, name, status, detail))
                counts[status] += 1
        except (OSError, ParseError) as error:
            writer.writerow((path, "", "ERROR", str(error)))
            counts["ERROR"] += 1
        print(path, dict(counts), file=sys.stderr)
        failed |= set(counts) != {"Pass"}
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
