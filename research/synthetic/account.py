"""Invented single-account walker.

Breach checks run after every cash-changing fill, including the session
flatten, and before a payout or a snapshot. Stops are filled before favorable
targets. A gap through a stop fills at the open. Adverse marks on open
symbols are applied together. Close-mark trailing ignores favorable wicks.
Intraday trailing may use a favorable wick only after the adverse side of
that bar has been tested against the prior floor. Modeled stop risk does not
limit a gap. The walker does not open a replacement account.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Mapping, Sequence

from research.synthetic.execute import clip_quantities, resolve_intrabar_exit, slipped
from research.synthetic.types import (
    AccountProfile,
    Bar,
    CostModel,
    Instrument,
    Session,
    Snapshot,
    Strategy,
    StrategyView,
    TrialResult,
)


@dataclass
class _Position:
    symbol: str
    quantity: int
    entry_ticks: int
    stop_ticks: int
    bars_open: int


@dataclass
class _Payout:
    day_index: int
    session_date: date
    gross: int
    receipt: int


@dataclass
class _Book:
    cash: int
    peak: int
    floor: int
    day_start_equity: int
    positions: dict[str, _Position] = field(default_factory=dict)
    payouts: list[_Payout] = field(default_factory=list)
    gross_withdrawn: int = 0
    best_day: int = 0
    qualifying_days: int = 0
    variable_cost: int = 0
    fills: int = 0
    contracts: int = 0
    round_trips: int = 0
    bars_in_market: int = 0
    max_gross: int = 0
    session_pnls: list[int] = field(default_factory=list)
    failed: bool = False
    failure_reason: str | None = None


def payout_gross(
    *,
    equity: int,
    starting: int,
    floor: int,
    gross_withdrawn: int,
    best_day: int,
    qualifying_days: int,
    day_index: int,
    days_since_payout: int | None,
    profile: AccountProfile,
) -> int:
    """Return the invented gross withdrawal, or 0 when the rules refuse it.

    The debit leaves ``retained_cushion`` currency units above the floor.
    It does not leave only one unit.
    """

    if qualifying_days < profile.qualifying_days_required:
        return 0
    total_profit = (equity - starting) + gross_withdrawn
    if total_profit <= 0:
        return 0
    if not _within_consistency(best_day, total_profit, profile.consistency_ratio):
        return 0
    if days_since_payout is None:
        if day_index < profile.min_days_before_first:
            return 0
    elif days_since_payout < profile.min_days_between:
        return 0
    above_buffer = equity - starting - profile.payout_buffer
    above_floor = equity - floor - profile.retained_cushion
    gross = min(above_buffer, above_floor)
    if gross < profile.min_withdrawal:
        return 0
    return gross


def validate_market(sessions: Sequence[Session], symbols: Sequence[str]) -> None:
    """Reject misaligned or non-chronological bars. Do not invent the missing ones."""

    if not symbols:
        raise ValueError("at least one instrument is required")
    previous: date | None = None
    for index, session in enumerate(sessions):
        if session.session_index != index:
            raise ValueError(f"session_index {session.session_index} is not chronological at {index}")
        if previous is not None and session.session_date <= previous:
            raise ValueError("session dates must be strictly increasing")
        previous = session.session_date
        lengths = []
        for symbol in symbols:
            if symbol not in session.bars:
                raise ValueError(f"session {index} is missing {symbol}")
            bars = session.bars[symbol]
            if not bars:
                raise ValueError(f"session {index} has no bars for {symbol}")
            lengths.append(len(bars))
            for bar_index, bar in enumerate(bars):
                if bar.symbol != symbol or bar.session_index != index or bar.bar_index != bar_index:
                    raise ValueError(f"bar alignment failed for {symbol} session {index}")
                if bar.session_date != session.session_date:
                    raise ValueError(f"bar date does not match session {index}")
                bar.check()
        if len(set(lengths)) != 1:
            raise ValueError(f"session {index} symbols do not share a bar count")


def run_trial(
    sessions: Sequence[Session],
    instruments: Mapping[str, Instrument],
    cost: CostModel,
    profile: AccountProfile,
    strategy: Strategy,
    *,
    start_session: int = 0,
    end_session: int | None = None,
    horizons: tuple[int, ...] = (30, 60, 90, 180),
    trial_id: str = "trial",
) -> TrialResult:
    """Walk one account from ``start_session`` inclusive to ``end_session`` exclusive.

    Bars before ``start_session`` are completed history. The signal may use
    them. A requested horizon that the supplied calendar does not reach, and
    that a failure has not already closed, raises instead of being filled in.
    """

    _validate_inputs(instruments, cost, profile, horizons)
    if not sessions:
        raise ValueError("sessions are required")
    symbols = tuple(instruments)
    validate_market(sessions, symbols)
    if start_session < 0 or start_session >= len(sessions):
        raise ValueError("start_session is outside the path")
    stop = len(sessions) if end_session is None else end_session
    if stop <= start_session or stop > len(sessions):
        raise ValueError("end_session is outside the path")
    start_date = sessions[start_session].session_date
    history: dict[str, list[Bar]] = {symbol: [] for symbol in symbols}
    for session in sessions[:start_session]:
        for symbol in symbols:
            history[symbol].extend(session.bars[symbol])

    book = _Book(
        cash=profile.starting_equity,
        peak=profile.starting_equity,
        floor=profile.starting_equity - profile.drawdown,
        day_start_equity=profile.starting_equity,
    )
    remaining = set(horizons)
    covers = {
        horizon: _series_covers(sessions, start_session, start_date, horizon) for horizon in remaining
    }
    pending = _targets(strategy, history, book, symbols, profile)
    snapshots: dict[int, Snapshot] = {}

    for index in range(start_session, stop):
        if book.failed:
            break
        session = sessions[index]
        if book.positions:
            raise RuntimeError("a position crossed the session boundary")
        book.day_start_equity = book.cash
        _run_session(
            session, book, history, pending, instruments, cost, profile, symbols, strategy
        )
        if book.failed:
            book.session_pnls.append(book.cash - book.day_start_equity)
        else:
            _close_session(book, session.session_date, start_date, profile)
        next_date = sessions[index + 1].session_date if index + 1 < stop else None
        for horizon in sorted(remaining):
            if _horizon_due(
                session.session_date,
                next_date,
                start_date,
                horizon,
                book.failed,
                covers[horizon],
            ):
                snapshots[horizon] = _snapshot(book, profile)
                remaining.remove(horizon)

    if remaining:
        missing = ", ".join(str(day) for day in sorted(remaining))
        raise RuntimeError(
            f"trial {trial_id} ended before horizon(s) {missing}; refusing to extrapolate"
        )
    return TrialResult(
        trial_id=trial_id,
        snapshots=snapshots,
        terminal=_snapshot(book, profile),
        fills=book.fills,
        round_trips=book.round_trips,
        bars_in_market=book.bars_in_market,
        failure_reason=book.failure_reason,
        contracts=book.contracts,
        max_gross_contracts=book.max_gross,
        start_session=start_session,
        session_pnls=tuple(book.session_pnls),
    )


def _run_session(
    session: Session,
    book: _Book,
    history: dict[str, list[Bar]],
    pending: dict[str, int],
    instruments: Mapping[str, Instrument],
    cost: CostModel,
    profile: AccountProfile,
    symbols: tuple[str, ...],
    strategy: Strategy,
) -> None:
    count = len(session.bars[symbols[0]])
    for bar_index in range(count):
        bars = {symbol: session.bars[symbol][bar_index] for symbol in symbols}
        held: set[str] = set()
        _apply_targets(
            book,
            pending,
            {symbol: bars[symbol].open_ticks for symbol in symbols},
            instruments,
            cost,
            profile,
            symbols,
            held,
        )
        if _fail_if_breach(book, {symbol: bars[symbol].open_ticks for symbol in symbols}, instruments, profile):
            _flatten_at(book, {symbol: bars[symbol].open_ticks for symbol in symbols}, instruments, cost, held)
            book.bars_in_market += len(held)
            return
        for symbol in list(book.positions):
            position = book.positions[symbol]
            fill = resolve_intrabar_exit(
                position.quantity,
                bars[symbol],
                position.stop_ticks,
                None,
                cost.slippage_ticks,
            )
            if fill is not None:
                held.add(symbol)
                _close_qty(book, symbol, abs(position.quantity), fill, instruments, cost, already_slipped=True)
        if _fail_if_breach(book, _open_or_stop_marks(book, bars), instruments, profile):
            _flatten_at(book, _open_or_stop_marks(book, bars), instruments, cost, held)
            book.bars_in_market += len(held)
            return
        adverse = _adverse_marks(book, bars)
        if book.positions and _fail_if_breach(book, adverse, instruments, profile):
            held.update(book.positions)
            _flatten_at(book, adverse, instruments, cost, held)
            book.bars_in_market += len(held)
            return
        if profile.trail_mark == "intraday" and book.positions:
            _update_peak(book, _equity(book, _favorable_marks(book, bars), instruments), profile)
        if bar_index == count - 1 and book.positions:
            closes = {symbol: bars[symbol].close_ticks for symbol in symbols}
            for symbol in list(book.positions):
                held.add(symbol)
                _close_qty(
                    book,
                    symbol,
                    abs(book.positions[symbol].quantity),
                    closes[symbol],
                    instruments,
                    cost,
                    already_slipped=False,
                )
            if _fail_if_breach(book, {}, instruments, profile):
                book.bars_in_market += len(held)
                return
        for position in book.positions.values():
            position.bars_open += 1
        book.bars_in_market += len(held)
        for symbol in symbols:
            history[symbol].append(bars[symbol])
        close_marks = {symbol: bars[symbol].close_ticks for symbol in book.positions}
        _update_peak(book, _equity(book, close_marks, instruments), profile)
        pending.clear()
        pending.update(_targets(strategy, history, book, symbols, profile))


def _apply_targets(
    book: _Book,
    pending: Mapping[str, int],
    opens: Mapping[str, int],
    instruments: Mapping[str, Instrument],
    cost: CostModel,
    profile: AccountProfile,
    symbols: tuple[str, ...],
    held: set[str],
) -> None:
    """Reduce or exit every symbol before any increase, then add one contract at a time."""

    for symbol in symbols:
        current = _qty(book, symbol)
        target = pending.get(symbol, 0)
        if current == 0:
            continue
        held.add(symbol)
        if target == 0 or _sign(target) != _sign(current):
            _close_qty(book, symbol, abs(current), opens[symbol], instruments, cost, already_slipped=False)
        elif abs(target) < abs(current):
            _close_qty(
                book,
                symbol,
                abs(current) - abs(target),
                opens[symbol],
                instruments,
                cost,
                already_slipped=False,
            )
    for symbol in symbols:
        target = pending.get(symbol, 0)
        while abs(_qty(book, symbol)) < abs(target):
            current = _qty(book, symbol)
            step = _sign(target)
            if current != 0 and _sign(current) != step:
                break
            if abs(current) + 1 > profile.max_contracts_per_symbol:
                break
            if _gross(book) + 1 > profile.max_contracts_total:
                break
            if not _risk_allows(book, symbol, opens, instruments, cost, profile):
                break
            held.add(symbol)
            _open_one(book, symbol, step, opens[symbol], instruments, cost, profile)
            _note_exposure(book, profile)


def _close_session(book: _Book, session_date: date, start_date: date, profile: AccountProfile) -> None:
    day_pnl = book.cash - book.day_start_equity
    book.session_pnls.append(day_pnl)
    if day_pnl > book.best_day:
        book.best_day = day_pnl
    if day_pnl >= profile.qualifying_day_profit:
        book.qualifying_days += 1
    last = book.payouts[-1].session_date if book.payouts else None
    gross = payout_gross(
        equity=book.cash,
        starting=profile.starting_equity,
        floor=book.floor,
        gross_withdrawn=book.gross_withdrawn,
        best_day=book.best_day,
        qualifying_days=book.qualifying_days,
        day_index=_day_index(session_date, start_date),
        days_since_payout=None if last is None else (session_date - last).days,
        profile=profile,
    )
    if gross <= 0:
        return
    receipt = gross * profile.trader_split_percent // 100
    book.cash -= gross
    if book.cash <= book.floor:
        raise RuntimeError("payout reserve left the account on or through the floor")
    book.gross_withdrawn += gross
    book.payouts.append(
        _Payout(
            day_index=_day_index(session_date, start_date),
            session_date=session_date,
            gross=gross,
            receipt=receipt,
        )
    )


def _open_one(
    book: _Book,
    symbol: str,
    step: int,
    raw_ticks: int,
    instruments: Mapping[str, Instrument],
    cost: CostModel,
    profile: AccountProfile,
) -> None:
    fill = slipped(raw_ticks, step, cost.slippage_ticks)
    _charge(book, 1, instruments[symbol].tick_value, cost)
    if symbol in book.positions:
        position = book.positions[symbol]
        old = abs(position.quantity)
        position.entry_ticks = (position.entry_ticks * old + fill) // (old + 1)
        position.quantity += step
        position.stop_ticks = _stop_price(position.entry_ticks, position.quantity, profile.stop_ticks)
    else:
        book.positions[symbol] = _Position(
            symbol,
            step,
            fill,
            _stop_price(fill, step, profile.stop_ticks),
            0,
        )


def _close_qty(
    book: _Book,
    symbol: str,
    count: int,
    raw_ticks: int,
    instruments: Mapping[str, Instrument],
    cost: CostModel,
    *,
    already_slipped: bool,
) -> None:
    position = book.positions[symbol]
    if count <= 0 or count > abs(position.quantity):
        raise RuntimeError("close quantity is outside the open position")
    side = -_sign(position.quantity)
    fill = raw_ticks if already_slipped else slipped(raw_ticks, side, cost.slippage_ticks)
    tick_value = instruments[symbol].tick_value
    pnl = (fill - position.entry_ticks) * _sign(position.quantity) * count * tick_value
    commission = cost.commission * count
    book.cash += pnl - commission
    book.variable_cost += commission + cost.slippage_ticks * tick_value * count
    book.fills += 1
    book.contracts += count
    left = abs(position.quantity) - count
    if left == 0:
        book.round_trips += 1
        del book.positions[symbol]
    else:
        position.quantity = _sign(position.quantity) * left


def _charge(book: _Book, count: int, tick_value: int, cost: CostModel) -> None:
    commission = cost.commission * count
    book.cash -= commission
    book.variable_cost += commission + cost.slippage_ticks * tick_value * count
    book.fills += 1
    book.contracts += count


def _fail_if_breach(
    book: _Book,
    marks: Mapping[str, int],
    instruments: Mapping[str, Instrument],
    profile: AccountProfile,
) -> bool:
    equity = _equity(book, marks, instruments)
    floor_hit = equity <= book.floor
    daily_hit = book.day_start_equity - equity >= profile.daily_loss_limit
    if not floor_hit and not daily_hit:
        return False
    book.failure_reason = "floor" if floor_hit else "daily_loss"
    book.failed = True
    return True


def _flatten_at(
    book: _Book,
    marks: Mapping[str, int],
    instruments: Mapping[str, Instrument],
    cost: CostModel,
    held: set[str],
) -> None:
    for symbol in list(book.positions):
        position = book.positions[symbol]
        held.add(symbol)
        raw = marks.get(symbol, position.entry_ticks)
        _close_qty(book, symbol, abs(position.quantity), raw, instruments, cost, already_slipped=False)
    book.failed = True


def _risk_allows(
    book: _Book,
    symbol: str,
    marks: Mapping[str, int],
    instruments: Mapping[str, Instrument],
    cost: CostModel,
    profile: AccountProfile,
) -> bool:
    """Modeled stop plus entry and exit costs must fit. A larger gap is not covered."""

    if not profile.risk_gate:
        return True
    equity = _equity(book, marks, instruments)
    capacity = equity - book.floor - profile.retained_cushion
    return _stop_risk(book, instruments, cost, profile) + _added_risk(instruments[symbol].tick_value, cost, profile) <= capacity


def _stop_risk(
    book: _Book,
    instruments: Mapping[str, Instrument],
    cost: CostModel,
    profile: AccountProfile,
) -> int:
    total = 0
    for position in book.positions.values():
        tick_value = instruments[position.symbol].tick_value
        total += abs(position.quantity) * (
            profile.stop_ticks * tick_value + cost.commission + cost.slippage_ticks * tick_value
        )
    return total


def _added_risk(tick_value: int, cost: CostModel, profile: AccountProfile) -> int:
    exit_risk = profile.stop_ticks * tick_value + cost.commission + cost.slippage_ticks * tick_value
    entry_cost = cost.commission + cost.slippage_ticks * tick_value
    return exit_risk + entry_cost


def _equity(book: _Book, marks: Mapping[str, int], instruments: Mapping[str, Instrument]) -> int:
    total = book.cash
    for symbol, position in book.positions.items():
        if symbol not in marks:
            raise RuntimeError(f"missing mark for open position {symbol}")
        total += (marks[symbol] - position.entry_ticks) * position.quantity * instruments[symbol].tick_value
    return total


def _update_peak(book: _Book, equity: int, profile: AccountProfile) -> None:
    if equity > book.peak:
        book.peak = equity
    if profile.floor_mode != "trailing":
        return
    ratcheted = book.peak - profile.drawdown
    if profile.lock_at_start:
        ratcheted = min(ratcheted, profile.starting_equity)
    if ratcheted > book.floor:
        book.floor = ratcheted


def _targets(
    strategy: Strategy,
    history: Mapping[str, Sequence[Bar]],
    book: _Book,
    symbols: tuple[str, ...],
    profile: AccountProfile,
) -> dict[str, int]:
    view = StrategyView(
        quantity={symbol: _qty(book, symbol) for symbol in symbols},
        bars_open={
            symbol: book.positions[symbol].bars_open if symbol in book.positions else 0
            for symbol in symbols
        },
    )
    desired = strategy.targets(history, view)
    return clip_quantities(
        {symbol: int(desired.get(symbol, 0)) for symbol in symbols},
        per_symbol=profile.max_contracts_per_symbol,
        total=profile.max_contracts_total,
    )


def _snapshot(book: _Book, profile: AccountProfile) -> Snapshot:
    receipts = sum(item.receipt for item in book.payouts)
    paid = bool(book.payouts)
    return Snapshot(
        failed_before_payout=book.failed and not paid,
        failed_after_payout=book.failed and paid,
        payout_count=len(book.payouts),
        first_payout_day=book.payouts[0].day_index if paid else None,
        gross_payout=sum(item.gross for item in book.payouts),
        net_cash=receipts - profile.activation_fee,
        variable_cost=book.variable_cost,
        cushion=0 if book.failed else max(0, book.cash - book.floor),
    )


def _horizon_due(
    session_date: date,
    next_date: date | None,
    start_date: date,
    horizon: int,
    failed: bool,
    covered: bool,
) -> bool:
    """Snapshot a horizon the supplied calendar actually reaches.

    A dead account keeps that frozen state through later covered horizons.
    A short calendar does not invent the missing days.
    """

    end = start_date + timedelta(days=horizon)
    if session_date >= end or not covered:
        return False
    if failed or next_date is None or next_date >= end:
        return True
    return False


def _series_covers(
    sessions: Sequence[Session],
    start_session: int,
    start_date: date,
    horizon: int,
) -> bool:
    end = start_date + timedelta(days=horizon)
    last = sessions[-1].session_date
    if any(session.session_date >= end for session in sessions[start_session:]):
        return True
    # A complete weekday calendar ends at most three days before the exclusive bound.
    return last >= end - timedelta(days=3)


def _validate_inputs(
    instruments: Mapping[str, Instrument],
    cost: CostModel,
    profile: AccountProfile,
    horizons: tuple[int, ...],
) -> None:
    if cost.commission < 0 or cost.slippage_ticks < 0:
        raise ValueError("commission and slippage cannot be negative")
    for instrument in instruments.values():
        if instrument.tick_value <= 0 or instrument.tick_size <= 0:
            raise ValueError(f"instrument {instrument.symbol} needs a positive tick value and size")
    for horizon in horizons:
        if not isinstance(horizon, int) or isinstance(horizon, bool) or horizon <= 0:
            raise ValueError("horizons must be positive integers")
    if profile.activation_fee < 0 or profile.payout_buffer < 0 or profile.min_withdrawal < 0:
        raise ValueError("fees, buffer, and minimum withdrawal cannot be negative")


def _note_exposure(book: _Book, profile: AccountProfile) -> None:
    gross = _gross(book)
    if gross > profile.max_contracts_total:
        raise RuntimeError("fill exceeded the account contract cap")
    for position in book.positions.values():
        if abs(position.quantity) > profile.max_contracts_per_symbol:
            raise RuntimeError("fill exceeded the per-symbol contract cap")
    if gross > book.max_gross:
        book.max_gross = gross


def _adverse_marks(book: _Book, bars: Mapping[str, Bar]) -> dict[str, int]:
    return {
        symbol: bars[symbol].low_ticks if position.quantity > 0 else bars[symbol].high_ticks
        for symbol, position in book.positions.items()
    }


def _favorable_marks(book: _Book, bars: Mapping[str, Bar]) -> dict[str, int]:
    return {
        symbol: bars[symbol].high_ticks if position.quantity > 0 else bars[symbol].low_ticks
        for symbol, position in book.positions.items()
    }


def _open_or_stop_marks(book: _Book, bars: Mapping[str, Bar]) -> dict[str, int]:
    """Mark survivors at the open after a stop has already been realized."""

    return {symbol: bars[symbol].open_ticks for symbol in book.positions}


def _stop_price(entry: int, quantity: int, stop_ticks: int) -> int:
    if quantity > 0:
        return entry - stop_ticks
    return entry + stop_ticks


def _qty(book: _Book, symbol: str) -> int:
    if symbol not in book.positions:
        return 0
    return book.positions[symbol].quantity


def _gross(book: _Book) -> int:
    return sum(abs(position.quantity) for position in book.positions.values())


def _sign(value: int) -> int:
    if value > 0:
        return 1
    if value < 0:
        return -1
    return 0


def _day_index(day: date, start: date) -> int:
    return (day - start).days + 1


def _within_consistency(best_day: int, total_profit: int, ratio: float) -> bool:
    scale = 1_000_000
    limit = int(round(ratio * scale))
    return best_day * scale <= limit * total_profit
