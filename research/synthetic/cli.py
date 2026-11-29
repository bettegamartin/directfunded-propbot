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
    v4 = commands.add_parser("v4", help="run the causal holdout on untouched seeds")
    v4.add_argument("--output-dir", type=Path, default=Path("research/synthetic/output/v4"))
    policy = commands.add_parser("policy", help="re-score frozen v4 rules under provider readings")
    policy.add_argument("--output-dir", type=Path, default=Path("research/synthetic/output/policy"))
    validate = commands.add_parser("validate", help="validate one schema 1.1 report")
    validate.add_argument("report", type=Path)
    commands.add_parser("accept", help="run tests, validate preserved reports, and print the gate")
    session = commands.add_parser("session", help="run the pre-registered session-bucket study")
    session.add_argument("--output-dir", type=Path, default=Path("research/synthetic/output/session"))
    rth = commands.add_parser("rth", help="run the 13-bar half-hour study")
    rth.add_argument("--output-dir", type=Path, default=Path("research/synthetic/output/rth"))
    book = commands.add_parser("book", help="run the cents size and regime study")
    book.add_argument("--output-dir", type=Path, default=Path("research/synthetic/output/book"))
    path = commands.add_parser("path", help="run the fine-print stop study in dollars")
    path.add_argument("--output-dir", type=Path, default=Path("research/synthetic/output/path"))
    pilot = commands.add_parser("pilot", help="pair the print ledger with the frozen hypotheses")
    pilot.add_argument("--output-dir", type=Path, default=Path("research/synthetic/output/pilot"))
    replay = commands.add_parser("replay", help="replay a local synthetic print CSV")
    replay.add_argument("--csv", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "run":
        return _run(args.output_dir)
    if args.command == "v3":
        return _v3(args.output_dir)
    if args.command == "v4":
        return _v4(args.output_dir)
    if args.command == "policy":
        return _provider(args.output_dir)
    if args.command == "validate":
        return _validate(args.report)
    if args.command == "accept":
        return _accept()
    if args.command == "session":
        return _session(args.output_dir)
    if args.command == "rth":
        return _rth(args.output_dir)
    if args.command == "book":
        return _book(args.output_dir)
    if args.command == "path":
        return _path(args.output_dir)
    if args.command == "pilot":
        return _pilot(args.output_dir)
    if args.command == "replay":
        return _replay(args.csv)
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


def _v4(output_dir: Path) -> int:
    from research.synthetic.causal import generate_causal
    from research.synthetic.diagnosis import diagnose
    from research.synthetic.market import generate_market
    from research.synthetic.spec import V3_DEV_SEEDS, V4_HOLDOUT_SEEDS
    from research.synthetic.strategy import v3_strategies, v4_strategies

    def market_for(kind: str, seed: int, days: int):
        if kind.startswith("legacy_"):
            return generate_market(kind.removeprefix("legacy_"), seed, days)
        return generate_causal(kind.removeprefix("causal_"), seed, days)

    def scenarios(prefix: str, models: tuple[str, ...]) -> tuple:
        rows = []
        for model in models:
            evidence = "stress" if "martingale" in model else "synthetic"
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

    output_dir.mkdir(parents=True, exist_ok=True)
    diagnostic = run_experiment(
        seeds=V3_DEV_SEEDS[:8],
        strategies=v3_strategies(),
        scenarios=scenarios("v3-dev-diagnostic", ("legacy_mixed",)),
        include_chrono=False,
        cost_multipliers=(1,),
        market_for=market_for,
    )
    (output_dir / "v3-dev-diagnostic.json").write_text(
        dump_json(diagnose(diagnostic.trials)), encoding="utf-8"
    )
    _edge_ladder(output_dir)
    models = ("causal_martingale", "causal_challenge", "causal_positive")
    strategies = v4_strategies()
    data = run_experiment(
        seeds=V4_HOLDOUT_SEEDS,
        strategies=strategies,
        scenarios=scenarios("v4-holdout", models),
        include_chrono=False,
        cost_multipliers=(1, 2),
        market_for=market_for,
    )
    documents = build_outputs(data, report_id="synthetic-v4-holdout")
    documents["uncertainty"] = uncertainty_table(data.trials)
    documents["diagnosis"] = diagnose(data.trials)
    documents["promotion"] = _promotion(data.trials)
    for doc_name, payload in documents.items():
        (output_dir / f"{doc_name}.json").write_text(dump_json(payload), encoding="utf-8")
    errors = validate_report(documents["report"])
    sys.stdout.write(render_summary(documents["report"], documents["rank"]))
    if errors:
        for error in errors[:8]:
            sys.stdout.write(f"- {error}\n")
        return 1
    sys.stdout.write(
        "valid schema_version=1.1 "
        f"report_id={documents['report']['report_id']} "
        f"paths={_path_count(documents['report'])}\n"
    )
    sys.stdout.write(documents["promotion"]["decision"] + "\n")
    _v4_policy(output_dir, market_for, strategies, scenarios)
    return 0


def _edge_ladder(output_dir: Path) -> None:
    from research.synthetic.causal import break_even_edge_per_bar, generate_causal
    from research.synthetic.spec import BASE_COST, SYN_A, V4_LADDER_SEEDS
    from research.synthetic.strategy import CostThresholdTrend, Trend

    strategies = (
        Trend("trend-l20", 20, ("SYN-A",)),
        CostThresholdTrend("trend-cost-threshold", 20, ("SYN-A",)),
    )
    rows = []
    for edge in (0.0, 0.25, 0.5, 1.0, 2.0):
        def market_for(kind: str, seed: int, days: int, edge_ticks: float = edge):
            del kind
            return generate_causal("ladder", seed, days, edge_ticks=edge_ticks)

        data = run_experiment(
            seeds=V4_LADDER_SEEDS,
            strategies=strategies,
            scenarios=(
                __import__("research.synthetic.experiment", fromlist=["ScenarioSpec"]).ScenarioSpec(
                    "ladder", "ladder", "synthetic", f"cohort-ladder-{edge}", f"dataset-ladder-{edge}", "repeat"
                ),
            ),
            include_chrono=False,
            cost_multipliers=(1,),
            market_for=market_for,
        )
        for configuration in ("trend-l20", "trend-cost-threshold"):
            bucket = [trial for trial in data.trials if trial.configuration_id == configuration]
            rows.append(
                {
                    "edge_ticks": edge,
                    "configuration_id": configuration,
                    "paths": len(bucket),
                    "mean_gross_trade_pnl": _mean_attr(bucket, "gross_trade_pnl"),
                    "mean_net_trading_pnl": _mean_trading(bucket),
                    "mean_net_cash": _mean_net_cash(bucket),
                }
            )
    payload = {
        "analytical_break_even_ticks_per_bar": break_even_edge_per_bar(BASE_COST, SYN_A.tick_value, 6),
        "round_trip_cost": 14,
        "note": (
            "The analytical break-even pays one round trip over a 6-bar session "
            "before the activation fee. It is not a promise of profitability. "
            "Ladder seeds are a small fixture, not the holdout."
        ),
        "rows": rows,
    }
    (output_dir / "edge-ladder.json").write_text(dump_json(payload), encoding="utf-8")


def _v4_policy(output_dir: Path, market_for, strategies, scenarios) -> None:
    from dataclasses import replace

    from research.synthetic.spec import ACCOUNT, V4_POLICY_SEEDS
    from research.synthetic.strategy import gated_strategy_names

    gates = gated_strategy_names()
    specs = (
        ("close-reserve-160", ACCOUNT),
        ("intraday-reserve-160", replace(ACCOUNT, trail_mark="intraday", name="intraday-160")),
        ("close-reserve-500", replace(ACCOUNT, retained_cushion=500, name="close-500")),
    )
    models = ("causal_martingale", "causal_positive")
    for label, base in specs:
        profiles = {
            strategy.name: replace(base, risk_gate=strategy.name in gates, name=f"{label}-{strategy.name}")
            for strategy in strategies
        }
        data = run_experiment(
            seeds=V4_POLICY_SEEDS,
            strategies=strategies,
            profiles=profiles,
            scenarios=scenarios(f"v4-{label}", models),
            include_chrono=False,
            cost_multipliers=(1,),
            market_for=market_for,
        )
        folder = output_dir / "policy" / label
        folder.mkdir(parents=True, exist_ok=True)
        documents = build_outputs(data, report_id=f"synthetic-v4-{label}")
        for doc_name, payload in documents.items():
            (folder / f"{doc_name}.json").write_text(dump_json(payload), encoding="utf-8")
        errors = validate_report(documents["report"])
        if errors:
            raise RuntimeError(errors[0])
        sys.stdout.write(f"policy {label} valid\n")
        sys.stdout.write(render_summary(documents["report"], documents["rank"]))


def _promotion(trials) -> dict[str, object]:
    worlds = ("causal_martingale", "causal_challenge")
    promoted = []
    names = sorted({trial.configuration_id.removesuffix("-cost2x") for trial in trials})
    for name in names:
        ok = True
        for world in worlds:
            for suffix in ("", "-cost2x"):
                bucket = [
                    trial
                    for trial in trials
                    if trial.configuration_id == f"{name}{suffix}" and trial.scenario_name == world
                ]
                if not bucket or _mean_trading(bucket) <= 0 or _mean_net_cash(bucket) <= 0:
                    ok = False
        if ok:
            promoted.append(name)
    if promoted:
        decision = "promoted: " + ", ".join(promoted)
    else:
        decision = (
            "no candidate promoted: none had positive net trading pnl and positive "
            "expected net cash on the causal martingale and the causal challenge, at base cost and at cost stress"
        )
    return {"decision": decision, "promoted": promoted, "worlds": list(worlds), "cost_stress": [1, 2]}


def _mean_attr(trials, name: str) -> float:
    values = [getattr(trial.result, name) for trial in trials]
    return sum(values) / len(values) if values else 0.0


def _mean_trading(trials) -> float:
    values = [trial.result.price_pnl - trial.result.commission_paid for trial in trials]
    return sum(values) / len(values) if values else 0.0


def _mean_net_cash(trials) -> float:
    values = [trial.result.terminal.net_cash for trial in trials]
    return sum(values) / len(values) if values else 0.0


def _provider(output_dir: Path) -> int:
    """Same v4 paths and rules. Only the account policy changes."""

    from research.synthetic.causal import generate_causal
    from research.synthetic.policy import (
        futureify_spec,
        provider_profile,
        source_catalog,
        tradeify_spec,
    )
    from research.synthetic.spec import (
        ASSUMPTIONS_FUTUREIFY,
        ASSUMPTIONS_TRADEIFY,
        V4_HOLDOUT_SEEDS,
        V4_LADDER_SEEDS,
    )
    from research.synthetic.strategy import CostThresholdTrend, Trend, v4_strategies

    def market_for(kind: str, seed: int, days: int):
        return generate_causal(kind.removeprefix("causal_"), seed, days)

    def scenarios(prefix: str) -> tuple:
        rows = []
        for model in ("causal_martingale", "causal_challenge", "causal_positive"):
            evidence = "stress" if "martingale" in model else "synthetic"
            rows.append(
                __import__("research.synthetic.experiment", fromlist=["ScenarioSpec"]).ScenarioSpec(
                    model, model, evidence, f"cohort-{prefix}-{model}", f"dataset-{prefix}-{model}", "repeat"
                )
            )
        return tuple(rows)

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "sources.json").write_text(dump_json(source_catalog()), encoding="utf-8")
    strategies = v4_strategies()
    plans = (
        ("invented", None, None, None, None, None),
        (
            "tradeify",
            tradeify_spec(),
            ASSUMPTIONS_TRADEIFY,
            "listed-fee-tradeify-25k",
            "Listed price 345 is retained and a failed account is not replaced. Simulated approval is not a provider payment.",
            _provider_limitations("Tradeify Lightning 25k"),
        ),
        (
            "futureify",
            futureify_spec(),
            ASSUMPTIONS_FUTUREIFY,
            "listed-fee-futureify-25k",
            "Listed price 395 is retained and a failed account is not replaced. A second payout cycle is refused because it is not stated.",
            _provider_limitations("Futureify Direct 25k"),
        ),
    )
    stored = {}
    for label, spec, assumptions, policy_id, summary, limitations in plans:
        profiles = None
        options: dict[str, object] = {}
        if spec is not None:
            profile = provider_profile(spec)
            profiles = {strategy.name: profile for strategy in strategies}
            options = {
                "listed_fee": spec.listed_fee,
                "limitations": limitations,
                "policy_id": policy_id,
                "policy_summary": summary,
            }
        data = run_experiment(
            seeds=V4_HOLDOUT_SEEDS,
            strategies=strategies,
            profiles=profiles,
            scenarios=scenarios(label),
            include_chrono=False,
            cost_multipliers=(1,),
            market_for=market_for,
            assumptions_override=assumptions,
        )
        documents = build_outputs(data, report_id=f"synthetic-policy-{label}", **options)
        folder = output_dir / label
        folder.mkdir(parents=True, exist_ok=True)
        for doc_name, payload in documents.items():
            (folder / f"{doc_name}.json").write_text(dump_json(payload), encoding="utf-8")
        errors = validate_report(documents["report"])
        if errors:
            for error in errors[:8]:
                sys.stdout.write(f"- {error}\n")
            return 1
        sys.stdout.write(
            f"valid schema_version=1.1 report_id={documents['report']['report_id']} "
            f"paths={_path_count(documents['report'])}\n"
        )
        stored[label] = data.trials
    comparison = _policy_comparison(stored)
    (output_dir / "comparison.json").write_text(dump_json(comparison), encoding="utf-8")
    sys.stdout.write(comparison["note"] + "\n")
    for row in comparison["rows"]:
        if row["scenario_name"] != "causal_challenge" or row["configuration_id"] not in {
            "no-trade",
            "trend-cost-threshold",
            "diversify-vol",
        }:
            continue
        sys.stdout.write(
            f"{row['policy']} {row['configuration_id']} "
            f"net_trade={row['mean_net_trading_pnl']:.1f} "
            f"net_cash={row['mean_net_cash']:.1f} "
            f"first={row['first_payout_paths']} repeat={row['repeat_payout_paths']} "
            f"fail={row['failure_paths']} idle={row['inactivity_paths']}\n"
        )
    _provider_ladder(output_dir, market_for)
    del Trend, CostThresholdTrend, V4_LADDER_SEEDS
    return 0


