"""Deterministic invented OHLC paths on an integer tick grid.

The generator uses ``random.Random`` only. It does not read a file or open
a network connection. Paths are not samples from a real market.
"""

from __future__ import annotations

import hashlib
import math
import random
from datetime import date, timedelta
from typing import Mapping, Sequence

from research.synthetic.spec import (
    ADVERSE_EXTRA_WICK,
    ADVERSE_GAP_TICKS,
    ADVERSE_VOL_SCALE,
    ADVERSE_WICK_PROBABILITY,
    BASE_VOL_TICKS,
    BARS_PER_SESSION,
    GAP_TICKS,
    INSTRUMENTS,
    INTRASESSION_GAP_PROBABILITY,
    MIXED_RHO,
    NULL_RHO,
    RANGE_PULL,
    REGIME_SESSIONS,
    SERIES_START,
    START_TICKS,
    TREND_DRIFT_TICKS,
    VOLATILE_GAP_PROBABILITY,
    VOLATILE_SCALE,
)
from research.synthetic.types import Bar, Instrument, Session


def session_dates(start: date, calendar_days: int) -> tuple[date, ...]:
    """Weekday dates in ``[start, start + calendar_days)``. No holidays."""

    if calendar_days < 1:
        raise ValueError("calendar_days must be positive")
    dates = []
    for offset in range(calendar_days):
        day = start + timedelta(days=offset)
        if day.weekday() < 5:
            dates.append(day)
    if not dates:
        raise ValueError("calendar window contains no weekdays")
    return tuple(dates)


def shock_pair(z_a: float, z_b: float, rho: float) -> tuple[float, float]:
    """Return correlated standard shocks. ``rho`` 0 leaves the draws independent."""

    if not -1 <= rho <= 1:
        raise ValueError("rho must be between -1 and 1")
    other = rho * z_a + math.sqrt(1 - rho * rho) * z_b
    return z_a, other


