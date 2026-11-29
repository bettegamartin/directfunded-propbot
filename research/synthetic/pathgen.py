"""Path-first prints for the stop-fill check and three wider exits.

Each 30-minute bar is six traded prints. A stop fills at the first print that
trades through it. It does not fill at the stop price when the path jumped
past that price. The coarse clock adds a wick the prints never traded and
then fills at the stop. That clock is only a paired diagnostic.

Money inside the walker is still integer cents. Published figures in this
phase are dollars, cents divided by 100. They are not schema 1.1 amounts and
they are not comparable with a report that stored cents under the code USD.

SYN-M remains an invented micro-like unit at 125 cents per tick, not MES.
Position size stays one contract. Scaling is not used.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, replace
from datetime import date

from research.synthetic.book import (
    BOOK_CENTS,
    CENTS_COST,
    COMMISSION_CENTS,
    COST_TICKS,
    MICRO_CENTS,
    MICRO_TICK_CENTS,
    OrbHold,
    TrendBreak,
    cents_account,
    paired_provider,
)
from research.synthetic.market import session_dates
from research.synthetic.rth import LAST_BAR, OPEN_BAR, SYN_M, SYN_N, LateMicro
from research.synthetic.spec import SERIES_START
from research.synthetic.types import AccountProfile, Bar, Session, StrategyView

PRINTS = 6
WIDE_STOP = 16
TRAIL_TICKS = 8
TIME_BARS = 10
VOL_DIVISOR = 4
JUMP_P = 0.02
JUMP_P_HELD = 0.08
STAY = 0.75
CROSS_CORR = 0.4
VOL = {SYN_M: 8.0, SYN_N: 14.0}
STARTS = {SYN_M: 5_000, SYN_N: 4_000}

# drift is the bar-close coefficient. It was written down before the run.
FAMILIES: dict[str, dict[str, float]] = {
    "zero": {"drift": 0.0, "mode": 0.0, "jump_p": JUMP_P},
    "weak": {"drift": 0.15, "mode": 1.0, "jump_p": JUMP_P},
    "inverted": {"drift": 0.4, "mode": 2.0, "jump_p": JUMP_P},
    "switching": {"drift": 0.15, "mode": 3.0, "jump_p": JUMP_P},
    "jump-weak": {"drift": 0.15, "mode": 1.0, "jump_p": JUMP_P_HELD},
}
DEV_FAMILIES = ("zero", "weak", "inverted")
# jump-weak is the evaluation family that development does not see.
EVAL_FAMILIES = DEV_FAMILIES + ("switching", "jump-weak")

STOP_CRITERION = {
    "further_synthetic_iteration_adds_information_only_if": (
        "A fine-print stop on the zero path is distinguishable from zero gross, "
        "or a predeclared exit survives doubled cost on a weak path without "
        "using the coarse stop fill."
    ),
    "stop_when": (
        "The fine-print martingale gross, with and without the stop, sits inside sampling noise of zero.",
        "The weak-world net per trade fails at doubled cost.",
        "A positive zero-world or inverted result appears only when the coarse wick fills at the stop.",
    ),
    "next_information": (
        "One trailing minute year, split six months then three then three. "
        "Not another planted coefficient and not a larger contract size."
    ),
}


@dataclass(frozen=True)
class Tape:
    """Honest bars plus the prints those bars were aggregated from."""

    sessions: tuple[Session, ...]
    prints: tuple[tuple[tuple[int, ...], ...], ...]
    wick: tuple[tuple[tuple[int, int], ...], ...]
    pins: int


def to_usd(cents: float) -> float:
    """One dollar is 100 cents. This is the only published conversion."""

    return cents / 100.0


def stop_fill(
    prices: tuple[int, ...],
    *,
    side: int,
    entry: int,
    stop_ticks: int,
    wick_down: int = 0,
    wick_up: int = 0,
    clock: str = "fine",
) -> int | None:
    """Exit price of a stop, or None when that clock does not trade it.

    ``fine`` uses the prints in order and fills at the print. ``coarse``
    extends the range by the wick and fills at the stop price itself.
    """

    if side == 0 or not prices or stop_ticks < 0:
        return None
    stop = entry - stop_ticks if side > 0 else entry + stop_ticks
    if clock == "fine":
        for price in prices:
            if side > 0 and price <= stop:
                return price
            if side < 0 and price >= stop:
                return price
        return None
    if clock != "coarse":
        raise ValueError(clock)
    low = min(prices) - max(0, wick_down)
    high = max(prices) + max(0, wick_up)
    opened = prices[0]
    if side > 0:
        if opened <= stop:
            return opened
        if low <= stop:
            return stop
        return None
    if opened >= stop:
        return opened
    if high >= stop:
        return stop
    return None


def generate_tape(family: str, seed: int, calendar_days: int, start: date = SERIES_START) -> Tape:
    if family not in FAMILIES:
        raise ValueError(f"unknown path family {family}")
    spec = FAMILIES[family]
    rng = random.Random(seed)
    previous = dict(STARTS)
    regime = 0
    pins = 0
    sessions: list[Session] = []
    all_prints: list[tuple[tuple[int, ...], ...]] = []
    all_wick: list[tuple[tuple[int, int], ...]] = []
    for session_index, session_date in enumerate(session_dates(start, calendar_days)):
        regime = _regime(rng, regime, spec)
        scale = {symbol: (2.0 if rng.random() < 0.15 else 1.0) for symbol in (SYN_M, SYN_N)}
        if regime == 0 and spec["mode"] == 3.0 and rng.random() < 0.2:
            scale = {symbol: scale[symbol] * 0.35 for symbol in scale}
        opening = {SYN_M: 0, SYN_N: 0}
        bars: dict[str, list[Bar]] = {SYN_M: [], SYN_N: []}
        session_prints: dict[str, list[tuple[int, ...]]] = {SYN_M: [], SYN_N: []}
        session_wick: dict[str, list[tuple[int, int]]] = {SYN_M: [], SYN_N: []}
        for bar_index in range(LAST_BAR + 1):
            shared = [rng.gauss(0.0, 1.0) for _print in range(PRINTS)]
            for symbol in (SYN_M, SYN_N):
                drift = _drift(spec, regime, opening[symbol], scale[symbol] * VOL[symbol], bar_index)
                prices, used = _prints(
                    rng,
                    previous[symbol],
                    scale[symbol] * VOL[symbol],
                    drift,
                    spec["jump_p"],
                    shared,
                )
                pins += used
                previous[symbol] = prices[-1]
                session_prints[symbol].append(prices)
                wick = (int(abs(rng.gauss(0.0, 1.0))), int(abs(rng.gauss(0.0, 1.0))))
                session_wick[symbol].append(wick)
                bar = Bar(
                    symbol,
                    session_date,
                    session_index,
                    bar_index,
                    prices[0],
                    max(prices),
                    min(prices),
                    prices[-1],
                )
                bar.check()
                bars[symbol].append(bar)
                if bar_index == OPEN_BAR:
                    opening[symbol] = _sign(prices[-1] - prices[0])
        sessions.append(
            Session(
                session_date,
                session_index,
                {symbol: tuple(bars[symbol]) for symbol in (SYN_M, SYN_N)},
            )
        )
        all_prints.append(tuple(session_prints[SYN_M]))
        all_wick.append(tuple(session_wick[SYN_M]))
    return Tape(tuple(sessions), tuple(all_prints), tuple(all_wick), pins)


def path_strategies() -> tuple:
    return (
        _Flat("no-trade"),
        LateMicro("late-m30"),
        OrbHold("orb-hold"),
        TrendBreak("trend-break"),
        OrbWide("orb-wide"),
        TrendWide("trend-wide"),
        SelectFilter("select"),
    )


def research_rules() -> tuple:
    return tuple(rule for rule in path_strategies() if rule.name != "no-trade")


class _Flat:
    def __init__(self, name: str) -> None:
        self.name = name

    def targets(self, history: object, view: StrategyView) -> dict[str, int]:
        del history, view
        return {}


class OrbWide:
    """Opening-range break that must clear a fraction of the prior range."""

    def __init__(self, name: str) -> None:
        self.name = name

    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        return _wide_orb(history, view)


class TrendWide:
    """Compression break with a volatility floor and a time exit."""

    def __init__(self, name: str) -> None:
        self.name = name

    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        return _wide_trend(history, view)


class SelectFilter:
    """Trade the wide break only after a completed directional session."""

    def __init__(self, name: str) -> None:
        self.name = name

    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        bars = history.get(SYN_M, ())
        last = bars[-1] if bars else None
        if last is None or _prior_state(bars, last.session_index) != "trend":
            return {SYN_M: 0}
        return _wide_trend(history, view)


def fine_result(
    tape: Tape,
    strategy: object,
    *,
    stop_ticks: int | None,
    trail_ticks: int | None = None,
    slippage: int = 1,
    commission: int = COMMISSION_CENTS,
) -> dict[str, float]:
    """Next-print entry, fine-print stop, flat at the session close."""

    return _walk(
        tape,
        strategy,
        clock="fine",
        stop_ticks=stop_ticks,
        trail_ticks=trail_ticks,
        slippage=slippage,
        commission=commission,
    )


def coarse_result(
    tape: Tape,
    strategy: object,
    *,
    stop_ticks: int | None,
    slippage: int = 1,
) -> dict[str, float]:
    """Same signals. The stop fills at the stop price if the wick crosses it."""

    return _walk(tape, strategy, clock="coarse", stop_ticks=stop_ticks, trail_ticks=None, slippage=slippage)


def bias_book(tape: Tape, side: int, *, stop_ticks: int | None, slippage: int = 1) -> dict[str, dict[str, float]]:
    """Strategy-agnostic. ``side`` is +1, -1, or 0 for a fresh sign each session."""

    out = {}
    for clock in ("fine", "coarse"):
        out[clock] = _fixed_side(tape, side, clock=clock, stop_ticks=stop_ticks, slippage=slippage)
    return out


def path_account(*, risk_gate: bool) -> AccountProfile:
    """No intrabar wick fill. The stop distance is the wide one, for the gate only."""

    base = cents_account(risk_gate=risk_gate, cap=1)
    return replace(base, stop_ticks=WIDE_STOP, intrabar_stop=False, name=base.name + "-path")


def path_provider(policy_id: str, *, risk_gate: bool) -> AccountProfile:
    plain, gated = paired_provider(policy_id, 1)
    chosen = gated if risk_gate else plain
    return replace(chosen, stop_ticks=WIDE_STOP, intrabar_stop=False, max_contracts_per_symbol=1, max_contracts_total=1)


def path_rank(rows: list[dict[str, object]]) -> dict[str, object]:
    """Written before the run. A coarse-stop gain is not a lead."""

    index = {(row["rule"], row["family"], row["clock"], row["cost"]): row for row in rows}

    def net(rule: str, family: str, clock: str = "fine", cost: int = 1) -> float | None:
        row = index.get((rule, family, clock, cost))
        if row is None:
            return None
        return float(row["per_trade_net_usd"])

    specs = (
        ("late-m30", "weak", "Opening half-hour, kept as the reference."),
        ("orb-hold", "weak", "Original opening-range hold."),
        ("trend-break", "weak", "Original compression break."),
        ("orb-wide", "weak", "Volatility floor, 16-tick stop, trail, and a time exit."),
        ("trend-wide", "weak", "Same wider exit on the compression break."),
        ("select", "weak", "Wide break only after a completed directional session."),
    )
    judged = []
    for name, matching, note in specs:
        weak = net(name, matching)
        zero = net(name, "zero")
        zero_coarse = net(name, "zero", "coarse")
        inverted = net(name, "inverted")
        doubled = net(name, matching, "fine", 2)
        if None in (weak, zero, doubled):
            status = "missing"
        elif zero is not None and zero <= 0 and (zero_coarse or 0) > 0 and weak <= 0:
            status = "stop_artifact"
        elif weak > 0 and zero <= 0 and (inverted is None or inverted < weak) and doubled > 0:
            status = "research_lead"
        elif weak > 0 and doubled <= 0:
            status = "cost_fragile"
        else:
            status = "not_yet"
        judged.append(
            {
                "rule": name,
                "status": status,
                "weak_per_trade_usd": weak,
                "zero_per_trade_usd": zero,
                "zero_coarse_per_trade_usd": zero_coarse,
                "inverted_per_trade_usd": inverted,
                "weak_per_trade_usd_cost2x": doubled,
                "note": note,
            }
        )
    return {
        "qualified_as_real_strategy": False,
        "research_leads": [row["rule"] for row in judged if row["status"] == "research_lead"],
        "rows": judged,
        "criterion": STOP_CRITERION,
        "futureify_cap": "unknown",
        "futureify_second_cycle": "unknown",
        "tradeify_ten_second_gate": "unevaluable",
        "schema_1_1": False,
        "unit": "USD",
    }


def dollar_row(name: str, family: str, **cents: float) -> dict[str, object]:
    return {
        "configuration_id": name,
        "scenario_name": family,
        "unit": "USD",
        "schema_1_1": False,
        **{key: to_usd(value) if key.endswith("_cents") else value for key, value in cents.items()},
    }


def _walk(
    tape: Tape,
    strategy: object,
    *,
    clock: str,
    stop_ticks: int | None,
    trail_ticks: int | None,
    slippage: int,
    commission: int = COMMISSION_CENTS,
) -> dict[str, float]:
    history: list[Bar] = []
    pending = 0
    position = 0
    entry = 0
    best = 0
    bars_open = 0
    gross = 0
    net = 0
    trips = 0
    stops = 0
    for session_index, session in enumerate(tape.sessions):
        series = session.bars[SYN_M]
        for bar_index, bar in enumerate(series):
            prices = tape.prints[session_index][bar_index]
            wick_down, wick_up = tape.wick[session_index][bar_index]
            session_close = bar_index == len(series) - 1
            if pending != position:
                position, entry, best, gross, net, trips, bars_open = _retarget(
                    position, pending, prices[0], entry, gross, net, trips, slippage, commission
                )
                best = prices[0]
            if position != 0 and stop_ticks is not None:
                exit_at = _managed_stop(prices, position, entry, best, stop_ticks, trail_ticks, wick_down, wick_up, clock)
                if exit_at is not None:
                    gross, net, trips = _exit(gross, net, trips, position, entry, exit_at, slippage, commission)
                    position = 0
                    pending = 0
                    stops += 1
                    bars_open = 0
            if session_close:
                if position != 0:
                    gross, net, trips = _exit(gross, net, trips, position, entry, prices[-1], slippage, commission)
                position = 0
                pending = 0
                bars_open = 0
                history.append(bar)
                continue
            if position != 0:
                best = _extreme(best, prices, position)
                bars_open += 1
            history.append(bar)
            view = StrategyView({SYN_M: position}, {SYN_M: bars_open})
            pending = strategy.targets({SYN_M: tuple(history)}, view).get(SYN_M, 0)
    return {
        "gross_cents": float(gross),
        "net_cents": float(net),
        "round_trips": float(trips),
        "stops": float(stops),
        "gross_usd": to_usd(gross),
        "net_usd": to_usd(net),
        "per_trade_net_usd": to_usd(net / trips) if trips else 0.0,
    }


def _fixed_side(tape: Tape, side: int, *, clock: str, stop_ticks: int | None, slippage: int) -> dict[str, float]:
    rng = random.Random(0)
    gross = 0
    net = 0
    trips = 0
    stops = 0
    for session_index, session in enumerate(tape.sessions):
        direction = side if side != 0 else (1 if rng.random() < 0.5 else -1)
        position = 0
        entry = 0
        for bar_index, _bar in enumerate(session.bars[SYN_M]):
            prices = tape.prints[session_index][bar_index]
            wick_down, wick_up = tape.wick[session_index][bar_index]
            if bar_index == OPEN_BAR and position == 0:
                position, entry, _best, gross, net, trips, _bars = _retarget(
                    0, direction, prices[0], 0, gross, net, trips, slippage, COMMISSION_CENTS
                )
            if position != 0 and stop_ticks is not None:
                exit_at = stop_fill(
                    prices,
                    side=position,
                    entry=entry,
                    stop_ticks=stop_ticks,
                    wick_down=wick_down,
                    wick_up=wick_up,
                    clock=clock,
                )
                if exit_at is not None:
                    gross, net, trips = _exit(gross, net, trips, position, entry, exit_at, slippage, COMMISSION_CENTS)
                    position = 0
                    stops += 1
            if bar_index == len(session.bars[SYN_M]) - 1 and position != 0:
                gross, net, trips = _exit(gross, net, trips, position, entry, prices[-1], slippage, COMMISSION_CENTS)
                position = 0
        if position != 0:
            raise RuntimeError("a bias position crossed the session")
    return {
        "gross_cents": float(gross),
        "net_cents": float(net),
        "round_trips": float(trips),
        "stops": float(stops),
        "gross_usd": to_usd(gross),
        "net_usd": to_usd(net),
    }


def _managed_stop(
    prices: tuple[int, ...],
    position: int,
    entry: int,
    best: int,
    stop_ticks: int,
    trail_ticks: int | None,
    wick_down: int,
    wick_up: int,
    clock: str,
) -> int | None:
    if clock == "coarse" or trail_ticks is None:
        return stop_fill(
            prices,
            side=position,
            entry=entry,
            stop_ticks=stop_ticks,
            wick_down=wick_down,
            wick_up=wick_up,
            clock=clock,
        )
    protective = entry - stop_ticks if position > 0 else entry + stop_ticks
    running = best
    for price in prices:
        if position > 0:
            if price <= protective or price <= running - trail_ticks:
                return price
            running = max(running, price)
        else:
            if price >= protective or price >= running + trail_ticks:
                return price
            running = min(running, price)
    return None


def _retarget(
    position: int,
    pending: int,
    price: int,
    entry: int,
    gross: int,
    net: int,
    trips: int,
    slippage: int,
    commission: int,
) -> tuple[int, int, int, int, int, int, int]:
    if position != 0:
        gross, net, trips = _exit(gross, net, trips, position, entry, price, slippage, commission)
    if pending != 0:
        net -= _cost(pending, slippage, commission)
        return pending, price, price, gross, net, trips, 0
    return 0, 0, 0, gross, net, trips, 0


def _exit(
    gross: int,
    net: int,
    trips: int,
    position: int,
    entry: int,
    price: int,
    slippage: int,
    commission: int,
) -> tuple[int, int, int]:
    move = price - entry
    gross += position * move * MICRO_TICK_CENTS
    net += position * move * MICRO_TICK_CENTS - _cost(position, slippage, commission)
    return gross, net, trips + 1


def _cost(quantity: int, slippage: int, commission: int) -> int:
    return abs(quantity) * (commission + slippage * MICRO_TICK_CENTS)


def _extreme(best: int, prices: tuple[int, ...], position: int) -> int:
    if position > 0:
        return max(best, max(prices))
    return min(best, min(prices))


def _prints(
    rng: random.Random,
    previous: int,
    vol: float,
    drift: float,
    jump_p: float,
    shared: list[float],
) -> tuple[tuple[int, ...], int]:
    price = previous
    pins = 0
    width = vol / (PRINTS ** 0.5)
    out = []
    for index in range(PRINTS):
        if rng.random() < jump_p:
            step = int(round(rng.choice((-1.0, 1.0)) * vol * 3))
        else:
            idio = rng.gauss(0.0, 1.0)
            shock = CROSS_CORR * shared[index] + (1.0 - CROSS_CORR ** 2) ** 0.5 * idio
            step = int(round(shock * width))
        if index == PRINTS - 1:
            step += int(round(drift))
        price += step
        if price < 1:
            price = 1
            pins += 1
        out.append(price)
    return tuple(out), pins


def _regime(rng: random.Random, current: int, spec: dict[str, float]) -> int:
    if spec["mode"] != 3.0:
        return 0
    if rng.random() < STAY:
        return current
    return rng.choice((-1, 0, 1))


def _drift(spec: dict[str, float], regime: int, opening_sign: int, vol: float, bar_index: int) -> float:
    mode = spec["mode"]
    if mode == 1.0 and bar_index > OPEN_BAR:
        return spec["drift"] * vol * opening_sign
    if mode == 2.0 and bar_index > OPEN_BAR:
        return -spec["drift"] * vol * opening_sign
    if mode == 3.0:
        return spec["drift"] * vol * regime
    return 0.0


def _wide_orb(history: dict, view: StrategyView) -> dict[str, int]:
    bars = history.get(SYN_M, ())
    last = bars[-1] if bars else None
    if last is None or last.bar_index >= LAST_BAR:
        return {SYN_M: 0}
    found = _orb_level(bars, last.session_index)
    if found is None:
        return {SYN_M: 0}
    entry_index, direction = found
    held = view.quantity.get(SYN_M, 0)
    if held == direction and view.bars_open.get(SYN_M, 0) < TIME_BARS:
        return {SYN_M: direction}
    if held == 0 and last.bar_index == entry_index:
        return {SYN_M: direction}
    return {SYN_M: 0}


def _wide_trend(history: dict, view: StrategyView) -> dict[str, int]:
    bars = history.get(SYN_M, ())
    last = bars[-1] if bars else None
    if last is None or last.bar_index >= LAST_BAR:
        return {SYN_M: 0}
    found = _trend_level(bars, last.session_index)
    if found is None:
        return {SYN_M: 0}
    entry_index, direction = found
    held = view.quantity.get(SYN_M, 0)
    if held == direction and view.bars_open.get(SYN_M, 0) < TIME_BARS:
        return {SYN_M: direction}
    if held == 0 and last.bar_index == entry_index:
        return {SYN_M: direction}
    return {SYN_M: 0}


def _orb_level(bars: tuple[Bar, ...] | list[Bar], session_index: int) -> tuple[int, int] | None:
    current = [bar for bar in bars if bar.session_index == session_index]
    opening = next((bar for bar in current if bar.bar_index == OPEN_BAR), None)
    if opening is None:
        return None
    floor = max(COST_TICKS, _prior_width(bars, session_index) // VOL_DIVISOR)
    for bar in current:
        if bar.bar_index == OPEN_BAR or bar.bar_index > TIME_BARS:
            continue
        if bar.close_ticks >= opening.high_ticks + floor:
            return bar.bar_index, 1
        if bar.close_ticks <= opening.low_ticks - floor:
            return bar.bar_index, -1
    return None


def _trend_level(bars: tuple[Bar, ...] | list[Bar], session_index: int) -> tuple[int, int] | None:
    if session_index < 2 or not _compressed(bars, session_index):
        return None
    prior = [bar for bar in bars if bar.session_index == session_index - 1]
    if not prior:
        return None
    floor = max(COST_TICKS, _prior_width(bars, session_index) // VOL_DIVISOR)
    hi = max(bar.high_ticks for bar in prior) + floor
    lo = min(bar.low_ticks for bar in prior) - floor
    for bar in bars:
        if bar.session_index != session_index or bar.bar_index == OPEN_BAR or bar.bar_index > TIME_BARS:
            continue
        if bar.close_ticks >= hi:
            return bar.bar_index, 1
        if bar.close_ticks <= lo:
            return bar.bar_index, -1
    return None


def _prior_state(bars: tuple[Bar, ...] | list[Bar], session_index: int) -> str:
    prior = [bar for bar in bars if bar.session_index == session_index - 1]
    before = [bar for bar in bars if bar.session_index == session_index - 2]
    if not prior:
        return "flat"
    if not _directional(prior):
        return "range"
    if before and _sign(before[-1].close_ticks - before[0].open_ticks) != _sign(prior[-1].close_ticks - prior[0].open_ticks):
        return "range"
    return "trend"


def _directional(bars: list[Bar]) -> bool:
    width = max(bar.high_ticks for bar in bars) - min(bar.low_ticks for bar in bars)
    net = abs(bars[-1].close_ticks - bars[0].open_ticks)
    return width > 0 and net * VOL_DIVISOR >= width


def _compressed(bars: tuple[Bar, ...] | list[Bar], session_index: int) -> bool:
    widths = []
    for index in range(session_index - 6, session_index - 1):
        if index < 0:
            continue
        chosen = [bar for bar in bars if bar.session_index == index]
        if chosen:
            widths.append(max(bar.high_ticks for bar in chosen) - min(bar.low_ticks for bar in chosen))
    prior = [bar for bar in bars if bar.session_index == session_index - 1]
    if len(widths) < 3 or not prior:
        return False
    prior_width = max(bar.high_ticks for bar in prior) - min(bar.low_ticks for bar in prior)
    ordered = sorted(widths)
    return prior_width < ordered[len(ordered) // 2]


def _prior_width(bars: tuple[Bar, ...] | list[Bar], session_index: int) -> int:
    prior = [bar for bar in bars if bar.session_index == session_index - 1]
    if not prior:
        return 0
    return max(bar.high_ticks for bar in prior) - min(bar.low_ticks for bar in prior)


def _sign(value: int) -> int:
    if value > 0:
        return 1
    if value < 0:
        return -1
    return 0


# Re-export the cost model the account run uses. It is cents, converted later.
PATH_COST = CENTS_COST
PATH_INSTRUMENTS = {MICRO_CENTS.symbol: MICRO_CENTS, BOOK_CENTS.symbol: BOOK_CENTS}