def _provider_limitations(name: str) -> tuple[str, ...]:
    return (
        f"Invented prices. The {name} numbers are a reading of public pages retrieved 2026-11-28, not a contract.",
        "USD is only the schema currency shape. It is not a claim that a provider paid these amounts.",
        "Payout meaning is simulated eligibility plus a labeled next-session approval. It is not an actual payment.",
        "One account is modeled. Failure does not open a replacement. The listed purchase price is subtracted from receipts.",
        "The floor updates from end-of-day cash. An intraday touch of the prior floor still fails the account.",
        "Session flattening is the simulator. It is not a quoted rule about holding a position overnight.",
        "The funded 10-second holding test cannot be measured on these bars, so it is omitted rather than passed.",
        "SYN-A and SYN-B are not a quoted product group, so a two-symbol book is not marked as hedging.",
        "Schema 1.1 has no sampling-interval field. Generator-conditional intervals stay beside this report.",
        "This ordering compares account rules on unchanged signals. It is not an edge and not a reason to buy an account.",
    )


def _policy_comparison(stored: dict[str, object]) -> dict[str, object]:
    rows = []
    for label, trials in stored.items():
        groups: dict[tuple[str, str], list] = {}
        for trial in trials:
            groups.setdefault((trial.configuration_id, trial.scenario_name), []).append(trial)
        for (configuration_id, scenario_name), bucket in sorted(groups.items()):
            count = len(bucket)
            gross = [trial.result.gross_trade_pnl for trial in bucket]
            price = [trial.result.price_pnl for trial in bucket]
            fees = [trial.result.commission_paid for trial in bucket]
            rows.append(
                {
                    "policy": label,
                    "configuration_id": configuration_id,
                    "scenario_name": scenario_name,
                    "paths": count,
                    "mean_gross_trade_pnl": sum(gross) / count,
                    "mean_slippage_loss": sum(g - p for g, p in zip(gross, price)) / count,
                    "mean_commission": sum(fees) / count,
                    "mean_net_trading_pnl": sum(p - f for p, f in zip(price, fees)) / count,
                    "mean_net_cash": sum(trial.result.terminal.net_cash for trial in bucket) / count,
                    "first_payout_paths": sum(1 for trial in bucket if trial.result.terminal.payout_count >= 1),
                    "repeat_payout_paths": sum(1 for trial in bucket if trial.result.terminal.payout_count >= 2),
                    "mean_payout_count": sum(trial.result.terminal.payout_count for trial in bucket) / count,
                    "failure_paths": sum(1 for trial in bucket if trial.result.failure_reason),
                    "inactivity_paths": sum(1 for trial in bucket if trial.result.failure_reason == "inactivity"),
                    "mean_idle_warnings": sum(trial.result.idle_warnings for trial in bucket) / count,
                    "mean_round_trips": sum(trial.result.round_trips for trial in bucket) / count,
                    "mean_denied": sum(trial.result.payout_denied for trial in bucket) / count,
                }
            )
    return {
        "note": (
            "Same v4 seeds, generators, and strategy rules. "
            "No candidate is promoted. A positive synthetic net cash would still not be a market edge."
        ),
        "rows": rows,
    }


