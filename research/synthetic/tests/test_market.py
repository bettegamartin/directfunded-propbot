"""Generator tests for invented tick paths."""

from __future__ import annotations

import unittest

from research.synthetic.market import generate_market, path_digest, regime_name, shock_pair
from research.synthetic.spec import MIXED_RHO, NULL_RHO


class MarketTests(unittest.TestCase):
    def test_same_seed_is_identical_and_another_seed_differs(self) -> None:
        first = generate_market("mixed", 11, 30)
        second = generate_market("mixed", 11, 30)
        other = generate_market("mixed", 12, 30)
        self.assertEqual(path_digest(first), path_digest(second))
        self.assertNotEqual(path_digest(first), path_digest(other))

    def test_prices_stay_on_the_tick_grid(self) -> None:
        sessions = generate_market("adverse", 21, 40)
        previous = {"SYN-A": None, "SYN-B": None}
        gaps = 0
        for session in sessions:
            for symbol, bars in session.bars.items():
                for bar in bars:
                    bar.check()
                    for price in (bar.open_ticks, bar.high_ticks, bar.low_ticks, bar.close_ticks):
                        self.assertIsInstance(price, int)
                    if previous[symbol] is not None and bar.bar_index == 0 and bar.open_ticks != previous[symbol]:
                        gaps += 1
                    previous[symbol] = bar.close_ticks
        self.assertGreater(gaps, 0)

    def test_null_path_has_no_gaps_and_mixed_path_has_a_gap(self) -> None:
        null_gaps = _session_open_gaps(generate_market("null", 5, 60))
        mixed_gaps = _session_open_gaps(generate_market("mixed", 5, 180))
        self.assertEqual(null_gaps, 0)
        self.assertGreater(mixed_gaps, 0)

    def test_shock_pair_matches_the_declared_correlation(self) -> None:
        self.assertEqual(shock_pair(0.4, -0.2, 0.0), (0.4, -0.2))
        same, paired = shock_pair(0.4, -0.2, 1.0)
        self.assertEqual(same, 0.4)
        self.assertAlmostEqual(paired, 0.4)
        self.assertEqual(NULL_RHO, 0.0)
        self.assertEqual(MIXED_RHO, 0.6)

    def test_regimes_are_predeclared(self) -> None:
        self.assertEqual(regime_name("null", 25), "null")
        self.assertEqual(regime_name("adverse", 25), "adverse")
        self.assertEqual(
            [regime_name("mixed", session) for session in (0, 10, 20, 30)],
            ["trend", "range", "volatile", "trend"],
        )

    def test_close_changes_are_correlated_only_on_the_mixed_path(self) -> None:
        mixed = _close_correlation(generate_market("mixed", 9, 180))
        null = _close_correlation(generate_market("null", 9, 180))
        self.assertGreater(mixed, 0.4)
        self.assertLess(abs(null), 0.15)


def _session_open_gaps(sessions: tuple) -> int:
    previous = {}
    gaps = 0
    for session in sessions:
        for symbol, bars in session.bars.items():
            if symbol in previous and bars[0].open_ticks != previous[symbol]:
                gaps += 1
            previous[symbol] = bars[-1].close_ticks
    return gaps


def _close_correlation(sessions: tuple) -> float:
    changes = {"SYN-A": [], "SYN-B": []}
    previous = {}
    for session in sessions:
        for symbol, bars in session.bars.items():
            for bar in bars:
                if symbol in previous:
                    changes[symbol].append(bar.close_ticks - previous[symbol])
                previous[symbol] = bar.close_ticks
    return _corr(changes["SYN-A"], changes["SYN-B"])


def _corr(left: list[int], right: list[int]) -> float:
    count = len(left)
    mean_left = sum(left) / count
    mean_right = sum(right) / count
    cov = sum((a - mean_left) * (b - mean_right) for a, b in zip(left, right))
    var_left = sum((a - mean_left) ** 2 for a in left)
    var_right = sum((b - mean_right) ** 2 for b in right)
    return cov / ((var_left * var_right) ** 0.5)


if __name__ == "__main__":
    unittest.main()
