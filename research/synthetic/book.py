"""Cents book for signal quality and contract size.

Every integer in this module is one cent. One dollar is 100 cents. The
evidence schema still stores the currency code USD, which is only the
required three-letter shape. SYN-M is an invented micro-like unit at 125
cents per tick. It is not MES. Ten of those ticks are the labelled
mini-equivalent and are not a listed mini.

The phase 8 mixed family is not modified. These regimes are a separate
generator. Signals never receive the regime label. A null result is a
falsification, not a failed project. Scaling a contract count multiplies
both the price result and the cost. It does not create an edge.
"""

from __future__ import annotations

import random
from dataclasses import replace
from datetime import date

from research.synthetic.causal import causal_bar
from research.synthetic.market import session_dates
from research.synthetic.policy import cents_spec, futureify_spec, provider_profile, tradeify_spec
from research.synthetic.rth import LAST_BAR, OPEN_BAR, SYN_M, SYN_N, GapHold, LateMicro
from research.synthetic.spec import ACCOUNT, SERIES_START
from research.synthetic.types import AccountProfile, Bar, CostModel, Instrument, Session, StrategyView

CENT = 100
MICRO_TICK_CENTS = 125
MINI_EQUIVALENT_TICK_CENTS = MICRO_TICK_CENTS * 10
COMMISSION_CENTS = 50
WIDE_COMMISSION_CENTS = COMMISSION_CENTS * 10
# One round trip: 2*50 + 2*1*125 = 350 cents, which is 3 ticks at 125 cents.
COST_TICKS = 3
STOP_TICKS = 8
SIZE_GRID = (1, 2, 4, 6)
TRADEIFY_MICRO_CAP = 10
FUTUREIFY_CAP = "unknown"
# Research reserve so a 4-lot micro can still fit and a 4-lot mini-equivalent cannot.
# Not a quoted provider buffer.
RETAINED_CENTS = 80_000
STAY = 0.75
CROSS_CORR = 0.4
HOLD_CAP = 8

CENTS_COST = CostModel(name="cents-base", commission=COMMISSION_CENTS, slippage_ticks=1)
WIDE_COST = CostModel(name="cents-wide", commission=WIDE_COMMISSION_CENTS, slippage_ticks=1)

MICRO_CENTS = Instrument(
    SYN_M,
    1.0,
    MICRO_TICK_CENTS,
    "USD",
    "invented-rth-13x30m",
    "Invented micro-like unit, 125 cents per tick. Not MES. The schema code USD is the cent unit.",
)
BOOK_CENTS = Instrument(
    SYN_N,
    1.0,
    MICRO_TICK_CENTS,
    "USD",
    "invented-rth-13x30m",
    "Second invented micro-like book at 125 cents per tick. Not a listed micro.",
)
WIDE_CENTS = Instrument(
    SYN_M,
    1.0,
    MINI_EQUIVALENT_TICK_CENTS,
    "USD",
    "invented-rth-13x30m",
    "Invented mini-equivalent, 1250 cents per tick, ten micro ticks. Not a listed mini.",
)

STARTS = {SYN_M: 5_000, SYN_N: 4_000}
VOL_TICKS = {SYN_M: 8, SYN_N: 14}

# drift is the per-bar coefficient. rho is the last-bar multiple of the opening half-hour.
# gap is the Markov gap-fill coefficient. inverted flips the planted continuation.
FAMILIES: dict[str, dict[str, float]] = {
    "flat": {"drift": 0.0, "rho": 0.0, "gap": 0.0, "mode": 0.0},
    "trend-weak": {"drift": 0.15, "rho": 0.0, "gap": 0.0, "mode": 1.0},
    "trend-strong": {"drift": 0.6, "rho": 0.0, "gap": 0.0, "mode": 1.0},
    "trend-inverted": {"drift": 0.4, "rho": 0.0, "gap": 0.0, "mode": 2.0},
    "orb-weak": {"drift": 0.25, "rho": 0.0, "gap": 0.0, "mode": 3.0},
    "orb-inverted": {"drift": 0.4, "rho": 0.0, "gap": 0.0, "mode": 4.0},
    "gap-persist": {"drift": 0.0, "rho": 0.0, "gap": 0.5, "mode": 5.0},
    "late-weak": {"drift": 0.0, "rho": 0.15, "gap": 0.0, "mode": 0.0},
    "late-strong": {"drift": 0.0, "rho": 0.8, "gap": 0.0, "mode": 0.0},
}
DEV_FAMILIES = ("flat", "trend-weak", "orb-weak", "gap-persist", "late-weak")
EVAL_FAMILIES = DEV_FAMILIES + ("trend-strong", "trend-inverted", "orb-inverted", "late-strong")