def _provider_ladder(output_dir: Path, market_for) -> None:
    from research.synthetic.causal import generate_causal
    from research.synthetic.policy import futureify_spec, provider_profile, tradeify_spec
    from research.synthetic.spec import V4_LADDER_SEEDS
    from research.synthetic.strategy import CostThresholdTrend, Trend

    strategies = (
        Trend("trend-l20", 20, ("SYN-A",)),
        CostThresholdTrend("trend-cost-threshold", 20, ("SYN-A",)),
    )
    spec = __import__("research.synthetic.experiment", fromlist=["ScenarioSpec"]).ScenarioSpec(
        "ladder", "ladder", "synthetic", "cohort-policy-ladder", "dataset-policy-ladder", "repeat"
    )
    rows = []
    for edge in (0.0, 0.25, 0.5, 1.0, 2.0):
        def loader(kind: str, seed: int, days: int, edge_ticks: float = edge):
            del kind
            return generate_causal("ladder", seed, days, edge_ticks=edge_ticks)

        for label, profile in (
            ("invented", None),
            ("tradeify", provider_profile(tradeify_spec())),
            ("futureify", provider_profile(futureify_spec())),
        ):
            profiles = None if profile is None else {strategy.name: profile for strategy in strategies}
            data = run_experiment(
                seeds=V4_LADDER_SEEDS,
                strategies=strategies,
                profiles=profiles,
                scenarios=(spec,),
                include_chrono=False,
                cost_multipliers=(1,),
                market_for=loader,
            )
            for configuration in ("trend-l20", "trend-cost-threshold"):
                bucket = [trial for trial in data.trials if trial.configuration_id == configuration]
                count = len(bucket)
                rows.append(
                    {
                        "policy": label,
                        "edge_ticks": edge,
                        "configuration_id": configuration,
                        "paths": count,
                        "mean_gross_trade_pnl": sum(trial.result.gross_trade_pnl for trial in bucket) / count,
                        "mean_net_trading_pnl": sum(
                            trial.result.price_pnl - trial.result.commission_paid for trial in bucket
                        )
                        / count,
                        "mean_net_cash": sum(trial.result.terminal.net_cash for trial in bucket) / count,
                        "first_payout_paths": sum(1 for trial in bucket if trial.result.terminal.payout_count >= 1),
                        "repeat_payout_paths": sum(1 for trial in bucket if trial.result.terminal.payout_count >= 2),
                        "failure_paths": sum(1 for trial in bucket if trial.result.failure_reason),
                    }
                )
    payload = {
        "seeds": "81000001-81000032",
        "note": (
            "The strong-edge ladder is a known synthetic drift, not a market. "
            "Policies are paired on those same paths. Nothing was refit."
        ),
        "rows": rows,
    }
    (output_dir / "ladder.json").write_text(dump_json(payload), encoding="utf-8")
    del market_for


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


def _session(output_dir: Path) -> int:
    """Pre-registered session rules. The code does not change after the dev grid."""

    from dataclasses import replace

    from research.synthetic.policy import futureify_spec, provider_profile, tradeify_spec
    from research.synthetic.session_market import DEV_FAMILIES, EVAL_FAMILIES, generate_session_market
    from research.synthetic.session_rules import research_gate, session_strategies
    from research.synthetic.spec import (
        ACCOUNT,
        ASSUMPTIONS_SESSION,
        SESSION_DEV_SEEDS,
        SESSION_EVAL_SEEDS,
        SESSION_POLICY_SEEDS,
        SYN_A,
        SYN_B,
    )

    def market_for(kind: str, seed: int, days: int):
        return generate_session_market(kind, seed, days)

    def scenarios(prefix: str, models: tuple[str, ...]) -> tuple:
        rows = []
        for model in models:
            evidence = "stress" if model in {"null", "inverted"} else "synthetic"
            rows.append(
                __import__("research.synthetic.experiment", fromlist=["ScenarioSpec"]).ScenarioSpec(
                    model, model, evidence, f"cohort-{prefix}-{model}", f"dataset-{prefix}-{model}", "repeat"
                )
            )
        return tuple(rows)

    instruments = {
        "SYN-A": SYN_A,
        "SYN-B": replace(
            SYN_B,
            tick_value=25,
            note="Invented larger tick value for dollar-risk sizing. Not a listed future.",
        ),
    }
    strategies = session_strategies()
    gated = replace(ACCOUNT, risk_gate=True, name="session-dollar-gate")
    profiles = {strategy.name: gated for strategy in strategies}
    profiles["no-trade"] = ACCOUNT
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "hypotheses.json").write_text(dump_json(_hypotheses()), encoding="utf-8")
    plans = (
        ("development", "synthetic-session-dev", SESSION_DEV_SEEDS, DEV_FAMILIES, (1,)),
        ("evaluation", "synthetic-session-eval", SESSION_EVAL_SEEDS, EVAL_FAMILIES, (1, 2)),
    )
    eval_rows = []
    for name, report_id, seeds, models, costs in plans:
        data = run_experiment(
            seeds=seeds,
            strategies=strategies,
            profiles=profiles,
            scenarios=scenarios(name, models),
            include_chrono=False,
            cost_multipliers=costs,
            market_for=market_for,
            assumptions_override=ASSUMPTIONS_SESSION,
            instruments=instruments,
        )
        rows = _session_rows(data.trials)
        documents = build_outputs(
            data,
            report_id=report_id,
            limitations=_session_limitations(),
            policy_summary=(
                "Invented account fee is retained. Session buckets are not a provider contract "
                "and a null-world loss is not a reason to stop."
            ),
        )
        folder = output_dir / name
        folder.mkdir(parents=True, exist_ok=True)
        for doc_name, payload in documents.items():
            (folder / f"{doc_name}.json").write_text(dump_json(payload), encoding="utf-8")
        (folder / "session_diagnosis.json").write_text(dump_json({"rows": rows}), encoding="utf-8")
        errors = validate_report(documents["report"])
        if errors:
            for error in errors[:8]:
                sys.stdout.write(f"- {error}\n")
            return 1
        sys.stdout.write(
            f"valid schema_version=1.1 report_id={documents['report']['report_id']} "
            f"paths={_path_count(documents['report'])}\n"
        )
        if name == "evaluation":
            eval_rows = rows
    gate = research_gate(eval_rows)
    gate["next_directions"] = [
        "On a later free minute sample, test the half-hour sign with a cost filter equal to one published round trip, splitting years before looking.",
        "Test the gap fade only where the open bucket already reversed, on the same untouched split.",
        "Do not search another 20-bar lookback. Compression still needs a low-range state before it can be identified.",
    ]
    (output_dir / "research_gate.json").write_text(dump_json(gate), encoding="utf-8")
    sys.stdout.write(gate["note"] + "\n")
    for row in gate["rows"]:
        sys.stdout.write(
            f"{row['configuration_id']} {row['status']} "
            f"null={row['null_net_trading_pnl']:.1f} match={row['matching_net_trading_pnl']:.1f}\n"
        )
    _session_provider(output_dir, market_for, strategies, instruments)
    return 0


def _session_provider(output_dir: Path, market_for, strategies, instruments) -> None:
    from research.synthetic.policy import futureify_spec, provider_profile, tradeify_spec
    from research.synthetic.spec import SESSION_POLICY_SEEDS

    spec = __import__("research.synthetic.experiment", fromlist=["ScenarioSpec"]).ScenarioSpec
    scenarios = tuple(
        spec(model, model, "synthetic" if model == "strong" else "stress", f"cohort-provider-{model}", f"dataset-provider-{model}", "repeat")
        for model in ("null", "strong")
    )
    for label, policy in (("tradeify", tradeify_spec()), ("futureify", futureify_spec())):
        profile = provider_profile(policy)
        profiles = {strategy.name: profile for strategy in strategies}
        data = run_experiment(
            seeds=SESSION_POLICY_SEEDS,
            strategies=strategies,
            profiles=profiles,
            scenarios=scenarios,
            include_chrono=False,
            cost_multipliers=(1,),
            market_for=market_for,
            instruments=instruments,
        )
        folder = output_dir / "provider" / label
        folder.mkdir(parents=True, exist_ok=True)
        rows = _session_rows(data.trials)
        (folder / "session_diagnosis.json").write_text(dump_json({"rows": rows, "paths": len(SESSION_POLICY_SEEDS)}), encoding="utf-8")
        sys.stdout.write(f"provider {label} paths={len(SESSION_POLICY_SEEDS)} models=null,strong\n")


