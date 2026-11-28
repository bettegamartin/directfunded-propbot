"""Schema 1.1 export and the local paired record.

Trade counts stay out of the schema. Shared paths keep one cohort fingerprint.
This module does not call ``compare`` and does not rename a cohort so that a
comparison would pass.
"""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Any, Mapping, Sequence

from research.synthetic.experiment import ExperimentData, LabeledTrial
from research.synthetic.spec import (
    ACCOUNT,
    ASSUMPTIONS_TEXT,
    CURRENCY,
    POLICY_ID,
    POLICY_SUMMARY,
    REPORT_ID,
    SCHEMA_SIMULATOR_VERSION,
    frozen_config,
)
from research.synthetic.types import Snapshot

HORIZON_POLICY_SUMMARY = (
    "Within this horizon the invented activation fee is retained and the account is not replaced."
)
NO_PAYOUT_REASON = "No trial had a simulated withdrawal by this horizon."
RANK_DISCLAIMER = (
    "Synthetic pipeline order only. This is not a strategy selection, a payout "
    "claim, or approval to buy an account."
)
PAIRED_NOTE = (
    "Shared synthetic paths keep one cohort fingerprint. The evidence compare "
    "command rejects that repeated alias. These rows are the local paired "
    "arithmetic. No sampling-error estimate and no significance test is included."
)

LIMITATIONS = (
    "Invented prices, instruments, and account rules. Not a market sample and not a provider rulebook.",
    "USD is only the schema currency shape for invented units. It is not a funded-account currency claim.",
    "Payout meaning is simulated eligibility. A withdrawal in this model is not an actual cash payment.",
    "One initial account is modeled. Failure does not open a replacement and the activation fee is retained.",
    "Bar extremes can breach the floor. This report uses close-mark trailing, so favorable wicks do not raise the floor.",
    "Session flattening exits at the close. A persisting signal pays another entry cost on the next session open.",
    "Overlapping chronological starts share one path and are dependent. Repeated seeds are independent inventions.",
    "Schema 1.1 has no sampling-interval field. A generator-conditional interval is written beside this report.",
    "Ranking is a pipeline sanity check on invented paths. It is not evidence of an edge or a real payout.",
    "Schema 1.1 cannot hold one cohort alias twice inside one configuration, so cost stress is a second configuration.",
    "Trader net cash is the activation fee out plus simulated receipts. Execution costs reduce equity and are not invoiced again.",
)


def build_outputs(data: ExperimentData, report_id: str | None = None, **report_options: object) -> dict[str, object]:
    """Return the JSON documents written by the command line."""

    report = build_report(data.trials, report_id=report_id or REPORT_ID, **report_options)
    return {
        "report": report,
        "paired": build_paired(data.trials),
        "activity": build_activity(data.trials),
        "segments": build_segments(data),
        "rank": build_rank(report),
        "manifest": build_manifest(data),
    }


def build_report(
    trials: Sequence[LabeledTrial],
    report_id: str | None = None,
    *,
    listed_fee: int | None = None,
    limitations: Sequence[str] | None = None,
    policy_id: str | None = None,
    policy_summary: str | None = None,
) -> dict[str, Any]:
    grouped: dict[str, dict[str, list[LabeledTrial]]] = defaultdict(lambda: defaultdict(list))
    order: list[str] = []
    scenario_order: dict[str, list[str]] = defaultdict(list)
    for trial in trials:
        if trial.configuration_id not in grouped:
            order.append(trial.configuration_id)
        if trial.scenario_name not in grouped[trial.configuration_id]:
            scenario_order[trial.configuration_id].append(trial.scenario_name)
        grouped[trial.configuration_id][trial.scenario_name].append(trial)

    configurations = []
    for configuration_id in order:
        scenarios = []
        for scenario_name in scenario_order[configuration_id]:
            bucket = grouped[configuration_id][scenario_name]
            _check_trial_order(bucket)
            sample = bucket[0]
            scenarios.append(
                {
                    "scenario_name": scenario_name,
                    "evidence_class": sample.evidence_class,
                    "cohort_fingerprint": sample.cohort,
                    "dataset_fingerprint": sample.dataset,
                    "simulation": {
                        "assumptions_id": sample.assumptions_id,
                        "simulator_version": SCHEMA_SIMULATOR_VERSION,
                        "assumptions_summary": ASSUMPTIONS_TEXT[sample.assumptions_id],
                    },
                    "horizons": [
                        _horizon(bucket, day, listed_fee) for day in sorted(sample.result.snapshots)
                    ],
                }
            )
        configurations.append({"configuration_id": configuration_id, "scenarios": scenarios})

    return {
        "schema_version": "1.1",
        "report_id": report_id or REPORT_ID,
        "currency": CURRENCY,
        "units": {"cash": CURRENCY, "time": "calendar_days", "probability": "fraction"},
        "payout_meaning": "simulated_eligibility",
        "fee_replacement_policy": _policy(policy_id, policy_summary),
        "provenance": {
            "data_origin": "synthetic_fixture",
            "live_evidence": False,
            "uncertainty": "high",
            "actual_payment_scope": "not_applicable",
            "limitations": list(limitations) if limitations is not None else list(LIMITATIONS),
        },
        "configurations": configurations,
    }