SHORTLIST = {
    "unit": "cent",
    "dollars_per_100_cents": 1,
    "schema_currency_code": "USD",
    "micro_tick_cents": MICRO_TICK_CENTS,
    "mini_equivalent_tick_cents": MINI_EQUIVALENT_TICK_CENTS,
    "commission_cents_per_micro_fill": COMMISSION_CENTS,
    "sizes": list(SIZE_GRID),
    "tradeify_micro_cap": TRADEIFY_MICRO_CAP,
    "futureify_cap": FUTUREIFY_CAP,
    "stop_ticks": STOP_TICKS,
    "rules": ["late-m30", "gap-hold", "trend-break", "orb-hold", "switch"],
    "free_data": "not run; one trailing QuantConnect minute year; no download and no paper orders",
}


def cents_account(*, risk_gate: bool, cap: int = SIZE_GRID[-1]) -> AccountProfile:
    """Invented account scaled so 100 cents replace one old currency unit."""

    return replace(
        ACCOUNT,
        name="invented-cents-book" if not risk_gate else "invented-cents-book-gate",
        starting_equity=ACCOUNT.starting_equity * CENT,
        drawdown=ACCOUNT.drawdown * CENT,
        daily_loss_limit=ACCOUNT.daily_loss_limit * CENT,
        qualifying_day_profit=ACCOUNT.qualifying_day_profit * CENT,
        payout_buffer=ACCOUNT.payout_buffer * CENT,
        min_withdrawal=ACCOUNT.min_withdrawal * CENT,
        activation_fee=ACCOUNT.activation_fee * CENT,
        stop_ticks=STOP_TICKS,
        max_contracts_per_symbol=cap,
        max_contracts_total=cap,
        retained_cushion=ACCOUNT.retained_cushion * CENT,
        risk_gate=risk_gate,
    )


def paired_provider(policy_id: str, cap: int) -> tuple[AccountProfile, AccountProfile]:
    """Same stop, same reserve, same cap. Only the risk gate changes."""

    base = tradeify_spec() if policy_id.startswith("tradeify") else futureify_spec()
    scaled = cents_spec(base)
    profile = provider_profile(scaled, stop_ticks=STOP_TICKS)
    plain = replace(
        profile,
        starting_equity=2_500_000,
        drawdown=100_000,
        activation_fee=scaled.listed_fee,
        stop_ticks=STOP_TICKS,
        max_contracts_per_symbol=cap,
        max_contracts_total=cap,
        retained_cushion=RETAINED_CENTS,
        risk_gate=False,
        name=f"{scaled.policy_id}-plain",
    )
    gated = replace(plain, risk_gate=True, name=f"{scaled.policy_id}-gate")
    return plain, gated


def generate_book(family: str, seed: int, calendar_days: int, start: date = SERIES_START) -> tuple[Session, ...]:
    sessions, _pins = _generate(family, seed, calendar_days, start)
    return sessions


def full_pins(family: str, seed: int, calendar_days: int) -> int:
    _sessions, pins = _generate(family, seed, calendar_days, SERIES_START)
    return pins


