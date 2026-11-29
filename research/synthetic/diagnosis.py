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
        slippage = [g - p for g, p in zip(gross, price)]
        net_trading = [p - f for p, f in zip(price, fees)]
        trade_total = sum(trades)
        never_traded = sum(
            1
            for trial in bucket
            if trial.result.entry_blocks > 0
            and trial.result.round_trips == 0
            and trial.result.failure_reason is None
        )
        stalled = sum(1 for trial in bucket if trial.result.blocks_after_trade > 0)
        requests = sum(trial.result.entry_requests for trial in bucket)
        blocks = sum(trial.result.entry_blocks for trial in bucket)
        sessions = [len(trial.result.session_pnls) for trial in bucket]
        flat_days = [trial.result.flat_sessions for trial in bucket]
        cushions = []
        capacities = []
        for trial in bucket:
            shot = trial.result.snapshots.get(180) or trial.result.terminal
            cushions.append(shot.cushion)
            capacities.append(trial.result.terminal_capacity)
        repeat = sum(
            1
            for trial in bucket
            if (trial.result.snapshots.get(180) or trial.result.terminal).payout_count >= 2
        )
        net_cash = [
            (trial.result.snapshots.get(180) or trial.result.terminal).net_cash for trial in bucket
        ]
        rows.append(
            {
                "configuration_id": configuration_id,
                "scenario_name": scenario_name,
                "paths": count,
                "mean_gross_trade_pnl": _mean(gross),
                "mean_slippage_loss": _mean(slippage),
                "mean_commission": _mean(fees),
                "mean_net_trading_pnl": _mean(net_trading),
                "mean_net_cash": _mean(net_cash),
                "mean_round_trips": _mean(trades),
                "trades_per_week": (sum(trades) / count) / weeks if count else 0.0,
                "mean_flat_sessions": _mean(flat_days),
                "mean_sessions": _mean(sessions),
                "stranded_never_traded_paths": never_traded,
                "stalled_after_activity_paths": stalled,
                "entry_requests": requests,
                "entry_blocks": blocks,
                "fraction_entries_blocked": (blocks / requests) if requests else 0.0,
                "cushion_p10": _quantile(cushions, 0.10),
                "cushion_p50": _quantile(cushions, 0.50),
                "mean_terminal_capacity": _mean(capacities),
                "mean_net_pnl_per_trade": (sum(net_trading) / trade_total) if trade_total else None,
                "repeat_payout_paths": repeat,
                "repeat_payout_share": repeat / count if count else 0.0,
                "activity_by_horizon": _horizon_activity(bucket),
                "reconciles": _reconciles(gross, price, fees, net_trading),
            }
        )
    return {
        "note": (
            "Net trading pnl is price pnl after slippage minus commission. "
            "Net cash is the withdrawal-option payoff after the activation fee. "
            "Slippage loss is gross trade pnl minus slipped price pnl. "
            "A blocked entry after the account has already traded is stalled, "
            "not only a path that never traded. This is not a market edge."
        ),
        "rows": rows,
    }


def _horizon_activity(bucket: Sequence[LabeledTrial]) -> dict[str, dict[str, float]]:
    totals: dict[int, dict[str, float]] = {}
    for day in (30, 60, 90, 180):
        rows = []
        for trial in bucket:
            activity = (trial.result.horizon_activity or {}).get(day)
            if activity is None:
                continue
            rows.append(activity)
        if not rows:
            continue
        totals[day] = {
            "paths": float(len(rows)),
            "mean_gross_trade_pnl": _mean([row["gross_trade_pnl"] for row in rows]),
            "mean_net_trading_pnl": _mean(
                [row["price_pnl"] - row["commission_paid"] for row in rows]
            ),
            "mean_round_trips": _mean([row["round_trips"] for row in rows]),
            "mean_entry_blocks": _mean([row["entry_blocks"] for row in rows]),
            "mean_capacity": _mean([row["capacity"] for row in rows]),
        }
    return {str(day): values for day, values in totals.items()}


def _reconciles(
    gross: Sequence[float],
    price: Sequence[float],
    fees: Sequence[float],
    net_trading: Sequence[float],
) -> bool:
    for gross_value, price_value, fee, net in zip(gross, price, fees, net_trading):
        slippage = gross_value - price_value
        if net != price_value - fee:
            return False
        if abs((gross_value - slippage - fee) - net) > 1e-9:
            return False
    return True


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