def build_paired(trials: Sequence[LabeledTrial]) -> dict[str, Any]:
    index = {(trial.configuration_id, trial.scenario_name, trial.trial_id): trial for trial in trials}
    configs = list(dict.fromkeys(trial.configuration_id for trial in trials))
    base_configs = [name for name in configs if not name.endswith("-cost2x")]
    scenarios = list(dict.fromkeys(trial.scenario_name for trial in trials))
    horizons = sorted(trials[0].result.snapshots) if trials else []
    rows = []
    comparisons = []
    for scenario in scenarios:
        for right_name in base_configs:
            if right_name == "no-trade":
                continue
            comparisons.append(("no-trade", right_name, scenario))
        for base_name in base_configs:
            cost_name = f"{base_name}-cost2x"
            if cost_name in configs:
                comparisons.append((base_name, cost_name, scenario))
    for left_name, right_name, scenario in comparisons:
        for day in horizons:
            rows.append(_paired_row(index, left_name, right_name, scenario, day))
    return {
        "method": "mean of per-trial net-cash differences on shared trial ids",
        "statistical_test": "not_performed",
        "sampling_error": "unknown",
        "net_cash_denominator": "per_initial_trial",
        "note": PAIRED_NOTE,
        "rows": rows,
    }


def build_activity(trials: Sequence[LabeledTrial]) -> dict[str, Any]:
    grouped: dict[tuple[str, str], list[LabeledTrial]] = defaultdict(list)
    for trial in trials:
        grouped[(trial.configuration_id, trial.scenario_name)].append(trial)
    rows = []
    for (configuration_id, scenario_name), bucket in grouped.items():
        count = len(bucket)
        reasons: dict[str, int] = defaultdict(int)
        for trial in bucket:
            if trial.result.failure_reason:
                reasons[trial.result.failure_reason] += 1
        rows.append(
            {
                "configuration_id": configuration_id,
                "scenario_name": scenario_name,
                "trial_count": count,
                "mean_fills": sum(trial.result.fills for trial in bucket) / count,
                "mean_round_trips": sum(trial.result.round_trips for trial in bucket) / count,
                "mean_bars_in_market": sum(trial.result.bars_in_market for trial in bucket) / count,
                "mean_contracts": sum(trial.result.contracts for trial in bucket) / count,
                "failure_reasons": dict(sorted(reasons.items())),
            }
        )
    return {
        "note": (
            "Trade activity is outside schema 1.1. Counts are invented-path "
            "pipeline diagnostics, not a performance claim."
        ),
        "rows": rows,
    }


