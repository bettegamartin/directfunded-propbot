"""Thirteen-bar invented regular session. Each bar is 30 minutes.

Bar 0 is the opening half-hour. Bar 12 is the final half-hour. The overnight
gap is bar 0's open minus the prior close. A last-bucket order is decided
only after bar 11 has closed, so the fill is the next open, not that close.
Nothing here is a listed future. SYN-M is an invented micro-like unit: one
currency unit per tick. Ten of those units are the labelled mini-equivalent
and are not traded. SYN-N is a second invented book with the same tick value,
not a real micro and not the old high-tick SYN-B.
"""

from __future__ import annotations

import random
from datetime import date

from research.synthetic.causal import causal_bar, generate_causal
from research.synthetic.market import session_dates
from research.synthetic.spec import SERIES_START
from research.synthetic.types import Bar, Instrument, Session, StrategyView

RTH_BARS = 13
OPEN_BAR = 0
LAST_BAR = 12
# The last bucket is entered only once this bar has closed.
ENTRY_DECISION_BAR = 11
# Gap-once may stay in for this many completed bars after the open bar, then flat.
GAP_TIME_STOP = 6
# Half the gap, integer ticks. Predeclared, not searched.
GAP_TARGET_NUMERATOR = 1
GAP_TARGET_DENOMINATOR = 2
# One round trip of the walker's base cost at tick value 1: 2*2 + 2*1*1.
# Integer currency cannot hold a fractional exchange fee. This is not that fee.
ROUND_TRIP_TICKS = 6
# Fixed protective stop for the micro-like profile. Not a searched grid.
VOL_STOP_TICKS = 8
MINI_EQUIVALENT_TICKS = 10

SYN_M = "SYN-M"
SYN_N = "SYN-N"
SYMBOLS = (SYN_M, SYN_N)
STARTS = {SYN_M: 5_000, SYN_N: 4_000}
VOL_TICKS = {SYN_M: 8, SYN_N: 8}

MICRO = Instrument(
    SYN_M,
    1.0,
    1,
    "USD",
    "invented-rth-13x30m",
    "Invented micro-like unit, one currency unit per tick. Not MES and not one tenth of a listed mini.",
)
MICRO_BOOK = Instrument(
    SYN_N,
    1.0,
    1,
    "USD",
    "invented-rth-13x30m",
    "Second invented micro-like book, same tick value as SYN-M. Not a listed micro and not SYN-B.",
)

# rho multiplies the completed opening half-hour (close of bar 0 minus prior close)
# into the last bar only. gap_fill drifts the middle bars against the overnight gap.
FAMILIES: dict[str, dict[str, float]] = {
    "null": {"rho": 0.0, "gap_fill": 0.0, "jump_p": 0.02, "mixed": 0.0},
    "weak": {"rho": 0.15, "gap_fill": 0.0, "jump_p": 0.02, "mixed": 0.0},
    "strong": {"rho": 0.8, "gap_fill": 0.0, "jump_p": 0.0, "mixed": 0.0},
    "inverted": {"rho": -0.5, "gap_fill": 0.0, "jump_p": 0.02, "mixed": 0.0},
    "gap-weak": {"rho": 0.0, "gap_fill": 0.25, "jump_p": 0.02, "mixed": 0.0},
    "gap-revert": {"rho": 0.0, "gap_fill": 0.6, "jump_p": 0.02, "mixed": 0.0},
    "gap-continue": {"rho": 0.0, "gap_fill": -0.4, "jump_p": 0.02, "mixed": 0.0},
    "mixed": {"rho": 0.0, "gap_fill": 0.0, "jump_p": 0.05, "mixed": 1.0},
}
# Strong is a positive control and is not in the development grid.
DEV_FAMILIES = ("null", "weak", "gap-weak", "gap-revert")
EVAL_FAMILIES = ("null", "weak", "strong", "inverted", "gap-weak", "gap-revert", "gap-continue", "mixed")


