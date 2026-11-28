"""Command line for the offline synthetic prototype.

``run`` writes the corrected regression, the development comparison, and the
untouched evaluation. It does not place an order or search parameters.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from research.evidence.contract import ContractError, compare_configurations, load_report_path, validate_report
from research.synthetic.experiment import named_scenarios, run_experiment
from research.synthetic.report import build_outputs, dump_json, render_summary
from research.synthetic.spec import (
    BASELINE_CHRONO_SEED,
    BASELINE_REPEAT_SEEDS,
    DEV_SEEDS,
    EVAL_CHRONO_SEED,
    EVAL_SEEDS,
)
from research.synthetic.strategy import evaluation_strategies, frozen_strategies
from research.synthetic.summary import regime_table, regression_delta, uncertainty_table

DEFAULT_OUTPUT = Path("research/synthetic/output")
BASELINE_REPORT = Path("research/synthetic/baseline/report.json")
COMPARE_PAIRS = (
    ("no-trade", "trend-l20"),
    ("no-trade", "no-trade-cost2x"),
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="research.synthetic")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="run the v2 regression, development, and evaluation")
    run.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    v3 = commands.add_parser("v3", help="run the v3 holdout on new seeds")
    v3.add_argument("--output-dir", type=Path, default=Path("research/synthetic/output/v3"))
    validate = commands.add_parser("validate", help="validate one schema 1.1 report")
    validate.add_argument("report", type=Path)
    args = parser.parse_args(argv)
    if args.command == "run":
        return _run(args.output_dir)
    if args.command == "v3":
        return _v3(args.output_dir)
    if args.command == "validate":
        return _validate(args.report)
    return 2


def _run(output_dir: Path) -> int:
    output_dir.mkdir(parents=True, exist_ok=True)
    plans = (
        (
            "regression",
            "synthetic-regression-v2",
            run_experiment(
                seeds=BASELINE_REPEAT_SEEDS,
                chrono_seed=BASELINE_CHRONO_SEED,
                strategies=frozen_strategies(),
                scenarios=named_scenarios("regression", chrono=True),
            ),
        ),
        (
            "development",
            "synthetic-development-v2",
            run_experiment(
                seeds=DEV_SEEDS,
                chrono_seed=EVAL_CHRONO_SEED,
                strategies=evaluation_strategies(),
                scenarios=named_scenarios("development", chrono=False),
                include_chrono=False,
            ),
        ),
        (
            "evaluation",
            "synthetic-eval-v2",
            run_experiment(
                seeds=EVAL_SEEDS,
                chrono_seed=EVAL_CHRONO_SEED,
                strategies=evaluation_strategies(),
                scenarios=named_scenarios("evaluation", chrono=True),
            ),
        ),
    )
    written: dict[str, dict] = {}
    for name, report_id, data in plans:
        documents = build_outputs(data, report_id=report_id)
        documents["uncertainty"] = uncertainty_table(data.trials)
        documents["regimes"] = regime_table(data.trials)
        folder = output_dir / name
        folder.mkdir(parents=True, exist_ok=True)
        for doc_name, payload in documents.items():
            (folder / f"{doc_name}.json").write_text(dump_json(payload), encoding="utf-8")
        errors = validate_report(documents["report"])
        sys.stdout.write(f"\n== {name} ==\n")
        sys.stdout.write(render_summary(documents["report"], documents["rank"]))
        if errors:
            sys.stdout.write(f"rejected: {len(errors)} error(s)\n")
            for error in errors[:12]:
                sys.stdout.write(f"- {error}\n")
            return 1
        sys.stdout.write(
            "valid schema_version=1.1 "
            f"report_id={documents['report']['report_id']} "
            f"configurations={len(documents['report']['configurations'])} "
            f"paths={_path_count(documents['report'])}\n"
        )
        written[name] = documents
    baseline = json.loads(BASELINE_REPORT.read_text(encoding="utf-8"))
    delta = regression_delta(written["regression"]["report"], baseline)
    (output_dir / "regression_delta.json").write_text(dump_json(delta), encoding="utf-8")
    _print_expected_compare(written["evaluation"]["report"])
    sys.stdout.write(
        f"development paths={len(DEV_SEEDS)} evaluation paths={len(EVAL_SEEDS)} "
        "per repeat market model\n"
    )
    return 0


def _v3(output_dir: Path) -> int:
    from dataclasses import replace

    from research.synthetic.challenge import generate_challenge
    from research.synthetic.diagnosis import diagnose
    from research.synthetic.market import generate_market
    from research.synthetic.spec import ACCOUNT, GATED_ACCOUNT, V3_DEV_SEEDS, V3_HOLDOUT_SEEDS, V3_POLICY_SEEDS
    from research.synthetic.strategy import gated_strategy_names, v3_strategies

    def market_for(kind: str, seed: int, days: int):
        legacy = {"legacy_mixed": "mixed", "legacy_null": "null", "legacy_adverse": "adverse"}
        if kind in legacy:
            return generate_market(legacy[kind], seed, days)
        return generate_challenge(kind, seed, days)

    def scenarios(prefix: str, models: tuple[str, ...]) -> tuple:
        rows = []
        for model in models:
            evidence = "stress" if model in {"legacy_adverse", "challenge"} else "synthetic"
            rows.append(
                __import__("research.synthetic.experiment", fromlist=["ScenarioSpec"]).ScenarioSpec(
                    model,
                    model,
                    evidence,
                    f"cohort-{prefix}-{model}",
                    f"dataset-{prefix}-{model}",
                    "repeat",
                )
            )
        return tuple(rows)

    models = (
        "legacy_mixed",
        "legacy_null",
        "legacy_adverse",
        "martingale",
        "challenge",
        "positive_control",
    )
    strategies = v3_strategies()
    output_dir.mkdir(parents=True, exist_ok=True)
    plans = (
        ("development", "synthetic-v3-dev", V3_DEV_SEEDS, (1,), models),
        ("holdout", "synthetic-v3-holdout", V3_HOLDOUT_SEEDS, (1, 2), models),
    )
    for name, report_id, seeds, costs, plan_models in plans:
        data = run_experiment(
            seeds=seeds,
            strategies=strategies,
            scenarios=scenarios(name, plan_models),
            include_chrono=False,
            cost_multipliers=costs,
            market_for=market_for,
        )
        documents = build_outputs(data, report_id=report_id)
        documents["uncertainty"] = uncertainty_table(data.trials)
        documents["diagnosis"] = diagnose(data.trials)
        folder = output_dir / name
        folder.mkdir(parents=True, exist_ok=True)
        for doc_name, payload in documents.items():
            (folder / f"{doc_name}.json").write_text(dump_json(payload), encoding="utf-8")
        errors = validate_report(documents["report"])
        sys.stdout.write(f"\n== v3 {name} ==\n")
        sys.stdout.write(render_summary(documents["report"], documents["rank"]))
        if errors:
            sys.stdout.write(f"rejected: {len(errors)} error(s)\n")
            for error in errors[:8]:
                sys.stdout.write(f"- {error}\n")
            return 1
        sys.stdout.write(
            f"valid schema_version=1.1 report_id={documents['report']['report_id']} "
            f"paths={_path_count(documents['report'])}\n"
        )
    _policy(output_dir, market_for, strategies, scenarios)
    return 0


def _policy(output_dir: Path, market_for, strategies, scenarios) -> None:
    from dataclasses import replace

    from research.synthetic.spec import ACCOUNT, V3_POLICY_SEEDS
    from research.synthetic.strategy import gated_strategy_names

    gates = gated_strategy_names()
    specs = (
        ("intraday-reserve-160", replace(ACCOUNT, trail_mark="intraday", name="intraday-160")),
        ("close-reserve-500", replace(ACCOUNT, retained_cushion=500, name="close-500")),
    )
    models = ("legacy_mixed", "martingale")
    for label, base in specs:
        profiles = {
            strategy.name: replace(base, risk_gate=strategy.name in gates, name=f"{label}-{strategy.name}")
            for strategy in strategies
        }
        data = run_experiment(
            seeds=V3_POLICY_SEEDS,
            strategies=strategies,
            profiles=profiles,
            scenarios=scenarios(f"policy-{label}", models),
            include_chrono=False,
            cost_multipliers=(1,),
            market_for=market_for,
        )
        folder = output_dir / "policy" / label
        folder.mkdir(parents=True, exist_ok=True)
        documents = build_outputs(data, report_id=f"synthetic-v3-{label}")
        for doc_name, payload in documents.items():
            (folder / f"{doc_name}.json").write_text(dump_json(payload), encoding="utf-8")
        errors = validate_report(documents["report"])
        if errors:
            raise RuntimeError(errors[0])
        sys.stdout.write(f"policy {label} valid paths={_path_count(documents['report'])}\n")
        sys.stdout.write(render_summary(documents["report"], documents["rank"]))


def _validate(path: Path) -> int:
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


def _path_count(report: dict) -> str:
    counts = []
    for configuration in report["configurations"]:
        if configuration["configuration_id"] != "no-trade":
            continue
        for scenario in configuration["scenarios"]:
            counts.append(f"{scenario['scenario_name']}={scenario['horizons'][0]['trial_count']}")
    return ",".join(counts)


if __name__ == "__main__":
    raise SystemExit(main())