def build_segments(data: ExperimentData) -> dict[str, Any]:
    return {
        "note": (
            "One invented path is sliced into earliest 50 percent, next 25 percent, "
            "and the remainder. Each slice is one account trial. Parameters were not "
            "chosen from these slices. This is not a multi-trial cohort."
        ),
        "slice_bounds": {
            name: {"start_session": bounds[0], "end_session": bounds[1]}
            for name, bounds in data.slice_bounds.items()
        },
        "rows": [
            {
                "configuration_id": row.configuration_id,
                "slice": row.slice_name,
                "start_session": row.start_session,
                "end_session": row.end_session,
                "start_date": row.start_date,
                "end_date": row.end_date,
                "net_cash": row.result.terminal.net_cash,
                "payout_count": row.result.terminal.payout_count,
                "failed_before_payout": row.result.terminal.failed_before_payout,
                "failed_after_payout": row.result.terminal.failed_after_payout,
                "fills": row.result.fills,
                "round_trips": row.result.round_trips,
                "failure_reason": row.result.failure_reason,
            }
            for row in data.segments
        ],
    }


def build_rank(report: Mapping[str, Any]) -> dict[str, Any]:
    rows = []
    for configuration in report["configurations"]:
        if str(configuration["configuration_id"]).endswith("-cost2x"):
            continue
        match = next(
            (item for item in configuration["scenarios"] if item["scenario_name"] == "repeat_base"),
            configuration["scenarios"][0],
        )
        horizon = next(item for item in match["horizons"] if item["horizon_days"] == 180)
        outcomes = horizon["outcomes"]
        trials = horizon["trial_count"]
        rows.append(
            {
                "configuration_id": configuration["configuration_id"],
                "scenario_name": match["scenario_name"],
                "trial_count": trials,
                "net_cash_mean": horizon["net_cash"]["mean"]["value"],
                "net_cash_median": horizon["net_cash"]["median"]["value"],
                "repeat_mean": horizon["repeated_payouts"]["mean_count_per_trial"]["value"],
                "failure_rate": outcomes["failure"]["count"] / trials,
                "failure_after_payout_rate": outcomes["failure_after_payout"]["count"] / trials,
                "gross_payout_mean": horizon["gross_payouts"]["mean_per_initial_trial"]["value"],
                "payout_count": outcomes["first_eligible_payout"]["count"],
                "failure_count": outcomes["failure"]["count"],
                "surviving_count": outcomes["surviving_without_payout"]["count"],
            }
        )
    rows.sort(
        key=lambda row: (
            -row["net_cash_mean"],
            -row["repeat_mean"],
            row["failure_rate"],
            row["failure_after_payout_rate"],
            row["configuration_id"],
        )
    )
    for index, row in enumerate(rows, start=1):
        row["rank"] = index
    return {
        "disclaimer": RANK_DISCLAIMER,
        "horizon_days": 180,
        "scenario_name": rows[0]["scenario_name"] if rows else "repeat_base",
        "net_cash_denominator": "per_initial_trial",
        "uncertainty": "high",
        "sort_keys": [
            "higher net_cash.mean per initial trial",
            "higher repeated_payouts.mean_count_per_trial",
            "lower failure count divided by trial_count",
            "lower failure_after_payout count divided by trial_count",
            "alphabetical configuration_id when those metrics tie",
        ],
        "gross_payouts_are_not_a_sort_key": True,
        "order": rows,
    }


def build_manifest(data: ExperimentData) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for trial in data.trials:
        key = f"{trial.configuration_id}:{trial.scenario_name}"
        counts[key] = counts.get(key, 0) + 1
    return {
        "simulator_version": SCHEMA_SIMULATOR_VERSION,
        "pinned_validator_commit": "d67adfd4ba17b6567ea4c8fd0df53ec34c65fc1b",
        "parameters_frozen_in": "research/synthetic/spec.py",
        "parameter_search": "not_performed",
        "frozen_config": frozen_config(),
        "chrono_start_sessions": list(data.chrono_starts),
        "trial_counts": counts,
        "path_digests": list(data.digests),
        "schema_note": (
            "A repeated cohort fingerprint is unique inside one configuration and "
            "shared across configurations that walked the same paths. compare rejects "
            "that share. Cost stress uses a different assumptions id, so it is not "
            "given a new cohort alias."
        ),
    }


