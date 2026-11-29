"""Generator-conditional summaries that schema 1.1 cannot carry.

Intervals describe resampling of this invented generator. They are not market
confidence intervals and they are not significance tests. Regime labels are
applied after the trial. Strategies never receive them.
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Mapping, Sequence

from research.synthetic.experiment import ExperimentData, LabeledTrial
from research.synthetic.market import regime_name


def uncertainty_table(trials: Sequence[LabeledTrial], horizon: int = 180) -> dict[str, Any]:
    grouped: dict[tuple[str, str], list[int]] = defaultdict(list)
    for trial in trials:
        shot = trial.result.snapshots.get(horizon)
        if shot is None:
            continue
        grouped[(trial.configuration_id, trial.scenario_name)].append(shot.net_cash)
    rows = []
    for (configuration_id, scenario_name), values in sorted(grouped.items()):
        rows.append(
            {
                "configuration_id": configuration_id,
                "scenario_name": scenario_name,
                "horizon_days": horizon,
                **_interval(values),
            }
        )
    return {
        "label": (
            "Intervals are conditional on the invented generator and the frozen rules. "
            "They are not a market sampling interval and not a test of an edge."
        ),
        "net_cash_denominator": "per_initial_trial",
        "rows": rows,
    }


def regime_table(trials: Sequence[LabeledTrial]) -> dict[str, Any]:
    """Attribute pre-payout session pnl on mixed paths to the generator regime."""

    totals: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    for trial in trials:
        if trial.kind != "mixed" or trial.configuration_id.endswith("-cost2x"):
            continue
        if trial.scenario_name not in {"repeat_base", "chrono_base"}:
            continue
        for offset, pnl in enumerate(trial.result.session_pnls):
            regime = regime_name("mixed", trial.result.start_session + offset)
            bucket = totals[(trial.configuration_id, regime)]
            bucket[0] += pnl
            bucket[1] += 1
    rows = []
    for (configuration_id, regime), (total, count) in sorted(totals.items()):
        rows.append(
            {
                "configuration_id": configuration_id,
                "regime": regime,
                "sessions": count,
                "mean_session_pnl_before_payout": total / count if count else None,
            }
        )
    return {
        "note": (
            "Regime is a generator label for completed sessions. It is not an input "
            "to any signal. Session pnl is account equity change before a withdrawal."
        ),
        "rows": rows,
    }


def regression_delta(corrected: Mapping[str, Any], baseline: Mapping[str, Any]) -> dict[str, Any]:
    """Same-path comparison of the corrected walker against the stored baseline report."""

    base_index = _index(baseline)
    rows = []
    for configuration in corrected["configurations"]:
        for scenario in configuration["scenarios"]:
            for horizon in scenario["horizons"]:
                key = (
                    configuration["configuration_id"],
                    scenario["scenario_name"],
                    horizon["horizon_days"],
                )
                previous = base_index.get(key)
                if previous is None:
                    continue
                rows.append(
                    {
                        "configuration_id": key[0],
                        "scenario_name": key[1],
                        "horizon_days": key[2],
                        "baseline_net_mean": previous["net_cash"]["mean"]["value"],
                        "corrected_net_mean": horizon["net_cash"]["mean"]["value"],
                        "net_mean_delta": horizon["net_cash"]["mean"]["value"]
                        - previous["net_cash"]["mean"]["value"],
                        "baseline_failure": previous["outcomes"]["failure"]["count"],
                        "corrected_failure": horizon["outcomes"]["failure"]["count"],
                        "baseline_payout": previous["outcomes"]["first_eligible_payout"]["count"],
                        "corrected_payout": horizon["outcomes"]["first_eligible_payout"]["count"],
                        "baseline_failure_after": previous["outcomes"]["failure_after_payout"]["count"],
                        "corrected_failure_after": horizon["outcomes"]["failure_after_payout"]["count"],
                    }
                )
    return {
        "label": "Same seeds and generator paths. Walker rules changed. This is not a new market sample.",
        "rows": rows,
    }


def _index(report: Mapping[str, Any]) -> dict[tuple[str, str, int], Mapping[str, Any]]:
    found = {}
    for configuration in report["configurations"]:
        for scenario in configuration["scenarios"]:
            for horizon in scenario["horizons"]:
                found[
                    (
                        configuration["configuration_id"],
                        scenario["scenario_name"],
                        horizon["horizon_days"],
                    )
                ] = horizon
    return found


def _interval(values: Sequence[int]) -> dict[str, Any]:
    count = len(values)
    if count == 0:
        raise RuntimeError("refusing to summarize an empty path set")
    mean = sum(values) / count
    if count < 2:
        return {
            "paths": count,
            "mean": mean,
            "stdev": None,
            "stderr_of_mean": None,
            "percentile_2_5": None,
            "percentile_97_5": None,
            "mean_interval_low": None,
            "mean_interval_high": None,
            "interval_status": "unknown",
            "reason": "Fewer than two paths. No generator interval is invented.",
        }
    variance = sum((value - mean) ** 2 for value in values) / (count - 1)
    stdev = math.sqrt(variance)
    stderr = stdev / math.sqrt(count)
    ordered = sorted(values)
    return {
        "paths": count,
        "mean": mean,
        "stdev": stdev,
        "stderr_of_mean": stderr,
        "percentile_2_5": _percentile(ordered, 0.025),
        "percentile_97_5": _percentile(ordered, 0.975),
        "mean_interval_low": mean - 1.96 * stderr,
        "mean_interval_high": mean + 1.96 * stderr,
        "interval_status": "known",
        "reason": "Normal approximation for the mean under this generator.",
    }


def _percentile(ordered: Sequence[int], probability: float) -> float:
    if len(ordered) == 1:
        return float(ordered[0])
    position = (len(ordered) - 1) * probability
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    weight = position - low
    return ordered[low] * (1 - weight) + ordered[high] * weight
