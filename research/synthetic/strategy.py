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
    return frozenset(
        {
            "trend-gated",
            "diversify-gated",
            "trend-vol",
            "diversify-vol",
            "trend-hysteresis",
            "range-selective",
            "regime-alloc",
        }
    )


class HysteresisTrend(Trend):
    """Volatility-normalized trend with a confirmation cooldown.

    Entry needs the completed sign to agree for ``confirm`` bars and the
    move to be at least ``z_enter`` mean-absolute-changes. An open position
    exits only when the opposite move clears ``z_exit``. No generator label.
    """

    def __init__(self, name: str, lookback: int, symbols: tuple[str, ...]) -> None:
        super().__init__(name, lookback, symbols)
        self.confirm = 5
        self.z_enter = 1
        self.z_exit = 1

    def targets(self, history: Mapping[str, Sequence[Bar]], view: StrategyView) -> dict[str, int]:
        desired: dict[str, int] = {}
        for symbol in self.symbols:
            bars = history.get(symbol, ())
            current = view.quantity.get(symbol, 0)
            score = _normalized_move(bars, self.lookback)
            if score is None:
                desired[symbol] = 0
                continue
            if current == 0:
                confirmed = _sign_agrees(bars, self.lookback, self.confirm)
                desired[symbol] = _sign(score) if confirmed and abs(score) >= self.z_enter else 0
            elif score * current < 0 and abs(score) >= self.z_exit:
                desired[symbol] = 0
            else:
                desired[symbol] = _sign(current)
        return desired


class SelectiveReversion(MeanReversion):
    """Fade only when the short completed range is compressed versus a longer one."""

    def __init__(self, name: str) -> None:
        super().__init__(name, 20, 10, (PRIMARY_SYMBOL,))
        self.slow = 40

    def targets(self, history: Mapping[str, Sequence[Bar]], view: StrategyView) -> dict[str, int]:
        bars = history.get(PRIMARY_SYMBOL, ())
        current = view.quantity.get(PRIMARY_SYMBOL, 0)
        if len(bars) < self.slow:
            return {PRIMARY_SYMBOL: 0}
        short = _mad(bars[-self.lookback :])
        long = _mad(bars[-self.slow :])
        if long <= 0 or short >= 0.8 * long:
            return {PRIMARY_SYMBOL: 0 if current == 0 else _mean_reversion(bars, current, view.bars_open.get(PRIMARY_SYMBOL, 0), self.lookback, self.max_hold)}
        return {
            PRIMARY_SYMBOL: _mean_reversion(
                bars,
                current,
                view.bars_open.get(PRIMARY_SYMBOL, 0),
                self.lookback,
                self.max_hold,
            )
        }


class RegimeAlloc(Trend):
    """One shared contract on the stronger completed trend, flat when recent vol is high."""

    def __init__(self, name: str) -> None:
        super().__init__(name, TREND_LOOKBACK, (PRIMARY_SYMBOL, SECOND_SYMBOL))
        self.vol_cap = 12

    def targets(self, history: Mapping[str, Sequence[Bar]], view: StrategyView) -> dict[str, int]:
        del view
        scores = {}
        vols = {}
        for symbol in self.symbols:
            bars = history.get(symbol, ())
            if len(bars) <= self.lookback:
                return {name: 0 for name in self.symbols}
            scores[symbol] = bars[-1].close_ticks - bars[-1 - self.lookback].close_ticks
            vols[symbol] = _mad(bars[-self.lookback :])
        if max(vols.values()) > self.vol_cap:
            return {name: 0 for name in self.symbols}
        symbol = max(scores, key=lambda name: (abs(scores[name]), name))
        if scores[symbol] == 0:
            return {name: 0 for name in self.symbols}
        out = {name: 0 for name in self.symbols}
        out[symbol] = _sign(scores[symbol])
        return out