def render_summary(report: Mapping[str, Any], rank: Mapping[str, Any]) -> str:
    lines = [
        "schema 1.1 synthetic summary. Invented paths only. Not a payout claim.",
        "config scenario day trials pay fail survive after net_mean net_median gross_mean",
    ]
    for configuration in report["configurations"]:
        for scenario in configuration["scenarios"]:
            for horizon in scenario["horizons"]:
                outcomes = horizon["outcomes"]
                lines.append(
                    " ".join(
                        [
                            str(configuration["configuration_id"]),
                            str(scenario["scenario_name"]),
                            str(horizon["horizon_days"]),
                            str(horizon["trial_count"]),
                            str(outcomes["first_eligible_payout"]["count"]),
                            str(outcomes["failure"]["count"]),
                            str(outcomes["surviving_without_payout"]["count"]),
                            str(outcomes["failure_after_payout"]["count"]),
                            _num(horizon["net_cash"]["mean"]["value"]),
                            _num(horizon["net_cash"]["median"]["value"]),
                            _num(horizon["gross_payouts"]["mean_per_initial_trial"]["value"]),
                        ]
                    )
                )
    lines.append(
        f"sanity order at {rank['scenario_name']} 180 days, denominator per_initial_trial:"
    )
    for row in rank["order"]:
        lines.append(
            f"{row['rank']} {row['configuration_id']} net_mean={_num(row['net_cash_mean'])} "
            f"fail={row['failure_count']}/{row['trial_count']} gross_mean={_num(row['gross_payout_mean'])}"
        )
    lines.append(str(rank["disclaimer"]))
    return "\n".join(lines) + "\n"


def dump_json(payload: object) -> str:
    return json.dumps(payload, indent=2, allow_nan=False) + "\n"


def _horizon(bucket: Sequence[LabeledTrial], day: int, listed_fee: int | None = None) -> dict[str, Any]:
    shots = [trial.result.snapshots[day] for trial in bucket]
    trials = len(shots)
    payout = sum(1 for shot in shots if shot.paid)
    failure = sum(1 for shot in shots if shot.failed_before_payout)
    surviving = sum(1 for shot in shots if shot.surviving)
    after = sum(1 for shot in shots if shot.failed_after_payout)
    if payout + failure + surviving != trials:
        raise RuntimeError("outcome partition does not match the trial count")
    days = [shot.first_payout_day for shot in shots if shot.paid and shot.first_payout_day is not None]
    if payout == 0:
        median_days: dict[str, Any] = {"status": "not_applicable", "reason": NO_PAYOUT_REASON}
        fee_success: dict[str, Any] = {"status": "not_applicable", "reason": NO_PAYOUT_REASON}
    else:
        median_days = {"status": "known", "value": _median(days)}
        fee_success = {"status": "known", "value": float(ACCOUNT.activation_fee if listed_fee is None else listed_fee)}
    fixed = float(ACCOUNT.activation_fee if listed_fee is None else listed_fee)
    variable = _mean([shot.variable_cost for shot in shots])
    return {
        "horizon_days": day,
        "trial_count": trials,
        "outcomes": {
            "first_eligible_payout": _count(payout, trials),
            "failure": _count(failure, trials),
            "surviving_without_payout": _count(surviving, trials),
            "failure_after_payout": _count(after, trials),
        },
        "conditional_median_days_to_first_payout": median_days,
        "costs_and_fees": {
            "fixed_fees": {"status": "known", "value": fixed},
            "variable_fees": {"status": "known", "value": variable},
            "total": {"status": "known", "value": fixed + variable},
        },
        "gross_payouts": {
            "denominator": "per_initial_trial",
            "mean_per_initial_trial": {
                "status": "known",
                "value": _mean([shot.gross_payout for shot in shots]),
            },
        },
        "expected_fee_cost_per_success": {
            "denominator": "per_first_eligible_payout",
            "mean": fee_success,
        },
        "horizon_replacement_policy": {
            "summary": HORIZON_POLICY_SUMMARY,
            "fee_disposition": "retained_by_provider",
            "replacement_offered": {"status": "known", "value": False},
        },
        "net_cash": {
            "denominator": "per_initial_trial",
            "median": {"status": "known", "value": _median([shot.net_cash for shot in shots])},
            "mean": {"status": "known", "value": _mean([shot.net_cash for shot in shots])},
        },
        "remaining_cushion": {
            "median": {"status": "known", "value": _median([shot.cushion for shot in shots])}
        },
        "repeated_payouts": {
            "mean_count_per_trial": {
                "status": "known",
                "value": _mean([shot.payout_count for shot in shots]),
            },
            "share_with_two_or_more": {
                "status": "known",
                "value": sum(1 for shot in shots if shot.payout_count >= 2) / trials,
            },
        },
        "cumulative_payout_incidence": {"status": "known", "value": payout / trials},
    }


