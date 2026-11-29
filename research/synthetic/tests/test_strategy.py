"""Completed-bar signal tests."""

from __future__ import annotations

import unittest
from datetime import date

from research.synthetic.strategy import Breakout, MeanReversion, NoTrade, Trend, frozen_strategies
from research.synthetic.types import Bar, StrategyView


def _bars(closes: list[int], highs: list[int] | None = None, lows: list[int] | None = None) -> tuple[Bar, ...]:
    built = []
    for index, close in enumerate(closes):
        high = close if highs is None else highs[index]
        low = close if lows is None else lows[index]
        built.append(
            Bar("SYN-A", date(2024, 1, 2), 0, index, close, max(high, close), min(low, close), close)
        )
    return tuple(built)


def _view(quantity: int = 0, bars_open: int = 0) -> StrategyView:
    return StrategyView(quantity={"SYN-A": quantity}, bars_open={"SYN-A": bars_open})


class StrategyTests(unittest.TestCase):
    def test_frozen_menu_is_the_short_predeclared_setting(self) -> None:
        names = [strategy.name for strategy in frozen_strategies()]
        self.assertEqual(
            names,
            ["no-trade", "trend-l20", "breakout-n20", "meanrev-l20", "diversify-l20"],
        )

    def test_trend_uses_only_completed_bars_and_ignores_the_future(self) -> None:
        strategy = Trend("trend", 2, ("SYN-A",))
        prefix = _bars([10, 10, 13])
        future = _bars([10, 10, 13, 1])
        self.assertEqual(strategy.targets({"SYN-A": prefix}, _view())["SYN-A"], 1)
        self.assertEqual(strategy.targets({"SYN-A": future[:3]}, _view())["SYN-A"], 1)
        self.assertEqual(strategy.targets({"SYN-A": _bars([10, 10, 9])}, _view())["SYN-A"], -1)
        self.assertEqual(strategy.targets({"SYN-A": _bars([10, 10])}, _view())["SYN-A"], 0)

    def test_breakout_enters_flattens_and_respects_the_hold(self) -> None:
        strategy = Breakout("breakout", 2, 10, ("SYN-A",))
        entered = _bars([10, 10, 12], highs=[10, 10, 12], lows=[10, 10, 10])
        self.assertEqual(strategy.targets({"SYN-A": entered}, _view())["SYN-A"], 1)
        inside = _bars([10, 10, 12, 10], highs=[10, 10, 12, 12], lows=[10, 10, 10, 9])
        self.assertEqual(strategy.targets({"SYN-A": inside}, _view(1, 1))["SYN-A"], 0)
        still_out = _bars([10, 10, 12, 14], highs=[10, 10, 12, 14], lows=[10, 10, 10, 12])
        self.assertEqual(strategy.targets({"SYN-A": still_out}, _view(1, 10))["SYN-A"], 0)
        self.assertEqual(strategy.targets({"SYN-A": still_out}, _view(1, 9))["SYN-A"], 1)

    def test_mean_reversion_fades_a_completed_stretch(self) -> None:
        strategy = MeanReversion("meanrev", 5, 10, ("SYN-A",))
        spike = _bars([10, 10, 10, 10, 20])
        self.assertEqual(strategy.targets({"SYN-A": spike}, _view())["SYN-A"], -1)
        flat = _bars([10, 10, 10, 10, 10])
        self.assertEqual(strategy.targets({"SYN-A": flat}, _view())["SYN-A"], 0)

    def test_no_trade_and_diversified_trend_targets(self) -> None:
        self.assertEqual(NoTrade().targets({}, _view()), {})
        strategy = Trend("diversify", 1, ("SYN-A", "SYN-B"))
        history = {
            "SYN-A": _bars([5, 7]),
            "SYN-B": _bars([9, 4]),
        }
        self.assertEqual(
            strategy.targets(history, StrategyView(quantity={}, bars_open={})),
            {"SYN-A": 1, "SYN-B": -1},
        )

    def test_volatility_filter_uses_only_completed_closes(self) -> None:
        from research.synthetic.strategy import VolAwareTrend

        strategy = VolAwareTrend("trend-vol", 2, ("SYN-A",), 5)
        small = _bars([10, 10, 12])
        large = _bars([10, 10, 16])
        self.assertEqual(strategy.targets({"SYN-A": small}, _view())["SYN-A"], 0)
        self.assertEqual(strategy.targets({"SYN-A": large}, _view())["SYN-A"], 1)
        self.assertEqual(strategy.targets({"SYN-A": small}, _view(1))["SYN-A"], 1)
        flipped = _bars([16, 16, 10])
        self.assertEqual(strategy.targets({"SYN-A": flipped}, _view(1))["SYN-A"], -1)


if __name__ == "__main__":
    unittest.main()