def _session_rows(trials) -> list[dict[str, object]]:
    groups: dict[tuple[str, str, int], list] = {}
    for trial in trials:
        cost = 2 if trial.configuration_id.endswith("-cost2x") else 1
        name = trial.configuration_id.removesuffix("-cost2x")
        groups.setdefault((name, trial.scenario_name, cost), []).append(trial)
    rows = []
    for (name, scenario_name, cost), bucket in sorted(groups.items()):
        count = len(bucket)
        gross = [trial.result.gross_trade_pnl for trial in bucket]
        price = [trial.result.price_pnl for trial in bucket]
        fees = [trial.result.commission_paid for trial in bucket]
        net = [p - f for p, f in zip(price, fees)]
        rows.append(
            {
                "configuration_id": name,
                "scenario_name": scenario_name,
                "cost": cost,
                "paths": count,
                "mean_gross_trade_pnl": sum(gross) / count,
                "mean_slippage_loss": sum(g - p for g, p in zip(gross, price)) / count,
                "mean_commission": sum(fees) / count,
                "mean_net_trading_pnl": sum(net) / count,
                "mean_net_cash": sum(trial.result.terminal.net_cash for trial in bucket) / count,
                "first_payout_paths": sum(1 for trial in bucket if trial.result.terminal.payout_count >= 1),
                "repeat_payout_paths": sum(1 for trial in bucket if trial.result.terminal.payout_count >= 2),
                "mean_payout_count": sum(trial.result.terminal.payout_count for trial in bucket) / count,
                "failure_paths": sum(1 for trial in bucket if trial.result.failure_reason),
                "inactivity_paths": sum(1 for trial in bucket if trial.result.failure_reason == "inactivity"),
                "mean_round_trips": sum(trial.result.round_trips for trial in bucket) / count,
                "mean_cushion": sum(trial.result.terminal.cushion for trial in bucket) / count,
            }
        )
    return rows


def _session_limitations() -> tuple[str, ...]:
    return (
        "Invented session buckets, not a futures tape. SYN-A and SYN-B are not listed contracts.",
        "Six 30-minute buckets stand in for the open, the first half-hour, the middle, and the last half-hour.",
        "A 5-minute or 15-minute tape was not run. Minute history is reserved for a later free-data plan.",
        "A null-world trading loss falsifies an unconditional edge. It is not a reason to stop the research.",
        "Planted effects are sensitivity cases. They are not estimates from Gao or from Holmberg.",
        "The lead world was withheld from the development grid. Thresholds were not changed after it.",
        "Provider payouts in the small slice are conditional model approvals, not verified eligibility.",
        "Schema 1.1 has no sampling-interval field. Net trading pnl is written beside the report.",
        "This ordering is not a strategy selection, a market edge, or a reason to buy an account.",
        "USD is only the schema currency shape. It is not a claim that anyone was paid.",
    )


def _hypotheses() -> dict[str, object]:
    return {
        "frozen_before_the_run": True,
        "not_market_claims": True,
        "sources": [
            {
                "id": "gao-2018",
                "citation": "Gao, Han, Li, and Zhou, Journal of Financial Economics 129(2), 394-414, 2018.",
                "doi": "10.1016/j.jfineco.2018.05.009",
                "retrieved": "public RePEc abstract, 2026-11-28",
                "use": "Hypothesis only: first half-hour predicts the last half-hour, stronger when volatile.",
            },
            {
                "id": "holmberg-2013",
                "citation": "Holmberg, Lönnbark, and Lundström, Finance Research Letters 10(1), 27-33, 2013.",
                "doi": "10.1016/j.frl.2012.09.001",
                "retrieved": "public RePEc record, 2026-11-28",
                "use": "Hypothesis only: opening-range breakout on crude oil. Their test assumed no costs.",
            },
            {
                "id": "ssrn-7428398",
                "citation": "SSRN abstract 7428398.",
                "retrieved": "not retrieved this run",
                "use": "Marked preprint. Not used as a fitted cost.",
            },
        ],
        "rules": [
            "late-follow: last bucket takes the completed first-bucket sign. Known-mechanism control.",
            "late-momentum: same sign only if the move clears max(6 ticks, one quarter of the prior session range).",
            "gap-reversal: fade a gap of at least 6 ticks only if the open bucket already moved against it.",
            "compression-break: break the prior session after a compressed range and an open range of at least 6 ticks.",
            "lead-lag: SYN-A's last bucket follows SYN-B's completed first bucket. The lead world was withheld from development.",
        ],
    }


def _rth(output_dir: Path) -> int:
    """13-bar clock. The coarse session study is not overwritten."""

    from dataclasses import replace

    from research.synthetic.causal import generate_causal
    from research.synthetic.policy import futureify_spec, provider_profile, tradeify_spec
    from research.synthetic.rth import (
        DEV_FAMILIES,
        EVAL_FAMILIES,
        MICRO,
        MICRO_BOOK,
        VOL_STOP_TICKS,
        generate_rth,
        rth_gate,
        rth_strategies,
        shadow_mean,
    )
    from research.synthetic.spec import (
        ACCOUNT,
        ASSUMPTIONS_RTH,
        RTH_DEV_SEEDS,
        RTH_EVAL_SEEDS,
        RTH_POLICY_SEEDS,
        RTH_SHADOW_SEEDS,
    )

    def market_for(kind: str, seed: int, days: int):
        return generate_rth(kind, seed, days)

    def scenarios(prefix: str, models: tuple[str, ...]) -> tuple:
        rows = []
        for model in models:
            evidence = "stress" if model in {"null", "inverted", "gap-continue"} else "synthetic"
            rows.append(
                __import__("research.synthetic.experiment", fromlist=["ScenarioSpec"]).ScenarioSpec(
                    model, model, evidence, f"cohort-{prefix}-{model}", f"dataset-{prefix}-{model}", "repeat"
                )
            )
        return tuple(rows)

    instruments = {MICRO.symbol: MICRO, MICRO_BOOK.symbol: MICRO_BOOK}
    strategies = rth_strategies()
    gated = replace(ACCOUNT, risk_gate=True, stop_ticks=VOL_STOP_TICKS, name="rth-dollar-gate")
    profiles = {strategy.name: gated for strategy in strategies}
    profiles["no-trade"] = ACCOUNT
    output_dir.mkdir(parents=True, exist_ok=True)
    plans = (
        ("development", "synthetic-rth-dev", RTH_DEV_SEEDS, DEV_FAMILIES, (1,)),
        ("evaluation", "synthetic-rth-eval", RTH_EVAL_SEEDS, EVAL_FAMILIES, (1, 2)),
    )
    eval_rows: list[dict[str, object]] = []
    for name, report_id, seeds, models, costs in plans:
        data = run_experiment(
            seeds=seeds,
            strategies=strategies,
            profiles=profiles,
            scenarios=scenarios(name, models),
            include_chrono=False,
            cost_multipliers=costs,
            market_for=market_for,
            assumptions_override=ASSUMPTIONS_RTH,
            instruments=instruments,
        )
        rows = _rth_rows(data.trials)
        documents = build_outputs(
            data,
            report_id=report_id,
            limitations=_rth_limitations(),
            policy_summary=(
                "Invented fee retained. Thirteen 30-minute bars. SYN-M is not a listed micro. "
                "Null losses are expected. Provider cash is not a payment."
            ),
        )
        folder = output_dir / name
        folder.mkdir(parents=True, exist_ok=True)
        for doc_name, payload in documents.items():
            (folder / f"{doc_name}.json").write_text(dump_json(payload), encoding="utf-8")
        (folder / "rth_diagnosis.json").write_text(dump_json({"rows": rows}), encoding="utf-8")
        errors = validate_report(documents["report"])
        if errors:
            for error in errors[:8]:
                sys.stdout.write(f"- {error}\n")
            return 1
        sys.stdout.write(f"valid schema_version=1.1 report_id={documents['report']['report_id']}\n")
        if name == "evaluation":
            eval_rows = rows
    gate = rth_gate(eval_rows)
    (output_dir / "research_gate.json").write_text(dump_json(gate), encoding="utf-8")
    for row in gate["rows"]:
        sys.stdout.write(
            f"{row['configuration_id']} {row['status']} "
            f"null={row['null_net_trading_pnl']:.1f} match={row['matching_net_trading_pnl']:.1f} "
            f"x2={row['matching_net_trading_pnl_cost2x']:.1f}\n"
        )
    _rth_shadow(output_dir, RTH_SHADOW_SEEDS)
    _rth_provider(output_dir, market_for, strategies, instruments, tradeify_spec, futureify_spec, provider_profile, replace)
    return 0


