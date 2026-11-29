"""Challenge-generator and new-strategy checks. Parameters are frozen."""

from __future__ import annotations

import unittest

from research.synthetic.challenge import POSITIVE_EDGE_TICKS, generate_challenge
from research.synthetic.market import generate_market, path_digest
from research.synthetic.spec import V3_DEV_SEEDS, V3_HOLDOUT_SEEDS
from research.synthetic.strategy import HysteresisTrend, SelectiveReversion, v3_strategies
from research.synthetic.types import StrategyView


class ChallengeTests(unittest.TestCase):
    def test_worlds_are_deterministic_and_not_copies_of_the_legacy_path(self) -> None:
        first = generate_challenge("challenge", 7, 20)
        second = generate_challenge("challenge", 7, 20)
        legacy = generate_market("mixed", 7, 20)
        self.assertEqual(path_digest(first), path_digest(second))
        self.assertNotEqual(path_digest(first), path_digest(legacy))

    def test_drifts_are_not_all_positive_and_jumps_are_not_identical(self) -> None:
        negative = 0
        jump_disagreements = 0
        for seed in range(11, 31):
            sessions = generate_challenge("challenge", seed, 30)
            move_a = sessions[-1].bars["SYN-A"][-1].close_ticks - sessions[0].bars["SYN-A"][0].open_ticks
            move_b = sessions[-1].bars["SYN-B"][-1].close_ticks - sessions[0].bars["SYN-B"][0].open_ticks
            if move_a < 0 or move_b < 0:
                negative += 1
            for session in sessions:
                for bar_a, bar_b in zip(session.bars["SYN-A"], session.bars["SYN-B"]):
                    gap_a = bar_a.open_ticks - (
                        session.bars["SYN-A"][bar_a.bar_index - 1].close_ticks if bar_a.bar_index else bar_a.open_ticks
                    )
                    gap_b = bar_b.open_ticks - (
                        session.bars["SYN-B"][bar_b.bar_index - 1].close_ticks if bar_b.bar_index else bar_b.open_ticks
                    )
                    if bar_a.bar_index and (gap_a == 0) != (gap_b == 0) and (gap_a or gap_b):
                        jump_disagreements += 1
        self.assertGreater(negative, 0)
        self.assertGreater(jump_disagreements, 0)
        self.assertGreater(POSITIVE_EDGE_TICKS, 0)

    def test_martingale_has_no_injected_drift_constant(self) -> None:
        # A short path is not a proof of zero mean. The family forces zero drift
        # parameters; this checks the path is not a copy of the positive control.
        null_path = path_digest(generate_challenge("martingale", 3, 15))
        control = path_digest(generate_challenge("positive_control", 3, 15))
        self.assertNotEqual(null_path, control)

    def test_new_candidates_read_only_completed_bars(self) -> None:
        names = [strategy.name for strategy in v3_strategies()]
        self.assertEqual(
            names,
            [
                "no-trade",
                "breakout-n20",
                "meanrev-l20",
                "diversify-vol",
                "trend-hysteresis",
                "range-selective",
                "regime-alloc",
            ],
        )
        self.assertTrue(set(V3_DEV_SEEDS).isdisjoint(V3_HOLDOUT_SEEDS))
        strategy = HysteresisTrend("trend-hysteresis", 2, ("SYN-A",))
        from research.synthetic.tests.test_strategy import _bars

        short = _bars([10, 11, 12])
        self.assertEqual(strategy.targets({"SYN-A": short}, StrategyView(quantity={}, bars_open={}))["SYN-A"], 0)
        selective = SelectiveReversion("range-selective")
        self.assertEqual(selective.targets({"SYN-A": short}, StrategyView(quantity={}, bars_open={}))["SYN-A"], 0)


if __name__ == "__main__":
    unittest.main()
