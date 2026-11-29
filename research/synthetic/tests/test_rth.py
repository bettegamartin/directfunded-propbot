"""Corrected 30-minute clock. The coarse six-bar study is not this module."""

from __future__ import annotations

import unittest
from datetime import date

from research.synthetic.rth import (
    DEV_FAMILIES,
    EVAL_FAMILIES,
    LAST_BAR,
    MICRO,
    OPEN_BAR,
    ROUND_TRIP_TICKS,
    GapHold,
    GapOnce,
    LateMicro,
    generate_rth,
    pin_count,
)
from research.synthetic.spec import RTH_EVAL_SEEDS, SESSION_EVAL_SEEDS
from research.synthetic.types import Bar, StrategyView


class RthTests(unittest.TestCase):
    def test_opening_signal_is_one_bar_not_two(self) -> None:
        from research.synthetic.rth import _half_hour

        yesterday, today = _two_sessions(gap=5, open_move=4)
        half = _half_hour(yesterday + today, 1)
        opening = today[0]
        # Prior close is 100. The two-bar span would include bar 1 and is not the signal.
        self.assertEqual(half, opening.close_ticks - 100)
        self.assertNotEqual(half, today[1].close_ticks - opening.open_ticks)
        self.assertEqual(OPEN_BAR, 0)
        self.assertEqual(LAST_BAR, 12)

    def test_last_bucket_is_not_filled_on_the_signal_close(self) -> None:
        yesterday, today = _two_sessions(open_move=8)
        rule = LateMicro("late-m30")
        too_soon = rule.targets(_book(yesterday + today[:1]), StrategyView({}, {}))
        ready = rule.targets(_book(yesterday + today[:12]), StrategyView({}, {}))
        after = rule.targets(_book(yesterday + today), StrategyView({}, {}))
        self.assertEqual(too_soon[MICRO.symbol], 0)
        self.assertEqual(ready[MICRO.symbol], 1)
        self.assertEqual(after[MICRO.symbol], 0)

    def test_gap_once_does_not_reenter_and_hold_does(self) -> None:
        yesterday, today = _two_sessions(gap=8, open_move=-3)
        once = GapOnce("gap-once")
        hold = GapHold("gap-hold")
        entered = once.targets(_book(yesterday + today[:1]), StrategyView({MICRO.symbol: 0}, {}))
        stopped = once.targets(_book(yesterday + today[:3]), StrategyView({MICRO.symbol: 0}, {}))
        still_holding = hold.targets(_book(yesterday + today[:3]), StrategyView({}, {}))
        self.assertEqual(entered[MICRO.symbol], -1)
        self.assertEqual(stopped[MICRO.symbol], 0)
        self.assertEqual(still_holding[MICRO.symbol], -1)

    def test_null_last_bar_is_not_forced_and_pins_stay_off(self) -> None:
        sessions = generate_rth("null", 3, 40)
        self.assertEqual(len(sessions[0].bars[MICRO.symbol]), 13)
        signed = []
        for session in sessions:
            bars = session.bars[MICRO.symbol]
            half = bars[0].close_ticks - (session.bars[MICRO.symbol][0].open_ticks if session.session_index == 0 else 0)
            if session.session_index == 0:
                continue
            prior = sessions[session.session_index - 1].bars[MICRO.symbol][-1].close_ticks
            half = bars[0].close_ticks - prior
            last = bars[-1].close_ticks - bars[-1].open_ticks
            if half == 0:
                continue
            signed.append(last if half > 0 else -last)
        self.assertLess(abs(sum(signed) / len(signed)), 3.0)
        self.assertEqual(pin_count("null", 3, 20), 0)
        self.assertTrue(set(RTH_EVAL_SEEDS).isdisjoint(SESSION_EVAL_SEEDS))
        self.assertNotIn("strong", DEV_FAMILIES)
        self.assertIn("strong", EVAL_FAMILIES)
        self.assertEqual(ROUND_TRIP_TICKS, 6)


def _book(bars: tuple[Bar, ...]) -> dict:
    return {MICRO.symbol: bars, "SYN-N": bars}


def _two_sessions(gap: int = 0, open_move: int = 4) -> tuple[tuple[Bar, ...], tuple[Bar, ...]]:
    def build(session: int, start: int, first_move: int) -> tuple[Bar, ...]:
        price = start
        rows = []
        for index in range(13):
            delta = first_move if index == 0 else 0
            close = price + delta
            bar = Bar(MICRO.symbol, date(2024, 1, 2), session, index, price, max(price, close) + 1, min(price, close), close)
            bar.check()
            rows.append(bar)
            price = close
        return tuple(rows)

    yesterday = build(0, 100, 0)
    today = build(1, 100 + gap, open_move)
    return yesterday, today


if __name__ == "__main__":
    unittest.main()
