"""Causal price paths. The open is fixed before the bar's high, low, and close.

``research.synthetic.challenge`` remains the biased v3 diagnostic. This module
does not rewrite an open after seeing the wick. Prices are positive integers
started far from 1. A bar that would print a non-positive open or close is
counted and pinned on that bar only. It does not shift earlier bars. The
no-edge tests use paths that do not hit that boundary.

Jump, drift, persistence, and a time-varying correlation live in this
generator. Strategies receive only completed bars.
"""

from __future__ import annotations

import random
from datetime import date

from research.synthetic.market import session_dates
from research.synthetic.spec import BARS_PER_SESSION, SERIES_START, START_TICKS
from research.synthetic.types import Bar, CostModel, Session

CAUSAL_EDGE_TICKS = 0.8
# Base cost is 2 currency units per side and 1 tick of slippage. Tick value is 5.
# One round trip costs 14. A position held for one 6-bar session breaks even at
# 14 / (6 * 5) ticks of edge per bar before the account fee.
SESSION_HOLD_BARS = BARS_PER_SESSION


def round_trip_cost(cost: CostModel, tick_value: int) -> int:
    return 2 * cost.commission + 2 * cost.slippage_ticks * tick_value


def break_even_edge_per_bar(cost: CostModel, tick_value: int, hold_bars: int = SESSION_HOLD_BARS) -> float:
    """Edge, in ticks per bar, that pays one round trip over ``hold_bars`` before the activation fee."""

    if hold_bars < 1 or tick_value < 1:
        raise ValueError("hold and tick value must be positive")
    return round_trip_cost(cost, tick_value) / (hold_bars * tick_value)


def causal_bar(previous_close: int, jump: int, innovation: int, wick_up: int, wick_down: int) -> tuple[int, int, int, int, bool]:
    """Return open, high, low, close, and whether this bar pinned a non-positive print.

    The open depends only on ``previous_close`` and ``jump``.
    """

    pinned = False
    open_ticks = previous_close + jump
    close_ticks = open_ticks + innovation
    if open_ticks < 1:
        open_ticks = 1
        pinned = True
    if close_ticks < 1:
        close_ticks = 1
        pinned = True
    high_ticks = max(open_ticks, close_ticks) + max(0, wick_up)
    low_ticks = min(open_ticks, close_ticks) - max(0, wick_down)
    if low_ticks < 1:
        low_ticks = 1
    return open_ticks, high_ticks, low_ticks, close_ticks, pinned


def generate_causal(
    family: str,
    seed: int,
    calendar_days: int,
    start: date = SERIES_START,
    edge_ticks: float = CAUSAL_EDGE_TICKS,
) -> tuple[Session, ...]:
    if family not in {"martingale", "challenge", "positive", "ladder"}:
        raise ValueError(f"unknown causal family {family}")
    rng = random.Random(seed)
    world = _world(rng, family, edge_ticks)
    dates = session_dates(start, calendar_days)
    symbols = tuple(START_TICKS)
    previous = dict(START_TICKS)
    latent = {symbol: 0.0 for symbol in symbols}
    closes = {symbol: [] for symbol in symbols}
    rho = 0.0
    sessions: list[Session] = []
    for session_index, session_date in enumerate(dates):
        built = {symbol: [] for symbol in symbols}
        for bar_index in range(BARS_PER_SESSION):
            rho = max(-0.8, min(0.8, 0.9 * rho + rng.uniform(-0.08, 0.08)))
            shocks = _shocks(rng, rho)
            for index, symbol in enumerate(symbols):
                jump = _jump(rng, world)
                latent[symbol] = world["persistence"] * latent[symbol] + shocks[index]
                edge = _edge(family, closes[symbol], world["edge_ticks"])
                innovation = int(round(world["drift"][symbol] + latent[symbol] + edge))
                wick_up = int(abs(rng.gauss(0.0, 1.0)) * 2)
                wick_down = int(abs(rng.gauss(0.0, 1.0)) * 2)
                open_ticks, high_ticks, low_ticks, close_ticks, _pinned = causal_bar(
                    previous[symbol], jump, innovation, wick_up, wick_down
                )
                bar = Bar(
                    symbol,
                    session_date,
                    session_index,
                    bar_index,
                    open_ticks,
                    high_ticks,
                    low_ticks,
                    close_ticks,
                )
                bar.check()
                built[symbol].append(bar)
                previous[symbol] = close_ticks
                closes[symbol].append(close_ticks)
        sessions.append(
            Session(session_date, session_index, {symbol: tuple(built[symbol]) for symbol in symbols})
        )
    return tuple(sessions)


def _world(rng: random.Random, family: str, edge_ticks: float) -> dict[str, object]:
    zero = {"SYN-A": 0.0, "SYN-B": 0.0}
    if family == "martingale":
        return {"drift": zero, "persistence": 0.0, "edge_ticks": 0.0, "jump_probability": 0.0, "jump_scale": 0.0}
    if family == "ladder":
        return {"drift": zero, "persistence": 0.0, "edge_ticks": edge_ticks, "jump_probability": 0.0, "jump_scale": 0.0}
    if family == "positive":
        return {
            "drift": zero,
            "persistence": 0.0,
            "edge_ticks": edge_ticks,
            "jump_probability": 0.01,
            "jump_scale": 6.0,
        }
    return {
        "drift": {"SYN-A": rng.uniform(-0.15, 0.15), "SYN-B": rng.uniform(-0.15, 0.15)},
        "persistence": 0.0 if rng.random() < 0.3 else rng.uniform(0.0, 0.8),
        "edge_ticks": 0.0,
        "jump_probability": rng.uniform(0.0, 0.06),
        "jump_scale": rng.uniform(4.0, 16.0),
    }


def _shocks(rng: random.Random, rho: float) -> tuple[float, float]:
    left = rng.gauss(0.0, 1.0)
    right = rng.gauss(0.0, 1.0)
    return left, rho * left + (1 - rho * rho) ** 0.5 * right


def _jump(rng: random.Random, world: dict[str, object]) -> int:
    probability = float(world["jump_probability"])
    if rng.random() >= probability:
        return 0
    scale = float(world["jump_scale"])
    return int(round(rng.choice((-1.0, 1.0)) * scale))


def _edge(family: str, closes: list[int], edge_ticks: float) -> float:
    if family == "ladder":
        return edge_ticks
    if family != "positive" or len(closes) <= 20:
        return 0.0
    delta = closes[-1] - closes[-21]
    if delta > 0:
        return edge_ticks
    if delta < 0:
        return -edge_ticks
    return 0.0