def book_rank(rows: list[dict[str, object]]) -> dict[str, object]:
    """Written before the run. Strong regimes are controls, not the qualification world."""

    index = {(row["configuration_id"], row["scenario_name"], row["cost"]): row for row in rows}

    def pnl(name: str, world: str, cost: int = 1) -> float | None:
        row = index.get((name, world, cost))
        if row is None:
            return None
        return float(row["mean_net_trading_pnl"])

    specs = (
        ("late-m30", "late-weak", "flat", "flat", "late-strong", "Opening half-hour versus the last half-hour."),
        ("gap-hold", "gap-persist", "flat", "gap-persist", "gap-persist", "Hold the fade on a mixture of fill, zero, and continuation."),
        ("trend-break", "trend-weak", "flat", "trend-inverted", "trend-strong", "Compressed prior session, then one delayed break."),
        ("orb-hold", "orb-weak", "flat", "orb-inverted", "orb-weak", "Opening range with a longer hold and a cost-sized target."),
        ("switch", "gap-persist", "flat", "flat", "gap-persist", "Prior session chooses fade or break. No generator label."),
    )
    judged = []
    for name, matching, null_name, adverse, control, note in specs:
        match = pnl(name, matching)
        null = pnl(name, null_name)
        other = pnl(name, adverse)
        doubled = pnl(name, matching, 2)
        control_pnl = pnl(name, control)
        if None in (match, null, doubled):
            status = "missing"
        elif match > 0 and null <= 0 and doubled > 0 and (adverse == matching or (other is not None and other < match)):
            status = "research_lead"
        elif control_pnl is not None and control_pnl > 0 and match <= 0:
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
                "adverse_net_trading_pnl": other,
                "matching_net_trading_pnl_cost2x": doubled,
                "control_net_trading_pnl": control_pnl,
                "note": note,
            }
        )
    return {
        "qualified_as_real_strategy": False,
        "research_leads": [row["configuration_id"] for row in judged if row["status"] == "research_lead"],
        "rows": judged,
        "futureify_cap": FUTUREIFY_CAP,
        "futureify_second_cycle": "unknown",
        "tradeify_ten_second_gate": "unevaluable",
        "tradeify_micro_cap": TRADEIFY_MICRO_CAP,
        "note": (
            "A research lead is a conditional synthetic result, not a market edge and not a payment. "
            "Scaling multiplies price and cost. It does not create the edge. "
            "Futureify's contract cap and second payout cycle are unknown. "
            "The Tradeify 10-second gate is not measured."
        ),
    }


def book_strategies() -> tuple:
    return (
        _Flat("no-trade"),
        LateMicro("late-m30"),
        GapHold("gap-hold"),
        TrendBreak("trend-break"),
        OrbHold("orb-hold"),
        SwitchAlloc("switch"),
    )


class _Flat:
    def __init__(self, name: str) -> None:
        self.name = name

    def targets(self, history: object, view: StrategyView) -> dict[str, int]:
        del history, view
        return {}


def sized(strategy: object, contracts: int) -> object:
    if contracts not in SIZE_GRID:
        raise ValueError(f"size {contracts} is outside the frozen grid")
    return _Sized(strategy, contracts)


class _Sized:
    def __init__(self, inner: object, contracts: int) -> None:
        self.inner = inner
        self.contracts = contracts
        self.name = f"{inner.name}-x{contracts}"

    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        raw = self.inner.targets(history, view)
        out = {}
        for symbol, target in raw.items():
            out[symbol] = 0 if target == 0 else _sign(target) * self.contracts
        return out


class TrendBreak:
    """Break a compressed prior session, one bar after the break closes."""

    def __init__(self, name: str) -> None:
        self.name = name

    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        bars = history.get(SYN_M, ())
        last = _last(bars)
        if last is None or last.bar_index >= LAST_BAR:
            return {SYN_M: 0}
        found = _break(bars, last.session_index)
        if found is None:
            return {SYN_M: 0}
        break_index, direction = found
        held = view.quantity.get(SYN_M, 0)
        if held == direction:
            return {SYN_M: direction}
        if held == 0 and last.bar_index == break_index:
            return {SYN_M: direction}
        return {SYN_M: 0}


class OrbHold:
    """Opening-range expansion. Hold until a cost-sized target or the session end."""

    def __init__(self, name: str) -> None:
        self.name = name

    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        bars = history.get(SYN_M, ())
        last = _last(bars)
        if last is None or last.bar_index >= LAST_BAR:
            return {SYN_M: 0}
        found = _orb(bars, last.session_index)
        if found is None:
            return {SYN_M: 0}
        entry_index, direction, target_ticks = found
        if _reached(bars, last.session_index, entry_index, direction, target_ticks):
            return {SYN_M: 0}
        held = view.quantity.get(SYN_M, 0)
        if held == direction and view.bars_open.get(SYN_M, 0) < HOLD_CAP:
            return {SYN_M: direction}
        if held == 0 and last.bar_index == entry_index:
            return {SYN_M: direction}
        return {SYN_M: 0}