def generate_rth(
    family: str,
    seed: int,
    calendar_days: int,
    start: date = SERIES_START,
) -> tuple[Session, ...]:
    sessions, _pins = _generate(family, seed, calendar_days, start)
    return sessions


def pin_count(family: str, seed: int, calendar_days: int) -> int:
    _sessions, pins = _generate(family, seed, calendar_days, SERIES_START)
    return pins


def _generate(family: str, seed: int, calendar_days: int, start: date) -> tuple[tuple[Session, ...], int]:
    if family not in FAMILIES:
        raise ValueError(f"unknown rth family {family}")
    base = FAMILIES[family]
    rng = random.Random(seed)
    previous = dict(STARTS)
    pins = 0
    sessions: list[Session] = []
    for session_index, session_date in enumerate(session_dates(start, calendar_days)):
        spec = _draw(rng, base)
        scale = {symbol: (2.0 if rng.random() < 0.2 else 1.0) for symbol in SYMBOLS}
        drafted: dict[str, list[tuple[int, int, int, int]]] = {}
        half: dict[str, int] = {}
        for symbol in SYMBOLS:
            rows, half_return, used = _prefix(rng, previous[symbol], scale[symbol] * VOL_TICKS[symbol], spec)
            drafted[symbol] = rows
            half[symbol] = half_return
            pins += used
        for symbol in SYMBOLS:
            vol = scale[symbol] * VOL_TICKS[symbol]
            innovation = int(round(spec["rho"] * half[symbol] + rng.gauss(0, vol)))
            bar, used = _one(drafted[symbol][-1][3], innovation, rng)
            drafted[symbol].append(bar)
            pins += used
            previous[symbol] = bar[3]
        bars: dict[str, tuple[Bar, ...]] = {}
        for symbol in SYMBOLS:
            built = []
            for bar_index, ohlc in enumerate(drafted[symbol]):
                bar = Bar(symbol, session_date, session_index, bar_index, *ohlc)
                bar.check()
                built.append(bar)
            if len(built) != RTH_BARS:
                raise RuntimeError("rth bar count drifted")
            bars[symbol] = tuple(built)
        sessions.append(Session(session_date, session_index, bars))
    return tuple(sessions), pins


def _draw(rng: random.Random, base: dict[str, float]) -> dict[str, float]:
    if base["mixed"] == 0.0:
        return base
    draw = rng.random()
    if draw < 0.4:
        rho, gap_fill = 0.0, 0.0
    elif draw < 0.55:
        rho, gap_fill = 0.15, 0.0
    elif draw < 0.7:
        rho, gap_fill = -0.5, 0.0
    elif draw < 0.85:
        rho, gap_fill = 0.0, 0.25
    else:
        rho, gap_fill = 0.0, -0.4
    return {"rho": rho, "gap_fill": gap_fill, "jump_p": base["jump_p"], "mixed": 1.0}


def _prefix(
    rng: random.Random,
    previous_close: int,
    vol: float,
    spec: dict[str, float],
) -> tuple[list[tuple[int, int, int, int]], int, int]:
    pins = 0
    gap = int(round(rng.gauss(0, vol)))
    open_noise = int(round(rng.gauss(0, vol) - 0.2 * spec["gap_fill"] * gap))
    first, used = _open_bar(previous_close, gap, open_noise, rng)
    pins += used
    rows = [first]
    half = first[3] - previous_close
    fill_each = spec["gap_fill"] * gap / 10.0
    for _index in range(1, LAST_BAR):
        extra = 0
        if rng.random() < spec["jump_p"]:
            extra = int(round(rng.choice((-1.0, 1.0)) * vol * 3))
        innovation = int(round(rng.gauss(0, vol) - fill_each + extra))
        bar, used = _one(rows[-1][3], innovation, rng)
        pins += used
        rows.append(bar)
    return rows, half, pins


def _open_bar(previous: int, gap: int, innovation: int, rng: random.Random) -> tuple[tuple[int, int, int, int], int]:
    raw = causal_bar(previous, gap, innovation, _wick(rng), _wick(rng))
    return raw[:4], int(raw[4])