def regime_name(kind: str, session_index: int) -> str:
    """Predeclared regime label for one session.

    ``mixed`` cycles trend, range, and volatile every ``REGIME_SESSIONS``
    sessions. ``null`` and ``adverse`` stay on one label.
    """

    if kind == "null":
        return "null"
    if kind == "adverse":
        return "adverse"
    if kind != "mixed":
        raise ValueError(f"unknown generator kind {kind}")
    order = ("trend", "range", "volatile")
    return order[(session_index // REGIME_SESSIONS) % len(order)]


def path_digest(sessions: Sequence[Session]) -> str:
    """Short hash of the tick path so a rerun can be checked without storing prices."""

    lines = []
    for session in sessions:
        for symbol in sorted(session.bars):
            for bar in session.bars[symbol]:
                lines.append(
                    f"{symbol},{session.session_date.isoformat()},{bar.bar_index},"
                    f"{bar.open_ticks},{bar.high_ticks},{bar.low_ticks},{bar.close_ticks}"
                )
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:16]


def generate_market(
    kind: str,
    seed: int,
    calendar_days: int,
    start: date = SERIES_START,
    symbols: Sequence[str] = (tuple(INSTRUMENTS)[0], tuple(INSTRUMENTS)[1]),
) -> tuple[Session, ...]:
    """Build one two-instrument path.

    ``kind`` is ``mixed``, ``null``, or ``adverse``. The same seed and kind
    always return the same sessions.
    """

    if kind not in {"mixed", "null", "adverse"}:
        raise ValueError(f"unknown generator kind {kind}")
    if tuple(symbols) != tuple(START_TICKS):
        raise ValueError("this generator builds SYN-A and SYN-B in that order")
    dates = session_dates(start, calendar_days)
    rho = NULL_RHO if kind == "null" else MIXED_RHO
    rng = random.Random(seed)
    previous = dict(START_TICKS)
    session_open = dict(START_TICKS)
    previous_move = {symbol: 0 for symbol in symbols}
    sessions: list[Session] = []

    for session_index, session_date in enumerate(dates):
        regime = regime_name(kind, session_index)
        bars = {symbol: [] for symbol in symbols}
        anchors = dict(previous)
        for bar_index in range(BARS_PER_SESSION):
            gap = _gap(
                rng,
                kind,
                regime,
                bar_index,
                session_index,
                previous_move,
            )
            z_a = rng.gauss(0.0, 1.0)
            z_b = rng.gauss(0.0, 1.0)
            shocks = shock_pair(z_a, z_b, rho)
            vol = _volatility(regime)
            drift = TREND_DRIFT_TICKS if regime == "trend" else 0
            for symbol_index, symbol in enumerate(symbols):
                open_ticks = previous[symbol] + gap
                close_ticks = open_ticks + drift + int(round(vol * shocks[symbol_index]))
                if regime == "range":
                    close_ticks = int(
                        round(close_ticks * (1 - RANGE_PULL) + anchors[symbol] * RANGE_PULL)
                    )
                up_wick, down_wick = _wicks(rng, regime, vol)
                high_ticks = max(open_ticks, close_ticks) + up_wick
                low_ticks = min(open_ticks, close_ticks) - down_wick
                open_ticks, high_ticks, low_ticks, close_ticks = _keep_positive(
                    open_ticks, high_ticks, low_ticks, close_ticks
                )
                if bar_index == 0:
                    session_open[symbol] = open_ticks
                bar = Bar(
                    symbol=symbol,
                    session_date=session_date,
                    session_index=session_index,
                    bar_index=bar_index,
                    open_ticks=open_ticks,
                    high_ticks=high_ticks,
                    low_ticks=low_ticks,
                    close_ticks=close_ticks,
                )
                bar.check()
                bars[symbol].append(bar)
                previous[symbol] = close_ticks
        for symbol in symbols:
            previous_move[symbol] = previous[symbol] - session_open[symbol]
        sessions.append(
            Session(
                session_date=session_date,
                session_index=session_index,
                bars={symbol: tuple(bars[symbol]) for symbol in symbols},
            )
        )
    return tuple(sessions)


def instruments_for(symbols: Sequence[str]) -> Mapping[str, Instrument]:
    return {symbol: INSTRUMENTS[symbol] for symbol in symbols}


def _volatility(regime: str) -> int:
    if regime == "volatile":
        return BASE_VOL_TICKS * VOLATILE_SCALE
    if regime == "adverse":
        return BASE_VOL_TICKS * ADVERSE_VOL_SCALE
    if regime == "range":
        return max(1, BASE_VOL_TICKS // 2)
    return BASE_VOL_TICKS


def _gap(
    rng: random.Random,
    kind: str,
    regime: str,
    bar_index: int,
    session_index: int,
    previous_move: Mapping[str, int],
) -> int:
    if session_index == 0 and bar_index == 0:
        return 0
    if kind == "null":
        return 0
    if kind == "adverse" and bar_index == 0:
        move = previous_move.get(next(iter(previous_move)), 0)
        sign = -1 if move > 0 else 1 if move < 0 else -1
        return sign * ADVERSE_GAP_TICKS
    if bar_index == 0 and regime == "volatile" and rng.random() < VOLATILE_GAP_PROBABILITY:
        return rng.choice((-1, 1)) * GAP_TICKS
    probability = INTRASESSION_GAP_PROBABILITY[regime]
    if bar_index > 0 and probability > 0 and rng.random() < probability:
        return rng.choice((-1, 1)) * GAP_TICKS
    return 0


def _wicks(rng: random.Random, regime: str, vol: int) -> tuple[int, int]:
    scale = max(1, vol // 2)
    up = abs(int(round(abs(rng.gauss(0.0, 1.0)) * scale)))
    down = abs(int(round(abs(rng.gauss(0.0, 1.0)) * scale)))
    if regime == "adverse" and rng.random() < ADVERSE_WICK_PROBABILITY:
        up += ADVERSE_EXTRA_WICK
        down += ADVERSE_EXTRA_WICK
    return up, down


def _keep_positive(open_ticks: int, high_ticks: int, low_ticks: int, close_ticks: int) -> tuple[int, int, int, int]:
    if low_ticks >= 1:
        return open_ticks, high_ticks, low_ticks, close_ticks
    shift = 1 - low_ticks
    return open_ticks + shift, high_ticks + shift, low_ticks + shift, close_ticks + shift