class SwitchAlloc:
    """Fade or break from the prior session only. No generator label."""

    def __init__(self, name: str) -> None:
        self.name = name

    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        bars = history.get(SYN_M, ())
        last = _last(bars)
        if last is None or last.bar_index >= LAST_BAR or last.session_index < 2:
            return {SYN_M: 0}
        choice = _prior_choice(bars, last.session_index)
        if choice == "fade":
            return GapHold("gap-hold").targets(history, view)
        if choice == "break":
            return OrbHold("orb-hold").targets(history, view)
        return {SYN_M: 0}


def _generate(family: str, seed: int, calendar_days: int, start: date) -> tuple[tuple[Session, ...], int]:
    if family not in FAMILIES:
        raise ValueError(f"unknown book family {family}")
    spec = FAMILIES[family]
    rng = random.Random(seed)
    previous = dict(STARTS)
    regime = "zero"
    gap_state = 0.0
    pins = 0
    sessions: list[Session] = []
    for session_index, session_date in enumerate(session_dates(start, calendar_days)):
        regime = _next_regime(rng, regime, spec)
        gap_state = _next_gap(rng, gap_state, spec)
        scale = {symbol: _scale(rng, regime) for symbol in (SYN_M, SYN_N)}
        drafted: dict[str, list[tuple[int, int, int, int]]] = {}
        halves: dict[str, int] = {}
        shared_path = [rng.gauss(0, 1) for _index in range(13)]
        for symbol in (SYN_M, SYN_N):
            rows, half, used = _session_rows(
                rng, previous[symbol], scale[symbol] * VOL_TICKS[symbol], spec, regime, gap_state, shared_path
            )
            drafted[symbol] = rows
            halves[symbol] = half
            pins += used
        for symbol in (SYN_M, SYN_N):
            vol = scale[symbol] * VOL_TICKS[symbol]
            shared = shared_path[-1]
            idio = rng.gauss(0, 1)
            shock = CROSS_CORR * shared + (1.0 - CROSS_CORR ** 2) ** 0.5 * idio
            innovation = int(round(spec["rho"] * halves[symbol] + shock * vol))
            bar, used = _one(drafted[symbol][-1][3], innovation, rng)
            drafted[symbol].append(bar)
            pins += used
            previous[symbol] = bar[3]
        bars: dict[str, tuple[Bar, ...]] = {}
        for symbol in (SYN_M, SYN_N):
            built = []
            for bar_index, ohlc in enumerate(drafted[symbol]):
                bar = Bar(symbol, session_date, session_index, bar_index, *ohlc)
                bar.check()
                built.append(bar)
            bars[symbol] = tuple(built)
        sessions.append(Session(session_date, session_index, bars))
    return tuple(sessions), pins


def _next_regime(rng: random.Random, current: str, spec: dict[str, float]) -> str:
    if spec["mode"] not in {1.0, 2.0}:
        return "zero"
    if rng.random() < STAY:
        return current
    return rng.choice(("zero", "up", "down", "squeeze"))


def _next_gap(rng: random.Random, current: float, spec: dict[str, float]) -> float:
    if spec["mode"] != 5.0:
        return 0.0
    if rng.random() < STAY:
        return current
    return rng.choice((0.0, 0.5, -0.4))


def _scale(rng: random.Random, regime: str) -> float:
    if regime == "squeeze":
        return 0.35
    if rng.random() < 0.15:
        return 2.0
    return 1.0


def _session_rows(
    rng: random.Random,
    previous_close: int,
    vol: float,
    spec: dict[str, float],
    regime: str,
    gap_state: float,
    shared_path: list[float],
) -> tuple[list[tuple[int, int, int, int]], int, int]:
    pins = 0
    gap = int(round(rng.gauss(0, vol)))
    first, used = _open_bar(previous_close, gap, int(round(rng.gauss(0, vol))), rng)
    pins += used
    rows = [first]
    half = first[3] - previous_close
    opening_sign = _sign(first[3] - first[0])
    for index in range(1, LAST_BAR):
        drift = _drift(spec, regime, opening_sign, vol, gap, gap_state)
        shared = shared_path[index]
        idio = rng.gauss(0, 1)
        shock = CROSS_CORR * shared + (1.0 - CROSS_CORR ** 2) ** 0.5 * idio
        innovation = int(round(drift + shock * vol))
        bar, used = _one(rows[-1][3], innovation, rng)
        pins += used
        rows.append(bar)
    return rows, half, pins


