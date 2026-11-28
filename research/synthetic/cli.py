"""Command line for the offline synthetic prototype.

``run`` writes a schema 1.1 report and the local paired record. It does not
place an order, open a network connection, or search parameters.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from research.evidence.contract import ContractError, compare_configurations, validate_report
from research.synthetic.experiment import run_experiment
from research.synthetic.report import build_outputs, dump_json, render_summary

DEFAULT_OUTPUT = Path("research/synthetic/output")
COMPARE_PAIRS = (
    ("no-trade", "trend-l20"),
    ("no-trade", "no-trade-cost2x"),
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="research.synthetic")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="run the frozen synthetic plan")
    run.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    validate = commands.add_parser("validate", help="validate one schema 1.1 report")
    validate.add_argument("report", type=Path)
    args = parser.parse_args(argv)
    if args.command == "run":
        return _run(args.output_dir)
    if args.command == "validate":
        return _validate(args.report)
    return 2


def _run(output_dir: Path) -> int:
    data = run_experiment()
    documents = build_outputs(data)
    report = documents["report"]
    errors = validate_report(report)
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, payload in documents.items():
        (output_dir / f"{name}.json").write_text(dump_json(payload), encoding="utf-8")
    sys.stdout.write(render_summary(report, documents["rank"]))
    if errors:
        sys.stdout.write(f"rejected: {len(errors)} error(s)\n")
        for error in errors:
            sys.stdout.write(f"- {error}\n")
        return 1
    sys.stdout.write(
        "valid schema_version=1.1 "
        f"report_id={report['report_id']} "
        f"configurations={len(report['configurations'])}\n"
    )
    _print_expected_compare(report)
    return 0


def _validate(path: Path) -> int:
    from research.evidence.contract import load_report_path

    try:
        report = load_report_path(path)
    except ContractError as exc:
        sys.stdout.write(f"rejected: {len(exc.errors)} error(s)\n")
        for error in exc.errors:
            sys.stdout.write(f"- {error}\n")
        return 2
    errors = validate_report(report)
    if errors:
        sys.stdout.write(f"rejected: {len(errors)} error(s)\n")
        for error in errors:
            sys.stdout.write(f"- {error}\n")
        return 1
    sys.stdout.write(
        "valid schema_version=1.1 "
        f"report_id={report['report_id']} "
        f"configurations={len(report['configurations'])}\n"
    )
    return 0


def _print_expected_compare(report: object) -> None:
    for left, right in COMPARE_PAIRS:
        try:
            compare_configurations(report, left, right)
        except ContractError as exc:
            sys.stdout.write(f"compare {left} {right}: rejected: {exc.errors[0]}\n")
            continue
        sys.stdout.write(f"compare {left} {right}: unexpectedly comparable\n")


if __name__ == "__main__":
    raise SystemExit(main())
