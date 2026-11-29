"""Fill sequencing tests."""

from __future__ import annotations

import unittest
from datetime import date

from research.synthetic.execute import clip_quantities, resolve_intrabar_exit
from research.synthetic.types import Bar


def _bar(open_: int, high: int, low: int, close: int) -> Bar:
    return Bar("SYN-A", date(2024, 1, 2), 0, 0, open_, high, low, close)


class ExecuteTests(unittest.TestCase):
    def test_stop_gap_fills_at_the_open_and_an_inside_stop_fills_at_the_stop(self) -> None:
        gapped = resolve_intrabar_exit(1, _bar(80, 80, 70, 75), 90, None, 1)
        inside = resolve_intrabar_exit(1, _bar(100, 101, 89, 95), 90, None, 1)
        untouched = resolve_intrabar_exit(1, _bar(100, 110, 91, 105), 90, None, 1)
        self.assertEqual(gapped, 79)
        self.assertEqual(inside, 89)
        self.assertIsNone(untouched)

    def test_a_stop_and_a_target_in_one_bar_uses_the_stop(self) -> None:
        fill = resolve_intrabar_exit(1, _bar(100, 120, 80, 110), 90, 115, 0)
        short = resolve_intrabar_exit(-1, _bar(100, 120, 80, 90), 110, 85, 0)
        self.assertEqual(fill, 90)
        self.assertEqual(short, 110)

    def test_exact_stop_touch_is_a_fill(self) -> None:
        self.assertEqual(resolve_intrabar_exit(1, _bar(100, 100, 90, 95), 90, None, 0), 90)

    def test_caps_clip_per_symbol_and_then_the_account_total(self) -> None:
        clipped = clip_quantities(
            {"SYN-A": 5, "SYN-B": -4},
            per_symbol=1,
            total=1,
        )
        self.assertEqual(clipped["SYN-A"], 1)
        self.assertEqual(clipped["SYN-B"], 0)


if __name__ == "__main__":
    unittest.main()