def _one(previous: int, innovation: int, rng: random.Random) -> tuple[tuple[int, int, int, int], int]:
    raw = causal_bar(previous, 0, innovation, _wick(rng), _wick(rng))
    return raw[:4], int(raw[4])


def _wick(rng: random.Random) -> int:
    return int(abs(rng.gauss(0.0, 1.0)))


def rth_gate(rows: list[dict[str, object]]) -> dict[str, object]:
    """Written before the run. Strong is a control, not the qualification world."""

    index = {(row["configuration_id"], row["scenario_name"], row["cost"]): row for row in rows}

    def pnl(name: str, world: str, cost: int = 1) -> float:
        row = index.get((name, world, cost))
        if row is None:
            return 0.0
        return float(row["mean_net_trading_pnl"])

    specs = (
        ("late-m30", "weak", "null", "inverted", "Opening half-hour versus the last half-hour."),
        ("late-book", "weak", "null", "inverted", "Same signal on two micro-like books under one account."),
        ("gap-once", "gap-revert", "null", "gap-continue", "One entry, halfway target, no stop re-entry."),
        ("gap-hold", "gap-revert", "null", "gap-continue", "Hold the fade and allow a later re-entry."),
    )
    judged = []
    for name, matching, null_name, contrast, note in specs:
        match = pnl(name, matching)
        null = pnl(name, null_name)
        other = pnl(name, contrast)
        doubled = pnl(name, matching, 2)
        if match > 0 and null <= 0 and other < match and doubled > 0:
            status = "worth_later_data_test"
        elif pnl(name, "strong") > 0 and match <= 0:
            status = "control_only"
        else:
            status = "not_yet"
        judged.append(
            {
                "configuration_id": name,
                "status": status,
                "matching_world": matching,
                "matching_net_trading_pnl": match,
                "null_net_trading_pnl": null,
                "contrast_net_trading_pnl": other,
                "matching_net_trading_pnl_cost2x": doubled,
                "note": note,
            }
        )
    return {
        "qualified_as_real_strategy": False,
        "worth_later_data_test": [row["configuration_id"] for row in judged if row["status"] == "worth_later_data_test"],
        "rows": judged,
        "futureify_second_cycle": "unknown",
        "tradeify_ten_second_gate": "unevaluable",
        "note": (
            "Positive cash on a planted world is a withdrawal-option result, not trading proof "
            "and not a payment. A null loss is expected. Futureify repeats are unknown. "
            "The Tradeify 10-second gate is not measured."
        ),
    }


def rth_strategies() -> tuple:
    return (
        _Flat("no-trade"),
        GapHold("gap-hold"),
        GapOnce("gap-once"),
        LateMicro("late-m30"),
        LateBook("late-book"),
    )


class _Flat:
    def __init__(self, name: str) -> None:
        self.name = name

    def targets(self, history: object, view: StrategyView) -> dict[str, int]:
        del history, view
        return {}


class GapHold:
    """Original hold-to-close fade. A stop can be re-entered on a later bar."""

    def __init__(self, name: str) -> None:
        self.name = name

    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        del view
        return {SYN_M: _gap_direction(history.get(SYN_M, ()))}


class GapOnce:
    """One entry. Flat after a stop, a halfway gap target, or six bars."""

    def __init__(self, name: str) -> None:
        self.name = name

    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        bars = history.get(SYN_M, ())
        last = _last(bars)
        if last is None or last.bar_index >= LAST_BAR or last.bar_index >= GAP_TIME_STOP:
            return {SYN_M: 0}
        direction = _gap_direction(bars)
        if direction == 0:
            return {SYN_M: 0}
        if _halfway(bars, direction):
            return {SYN_M: 0}
        held = view.quantity.get(SYN_M, 0)
        if last.bar_index == OPEN_BAR and held == 0:
            return {SYN_M: direction}
        if held == direction:
            return {SYN_M: direction}
        return {SYN_M: 0}


