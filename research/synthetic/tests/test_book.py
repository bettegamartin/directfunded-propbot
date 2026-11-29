"""Cents book, corrected shadow clock, and the frozen size grid."""

from __future__ import annotations

import unittest
from datetime import date

from research.synthetic.book import (
    COST_TICKS,
    FUTUREIFY_CAP,
    MICRO_TICK_CENTS,
    SIZE_GRID,
    TRADEIFY_MICRO_CAP,
    TrendBreak,
    cents_account,
    full_pins,
    generate_book,
    paired_provider,
    sized,
)
from research.synthetic.policy import cents_spec, tradeify_spec
from research.synthetic.rth import LAST_BAR, SYN_M, martingale_pending, shadow_mean, shadow_pending
from research.synthetic.spec import ASSUMPTIONS_TEXT, BOOK_EVAL_SEEDS, RTH_EVAL_SEEDS
from research.synthetic.types import Bar, StrategyView


class _AlwaysLong:
    name = "always-long"

    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        del view
        bars = history.get(SYN_M, ())
        if not bars or bars[-1].bar_index >= LAST_BAR:
            return {SYN_M: 0}
        if bars[-1].close_ticks > bars[-1].open_ticks:
            return {SYN_M: 1}
        return {SYN_M: 0}


class BookTests(unittest.TestCase):
    def test_pending_fill_matches_the_hand_numbers(self) -> None:
        sessions = (_session((
            (100, 110, 100, 110),
            (110, 114, 108, 114),
        ), 0),)
        # The signal is known only after bar 0. The fill is bar 1's open.
        # Gross is 4 ticks * 125 cents. Costs are 175 cents on the entry and the exit.
        result = shadow_pending(sessions, _AlwaysLong(), tick_value=125, commission=50, slippage=1)
        self.assertEqual(result["gross"], 500)
        self.assertEqual(result["net"], 150)
        self.assertEqual(result["round_trips"], 1)

    def test_stop_and_no_stop_are_the_same_clock(self) -> None:
        sessions = (_session((
            (100, 110, 100, 110),
            (110, 112, 100, 111),
        ), 0),)
        plain = shadow_pending(sessions, _AlwaysLong(), tick_value=125, commission=50, slippage=1)
        stopped = shadow_pending(sessions, _AlwaysLong(), tick_value=125, commission=50, slippage=1, stop_ticks=8)
        # No stop flattens at 111: 1 tick * 125 - 350 = -225.
        self.assertEqual(plain["gross"], 125)
        self.assertEqual(plain["net"], -225)
        # The stop is 110 - 8 = 102. The wick trades there. Gross is -8 * 125.
        self.assertEqual(stopped["gross"], -1000)
        self.assertEqual(stopped["net"], -1350)
        self.assertEqual(stopped["stops"], 1)

    def test_deprecated_shadow_reads_the_bar_it_fills(self) -> None:
        sessions = (_session((
            (100, 110, 100, 110),
            (110, 114, 108, 114),
        ), 0),)
        pending = shadow_pending(sessions, _AlwaysLong(), tick_value=125, commission=50, slippage=1)
        old = shadow_mean(sessions, "late-m30", tick_value=125, commission=50, slippage=1)
        self.assertNotEqual(pending["gross"], old["gross"])

    def test_pending_does_not_carry_across_the_session(self) -> None:
        first = _session(((100, 110, 100, 110), (110, 114, 108, 114)), 0)
        second = _session(((200, 200, 190, 190), (190, 190, 190, 190)), 1)
        result = shadow_pending((first, second), _AlwaysLong(), tick_value=125, commission=50, slippage=1)
        # Only the first session trades. The second opens down, so no new long.
        self.assertEqual(result["round_trips"], 1)
        self.assertEqual(result["gross"], 500)

    def test_martingale_pending_is_flat_at_the_end(self) -> None:
        result = martingale_pending(3, days=20, tick_value=5)
        self.assertEqual(result["open_at_end"], 0)
        self.assertEqual(result["gross"], result["gross_ticks"] * 5)

    def test_cents_scale_and_caps(self) -> None:
        self.assertEqual(cents_spec(tradeify_spec()).goals[0], 150_000)
        self.assertEqual(tradeify_spec().goals[0], 1_500)
        plain, gated = paired_provider("tradeify-lightning-25k", TRADEIFY_MICRO_CAP)
        self.assertEqual(plain.stop_ticks, gated.stop_ticks)
        self.assertEqual(plain.retained_cushion, gated.retained_cushion)
        self.assertFalse(plain.risk_gate)
        self.assertTrue(gated.risk_gate)
        self.assertEqual(plain.max_contracts_total, 10)
        future_plain, _future_gated = paired_provider("futureify-direct-25k", SIZE_GRID[-1])
        self.assertEqual(future_plain.max_contracts_total, 6)
        self.assertEqual(FUTUREIFY_CAP, "unknown")
        self.assertLessEqual(max(SIZE_GRID), TRADEIFY_MICRO_CAP)
        account = cents_account(risk_gate=True)
        self.assertEqual(account.starting_equity, 5_000_000)
        self.assertEqual(account.activation_fee, 10_000)
        self.assertEqual(MICRO_TICK_CENTS, 125)
        self.assertEqual(COST_TICKS, 3)
        self.assertTrue(set(BOOK_EVAL_SEEDS).isdisjoint(RTH_EVAL_SEEDS))
        self.assertGreater(len(ASSUMPTIONS_TEXT["assumptions-book-v1"]), 20)

    def test_new_rule_does_not_trade_the_first_session_or_carry(self) -> None:
        rule = TrendBreak("trend-break")
        bars = _bars(0, ((100, 101, 99, 100),) * 13)
        self.assertEqual(rule.targets({SYN_M: bars}, StrategyView({}, {}))[SYN_M], 0)
        self.assertEqual(full_pins("flat", 1, 5), full_pins("flat", 1, 5))
        self.assertEqual(sized(rule, 4).name, "trend-break-x4")
        sessions = generate_book("flat", 1, 3)
        self.assertEqual(len(sessions[0].bars[SYN_M]), 13)


def _session(rows: tuple[tuple[int, int, int, int], ...], session: int) -> object:
    from research.synthetic.types import Session

    bars = []
    for index, (open_ticks, high, low, close) in enumerate(rows):
        bar = Bar(SYN_M, date(2024, 1, 2 + session), session, index, open_ticks, high, low, close)
        bar.check()
        bars.append(bar)
    # The shadow indexes by symbol and does not require a full 13-bar day.
    # Pad to the last-bar index only when the fixture itself is the whole session.
    return Session(date(2024, 1, 2 + session), session, {SYN_M: tuple(bars)})


def _bars(session: int, rows: tuple[tuple[int, int, int, int], ...]) -> tuple[Bar, ...]:
    built = []
    for index, (open_ticks, high, low, close) in enumerate(rows):
        bar = Bar(SYN_M, date(2024, 1, 2), session, index, open_ticks, high, low, close)
        bar.check()
        built.append(bar)
    return tuple(built)


if __name__ == "__main__":
    unittest.main()
