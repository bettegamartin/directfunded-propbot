"""Session-study generator and pre-registered rules. Prices are synthetic."""

from __future__ import annotations

import unittest
from datetime import date

from research.synthetic.session_market import DEV_FAMILIES, EVAL_FAMILIES, generate_session_market
from research.synthetic.session_rules import GapReversal, LateFollow, LeadLag, research_gate
from research.synthetic.spec import (
    SESSION_DEV_SEEDS,
    SESSION_EVAL_SEEDS,
    V4_HOLDOUT_SEEDS,
)
from research.synthetic.types import Bar, StrategyView


class SessionTests(unittest.TestCase):
    def test_null_last_bucket_is_not_forced_positive_and_strong_is(self) -> None:
        null = _conditional_last(generate_session_market("null", 7, 80))
        strong = _conditional_last(generate_session_market("strong", 7, 40))
        self.assertLess(abs(null), 2.5)
        self.assertGreater(strong, 2.0)

    def test_last_bucket_rule_does_not_read_the_last_bar(self) -> None:
        bars = _scripted()
        early = LateFollow("late-follow").targets({"SYN-A": bars[:4], "SYN-B": bars[:4]}, StrategyView({}, {}))
        ready = LateFollow("late-follow").targets({"SYN-A": bars[:5], "SYN-B": bars[:5]}, StrategyView({}, {}))
        self.assertEqual(early["SYN-A"], 0)
        self.assertEqual(ready["SYN-A"], 1)

    def test_lead_uses_the_other_symbol_first_bucket_only(self) -> None:
        leader = _scripted(symbol="SYN-B", close_delta=-8)
        follower = _scripted()
        decision = LeadLag("lead-lag").targets(
            {"SYN-A": follower[:5], "SYN-B": leader[:5]},
            StrategyView({}, {}),
        )
        self.assertEqual(decision["SYN-A"], -1)
        self.assertEqual(decision["SYN-B"], 0)
        too_soon = LeadLag("lead-lag").targets(
            {"SYN-A": follower[:4], "SYN-B": leader[:4]},
            StrategyView({}, {}),
        )
        self.assertEqual(too_soon["SYN-A"], 0)

    def test_gap_rule_needs_a_completed_open_and_a_prior_close(self) -> None:
        yesterday = _scripted(session=0, close_delta=0, open_move=0)
        today_open = _scripted(session=1, close_delta=0, open_gap=8, open_move=-3)
        rule = GapReversal("gap-reversal")
        flat = rule.targets({"SYN-A": yesterday}, StrategyView({}, {}))
        fade = rule.targets({"SYN-A": yesterday + today_open[:1]}, StrategyView({}, {}))
        self.assertEqual(flat["SYN-A"], 0)
        self.assertEqual(fade["SYN-A"], -1)

    def test_new_seeds_do_not_reuse_published_ranges_and_lead_is_withheld(self) -> None:
        self.assertTrue(set(SESSION_EVAL_SEEDS).isdisjoint(V4_HOLDOUT_SEEDS))
        self.assertTrue(set(SESSION_DEV_SEEDS).isdisjoint(SESSION_EVAL_SEEDS))
        self.assertNotIn("lead", DEV_FAMILIES)
        self.assertIn("lead", EVAL_FAMILIES)

    def test_research_gate_does_not_treat_a_null_loss_as_failure_of_the_project(self) -> None:
        rows = [
            {"configuration_id": "late-momentum", "scenario_name": "null", "cost": 1, "mean_net_trading_pnl": -20.0},
            {"configuration_id": "late-momentum", "scenario_name": "strong", "cost": 1, "mean_net_trading_pnl": 40.0},
            {"configuration_id": "late-momentum", "scenario_name": "inverted", "cost": 1, "mean_net_trading_pnl": -10.0},
            {"configuration_id": "no-trade", "scenario_name": "null", "cost": 1, "mean_net_trading_pnl": 0.0},
        ]
        gate = research_gate(rows)
        self.assertFalse(gate["qualified_as_real_strategy"])
        self.assertIn("late-momentum", gate["worth_later_data_test"])
        self.assertIn("not a reason to stop", gate["note"])


def _conditional_last(sessions) -> float:
    signed = []
    for session in sessions:
        bars = session.bars["SYN-A"]
        first = bars[1].close_ticks - bars[0].open_ticks
        last = bars[5].close_ticks - bars[5].open_ticks
        if first == 0:
            continue
        signed.append(last if first > 0 else -last)
    return sum(signed) / len(signed)


def _scripted(
    symbol: str = "SYN-A",
    session: int = 0,
    close_delta: int = 3,
    open_gap: int = 0,
    open_move: int = 0,
) -> tuple[Bar, ...]:
    bars = []
    price = 100 + open_gap
    for index in range(6):
        delta = open_move if index == 0 else close_delta if index == 1 else 0
        close = price + delta
        high = max(price, close) + 1
        low = min(price, close)
        bar = Bar(symbol, date(2024, 1, 2), session, index, price, high, low, close)
        bar.check()
        bars.append(bar)
        price = close
    return tuple(bars)


if __name__ == "__main__":
    unittest.main()
