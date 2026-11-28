"""Generic completed-bar toys. Parameters are stored on the strategy object.

Signals read only the bars they are given. A positive quantity is long, a
negative quantity is short, and zero is flat. Sizing is one contract before
the account cap is applied by the walker.
"""

from __future__ import annotations

from typing import Mapping, Sequence

from research.synthetic.spec import (
    BREAKOUT_LENGTH,
    BREAKOUT_MAX_HOLD,
    MEANREV_LOOKBACK,
    MEANREV_MAX_HOLD,
    PRIMARY_SYMBOL,
    SECOND_SYMBOL,
    TREND_LOOKBACK,
    VOL_ENTRY_TICKS,
)
from research.synthetic.types import Bar, StrategyView


def _sign(delta: int) -> int:
    if delta > 0:
        return 1
    if delta < 0:
        return -1
    return 0


class NoTrade:
    """Reference that never requests a position."""

    name = "no-trade"

    def targets(self, history: Mapping[str, Sequence[Bar]], view: StrategyView) -> dict[str, int]:
        del history, view
        return {}


class Trend:
    """Sign of the completed-bar close change over a frozen lookback."""

    def __init__(self, name: str, lookback: int, symbols: tuple[str, ...]) -> None:
        self.name = name
        self.lookback = lookback
        self.symbols = symbols

    def targets(self, history: Mapping[str, Sequence[Bar]], view: StrategyView) -> dict[str, int]:
        del view
        desired: dict[str, int] = {}
        for symbol in self.symbols:
            bars = history.get(symbol, ())
            if len(bars) <= self.lookback:
                desired[symbol] = 0
                continue
            delta = bars[-1].close_ticks - bars[-1 - self.lookback].close_ticks
            desired[symbol] = _sign(delta)
        return desired


class Breakout:
    """Break of the prior completed range, with a re-entry flat and a max hold."""

    def __init__(self, name: str, length: int, max_hold: int, symbols: tuple[str, ...]) -> None:
        self.name = name
        self.length = length
        self.max_hold = max_hold
        self.symbols = symbols

    def targets(self, history: Mapping[str, Sequence[Bar]], view: StrategyView) -> dict[str, int]:
        desired: dict[str, int] = {}
        for symbol in self.symbols:
            bars = history.get(symbol, ())
            quantity = view.quantity.get(symbol, 0)
            bars_open = view.bars_open.get(symbol, 0)
            desired[symbol] = _breakout(bars, quantity, bars_open, self.length, self.max_hold)
        return desired


class MeanReversion:
    """Fade a completed close outside a mean absolute-deviation band."""

    def __init__(self, name: str, lookback: int, max_hold: int, symbols: tuple[str, ...]) -> None:
        self.name = name
        self.lookback = lookback
        self.max_hold = max_hold
        self.symbols = symbols

    def targets(self, history: Mapping[str, Sequence[Bar]], view: StrategyView) -> dict[str, int]:
        desired: dict[str, int] = {}
        for symbol in self.symbols:
            bars = history.get(symbol, ())
            quantity = view.quantity.get(symbol, 0)
            bars_open = view.bars_open.get(symbol, 0)
            desired[symbol] = _mean_reversion(
                bars, quantity, bars_open, self.lookback, self.max_hold
            )
        return desired


class VolAwareTrend(Trend):
    """Trend that stays flat until a completed move clears a frozen size.

    An open position is held while the sign still agrees, even if the move
    later shrinks. A flip requires the same minimum move. The threshold is
    not read from a future regime label.
    """

    def __init__(self, name: str, lookback: int, symbols: tuple[str, ...], minimum_move: int) -> None:
        super().__init__(name, lookback, symbols)
        if minimum_move < 1:
            raise ValueError("minimum move must be positive")
        self.minimum_move = minimum_move

    def targets(self, history: Mapping[str, Sequence[Bar]], view: StrategyView) -> dict[str, int]:
        desired = super().targets(history, view)
        for symbol in self.symbols:
            bars = history.get(symbol, ())
            if len(bars) <= self.lookback:
                desired[symbol] = 0
                continue
            delta = bars[-1].close_ticks - bars[-1 - self.lookback].close_ticks
            current = view.quantity.get(symbol, 0)
            if current == 0 and abs(delta) < self.minimum_move:
                desired[symbol] = 0
            elif current != 0 and _sign(delta) == _sign(current):
                desired[symbol] = _sign(current)
            elif current != 0 and abs(delta) < self.minimum_move:
                desired[symbol] = 0
        return desired