def _rth_shadow(output_dir: Path, seeds: tuple[int, ...]) -> None:
    from research.synthetic.rth import generate_rth, martingale_shadow, pin_count, shadow_mean

    rows = []
    pins = 0
    for seed in seeds:
        sessions = generate_rth("null", seed, 180)
        pins += pin_count("null", seed, 30)
        for rule in ("gap-once", "late-m30"):
            plain = shadow_mean(sessions, rule)
            flipped = shadow_mean(sessions, rule, flip=True)
            rows.append({"seed": seed, "rule": rule, "gross": plain["gross"], "net": plain["net"], "flipped_gross": flipped["gross"]})
    martingale = [martingale_shadow(seed)["gross"] for seed in seeds]
    summary = {
        "paths": len(seeds),
        "price_floor_pins_on_30_day_resamples": pins,
        "martingale_sign_gross_mean": sum(martingale) / len(martingale),
        "rules": [],
    }
    for rule in ("gap-once", "late-m30"):
        chosen = [row for row in rows if row["rule"] == rule]
        summary["rules"].append(
            {
                "rule": rule,
                "gross_mean": _mean([row["gross"] for row in chosen]),
                "net_mean": _mean([row["net"] for row in chosen]),
                "flipped_gross_mean": _mean([row["flipped_gross"] for row in chosen]),
            }
        )
    (output_dir / "shadow.json").write_text(dump_json(summary), encoding="utf-8")
    sys.stdout.write(
        "shadow "
        + " ".join(f"{row['rule']} gross={row['gross_mean']:.1f} net={row['net_mean']:.1f}" for row in summary["rules"])
        + "\n"
    )


def _rth_provider(output_dir, market_for, strategies, instruments, tradeify_spec, futureify_spec, provider_profile, replace) -> None:
    from research.synthetic.rth import VOL_STOP_TICKS
    from research.synthetic.spec import RTH_POLICY_SEEDS

    spec = __import__("research.synthetic.experiment", fromlist=["ScenarioSpec"]).ScenarioSpec
    models = ("null", "weak", "strong", "gap-revert", "gap-continue", "mixed")
    scenarios = tuple(
        spec(model, model, "stress" if model in {"null", "gap-continue"} else "synthetic", f"cohort-rth-{model}", f"dataset-rth-{model}", "repeat")
        for model in models
    )
    for label, policy in (("tradeify", tradeify_spec()), ("futureify", futureify_spec())):
        plain = provider_profile(policy, stop_ticks=16)
        gated = replace(plain, risk_gate=True, stop_ticks=VOL_STOP_TICKS, name=f"{plain.name}-gate")
        for mode, profile in (("unchanged", plain), ("cushion", gated)):
            profiles = {strategy.name: profile for strategy in strategies}
            data = run_experiment(
                seeds=RTH_POLICY_SEEDS,
                strategies=strategies,
                profiles=profiles,
                scenarios=scenarios,
                include_chrono=False,
                cost_multipliers=(1,),
                market_for=market_for,
                instruments=instruments,
            )
            folder = output_dir / "provider" / label / mode
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "rth_diagnosis.json").write_text(
                dump_json({"paths": len(RTH_POLICY_SEEDS), "rows": _rth_rows(data.trials)}),
                encoding="utf-8",
            )
            sys.stdout.write(f"provider {label} {mode} paths={len(RTH_POLICY_SEEDS)}\n")


def _rth_rows(trials) -> list[dict[str, object]]:
    groups: dict[tuple[str, str, int], list] = {}
    for trial in trials:
        cost = 2 if trial.configuration_id.endswith("-cost2x") else 1
        name = trial.configuration_id.removesuffix("-cost2x")
        groups.setdefault((name, trial.scenario_name, cost), []).append(trial)
    rows = []
    weeks = 180 / 7.0
    for (name, scenario_name, cost), bucket in sorted(groups.items()):
        count = len(bucket)
        trading = [trial.result.price_pnl - trial.result.commission_paid for trial in bucket]
        cash = [trial.result.terminal.net_cash for trial in bucket]
        gross = [trial.result.gross_trade_pnl for trial in bucket]
        paid = [trial for trial in bucket if trial.result.terminal.payout_count >= 1]
        rows.append(
            {
                "configuration_id": name,
                "scenario_name": scenario_name,
                "cost": cost,
                "paths": count,
                "mean_gross_trade_pnl": sum(gross) / count,
                "mean_net_trading_pnl": sum(trading) / count,
                "trading_interval_low": _low(trading),
                "trading_interval_high": _high(trading),
                "trading_p05": _pct(trading, 0.05),
                "mean_net_cash": sum(cash) / count,
                "median_net_cash": _pct(cash, 0.50),
                "cash_p05": _pct(cash, 0.05),
                "first_payout_paths": len(paid),
                "repeat_payout_paths": sum(1 for trial in bucket if trial.result.terminal.payout_count >= 2),
                "mean_payout_count": sum(trial.result.terminal.payout_count for trial in bucket) / count,
                "failure_paths": sum(1 for trial in bucket if trial.result.failure_reason),
                "inactivity_paths": sum(1 for trial in bucket if trial.result.failure_reason == "inactivity"),
                "trades_per_week": (sum(trial.result.round_trips for trial in bucket) / count) / weeks,
                "mean_cushion_after_payout": (
                    sum(trial.result.terminal.cushion for trial in paid) / len(paid) if paid else None
                ),
            }
        )
    return rows


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _low(values: list[int]) -> float:
    return _mean([float(value) for value in values]) - 1.96 * _se(values)


def _high(values: list[int]) -> float:
    return _mean([float(value) for value in values]) + 1.96 * _se(values)


def _se(values: list[int]) -> float:
    count = len(values)
    if count < 2:
        return 0.0
    mean = sum(values) / count
    var = sum((value - mean) ** 2 for value in values) / (count - 1)
    return (var / count) ** 0.5


def _pct(values: list[int], probability: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(probability * (len(ordered) - 1)))))
    return float(ordered[index])


def _rth_limitations() -> tuple[str, ...]:
    return (
        "Thirteen 30-minute buckets are an invented session, not a futures tape and not the coarse six-bar study.",
        "SYN-M is one currency unit per tick. It is not MES. Ten such units are a labelled mini-equivalent and are not traded.",
        "The opening signal is bar 0 only. The last-bucket order is filled on the next open, not on the signal close.",
        "A null-world loss is expected. A model payout on a planted effect is not a provider payment.",
        "Futureify's second payout cycle is unknown. The Tradeify 10-second gate is not measured on these bars.",
        "Integer currency cannot represent a fractional exchange fee. Commission stays the walker's base 2.",
        "The strong coefficient is a positive control and was not used to choose the threshold.",
        "Free minute history is one trailing year. A two-year split does not fit that entitlement.",
        "This ordering is not a market edge, a strategy promotion, or a reason to buy an account.",
        "USD is only the schema currency shape.",
    )


def _pilot(output_dir: Path) -> int:
    """Same phase-10 seeds. The print ledger places the stop the account reserves."""

    from research.synthetic.empirical import SHORTLIST, frozen_names
    from research.synthetic.pathgen import (
        COMMISSION_CENTS,
        generate_tape,
        path_account,
        path_provider,
        research_rules,
    )
    from research.synthetic.spec import PATH_EVAL_SEEDS
    from research.synthetic.printbook import run_print_dollars

    output_dir.mkdir(parents=True, exist_ok=True)
    names = frozen_names() + ("no-trade",)
    rules = [rule for rule in research_rules() if rule.name in names or rule.name == "no-trade"]
    rules = [rule for rule in path_strategies_with_flat(rules)]
    seeds = PATH_EVAL_SEEDS[:16]
    stops = {"late-m30": 8, "orb-hold": 8, "trend-break": 8, "no-trade": None}
    profiles = {
        "invented": path_account(risk_gate=False),
        "tradeify-unchanged": path_provider("tradeify", risk_gate=False),
        "tradeify-cushion": path_provider("tradeify", risk_gate=True),
        "futureify-unchanged": path_provider("futureify", risk_gate=False),
    }
    rows = []
    for family in ("zero", "weak"):
        for seed in seeds:
            tape = generate_tape(family, seed, 180)
            for rule in rules:
                for cost in (1, 2):
                    for label, profile in profiles.items():
                        result = run_print_dollars(
                            tape,
                            rule,
                            profile,
                            stop_ticks=stops[rule.name],
                            slippage=cost,
                            commission=COMMISSION_CENTS * cost,
                        )
                        rows.append(
                            {
                                "rule": rule.name,
                                "family": family,
                                "cost": cost,
                                "profile": label,
                                "seed": seed,
                                **{key: result[key] for key in ("net_usd", "gross_usd", "net_cash_usd", "payout_count", "failed", "failure_reason")},
                            }
                        )
    summary = []
    groups: dict[tuple, list] = {}
    for row in rows:
        groups.setdefault((row["rule"], row["family"], row["cost"], row["profile"]), []).append(row)
    for key, bucket in sorted(groups.items()):
        summary.append(
            {
                "rule": key[0],
                "family": key[1],
                "cost": key[2],
                "profile": key[3],
                "paths": len(bucket),
                "unit": "USD",
                "schema_1_1": False,
                "mean_net_usd": _mean([float(row["net_usd"]) for row in bucket]),
                "mean_gross_usd": _mean([float(row["gross_usd"]) for row in bucket]),
                "mean_net_cash_usd": _mean([float(row["net_cash_usd"]) for row in bucket]),
                "payout_paths": sum(1 for row in bucket if int(row["payout_count"]) > 0),
                "failure_paths": sum(1 for row in bucket if int(row["failed"])),
            }
        )
    payload = {
        "unit": "USD",
        "schema_1_1": False,
        "do_not_compare_with": ["synthetic-book-eval"],
        "seeds": "95000001-95000016, the first 16 phase-10 evaluation seeds, not a new holdout",
        "stop_reference": "raw_print",
        "note": (
            "The stop in this ledger is the order. The phase-10 provider file reserved a stop it did not place. "
            "These dollars are not that file, and they are not provider eligibility."
        ),
        "hypotheses_not_candidates": SHORTLIST,
        "rows": summary,
    }
    (output_dir / "paired.json").write_text(dump_json(payload), encoding="utf-8")
    (output_dir / "shortlist.json").write_text(dump_json(SHORTLIST), encoding="utf-8")
    for row in summary:
        if row["profile"] == "invented" and row["cost"] == 1:
            sys.stdout.write(
                f"{row['rule']} {row['family']} net={row['mean_net_usd']:.2f} "
                f"cash={row['mean_net_cash_usd']:.2f} pay={row['payout_paths']}\n"
            )
    sys.stdout.write("dollar pilot schema_1_1=false\n")
    return 0


