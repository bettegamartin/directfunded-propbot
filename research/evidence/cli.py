"""Command-line entry for the evidence contract validator."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from research.evidence.contract import (
    DISCLAIMER,
    ContractError,
    UsageError,
    compare_configurations,
    load_report_path,
    validate_report,
)


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    try:
        args = parser.parse_args(argv)
        report = load_report_path(Path(args.path))
    except UsageError as exc:
        _print_errors(exc.errors)
        return 2
    except (RecursionError, OverflowError, MemoryError, ArithmeticError, ValueError) as exc:
        _print_errors([f"controlled rejection: {exc.__class__.__name__}"])
        return 2

    try:
        if args.command == "validate":
            errors = validate_report(report)
            if errors:
                _print_errors(errors)
                return 1
            scenario_count = sum(len(item["scenarios"]) for item in report["configurations"])
            horizon_count = sum(
                len(scenario["horizons"])
                for item in report["configurations"]
                for scenario in item["scenarios"]
            )
            print(
                f"valid schema_version={report['schema_version']} "
                f"report_id={report['report_id']} "
                f"configurations={len(report['configurations'])} "
                f"scenarios={scenario_count} "
                f"horizons={horizon_count}"
            )
            print(DISCLAIMER)
            return 0
        result = compare_configurations(report, args.left, args.right)
    except ContractError as exc:
        _print_errors(exc.errors)
        return 1
    except (RecursionError, OverflowError, MemoryError, ArithmeticError, ValueError) as exc:
        _print_errors([f"controlled rejection: {exc.__class__.__name__}"])
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m research.evidence",
        description=(
            "Validate a versioned feasibility evidence report, or compare two "
            "configurations inside one report. The tool checks consistency only."
        ),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser("validate", help="Validate one evidence report")
    validate.add_argument("path", help="Path to a UTF-8 JSON report")

    compare = subparsers.add_parser(
        "compare",
        help="Compare two configurations by paired scenario name and horizon",
    )
    compare.add_argument("path", help="Path to a UTF-8 JSON report")
    compare.add_argument("--left", required=True, help="Left configuration_id")
    compare.add_argument("--right", required=True, help="Right configuration_id")
    return parser


def _print_errors(errors: list[str]) -> None:
    print(f"rejected: {len(errors)} error(s)", file=sys.stderr)
    for error in errors:
        print(f"- {error}", file=sys.stderr)
