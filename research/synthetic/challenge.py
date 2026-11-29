"""Strategy-agnostic challenge paths. The legacy generator is unchanged.

Parameters below were frozen before any v3 result. They are not a calibrated
market and they are not adjusted to make a candidate profitable.

``martingale`` is a zero-drift, zero-persistence null. ``positive_control``
adds a momentum term that a completed-bar trend can see; it is a sanity check
that the pipeline can record a built-in edge, not evidence of a market edge.
``challenge`` draws a new world per seed, including negative drifts and a
zero-persistence draw. Jumps are independent across symbols. Tick rounding can
leave a small residual bias.
"""

from __future__ import annotations

import random
from datetime import date

from research.synthetic.market import session_dates
from research.synthetic.spec import BARS_PER_SESSION, SERIES_START, START_TICKS
from research.synthetic.types import Bar, Session

# Frozen challenge settings. Do not retune these after looking at results.
POSITIVE_EDGE_TICKS = 0.8
CHALLENGE_ZERO_PERSISTENCE_PROBABILITY = 0.3
MIXTURE_TAIL_PROBABILITY = 0.1
MIXTURE_TAIL_SCALE = 4.0


def generate_challenge(
    family: str,
    seed: int,
    calendar_days: int,
    start: date = SERIES_START,
) -> tuple[Session, ...]:
    if family not in {"martingale", "challenge", "positive_control"}:
        raise ValueError(f"unknown challenge family {family}")
    rng = random.Random(seed)
    world = _world(rng, family)
    dates = session_dates(start, calendar_days)
    symbols = tuple(START_TICKS)
    previous = dict(START_TICKS)
    latent = {symbol: 0.0 for symbol in symbols}
    closes = {symbol: [] for symbol in symbols}
    sessions: list[Session] = []
    for session_index, session_date in enumerate(dates):
        bars = {symbol: [] for symbol in symbols}
        for bar_index in range(BARS_PER_SESSION):
            shocks = _mixture_shocks(rng, world["rho"])
            jumps = {symbol: _jump(rng, world) for symbol in symbols}
            for index, symbol in enumerate(symbols):
                latent[symbol] = world["persistence"] * latent[symbol] + shocks[index]
                pull = world["reversion"] * (START_TICKS[symbol] - previous[symbol]) / 50.0
                edge = _edge(family, closes[symbol])
                vol = world["vol"] * (1.0 + world["vol_cycle"] * _cycle(session_index, bar_index))
                delta = world["drift"][symbol] + latent[symbol] + pull + edge + jumps[symbol]
                close_ticks = previous[symbol] + int(round(vol * 0.15 * latent[symbol] + delta))
                open_ticks = previous[symbol] + int(round(jumps[symbol]))
                wick = max(1, int(round(abs(rng.gauss(0.0, 1.0)) * world["vol"] / 4.0)))
                high_ticks = max(open_ticks, close_ticks) + wick
                low_ticks = min(open_ticks, close_ticks) - wick
                open_ticks, high_ticks, low_ticks, close_ticks = _positive(
                    open_ticks, high_ticks, low_ticks, close_ticks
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
                bars[symbol].append(bar)
                previous[symbol] = close_ticks
                closes[symbol].append(close_ticks)
        sessions.append(
            Session(
                session_date,
                session_index,
                {symbol: tuple(bars[symbol]) for symbol in symbols},
            )
        )
    return tuple(sessions)


def _world(rng: random.Random, family: str) -> dict:
    if family == "martingale":
        return {
            "drift": {"SYN-A": 0.0, "SYN-B": 0.0},
            "persistence": 0.0,
            "reversion": 0.0,
            "vol": 8.0,
            "vol_cycle": 0.0,
            "rho": 0.0,
            "jump_probability": 0.02,
            "jump_scale": 8.0,
        }
    if family == "positive_control":
        return {
            "drift": {"SYN-A": 0.0, "SYN-B": 0.0},
            "persistence": 0.2,
            "reversion": 0.0,
            "vol": 8.0,
            "vol_cycle": 0.25,
            "rho": 0.2,
            "jump_probability": 0.01,
            "jump_scale": 6.0,
        }
    persistence = 0.0 if rng.random() < CHALLENGE_ZERO_PERSISTENCE_PROBABILITY else rng.uniform(0.0, 0.85)
    return {
        "drift": {"SYN-A": rng.uniform(-0.2, 0.2), "SYN-B": rng.uniform(-0.2, 0.2)},
        "persistence": persistence,
        "reversion": rng.uniform(0.0, 0.4),
        "vol": rng.uniform(4.0, 14.0),
        "vol_cycle": rng.uniform(0.0, 0.5),
        "rho": rng.uniform(-0.2, 0.7),
        "jump_probability": rng.uniform(0.0, 0.08),
        "jump_scale": rng.uniform(4.0, 18.0),
    }


def _mixture_shocks(rng: random.Random, rho: float) -> tuple[float, float]:
    left = _mixture(rng)
    right = _mixture(rng)
    other = rho * left + (1 - rho * rho) ** 0.5 * right
    return left, other


def _mixture(rng: random.Random) -> float:
    shock = rng.gauss(0.0, 1.0)
    if rng.random() < MIXTURE_TAIL_PROBABILITY:
        shock *= MIXTURE_TAIL_SCALE
    return shock


def _jump(rng: random.Random, world: dict) -> float:
    if rng.random() >= world["jump_probability"]:
        return 0.0
    return rng.choice((-1.0, 1.0)) * world["jump_scale"]


def _edge(family: str, closes: list[int]) -> float:
    if family != "positive_control" or len(closes) <= 20:
        return 0.0
    delta = closes[-1] - closes[-21]
    if delta > 0:
        return POSITIVE_EDGE_TICKS
    if delta < 0:
        return -POSITIVE_EDGE_TICKS
    return 0.0


def _cycle(session_index: int, bar_index: int) -> float:
    # Bounded oscillation. It does not encode a future regime label.
    phase = (session_index * BARS_PER_SESSION + bar_index) % 40
    return 1.0 if phase < 20 else -1.0


def _positive(open_ticks: int, high_ticks: int, low_ticks: int, close_ticks: int) -> tuple[int, int, int, int]:
    """Biased diagnostic repair. Do not use this for holdout paths.

    Shifting every price by ``1 - low`` rewrites the open after the wick and
    the close exist, and it pushes paths up when they touch the boundary.
    ``generate_causal`` is the replacement. This function stays so the v3
    challenge paths remain reproducible.
    """

    if low_ticks >= 1:
        return open_ticks, high_ticks, low_ticks, close_ticks
    shift = 1 - low_ticks
    return open_ticks + shift, high_ticks + shift, low_ticks + shift, close_ticks + shift
