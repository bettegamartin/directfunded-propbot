"""Three preregistered MES development variants.

Importing this module does not construct QuantBook and does not request history.
No threshold here was chosen by searching a result. MNQ is not requested.

The frozen failed-break exit compares current.bar_index with 8. bar_index is
the half-hour index inside the session. It is not the number of bars since
the fill. A signal whose bar_index is 6 is still held when the current bar
is 7, and the target goes flat when the current bar is 8. That is two session
bars after the signal, not eight bars of holding. orb-hold is different: it
uses view.bars_open, which counts completed bars since the fill. The stop
variants call those same target functions and do not change the exit.

A protective stop is taken from the completed bars and from the entry open.
It is not widened, and it is not moved. If the distance is already through
the structure, or if it is wider than four round trips rounded up to a tick,
the entry is skipped. Four MES round trips are 14 dollars, which is 12 ticks.
"""

import math

from qc_constants import (
    COMMISSION,
    HOLD_CAP,
    LAST_BAR,
    ROUND_TRIP_TICKS,
    SLIP_TICKS,
    STOP_TICKS,
    SYN,
)
from qc_hypotheses import make_rules
from qc_session import OrbHold, _at, _last, _prior_close, _sign

CANDIDATES = ("failed-break-stop", "orb-hold-stop", "gap-fade")
BASELINES = ("failed-break", "orb-hold", "gap-fade-stop8")
FAILED_BREAK_HOLD = (
    "failed-break holds while current.bar_index < 8. "
    "bar_index counts half-hours from the session open, not bars since the fill."
)


def risk_cap_ticks(spec):
    """Four round trips, rounded up to a whole tick."""

    round_trip = 2.0 * (COMMISSION + SLIP_TICKS * spec["tick_dollars"])
    return int(math.ceil((4.0 * round_trip) / spec["tick_dollars"] - 1e-9))


def fixed_eight(history, side, entry, tick, spec):
    """The published 8-tick stop. It does not read the path after the signal."""

    del history, side, entry, tick, spec
    return STOP_TICKS


def allow_entry(name, history, side, entry, tick):
    """Gap-fade also requires room from the entry open back to the prior close."""

    if name not in ("gap-fade", "gap-fade-stop8"):
        return True
    if not history or side not in (-1, 1):
        return False
    prior = _prior_close(history, history[-1].session_index)
    if prior is None or tick <= 0:
        return False
    entry_ticks = int(round(entry / tick))
    return side * (prior - entry_ticks) >= ROUND_TRIP_TICKS


def structure_stop(name, history, side, entry, tick, spec):
    """Ticks of initial risk, or None when the entry is refused."""

    if not history or side == 0 or tick <= 0:
        return None
    last = history[-1]
    if name == "failed-break-stop":
        stop_price = _failed_level(history, last, side, tick)
    elif name == "orb-hold-stop":
        stop_price = _opening_level(history, last, side, tick)
    elif name == "gap-fade":
        stop_price = _opening_level(history, last, side, tick)
    else:
        return None
    if stop_price is None:
        return None
    return _ticks_beyond(entry, stop_price, side, tick, risk_cap_ticks(spec))


def _ticks_beyond(entry, stop_price, side, tick, cap):
    adverse = (entry - stop_price) if side > 0 else (stop_price - entry)
    if adverse <= 0:
        return None
    ticks = int(math.ceil((adverse / tick) - 1e-9))
    if ticks < 1 or ticks > cap:
        return None
    return ticks


def _failed_level(history, last, side, tick):
    current = [
        bar for bar in history
        if bar.session_index == last.session_index
        and 0 < bar.bar_index <= last.bar_index
    ]
    if not current:
        return None
    if side < 0:
        return (max(bar.high_ticks for bar in current) + 1) * tick
    return (min(bar.low_ticks for bar in current) - 1) * tick


def _opening_level(history, last, side, tick):
    opening = _at(
        [bar for bar in history if bar.session_index == last.session_index],
        0,
    )
    if opening is None:
        return None
    if side < 0:
        return (opening.high_ticks + 1) * tick
    return (opening.low_ticks - 1) * tick


class GapFade:
    """Fade a gap only after the opening half-hour has rejected it.

    The gap is the opening print against the prior close, and it must already
    clear the frozen 6-tick round-trip floor. The completed bar must close
    back toward that prior close and must close on the original side of it.
    Intrabar touches do not establish an ordered path. At the next open,
    the remaining directional room must still clear the frozen floor. The fill is
    the next open. One entry. There is no re-entry. The target is the prior
    close, and the session end flattens whatever remains. This is not the
    opposite of gap-continue: a bar that closes with the gap is not a trade.
    It is not gap-hold or gap-once, which fade the open without this completed
    rejection and use a halfway or hold-to-close exit. It is not the six-bucket
    gap-reversal, which has no remaining-distance check and can stay on later
    bars.
    """

    name = "gap-fade"

    def targets(self, history, view):
        bars = history.get(SYN, ())
        current = _last(bars)
        if current is None or current.bar_index >= LAST_BAR:
            return {SYN: 0}
        held = view.quantity.get(SYN, 0)
        found = _rejection(bars, current.session_index)
        if held:
            if found is None or _filled(current, found):
                return {SYN: 0}
            return {SYN: held}
        if found is None or current.bar_index != 0:
            return {SYN: 0}
        return {SYN: found[0]}


def _rejection(bars, session_index):
    current = [bar for bar in bars if bar.session_index == session_index]
    opening = _at(current, 0)
    prior = _prior_close(bars, session_index)
    if opening is None or prior is None:
        return None
    gap = opening.open_ticks - prior
    if abs(gap) < ROUND_TRIP_TICKS:
        return None
    direction = -_sign(gap)
    if direction == 0 or _sign(opening.close_ticks - opening.open_ticks) != direction:
        return None
    if direction > 0 and opening.close_ticks >= prior:
        return None
    if direction < 0 and opening.close_ticks <= prior:
        return None
    return direction, prior


def _filled(current, found):
    direction, prior = found
    if direction > 0:
        return current.close_ticks >= prior
    return current.close_ticks <= prior


def arms():
    """Candidate and matched 8-tick arm. The arm is not a fourth candidate."""

    frozen = {rule.name: rule for rule in make_rules()}
    fade = GapFade()
    return (
        {
            "name": "failed-break",
            "rule": frozen["failed-break"],
            "planner": fixed_eight,
            "candidate": False,
        },
        {
            "name": "failed-break-stop",
            "rule": frozen["failed-break"],
            "planner": _planned("failed-break-stop"),
            "candidate": True,
        },
        {
            "name": "orb-hold",
            "rule": OrbHold("orb-hold"),
            "planner": fixed_eight,
            "candidate": False,
        },
        {
            "name": "orb-hold-stop",
            "rule": OrbHold("orb-hold"),
            "planner": _planned("orb-hold-stop"),
            "candidate": True,
        },
        {
            "name": "gap-fade-stop8",
            "rule": _Named(fade, "gap-fade-stop8"),
            "planner": fixed_eight,
            "candidate": False,
        },
        {
            "name": "gap-fade",
            "rule": fade,
            "planner": _planned("gap-fade"),
            "candidate": True,
        },
    )


class _Named:
    """Same targets, with the comparison arm's name."""

    def __init__(self, rule, name):
        self.rule = rule
        self.name = name

    def targets(self, history, view):
        return self.rule.targets(history, view)


def _planned(name):
    def planner(history, side, entry, tick, spec):
        return structure_stop(name, history, side, entry, tick, spec)

    return planner


def hold_cap():
    return HOLD_CAP
