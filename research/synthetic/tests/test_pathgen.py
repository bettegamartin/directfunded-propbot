"""Fine prints versus a wick that fills at the stop price."""

from __future__ import annotations

import unittest
from datetime import date

from research.synthetic.pathgen import (
    PRINTS,
    WIDE_STOP,
    Tape,
    generate_tape,
    path_account,
    stop_fill,
    to_usd,
)
from research.synthetic.rth import LAST_BAR, SYN_M
from research.synthetic.spec import BOOK_EVAL_SEEDS, PATH_EVAL_SEEDS
from research.synthetic.types import Bar, Session


class PathTests(unittest.TestCase):
    def test_a_gap_fills_at_the_print_not_the_stop(self) -> None:
        prices = (100, 90)
        fine = stop_fill(prices, side=1, entry=100, stop_ticks=5, clock="fine")
        coarse = stop_fill(prices, side=1, entry=100, stop_ticks=5, clock="coarse")
        self.assertEqual(fine, 90)
        self.assertEqual(coarse, 95)
        self.assertEqual(1 * (fine - 100) * 125, -1250)
        self.assertEqual(1 * (coarse - 100) * 125, -625)

    def test_a_traded_stop_fills_at_that_print(self) -> None:
        prices = (100, 96, 95, 97)
        self.assertEqual(stop_fill(prices, side=1, entry=100, stop_ticks=5, clock="fine"), 95)

    def test_a_wick_is_not_a_print(self) -> None:
        prices = (100, 98, 99)
        fine = stop_fill(prices, side=1, entry=100, stop_ticks=5, clock="fine")
        coarse = stop_fill(prices, side=1, entry=100, stop_ticks=5, wick_down=5, clock="coarse")
        self.assertIsNone(fine)
        self.assertEqual(coarse, 95)

    def test_short_gap_is_adverse(self) -> None:
        prices = (100, 112)
        self.assertEqual(stop_fill(prices, side=-1, entry=100, stop_ticks=5, clock="fine"), 112)
        self.assertEqual(stop_fill(prices, side=-1, entry=100, stop_ticks=5, clock="coarse"), 105)

    def test_dollars_are_cents_divided_by_100(self) -> None:
        self.assertEqual(to_usd(1250), 12.5)
        self.assertEqual(to_usd(-10000), -100.0)
        account = path_account(risk_gate=False)
        self.assertFalse(account.intrabar_stop)
        self.assertEqual(account.stop_ticks, WIDE_STOP)
        self.assertTrue(set(PATH_EVAL_SEEDS).isdisjoint(BOOK_EVAL_SEEDS))

    def test_generated_bar_is_an_aggregate_of_its_prints(self) -> None:
        tape = generate_tape("zero", 1, 2)
        bar = tape.sessions[0].bars[SYN_M][0]
        prices = tape.prints[0][0]
        self.assertEqual(len(prices), PRINTS)
        self.assertEqual(bar.open_ticks, prices[0])
        self.assertEqual(bar.close_ticks, prices[-1])
        self.assertEqual(bar.high_ticks, max(prices))
        self.assertEqual(bar.low_ticks, min(prices))
        self.assertEqual(len(tape.sessions[0].bars[SYN_M]), LAST_BAR + 1)
        self.assertEqual(tape.pins, 0)

    def test_session_close_is_flat_and_the_entry_is_the_next_print(self) -> None:
        tape = _two_bar_tape()
        result = __import__("research.synthetic.pathgen", fromlist=["fine_result"]).fine_result(
            tape,
            _LongAfterFirst(),
            stop_ticks=None,
        )
        # Enter at the second bar's first print, 110, and flatten at its last print, 114.
        # Gross is 4 ticks * 125 cents. Two fills cost 175 cents each.
        self.assertEqual(result["gross_cents"], 500)
        self.assertEqual(result["net_cents"], 150)
        self.assertEqual(result["round_trips"], 1)
        self.assertEqual(result["gross_usd"], 5.0)


class _LongAfterFirst:
    name = "long-after-first"

    def targets(self, history: dict, view: object) -> dict[str, int]:
        del view
        bars = history[SYN_M]
        if bars[-1].bar_index == 0 and bars[-1].close_ticks > bars[-1].open_ticks:
            return {SYN_M: 1}
        return {SYN_M: 0}


def _two_bar_tape() -> Tape:
    def bar(index: int, prices: tuple[int, ...]) -> Bar:
        built = Bar(SYN_M, date(2024, 1, 2), 0, index, prices[0], max(prices), min(prices), prices[-1])
        built.check()
        return built

    first = (100, 104, 106, 108, 109, 110)
    second = (110, 111, 112, 113, 114, 114)
    session = Session(date(2024, 1, 2), 0, {SYN_M: (bar(0, first), bar(1, second))})
    return Tape((session,), ((first, second),), (((0, 0), (0, 0)),), 0)


if __name__ == "__main__":
    unittest.main()
