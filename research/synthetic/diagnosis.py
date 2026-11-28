"""Trading-pnl diagnosis. Schema net cash is simulated eligibility, not this table.

Gross trade pnl uses raw entry and exit prices. Price pnl uses slipped fills.
Commissions are separate. Activation fee is not trading pnl. None of these
numbers is a market edge.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Sequence

from research.synthetic.experiment import LabeledTrial


def diagnose(trials: Sequence[LabeledTrial], calendar_days: int = 180) -> dict[str, Any]:
    grouped: dict[tuple[str, str], list[LabeledTrial]] = defaultdict(list)
    for trial in trials:
        if trial.configuration_id.endswith("-cost2x"):
            continue
        grouped[(trial.configuration_id, trial.scenario_name)].append(trial)
    rows = []
    for (configuration_id, scenario_name), bucket in sorted(grouped.items()):
        count = len(bucket)
        trades = [trial.result.round_trips for trial in bucket]
        gross = [trial.result.gross_trade_pnl for trial in bucket]
        price = [trial.result.price_pnl for trial in bucket]
        fees = [trial.result.commission_paid for trial in bucket]
        weeks = calendar_days / 7.0
        trade_total = sum(trades)
        stranded = sum(
            1
            for trial in bucket
            if trial.result.gate_refusals > 0
            and trial.result.round_trips == 0
            and trial.result.failure_reason is None
        )
        sessions = [len(trial.result.session_pnls) for trial in bucket]
        flat_days = [trial.result.flat_sessions for trial in bucket]
        cushions = []
        for trial in bucket:
            shot = trial.result.snapshots.get(180) or trial.result.terminal
            cushions.append(shot.cushion)
        repeat = sum(1 for trial in bucket if (trial.result.snapshots.get(180) or trial.result.terminal).payout_count >= 2)
        rows.append(
            {
                "configuration_id": configuration_id,
                "scenario_name": scenario_name,
                "paths": count,
                "mean_gross_trade_pnl": _mean(gross),
                "mean_price_pnl_after_slippage": _mean(price),
                "mean_commission": _mean(fees),
                "mean_execution_drag": _mean([p - g for g, p in zip(gross, price)]) + _mean(fees),
                "mean_round_trips": _mean(trades),
                "trades_per_week": (sum(trades) / count) / weeks if count else 0.0,
                "mean_flat_sessions": _mean(flat_days),
                "mean_sessions": _mean(sessions),
                "stranded_flat_gate_paths": stranded,
                "cushion_p10": _quantile(cushions, 0.10),
                "cushion_p50": _quantile(cushions, 0.50),
                "mean_pnl_per_trade": (sum(price) / trade_total) if trade_total else None,
                "repeat_payout_paths": repeat,
                "repeat_payout_share": repeat / count if count else 0.0,
            }
        )
    return {
        "note": (
            "Gross trade pnl ignores slippage and commission. Simulated net cash "
            "still subtracts only the activation fee from withdrawals. A strategy "
            "can look less failed while its trading pnl stays negative. This is "
            "not evidence of a recoverable edge."
        ),
        "rows": rows,
    }


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _quantile(values: Sequence[int], probability: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    weight = position - low
    return ordered[low] * (1 - weight) + ordered[high] * weight
