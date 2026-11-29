"""Session-bucket paths for the pre-registered intraday hypotheses.

Six bars are a coarse diagnostic. The first-bucket return used by that study
runs from the open of bar 0 to the close of bar 1, which is 60 minutes, not
the published 30-minute half-hour. `research.synthetic.rth` is the corrected
clock. This module is unchanged so the saved session study can be rerun.
SYN-A and SYN-B are invented series, not listed futures. The generator may
plant a first-to-last coefficient, a gap fill, or a cross-instrument lead.
Strategies never receive those coefficients.

Coefficients were written down before the session study ran. They are not a
fit to a market, and they are not Gao's published estimates.
"""

from __future__ import annotations

import random
from datetime import date

from research.synthetic.causal import causal_bar
from research.synthetic.market import session_dates
from research.synthetic.spec import BARS_PER_SESSION, SERIES_START
from research.synthetic.types import Bar, Session

STARTS = {"SYN-A": 5_000, "SYN-B": 4_000}
VOL_TICKS = {"SYN-A": 8, "SYN-B": 14}
SYMBOLS = ("SYN-A", "SYN-B")

# rho: last-bucket innovation includes this multiple of the first-bucket return.
# gap_fill: later buckets drift against the overnight gap. lead: SYN-A's last
# bucket includes this multiple of SYN-B's completed first-bucket return.
FAMILIES: dict[str, dict[str, float]] = {
    "null": {"rho": 0.0, "gap_fill": 0.0, "lead": 0.0, "jump_p": 0.02},
    "weak": {"rho": 0.15, "gap_fill": 0.0, "lead": 0.0, "jump_p": 0.02},
    "strong": {"rho": 0.8, "gap_fill": 0.0, "lead": 0.0, "jump_p": 0.0},
    "inverted": {"rho": -0.5, "gap_fill": 0.0, "lead": 0.0, "jump_p": 0.02},
    "gap-revert": {"rho": 0.0, "gap_fill": 0.6, "lead": 0.0, "jump_p": 0.02},
    "lead": {"rho": 0.0, "gap_fill": 0.0, "lead": 0.6, "jump_p": 0.0},
}
DEV_FAMILIES = ("null", "weak", "strong", "inverted")
# `lead` is withheld from the development grid. Thresholds do not see it.
EVAL_FAMILIES = DEV_FAMILIES + ("gap-revert", "lead")


def generate_session_market(
    family: str,
    seed: int,
    calendar_days: int,
    start: date = SERIES_START,
) -> tuple[Session, ...]:
    if family not in FAMILIES:
        raise ValueError(f"unknown session family {family}")
    spec = FAMILIES[family]
    rng = random.Random(seed)
    previous = dict(STARTS)
    sessions: list[Session] = []
    for session_index, session_date in enumerate(session_dates(start, calendar_days)):
        scale = {symbol: (2.0 if rng.random() < 0.2 else 1.0) for symbol in SYMBOLS}
        drafted: dict[str, list[tuple[int, int, int, int]]] = {}
        first_return: dict[str, int] = {}
        for symbol in SYMBOLS:
            drafted[symbol] = _prefix(rng, previous[symbol], scale[symbol] * VOL_TICKS[symbol], spec)
            first_return[symbol] = drafted[symbol][1][3] - drafted[symbol][0][0]
        for symbol in SYMBOLS:
            lead = spec["lead"] * first_return["SYN-B"] if symbol == "SYN-A" else 0.0
            innovation = int(round(spec["rho"] * first_return[symbol] + lead + rng.gauss(0, scale[symbol] * VOL_TICKS[symbol])))
            previous_close = drafted[symbol][-1][3]
            drafted[symbol].append(_one(previous_close, innovation, rng))
            previous[symbol] = drafted[symbol][-1][3]
        bars = {}
        for symbol in SYMBOLS:
            built = []
            for bar_index, ohlc in enumerate(drafted[symbol]):
                bar = Bar(symbol, session_date, session_index, bar_index, *ohlc)
                bar.check()
                built.append(bar)
            if len(built) != BARS_PER_SESSION:
                raise RuntimeError("session bucket count drifted")
            bars[symbol] = tuple(built)
        sessions.append(Session(session_date, session_index, bars))
    return tuple(sessions)


def _prefix(rng: random.Random, previous_close: int, vol: float, spec: dict[str, float]) -> list[tuple[int, int, int, int]]:
    gap = int(round(rng.gauss(0, vol)))
    rows = [_open_bar(previous_close, gap, int(round(rng.gauss(0, vol) - 0.2 * spec["gap_fill"] * gap)), rng)]
    fill_each = spec["gap_fill"] * gap / 3.0
    for _bar_index in range(1, BARS_PER_SESSION - 1):
        jump_extra = 0
        if rng.random() < spec["jump_p"]:
            jump_extra = int(round(rng.choice((-1.0, 1.0)) * vol * 3))
        innovation = int(round(rng.gauss(0, vol) - fill_each + jump_extra))
        rows.append(_one(rows[-1][3], innovation, rng))
    return rows


def _open_bar(previous_close: int, gap: int, innovation: int, rng: random.Random) -> tuple[int, int, int, int]:
    return _print(causal_bar(previous_close, gap, innovation, _wick(rng), _wick(rng)))


def _one(previous_close: int, innovation: int, rng: random.Random, jump: int = 0) -> tuple[int, int, int, int]:
    return _print(causal_bar(previous_close, jump, innovation, _wick(rng), _wick(rng)))


def _print(bar: tuple[int, int, int, int, bool]) -> tuple[int, int, int, int]:
    return bar[0], bar[1], bar[2], bar[3]


def _wick(rng: random.Random) -> int:
    return int(abs(rng.gauss(0.0, 1.0)))