def path_strategies_with_flat(rules: list) -> list:
    from research.synthetic.pathgen import path_strategies

    wanted = {rule.name for rule in rules} | {"no-trade"}
    return [rule for rule in path_strategies() if rule.name in wanted]


def _replay(csv_path: Path) -> int:
    from research.synthetic.templates.qc_synthetic_research import main

    return main(["--csv", str(csv_path)])


def _path(output_dir: Path) -> int:
    """Fine-print study in dollars. Phase 9 files are not rewritten."""

    from research.synthetic.experiment import ScenarioSpec
    from research.synthetic.pathgen import (
        COMMISSION_CENTS,
        DEV_FAMILIES,
        EVAL_FAMILIES,
        PATH_COST,
        PATH_INSTRUMENTS,
        WIDE_STOP,
        bias_book,
        coarse_result,
        fine_result,
        generate_tape,
        path_account,
        path_provider,
        path_rank,
        path_strategies,
        research_rules,
    )
    from research.synthetic.spec import ASSUMPTIONS_BOOK, PATH_DEV_SEEDS, PATH_EVAL_SEEDS, PATH_POLICY_SEEDS

    output_dir.mkdir(parents=True, exist_ok=True)
    rules = research_rules()
    stops = {
        "late-m30": (8, None),
        "orb-hold": (8, None),
        "trend-break": (8, None),
        "orb-wide": (WIDE_STOP, 8),
        "trend-wide": (WIDE_STOP, 8),
        "select": (WIDE_STOP, 8),
    }
    rows: list[dict[str, object]] = []
    bias_rows: list[dict[str, float]] = []
    for family in EVAL_FAMILIES:
        for seed in PATH_EVAL_SEEDS:
            tape = generate_tape(family, seed, 180)
            for rule in rules:
                stop, trail = stops[rule.name]
                fine = fine_result(tape, rule, stop_ticks=stop, trail_ticks=trail)
                rows.append(_path_pack(rule.name, family, "fine", 1, fine))
                if family in {"zero", "weak"}:
                    doubled = fine_result(
                        tape,
                        rule,
                        stop_ticks=stop,
                        trail_ticks=trail,
                        slippage=2,
                        commission=COMMISSION_CENTS * 2,
                    )
                    rows.append(_path_pack(rule.name, family, "fine", 2, doubled))
                if family == "zero":
                    plain = fine_result(tape, rule, stop_ticks=None)
                    coarse = coarse_result(tape, rule, stop_ticks=stop)
                    rows.append(_path_pack(rule.name, family, "fine-open", 1, plain))
                    rows.append(_path_pack(rule.name, family, "coarse", 1, coarse))
            if family == "zero":
                for side, label in ((1, "long"), (-1, "short"), (0, "random")):
                    paired = bias_book(tape, side, stop_ticks=8)
                    open_book = bias_book(tape, side, stop_ticks=None)
                    bias_rows.append({"side": label, "seed": seed, "fine": paired["fine"]["gross_usd"], "coarse": paired["coarse"]["gross_usd"], "open": open_book["fine"]["gross_usd"]})
    summary = _path_means(rows)
    rank = path_rank(summary)
    (output_dir / "fine.json").write_text(dump_json({"unit": "USD", "schema_1_1": False, "rows": summary, "rank": rank}), encoding="utf-8")
    (output_dir / "bias.json").write_text(dump_json(_bias_summary(bias_rows)), encoding="utf-8")
    (output_dir / "shortlist.json").write_text(dump_json({"rank": rank, "paths": len(PATH_EVAL_SEEDS)}), encoding="utf-8")
    for row in rank["rows"]:
        sys.stdout.write(
            f"{row['rule']} {row['status']} weak={row['weak_per_trade_usd']} "
            f"zero={row['zero_per_trade_usd']} x2={row['weak_per_trade_usd_cost2x']}\n"
        )
    _path_accounts(output_dir, rules, path_account, path_provider, generate_tape, ScenarioSpec, ASSUMPTIONS_BOOK, PATH_COST, PATH_INSTRUMENTS, PATH_DEV_SEEDS, PATH_EVAL_SEEDS, PATH_POLICY_SEEDS, DEV_FAMILIES)
    return 0


def _path_pack(rule: str, family: str, clock: str, cost: int, result: dict[str, float]) -> dict[str, object]:
    packed: dict[str, object] = {"rule": rule, "family": family, "clock": clock, "cost": cost}
    packed.update(result)
    return packed