class LateMicro:
    """Single micro-like book. Last half-hour only, after bar 11 has closed."""

    def __init__(self, name: str) -> None:
        self.name = name

    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        del view
        return {SYN_M: _late_sign(history.get(SYN_M, ())), SYN_N: 0}


class LateBook:
    """Two micro-like books. The account gate, not this rule, shares the dollars."""

    def __init__(self, name: str) -> None:
        self.name = name

    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        del view
        return {
            SYN_M: _late_sign(history.get(SYN_M, ())),
            SYN_N: _late_sign(history.get(SYN_N, ())),
        }


def shadow_mean(
    sessions: tuple[Session, ...],
    rule: str,
    *,
    flip: bool = False,
    tick_value: int = 1,
    commission: int = 2,
    slippage: int = 1,
) -> dict[str, float]:
    """Deprecated diagnostic. The decision reads the bar and fills that bar's open.

    That is lookahead, and a position can cross the session boundary. The
    phase 8 shadow file was produced by this function. ``shadow_pending`` is
    the corrected clock. Do not use this one for a new claim.
    """

    history: list[Bar] = []
    position = 0
    entry = 0
    gross = 0
    net = 0
    trips = 0
    for session in sessions:
        for bar in session.bars[SYN_M]:
            history.append(bar)
            desired = _shadow_desired(rule, history)
            if flip:
                desired = -desired
            if desired == position:
                continue
            if position != 0:
                move = bar.open_ticks - entry
                gross += position * move * tick_value
                net += position * move * tick_value - _change_cost(position, 0, commission, slippage, tick_value)
                trips += 1
            if desired != 0:
                entry = bar.open_ticks
                net -= _change_cost(0, desired, commission, slippage, tick_value)
            position = desired
    if position != 0:
        last = history[-1]
        move = last.close_ticks - entry
        gross += position * move * tick_value
        net += position * move * tick_value - _change_cost(position, 0, commission, slippage, tick_value)
        trips += 1
    return {"gross": float(gross), "net": float(net), "round_trips": float(trips)}


def martingale_shadow(seed: int, days: int = 60) -> dict[str, float]:
    """Deprecated. No terminal close, and a position can cross sessions.

    ``martingale_pending`` marks the leftover position and flattens at the
    session close. This copy stays so the phase 8 number can be reproduced.
    """

    sessions = generate_causal("martingale", seed, days)
    history: list[Bar] = []
    position = 0
    entry = 0
    gross = 0
    for session in sessions:
        for bar in session.bars["SYN-A"]:
            if history:
                move = bar.open_ticks - entry
                if position != 0:
                    gross += position * move
                desired = _sign(history[-1].close_ticks - history[-1].open_ticks)
                if desired != 0:
                    entry = bar.open_ticks
                position = desired
            history.append(bar)
    return {"gross": float(gross)}