def _paired_row(
    index: Mapping[tuple[str, str, str], LabeledTrial],
    left_name: str,
    right_name: str,
    scenario: str,
    day: int,
) -> dict[str, Any]:
    left_ids = [trial_id for (config, name, trial_id) in index if config == left_name and name == scenario]
    right_ids = {trial_id for (config, name, trial_id) in index if config == right_name and name == scenario}
    joined = [trial_id for trial_id in left_ids if trial_id in right_ids]
    unjoined = len(left_ids) + len(right_ids) - 2 * len(joined)
    if not joined:
        raise RuntimeError(f"no shared trial ids for {left_name} vs {right_name} {scenario}")
    diffs = []
    left_pay = left_fail = left_after = 0
    right_pay = right_fail = right_after = 0
    for trial_id in joined:
        left = index[(left_name, scenario, trial_id)].result.snapshots[day]
        right = index[(right_name, scenario, trial_id)].result.snapshots[day]
        diffs.append(right.net_cash - left.net_cash)
        left_pay += int(left.paid)
        right_pay += int(right.paid)
        left_fail += int(left.failed_before_payout)
        right_fail += int(right.failed_before_payout)
        left_after += int(left.failed_after_payout)
        right_after += int(right.failed_after_payout)
    count = len(joined)
    return {
        "left_configuration_id": left_name,
        "right_configuration_id": right_name,
        "scenario_name": scenario,
        "horizon_days": day,
        "joined_trials": count,
        "unjoined_trials": unjoined,
        "mean_net_cash_difference_right_minus_left": _mean(diffs),
        "left_payout_rate": left_pay / count,
        "right_payout_rate": right_pay / count,
        "left_failure_before_payout_rate": left_fail / count,
        "right_failure_before_payout_rate": right_fail / count,
        "left_failure_after_payout_rate": left_after / count,
        "right_failure_after_payout_rate": right_after / count,
    }


def _check_trial_order(bucket: Sequence[LabeledTrial]) -> None:
    for trial in bucket:
        days = sorted(trial.result.snapshots)
        previous: Snapshot | None = None
        for day in days:
            shot = trial.result.snapshots[day]
            if previous is not None:
                if shot.payout_count < previous.payout_count:
                    raise RuntimeError("payout count decreased inside one trial")
                if shot.failed_before_payout < previous.failed_before_payout:
                    raise RuntimeError("failure-before-payout reversed inside one trial")
                if int(shot.surviving) > int(previous.surviving):
                    raise RuntimeError("survival increased inside one trial")
                if int(shot.failed_after_payout) < int(previous.failed_after_payout):
                    raise RuntimeError("failure-after-payout decreased inside one trial")
            previous = shot


def _policy(policy_id: str | None = None, summary: str | None = None) -> dict[str, Any]:
    return {
        "policy_id": policy_id or POLICY_ID,
        "summary": summary or POLICY_SUMMARY,
        "fee_disposition": "retained_by_provider",
        "replacement_offered": {"status": "known", "value": False},
    }


def _count(count: int, trials: int) -> dict[str, Any]:
    return {"status": "known", "count": count, "probability": count / trials}


def _mean(values: Sequence[int]) -> float:
    if not values:
        raise RuntimeError("refusing to average an empty trial set")
    return sum(values) / len(values)


def _median(values: Sequence[int | None]) -> float:
    ordered = sorted(float(value) for value in values if value is not None)
    if len(ordered) != len(values):
        raise RuntimeError("refusing to median a missing value")
    if not ordered:
        raise RuntimeError("refusing to median an empty set")
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2


def _num(value: float) -> str:
    return f"{value:.4f}"