def _path_means(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    groups: dict[tuple, list] = {}
    for row in rows:
        groups.setdefault((row["rule"], row["family"], row["clock"], row["cost"]), []).append(row)
    summary = []
    weeks = 180 / 7.0
    for key, bucket in sorted(groups.items()):
        count = len(bucket)
        nets = [float(row["net_usd"]) for row in bucket]
        trips = [float(row["round_trips"]) for row in bucket]
        total_trips = sum(trips)
        total_net = sum(float(row["net_cents"]) for row in bucket)
        summary.append(
            {
                "rule": key[0],
                "family": key[1],
                "clock": key[2],
                "cost": key[3],
                "paths": count,
                "unit": "USD",
                "schema_1_1": False,
                "mean_net_usd": _mean(nets),
                "net_interval_low": _mean(nets) - 1.96 * _se([int(value * 100) for value in nets]) / 100.0,
                "net_interval_high": _mean(nets) + 1.96 * _se([int(value * 100) for value in nets]) / 100.0,
                "per_trade_net_usd": (total_net / total_trips / 100.0) if total_trips else 0.0,
                "trades_per_week": (sum(trips) / count) / weeks,
                "mean_gross_usd": _mean([float(row["gross_usd"]) for row in bucket]),
            }
        )
    return summary


def _bias_summary(rows: list[dict[str, float]]) -> dict[str, object]:
    sides = []
    for label in ("long", "short", "random"):
        chosen = [row for row in rows if row["side"] == label]
        def band(key: str) -> dict[str, float]:
            values = [float(row[key]) for row in chosen]
            cents = [int(round(value * 100)) for value in values]
            return {
                "mean_usd": _mean(values),
                "low_usd": _mean(values) - 1.96 * _se(cents) / 100.0,
                "high_usd": _mean(values) + 1.96 * _se(cents) / 100.0,
            }
        sides.append({"side": label, "fine_stop": band("fine"), "coarse_stop": band("coarse"), "no_stop": band("open"), "paths": len(chosen)})
    return {
        "unit": "USD",
        "schema_1_1": False,
        "schema_blocked_reason": (
            "Cent integers published as schema USD would be read as dollars. "
            "The pinned checker was not changed. These figures are already dollars."
        ),
        "do_not_compare_with": ["synthetic-book-eval", "synthetic-book-size"],
        "note": "Gross dollars on a zero-drift path. A coarse fill at the stop price is the paired diagnostic.",
        "sides": sides,
    }


def _path_accounts(output_dir, rules, path_account, path_provider, generate_tape, scenario_spec, assumptions, cost, instruments, dev_seeds, eval_seeds, policy_seeds, dev_families) -> None:
    def market_for(kind: str, seed: int, days: int):
        return generate_tape(kind, seed, days).sessions

    def scenarios(prefix: str, models: tuple[str, ...]) -> tuple:
        return tuple(
            scenario_spec(model, model, "stress" if model in {"zero", "inverted"} else "synthetic", f"cohort-{prefix}-{model}", f"dataset-{prefix}-{model}", "repeat")
            for model in models
        )

    plans = (
        ("development", dev_seeds, dev_families),
        ("evaluation", eval_seeds, dev_families),
    )
    banner = {
        "unit": "USD",
        "internal_unit": "cent",
        "conversion": "cents divided by 100",
        "schema_1_1": False,
        "schema_blocked_reason": "The walker stores cents. A schema report would label those cents as USD.",
        "do_not_compare_with": ["synthetic-book-eval"],
        "intrabar_stop": False,
    }
    for name, seeds, models in plans:
        profile = path_account(risk_gate=False)
        data = run_experiment(
            seeds=seeds,
            strategies=rules,
            profiles={rule.name: profile for rule in rules},
            scenarios=scenarios(name, models),
            include_chrono=False,
            cost_multipliers=(1,),
            market_for=market_for,
            assumptions_for_cost={1: assumptions},
            instruments=instruments,
            base_cost=cost,
        )
        payload = dict(banner)
        payload["rows"] = _usd_account_rows(data.trials)
        (output_dir / f"{name}.json").write_text(dump_json(payload), encoding="utf-8")
        sys.stdout.write(f"dollar {name} paths={len(seeds)} schema_1_1=false\n")
    for label in ("tradeify", "futureify"):
        for gate, mode in ((False, "unchanged"), (True, "cushion")):
            profile = path_provider(label, risk_gate=gate)
            data = run_experiment(
                seeds=policy_seeds,
                strategies=rules,
                profiles={rule.name: profile for rule in rules},
                scenarios=scenarios(f"{label}-{mode}", ("zero", "weak")),
                include_chrono=False,
                cost_multipliers=(1,),
                market_for=market_for,
                assumptions_for_cost={1: assumptions},
                instruments=instruments,
                base_cost=cost,
            )
            payload = dict(banner)
            payload["rows"] = _usd_account_rows(data.trials)
            folder = output_dir / "provider" / label
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{mode}.json").write_text(dump_json(payload), encoding="utf-8")
            sys.stdout.write(f"dollar provider {label} {mode}\n")


def _usd_account_rows(trials) -> list[dict[str, object]]:
    rows = _rth_rows(trials)
    money = (
        "mean_gross_trade_pnl",
        "mean_net_trading_pnl",
        "trading_interval_low",
        "trading_interval_high",
        "trading_p05",
        "mean_net_cash",
        "median_net_cash",
        "cash_p05",
        "mean_cushion_after_payout",
    )
    converted = []
    for row in rows:
        item = dict(row)
        for key in money:
            if item.get(key) is not None:
                item[key] = item[key] / 100.0
        item["unit"] = "USD"
        item["schema_1_1"] = False
        converted.append(item)
    return converted


def _book(output_dir: Path) -> int:
    """Cents book. The phase 8 RTH outputs are not rewritten."""

    from research.synthetic.book import (
        BOOK_CENTS,
        CENTS_COST,
        DEV_FAMILIES,
        EVAL_FAMILIES,
        MICRO_CENTS,
        MINI_EQUIVALENT_TICK_CENTS,
        SHORTLIST,
        SIZE_GRID,
        TRADEIFY_MICRO_CAP,
        WIDE_CENTS,
        WIDE_COST,
        book_rank,
        book_strategies,
        cents_account,
        full_pins,
        generate_book,
        paired_provider,
        sized,
    )
    from research.synthetic.rth import martingale_pending, shadow_mean, shadow_pending
    from research.synthetic.spec import (
        ASSUMPTIONS_BOOK,
        ASSUMPTIONS_BOOK_2X,
        BOOK_DEV_SEEDS,
        BOOK_EVAL_SEEDS,
        BOOK_POLICY_SEEDS,
        BOOK_SIZE_SEEDS,
    )

    def market_for(kind: str, seed: int, days: int):
        return generate_book(kind, seed, days)

    def scenarios(prefix: str, models: tuple[str, ...]) -> tuple:
        spec = __import__("research.synthetic.experiment", fromlist=["ScenarioSpec"]).ScenarioSpec
        return tuple(
            spec(
                model,
                model,
                "stress" if model in {"flat", "trend-inverted", "orb-inverted"} else "synthetic",
                f"cohort-{prefix}-{model}",
                f"dataset-{prefix}-{model}",
                "repeat",
            )
            for model in models
        )

    instruments = {MICRO_CENTS.symbol: MICRO_CENTS, BOOK_CENTS.symbol: BOOK_CENTS}
    rules = book_strategies()
    gated = cents_account(risk_gate=True)
    profiles = {rule.name: gated for rule in rules}
    assumptions = {1: ASSUMPTIONS_BOOK, 2: ASSUMPTIONS_BOOK_2X}
    output_dir.mkdir(parents=True, exist_ok=True)
    plans = (
        ("development", "synthetic-book-dev", BOOK_DEV_SEEDS, DEV_FAMILIES, (1,)),
        ("evaluation", "synthetic-book-eval", BOOK_EVAL_SEEDS, EVAL_FAMILIES, (1, 2)),
    )
    eval_rows: list[dict[str, object]] = []
    for name, report_id, seeds, models, costs in plans:
        data = run_experiment(
            seeds=seeds,
            strategies=rules,
            profiles=profiles,
            scenarios=scenarios(name, models),
            include_chrono=False,
            cost_multipliers=costs,
            market_for=market_for,
            assumptions_for_cost=assumptions,
            instruments=instruments,
            base_cost=CENTS_COST,
        )
        if not _write_book(output_dir / name, report_id, data):
            return 1
        if name == "evaluation":
            eval_rows = _rth_rows(data.trials)
    rank = book_rank(eval_rows)
    (output_dir / "research_gate.json").write_text(dump_json(rank), encoding="utf-8")
    for row in rank["rows"]:
        match = row["matching_net_trading_pnl"]
        null = row["null_net_trading_pnl"]
        doubled = row["matching_net_trading_pnl_cost2x"]
        sys.stdout.write(
            f"{row['configuration_id']} {row['status']} "
            f"flat={null} match={match} x2={doubled}\n"
        )
    _book_shadow(output_dir, BOOK_EVAL_SEEDS[:32], rules, shadow_pending, shadow_mean, martingale_pending, generate_book, full_pins)
    _book_sizes(output_dir, market_for, rules, instruments, scenarios, gated, assumptions, sized)
    _book_provider(output_dir, market_for, rules, instruments, scenarios, assumptions, sized, paired_provider)
    _book_wide(output_dir, market_for, rules, scenarios, sized, paired_provider, WIDE_CENTS, WIDE_COST, MINI_EQUIVALENT_TICK_CENTS)
    (output_dir / "shortlist.json").write_text(
        dump_json({"frozen": SHORTLIST, "rank": rank, "paths": {"evaluation": len(BOOK_EVAL_SEEDS), "size": len(BOOK_SIZE_SEEDS), "provider": len(BOOK_POLICY_SEEDS)}}),
        encoding="utf-8",
    )
    del TRADEIFY_MICRO_CAP, SIZE_GRID
    return 0


def _write_book(folder: Path, report_id: str, data: object) -> bool:
    documents = build_outputs(
        data,
        report_id=report_id,
        limitations=_book_limitations(),
        policy_summary=(
            "Cents book. One dollar is 100 cents. The schema code USD is that cent unit. "
            "Null losses are expected. A receipt is not a payment."
        ),
    )
    folder.mkdir(parents=True, exist_ok=True)
    for doc_name, payload in documents.items():
        (folder / f"{doc_name}.json").write_text(dump_json(payload), encoding="utf-8")
    (folder / "book_diagnosis.json").write_text(dump_json({"rows": _rth_rows(data.trials)}), encoding="utf-8")
    errors = validate_report(documents["report"])
    if errors:
        for error in errors[:8]:
            sys.stdout.write(f"- {error}\n")
        return False
    sys.stdout.write(f"valid schema_version=1.1 report_id={documents['report']['report_id']}\n")
    return True


def _book_shadow(output_dir, seeds, rules, shadow_pending, shadow_mean, martingale_pending, generate_book, full_pins) -> None:
    from research.synthetic.book import EVAL_FAMILIES, MICRO_TICK_CENTS, COMMISSION_CENTS, STOP_TICKS

    pins = 0
    rows = []
    for index, seed in enumerate(seeds):
        if index < 8:
            pins += full_pins("flat", seed, 180)
        for family in EVAL_FAMILIES:
            sessions = generate_book(family, seed, 180)
            for rule in rules:
                if rule.name == "no-trade":
                    continue
                plain = shadow_pending(sessions, rule, tick_value=MICRO_TICK_CENTS, commission=COMMISSION_CENTS, slippage=1)
                stopped = shadow_pending(
                    sessions, rule, tick_value=MICRO_TICK_CENTS, commission=COMMISSION_CENTS, slippage=1, stop_ticks=STOP_TICKS
                )
                rows.append(
                    {
                        "family": family,
                        "rule": rule.name,
                        "gross": plain["per_contract_gross"],
                        "net": plain["per_contract_net"],
                        "stopped_net": stopped["per_contract_net"],
                        "stops": stopped["stops"],
                    }
                )
    sample = generate_book("flat", seeds[0], 30)
    late = next(rule for rule in rules if rule.name == "late-m30")
    deprecated = shadow_mean(sample, "late-m30", tick_value=MICRO_TICK_CENTS, commission=COMMISSION_CENTS)
    corrected = shadow_pending(sample, late, tick_value=MICRO_TICK_CENTS, commission=COMMISSION_CENTS, slippage=1)
    martingale = [martingale_pending(seed, days=60, tick_value=5) for seed in seeds[:32]]
    summary = {
        "paths": len(seeds),
        "price_floor_pins_full_horizon_flat_8": pins,
        "deprecated_flat_30d_gross": deprecated["gross"],
        "corrected_flat_30d_gross": corrected["gross"],
        "martingale_gross_ticks_mean": _mean([row["gross_ticks"] for row in martingale]),
        "martingale_open_at_end_max": max(row["open_at_end"] for row in martingale),
        "rules": [],
    }
    for rule in rules:
        if rule.name == "no-trade":
            continue
        for family in ("flat", "late-weak", "late-strong", "trend-weak", "trend-inverted", "orb-weak", "orb-inverted", "gap-persist"):
            chosen = [row for row in rows if row["rule"] == rule.name and row["family"] == family]
            summary["rules"].append(
                {
                    "rule": rule.name,
                    "family": family,
                    "per_contract_gross": _mean([row["gross"] for row in chosen]),
                    "per_contract_net": _mean([row["net"] for row in chosen]),
                    "per_contract_net_with_stop": _mean([row["stopped_net"] for row in chosen]),
                    "scaled_by_4_no_gate": _mean([row["net"] for row in chosen]) * 4,
                    "scaled_by_6_no_gate": _mean([row["net"] for row in chosen]) * 6,
                }
            )
    (output_dir / "shadow.json").write_text(dump_json(summary), encoding="utf-8")
    sys.stdout.write(f"shadow paths={len(seeds)} flat_pins={pins}\n")


def _book_sizes(output_dir, market_for, rules, instruments, scenarios, gated, assumptions, sized) -> None:
    from research.synthetic.book import CENTS_COST, DEV_FAMILIES
    from research.synthetic.spec import BOOK_SIZE_SEEDS

    traders = [rule for rule in rules if rule.name != "no-trade"]
    flat = [rule for rule in rules if rule.name == "no-trade"]
    strategies = flat + [sized(rule, count) for rule in traders for count in (1, 2, 4, 6)]
    profiles = {strategy.name: gated for strategy in strategies}
    data = run_experiment(
        seeds=BOOK_SIZE_SEEDS,
        strategies=strategies,
        profiles=profiles,
        scenarios=scenarios("size", DEV_FAMILIES),
        include_chrono=False,
        cost_multipliers=(1,),
        market_for=market_for,
        assumptions_for_cost=assumptions,
        instruments=instruments,
        base_cost=CENTS_COST,
    )
    if not _write_book(output_dir / "size", "synthetic-book-size", data):
        raise RuntimeError("size report failed validation")
    open_gate = cents_account_open()
    contrast = flat + [sized(rule, count) for rule in traders for count in (1, 6)]
    profiles = {strategy.name: open_gate for strategy in contrast}
    data = run_experiment(
        seeds=BOOK_SIZE_SEEDS,
        strategies=contrast,
        profiles=profiles,
        scenarios=scenarios("size-open", ("flat", "trend-weak")),
        include_chrono=False,
        cost_multipliers=(1,),
        market_for=market_for,
        assumptions_for_cost=assumptions,
        instruments=instruments,
        base_cost=CENTS_COST,
    )
    if not _write_book(output_dir / "size-open", "synthetic-book-size-open", data):
        raise RuntimeError("open size report failed validation")


def cents_account_open():
    from research.synthetic.book import cents_account

    return cents_account(risk_gate=False)


def _book_provider(output_dir, market_for, rules, instruments, scenarios, assumptions, sized, paired_provider) -> None:
    from research.synthetic.book import CENTS_COST, TRADEIFY_MICRO_CAP
    from research.synthetic.spec import BOOK_POLICY_SEEDS

    models = ("flat", "late-strong", "trend-weak")
    for label, cap in (("tradeify", TRADEIFY_MICRO_CAP), ("futureify", 6)):
        plain, gated = paired_provider(label, cap)
        for mode, profile in (("unchanged", plain), ("cushion", gated)):
            traders = [rule for rule in rules if rule.name != "no-trade"]
            strategies = [rule for rule in rules if rule.name == "no-trade"] + [
                sized(rule, count) for rule in traders for count in (1, 4)
            ]
            profiles = {strategy.name: profile for strategy in strategies}
            data = run_experiment(
                seeds=BOOK_POLICY_SEEDS,
                strategies=strategies,
                profiles=profiles,
                scenarios=scenarios(f"{label}-{mode}", models),
                include_chrono=False,
                cost_multipliers=(1, 2),
                market_for=market_for,
                assumptions_for_cost=assumptions,
                instruments=instruments,
                base_cost=CENTS_COST,
            )
            folder = output_dir / "provider" / label / mode
            if not _write_book(folder, f"synthetic-book-{label}-{mode}", data):
                raise RuntimeError(f"provider report failed {label} {mode}")


def _book_wide(output_dir, market_for, rules, scenarios, sized, paired_provider, wide, wide_cost, tick) -> None:
    from research.synthetic.book import BOOK_CENTS
    from dataclasses import replace

    from research.synthetic.spec import BOOK_POLICY_SEEDS
    from research.synthetic.types import Instrument

    wide_book = Instrument(BOOK_CENTS.symbol, 1.0, tick, "USD", BOOK_CENTS.session_label, "Wide book partner at the mini-equivalent tick. Not a listed contract.")
    plain, _gated = paired_provider("tradeify", 10)
    traders = [rule for rule in rules if rule.name != "no-trade"]
    strategies = [rule for rule in rules if rule.name == "no-trade"] + [
        sized(rule, count) for rule in traders for count in (1, 4)
    ]
    gated = replace(plain, risk_gate=True, name=plain.name + "-wide-gate")
    data = run_experiment(
        seeds=BOOK_POLICY_SEEDS[:32],
        strategies=strategies,
        profiles={strategy.name: gated for strategy in strategies},
        scenarios=scenarios("wide", ("flat", "trend-weak")),
        include_chrono=False,
        cost_multipliers=(1,),
        market_for=market_for,
        assumptions_for_cost={1: "assumptions-book-wide-v1"},
        instruments={wide.symbol: wide, wide_book.symbol: wide_book},
        base_cost=wide_cost,
    )
    if not _write_book(output_dir / "wide", "synthetic-book-wide", data):
        raise RuntimeError("wide report failed validation")


def _book_limitations() -> tuple[str, ...]:
    return (
        "Every integer in this book is one cent. The schema currency code stays USD and is not a dollar claim.",
        "SYN-M is 125 cents per tick, an invented micro-like unit. It is not MES. The 1250-cent book is ten such ticks and is not a listed mini.",
        "Orders fill on the next open. The session ends flat. The deprecated shadow, which fills the bar it reads, is not used for these ranks.",
        "Sizes 1, 2, 4, and 6 were frozen. Tradeify's quoted cap is 10 micro equivalents. Futureify's cap is unknown and is not set to 10.",
        "The same 8-tick stop is used with the gate on and off. A null loss is expected. Scaling does not create an edge.",
        "The strong and inverted regimes were withheld from development. They are controls, not a fitted market.",
        "A model receipt is a simulated withdrawal option, not a provider payment. The 10-second gate is unevaluable.",
        "Futureify's second payout cycle is unknown. Refusing a second request is not a probability of zero.",
        "Free minute history is one trailing year. No file was downloaded and no paper order was sent.",
        "This ordering is a research lead at most. It is not a market edge and not a reason to buy an account.",
    )


def _accept() -> int:
    """One command: both test suites, preserved-report validation, and the gate."""

    import subprocess

    from research.synthetic.policy import acceptance_lines

    suites = (
        [sys.executable, "-m", "unittest", "discover", "-s", "research/synthetic/tests", "-q"],
        [sys.executable, "-m", "unittest", "discover", "-s", "research/evidence/tests", "-q"],
    )
    for command in suites:
        completed = subprocess.run(command, check=False)
        if completed.returncode != 0:
            sys.stdout.write("OFFLINE SOFTWARE: NO-GO. A test suite failed.\n")
            return completed.returncode
    preserved = (
        Path("research/synthetic/output/policy/invented/report.json"),
        Path("research/synthetic/output/policy/tradeify/report.json"),
        Path("research/synthetic/output/policy/futureify/report.json"),
        Path("research/synthetic/output/v4/report.json"),
    )
    for path in preserved:
        if _validate(path) != 0:
            sys.stdout.write("OFFLINE SOFTWARE: NO-GO. A preserved report failed validation.\n")
            return 1
    for line in acceptance_lines():
        sys.stdout.write(line + "\n")
    return 0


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