def shadow_pending(
    sessions: tuple[Session, ...],
    strategy: object,
    *,
    tick_value: int,
    commission: int,
    slippage: int,
    stop_ticks: int | None = None,
    symbol: str = SYN_M,
) -> dict[str, float]:
    """Fill the target chosen on the previous completed bar.

    The position is flat at each session close. A stop, when requested, exits
    at the stop or at the open if the open is already through it. Gross is
    price movement in the same integer unit as ``tick_value``. Net subtracts
    commission and one tick of slippage on each fill.
    """

    history: dict[str, list[Bar]] = {}
    pending = 0
    position = 0
    entry = 0
    bars_open = 0
    gross = 0
    net = 0
    trips = 0
    stops = 0
    for session in sessions:
        series = session.bars[symbol]
        for bar in series:
            session_close = bar is series[-1]
            if pending != position:
                if position != 0:
                    gross, net, trips = _exit_open(gross, net, trips, position, entry, bar.open_ticks, tick_value, commission, slippage)
                if pending != 0:
                    entry = bar.open_ticks
                    net -= _fill_cost(pending, commission, slippage, tick_value)
                    bars_open = 0
                position = pending
            if position != 0 and stop_ticks is not None:
                stopped_at = _stop_fill(position, entry, bar, stop_ticks)
                if stopped_at is not None:
                    gross, net, trips = _exit_open(gross, net, trips, position, entry, stopped_at, tick_value, commission, slippage)
                    position = 0
                    pending = 0
                    stops += 1
                    bars_open = 0
            if session_close or bar.bar_index == LAST_BAR:
                if position != 0:
                    gross, net, trips = _exit_open(gross, net, trips, position, entry, bar.close_ticks, tick_value, commission, slippage)
                position = 0
                pending = 0
                bars_open = 0
                history.setdefault(symbol, []).append(bar)
                continue
            history.setdefault(symbol, []).append(bar)
            if position != 0:
                bars_open += 1
            view = StrategyView({symbol: position}, {symbol: bars_open})
            desired = strategy.targets(history, view).get(symbol, 0)
            pending = desired
    if position != 0:
        last = history[symbol][-1]
        gross, net, trips = _exit_open(gross, net, trips, position, entry, last.close_ticks, tick_value, commission, slippage)
    return {
        "gross": float(gross),
        "net": float(net),
        "round_trips": float(trips),
        "stops": float(stops),
        "per_contract_gross": float(gross),
        "per_contract_net": float(net),
    }


def martingale_pending(seed: int, days: int = 60, tick_value: int = 5) -> dict[str, float]:
    """Sign of a completed bar, filled on the next open, flat at the session close.

    ``gross_ticks`` is the price change. ``gross`` multiplies by ``tick_value``
    so the currency unit is explicit. The causal martingale uses SYN-A, whose
    tick value is 5. The leftover position is marked at the last close.
    """

    sessions = generate_causal("martingale", seed, days)
    pending = 0
    position = 0
    entry = 0
    gross_ticks = 0
    for session in sessions:
        bars = session.bars["SYN-A"]
        for bar in bars:
            if pending != position:
                if position != 0:
                    gross_ticks += position * (bar.open_ticks - entry)
                if pending != 0:
                    entry = bar.open_ticks
                position = pending
            if bar.bar_index == len(bars) - 1:
                if position != 0:
                    gross_ticks += position * (bar.close_ticks - entry)
                position = 0
                pending = 0
                continue
            pending = _sign(bar.close_ticks - bar.open_ticks)
    if position != 0:
        last = sessions[-1].bars["SYN-A"][-1]
        gross_ticks += position * (last.close_ticks - entry)
        position = 0
    return {
        "gross_ticks": float(gross_ticks),
        "gross": float(gross_ticks * tick_value),
        "open_at_end": float(position),
    }


def _exit_open(
    gross: int,
    net: int,
    trips: int,
    position: int,
    entry: int,
    exit_ticks: int,
    tick_value: int,
    commission: int,
    slippage: int,
) -> tuple[int, int, int]:
    move = exit_ticks - entry
    gross += position * move * tick_value
    net += position * move * tick_value - _fill_cost(position, commission, slippage, tick_value)
    return gross, net, trips + 1


def _fill_cost(quantity: int, commission: int, slippage: int, tick_value: int) -> int:
    return abs(quantity) * (commission + slippage * tick_value)


def _stop_fill(position: int, entry: int, bar: Bar, stop_ticks: int) -> int | None:
    if position > 0:
        stop = entry - stop_ticks
        if bar.open_ticks <= stop:
            return bar.open_ticks
        if bar.low_ticks <= stop:
            return stop
        return None
    stop = entry + stop_ticks
    if bar.open_ticks >= stop:
        return bar.open_ticks
    if bar.high_ticks >= stop:
        return stop
    return None


def _shadow_desired(rule: str, history: list[Bar]) -> int:
    if rule == "gap-once":
        view = StrategyView({SYN_M: 0}, {})
        # Shadow has no stop, so quantity is reconstructed from the decision itself.
        return _shadow_gap_once(history)
    if rule == "late-m30":
        return _late_sign(history)
    raise ValueError(rule)


