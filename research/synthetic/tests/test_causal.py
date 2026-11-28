"""Causal generator and diagnosis tests."""

from __future__ import annotations

import unittest
from datetime import date

from research.synthetic.account import run_trial
from research.synthetic.causal import (
    break_even_edge_per_bar,
    causal_bar,
    generate_causal,
)
from research.synthetic.diagnosis import diagnose
from research.synthetic.experiment import LabeledTrial
from research.synthetic.spec import BASE_COST, PRIMARY_SYMBOL, SYN_A, V3_HOLDOUT_SEEDS, V4_HOLDOUT_SEEDS
from research.synthetic.tests.support import make_cost, make_profile, make_sessions
from research.synthetic.types import Snapshot, StrategyView, TrialResult


class _AlwaysLong:
    name = "always-long"

    def targets(self, history, view: StrategyView) -> dict[str, int]:
        del history, view
        return {PRIMARY_SYMBOL: 1}


class CausalTests(unittest.TestCase):
    def test_open_does_not_depend_on_the_wick_or_the_close(self) -> None:
        first = causal_bar(100, jump=4, innovation=-200, wick_up=1, wick_down=50)
        second = causal_bar(100, jump=4, innovation=10, wick_up=9, wick_down=1)
        self.assertEqual(first[0], 104)
        self.assertEqual(second[0], 104)
        self.assertEqual(first[3], 1)
        self.assertGreaterEqual(first[2], 1)
        self.assertEqual(first[0], second[0])

    def test_no_edge_increments_are_near_zero_and_opens_match_prior_closes(self) -> None:
        sessions = generate_causal("martingale", 5, 40)
        increments = []
        previous = None
        for session in sessions:
            for bar in session.bars["SYN-A"]:
                if previous is not None:
                    self.assertEqual(bar.open_ticks, previous)
                    increments.append(bar.close_ticks - bar.open_ticks)
                previous = bar.close_ticks
        mean = sum(increments) / len(increments)
        self.assertLess(abs(mean), 0.2)

    def test_strong_edge_matches_the_no_cost_payoff(self) -> None:
        rows = [[(100 + 2 * index, 102 + 2 * index, 100 + 2 * index, 102 + 2 * index)] for index in range(4)]
        result = run_trial(
            make_sessions(PRIMARY_SYMBOL, rows),
            {PRIMARY_SYMBOL: SYN_A},
            make_cost(),
            make_profile(qualifying_days_required=99, stop_ticks=10_000),
            _AlwaysLong(),
            horizons=(),
        )
        self.assertEqual(result.price_pnl, 4 * 2 * SYN_A.tick_value)
        self.assertEqual(result.terminal.net_cash, -100)
        analytical = break_even_edge_per_bar(BASE_COST, SYN_A.tick_value, 6)
        self.assertAlmostEqual(analytical, 14 / 30)

    def test_diagnosis_separates_slippage_from_commission(self) -> None:
        snapshot = Snapshot(
            failed_before_payout=False,
            failed_after_payout=False,
            payout_count=0,
            first_payout_day=None,
            gross_payout=0,
            net_cash=-100,
            variable_cost=14,
            cushion=2000,
        )
        result = TrialResult(
            trial_id="t",
            snapshots={180: snapshot},
            terminal=snapshot,
            fills=2,
            round_trips=1,
            bars_in_market=1,
            failure_reason=None,
            price_pnl=80,
            gross_trade_pnl=100,
            commission_paid=4,
            entry_requests=2,
            entry_blocks=1,
            blocks_after_trade=1,
            terminal_capacity=500,
            horizon_activity={180: {"gross_trade_pnl": 100, "price_pnl": 80, "commission_paid": 4, "fills": 2, "round_trips": 1, "entry_requests": 2, "entry_blocks": 1, "flat_sessions": 0, "blocks_after_trade": 1, "capacity": 500}},
        )
        trial = LabeledTrial(
            configuration_id="sample",
            scenario_name="martingale",
            evidence_class="synthetic",
            cohort="c",
            dataset="d",
            assumptions_id="a",
            kind="martingale",
            trial_id="t",
            result=result,
        )
        row = diagnose([trial])["rows"][0]
        self.assertEqual(row["mean_slippage_loss"], 20)
        self.assertEqual(row["mean_commission"], 4)
        self.assertEqual(row["mean_net_trading_pnl"], 76)
        self.assertEqual(row["stalled_after_activity_paths"], 1)
        self.assertEqual(row["stranded_never_traded_paths"], 0)
        self.assertTrue(row["reconciles"])
        self.assertTrue(set(V4_HOLDOUT_SEEDS).isdisjoint(V3_HOLDOUT_SEEDS))


if __name__ == "__main__":
    unittest.main()