def _drift(spec: dict[str, float], regime: str, opening_sign: int, vol: float, gap: int, gap_state: float) -> float:
    mode = spec["mode"]
    if mode == 1.0:
        if regime == "up":
            return spec["drift"] * vol
        if regime == "down":
            return -spec["drift"] * vol
        return 0.0
    if mode == 2.0:
        return -spec["drift"] * vol * opening_sign
    if mode == 3.0:
        return spec["drift"] * vol * opening_sign
    if mode == 4.0:
        return -spec["drift"] * vol * opening_sign
    if mode == 5.0:
        return -gap_state * gap / 10.0
    return 0.0


def _open_bar(previous: int, gap: int, innovation: int, rng: random.Random) -> tuple[tuple[int, int, int, int], int]:
    raw = causal_bar(previous, gap, innovation, _wick(rng), _wick(rng))
    return raw[:4], int(raw[4])


def _one(previous: int, innovation: int, rng: random.Random) -> tuple[tuple[int, int, int, int], int]:
    raw = causal_bar(previous, 0, innovation, _wick(rng), _wick(rng))
    return raw[:4], int(raw[4])


def _wick(rng: random.Random) -> int:
    return int(abs(rng.gauss(0.0, 1.0)))


def _break(bars: list[Bar] | tuple[Bar, ...], session_index: int) -> tuple[int, int] | None:
    if session_index < 2 or not _compressed(bars, session_index):
        return None
    prior = [bar for bar in bars if bar.session_index == session_index - 1]
    if not prior:
        return None
    hi = max(bar.high_ticks for bar in prior)
    lo = min(bar.low_ticks for bar in prior)
    for bar in bars:
        if bar.session_index != session_index or bar.bar_index == OPEN_BAR:
            continue
        if bar.close_ticks >= hi + COST_TICKS:
            return bar.bar_index, 1
        if bar.close_ticks <= lo - COST_TICKS:
            return bar.bar_index, -1
    return None


def _compressed(bars: list[Bar] | tuple[Bar, ...], session_index: int) -> bool:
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
    median = ordered[len(ordered) // 2]
    return prior_width < median


def _orb(bars: list[Bar] | tuple[Bar, ...], session_index: int) -> tuple[int, int, int] | None:
    current = [bar for bar in bars if bar.session_index == session_index]
    opening = _at(current, OPEN_BAR)
    if opening is None:
        return None
    span = max(COST_TICKS * 2, opening.high_ticks - opening.low_ticks)
    for bar in current:
        if bar.bar_index == OPEN_BAR or bar.bar_index > HOLD_CAP:
            continue
        if bar.close_ticks >= opening.high_ticks + COST_TICKS:
            return bar.bar_index, 1, span
        if bar.close_ticks <= opening.low_ticks - COST_TICKS:
            return bar.bar_index, -1, span
    return None


def _reached(bars: list[Bar] | tuple[Bar, ...], session_index: int, entry_index: int, direction: int, target: int) -> bool:
    current = [bar for bar in bars if bar.session_index == session_index and bar.bar_index == entry_index]
    last = _last([bar for bar in bars if bar.session_index == session_index])
    if not current or last is None or last.bar_index <= entry_index:
        return False
    start = current[0].close_ticks
    if direction > 0:
        return last.close_ticks - start >= target
    return start - last.close_ticks >= target


def _prior_choice(bars: list[Bar] | tuple[Bar, ...], session_index: int) -> str:
    prior = [bar for bar in bars if bar.session_index == session_index - 1]
    before = [bar for bar in bars if bar.session_index == session_index - 2]
    if not prior or not before:
        return "flat"
    gap = prior[0].open_ticks - before[-1].close_ticks
    move = prior[-1].close_ticks - prior[0].open_ticks
    if abs(gap) < COST_TICKS or move == 0 or gap == 0:
        return "flat"
    if _sign(move) == -_sign(gap):
        return "fade"
    if _sign(move) == _sign(gap):
        return "break"
    return "flat"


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