def _shadow_gap_once(history: list[Bar]) -> int:
    """Same exits as GapOnce, with quantity implied by staying in from the entry bar."""

    last = _last(history)
    if last is None or last.bar_index >= LAST_BAR or last.bar_index >= GAP_TIME_STOP:
        return 0
    direction = _gap_direction(history)
    if direction == 0 or _halfway(history, direction):
        return 0
    if last.bar_index == OPEN_BAR:
        return direction
    # Still inside the time stop and the target. A stop is not simulated here.
    return direction


def _change_cost(old: int, new: int, commission: int, slippage: int, tick_value: int) -> int:
    return abs(new - old) * (commission + slippage * tick_value)


def _late_sign(bars: list[Bar] | tuple[Bar, ...]) -> int:
    last = _last(bars)
    if last is None or last.bar_index != ENTRY_DECISION_BAR:
        return 0
    half = _half_hour(bars, last.session_index)
    if half is None:
        return 0
    width = _prior_range(bars, last.session_index)
    threshold = max(ROUND_TRIP_TICKS, width // 8)
    if abs(half) < threshold:
        return 0
    return _sign(half)


def _gap_direction(bars: list[Bar] | tuple[Bar, ...]) -> int:
    last = _last(bars)
    if last is None or last.bar_index >= LAST_BAR:
        return 0
    current = [bar for bar in bars if bar.session_index == last.session_index]
    opening = _at(current, OPEN_BAR)
    if opening is None:
        return 0
    prior = _prior_close(bars, last.session_index)
    if prior is None:
        return 0
    gap = opening.open_ticks - prior
    if abs(gap) < ROUND_TRIP_TICKS:
        return 0
    if _sign(opening.close_ticks - opening.open_ticks) != -_sign(gap):
        return 0
    return -_sign(gap)


def _halfway(bars: list[Bar] | tuple[Bar, ...], direction: int) -> bool:
    last = _last(bars)
    if last is None or last.bar_index == OPEN_BAR:
        return False
    opening = _at([bar for bar in bars if bar.session_index == last.session_index], OPEN_BAR)
    prior = _prior_close(bars, last.session_index)
    if opening is None or prior is None:
        return False
    gap = opening.open_ticks - prior
    if gap == 0:
        return False
    midpoint = prior + (gap * GAP_TARGET_NUMERATOR) // GAP_TARGET_DENOMINATOR
    if direction < 0:
        return last.close_ticks <= midpoint
    return last.close_ticks >= midpoint


def _half_hour(bars: list[Bar] | tuple[Bar, ...], session_index: int) -> int | None:
    """Close of the opening 30 minutes minus the prior close. One bar, not two."""

    current = [bar for bar in bars if bar.session_index == session_index]
    opening = _at(current, OPEN_BAR)
    prior = _prior_close(bars, session_index)
    if opening is None or prior is None:
        return None
    return opening.close_ticks - prior


def _prior_range(bars: list[Bar] | tuple[Bar, ...], session_index: int) -> int:
    prior = [bar for bar in bars if bar.session_index == session_index - 1]
    if not prior:
        return 0
    return max(bar.high_ticks for bar in prior) - min(bar.low_ticks for bar in prior)


def _prior_close(bars: list[Bar] | tuple[Bar, ...], session_index: int) -> int | None:
    prior = [bar for bar in bars if bar.session_index == session_index - 1]
    if not prior:
        return None
    return prior[-1].close_ticks


def _at(bars: list[Bar], bar_index: int) -> Bar | None:
    for bar in bars:
        if bar.bar_index == bar_index:
            return bar
    return None


def _last(bars: list[Bar] | tuple[Bar, ...]) -> Bar | None:
    if not bars:
        return None
    return bars[-1]


def _sign(value: int) -> int:
    if value > 0:
        return 1
    if value < 0:
        return -1
    return 0