def v3_strategies() -> tuple:
    """Frozen before the v3 development run. Not chosen from holdout results."""

    primary = (PRIMARY_SYMBOL,)
    both = (PRIMARY_SYMBOL, SECOND_SYMBOL)
    return (
        NoTrade(),
        Breakout("breakout-n20", BREAKOUT_LENGTH, BREAKOUT_MAX_HOLD, primary),
        MeanReversion("meanrev-l20", MEANREV_LOOKBACK, MEANREV_MAX_HOLD, primary),
        VolAwareTrend("diversify-vol", TREND_LOOKBACK, both, VOL_ENTRY_TICKS),
        HysteresisTrend("trend-hysteresis", TREND_LOOKBACK, primary),
        SelectiveReversion("range-selective"),
        RegimeAlloc("regime-alloc"),
    )


def v4_strategies() -> tuple:
    """Two cost-aware alternatives plus controls. Thresholds are predeclared, not fit."""

    primary = (PRIMARY_SYMBOL,)
    both = (PRIMARY_SYMBOL, SECOND_SYMBOL)
    return (
        NoTrade(),
        Breakout("breakout-n20", BREAKOUT_LENGTH, BREAKOUT_MAX_HOLD, primary),
        MeanReversion("meanrev-l20", MEANREV_LOOKBACK, MEANREV_MAX_HOLD, primary),
        VolAwareTrend("diversify-vol", TREND_LOOKBACK, both, VOL_ENTRY_TICKS),
        CostThresholdTrend("trend-cost-threshold", TREND_LOOKBACK, primary),
        SlowTurnover("slow-turnover"),
    )


class CostThresholdTrend(Trend):
    """Enter only when the completed move is at least six ticks.

    Six ticks is about two round trips of the frozen base cost (14 currency
    units, tick value 5) and was set before this run. It is not a searched value.
    """

    def __init__(self, name: str, lookback: int, symbols: tuple[str, ...]) -> None:
        super().__init__(name, lookback, symbols)
        self.minimum_ticks = 6

    def targets(self, history: Mapping[str, Sequence[Bar]], view: StrategyView) -> dict[str, int]:
        desired: dict[str, int] = {}
        for symbol in self.symbols:
            bars = history.get(symbol, ())
            current = view.quantity.get(symbol, 0)
            if len(bars) <= self.lookback:
                desired[symbol] = 0
                continue
            delta = bars[-1].close_ticks - bars[-1 - self.lookback].close_ticks
            if abs(delta) < self.minimum_ticks:
                desired[symbol] = _sign(current) if current and _sign(delta) == _sign(current) else 0
            else:
                desired[symbol] = _sign(delta)
        return desired


class SlowTurnover(Trend):
    """Sixty-bar direction that changes only after ten agreeing completed bars."""

    def __init__(self, name: str) -> None:
        super().__init__(name, 60, (PRIMARY_SYMBOL,))
        self.budget = 10

    def targets(self, history: Mapping[str, Sequence[Bar]], view: StrategyView) -> dict[str, int]:
        bars = history.get(PRIMARY_SYMBOL, ())
        current = view.quantity.get(PRIMARY_SYMBOL, 0)
        if len(bars) <= self.lookback or not _sign_agrees(bars, self.lookback, self.budget):
            return {PRIMARY_SYMBOL: current}
        delta = bars[-1].close_ticks - bars[-1 - self.lookback].close_ticks
        return {PRIMARY_SYMBOL: _sign(delta)}


def _mad(bars: Sequence[Bar]) -> float:
    closes = [bar.close_ticks for bar in bars]
    center = sum(closes) / len(closes)
    return sum(abs(close - center) for close in closes) / len(closes)


def _normalized_move(bars: Sequence[Bar], lookback: int) -> float | None:
    if len(bars) <= lookback:
        return None
    delta = bars[-1].close_ticks - bars[-1 - lookback].close_ticks
    changes = [
        abs(bars[index].close_ticks - bars[index - 1].close_ticks)
        for index in range(len(bars) - lookback, len(bars))
        if index > 0
    ]
    scale = sum(changes) / len(changes) if changes else 0
    if scale == 0:
        return float(_sign(delta))
    return delta / scale


def _sign_agrees(bars: Sequence[Bar], lookback: int, bars_required: int) -> bool:
    if len(bars) < lookback + bars_required:
        return False
    signs = []
    for offset in range(bars_required):
        end = len(bars) - offset
        delta = bars[end - 1].close_ticks - bars[end - 1 - lookback].close_ticks
        signs.append(_sign(delta))
    return signs[0] != 0 and all(item == signs[0] for item in signs)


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