def evaluation_strategies() -> tuple[NoTrade | Trend | Breakout | MeanReversion | VolAwareTrend, ...]:
    """Controls plus the three predeclared risk treatments. Not fit on a result."""

    primary = (PRIMARY_SYMBOL,)
    both = (PRIMARY_SYMBOL, SECOND_SYMBOL)
    return (
        NoTrade(),
        Breakout("breakout-n20", BREAKOUT_LENGTH, BREAKOUT_MAX_HOLD, primary),
        MeanReversion("meanrev-l20", MEANREV_LOOKBACK, MEANREV_MAX_HOLD, primary),
        Trend("trend-l20", TREND_LOOKBACK, primary),
        Trend("diversify-l20", TREND_LOOKBACK, both),
        Trend("trend-gated", TREND_LOOKBACK, primary),
        Trend("diversify-gated", TREND_LOOKBACK, both),
        VolAwareTrend("trend-vol", TREND_LOOKBACK, primary, VOL_ENTRY_TICKS),
        VolAwareTrend("diversify-vol", TREND_LOOKBACK, both, VOL_ENTRY_TICKS),
    )


def gated_strategy_names() -> frozenset[str]:
    return frozenset({"trend-gated", "diversify-gated", "trend-vol", "diversify-vol"})


def frozen_strategies() -> tuple[NoTrade | Trend | Breakout | MeanReversion, ...]:
    """The five baseline candidates. Lookbacks are the short end of the public menu."""

    primary = (PRIMARY_SYMBOL,)
    return (
        NoTrade(),
        Trend("trend-l20", TREND_LOOKBACK, primary),
        Breakout("breakout-n20", BREAKOUT_LENGTH, BREAKOUT_MAX_HOLD, primary),
        MeanReversion("meanrev-l20", MEANREV_LOOKBACK, MEANREV_MAX_HOLD, primary),
        Trend("diversify-l20", TREND_LOOKBACK, (PRIMARY_SYMBOL, SECOND_SYMBOL)),
    )


def _breakout(
    bars: Sequence[Bar],
    quantity: int,
    bars_open: int,
    length: int,
    max_hold: int,
) -> int:
    if len(bars) <= length:
        return 0
    window = bars[-(length + 1) : -1]
    highest = max(bar.high_ticks for bar in window)
    lowest = min(bar.low_ticks for bar in window)
    close = bars[-1].close_ticks
    if close > highest:
        direction = 1
    elif close < lowest:
        direction = -1
    else:
        direction = 0
    if quantity != 0 and bars_open >= max_hold and direction == _sign(quantity):
        return 0
    return direction


def _mean_reversion(
    bars: Sequence[Bar],
    quantity: int,
    bars_open: int,
    lookback: int,
    max_hold: int,
) -> int:
    if len(bars) < lookback:
        return 0
    closes = [bar.close_ticks for bar in bars[-lookback:]]
    center = sum(closes) / len(closes)
    mad = sum(abs(close - center) for close in closes) / len(closes)
    upper = center + 2 * mad
    lower = center - 2 * mad
    close = closes[-1]
    if close > upper:
        direction = -1
    elif close < lower:
        direction = 1
    elif quantity > 0 and close >= center:
        direction = 0
    elif quantity < 0 and close <= center:
        direction = 0
    elif quantity != 0:
        direction = _sign(quantity)
    else:
        direction = 0
    if quantity != 0 and bars_open >= max_hold and direction == _sign(quantity):
        return 0
    return direction
