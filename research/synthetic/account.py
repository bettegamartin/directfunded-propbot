"""Invented single-account walker.

The walker marks the adverse side of a bar before any favorable side, flattens
at the session close, and does not open a replacement account. Simulated
withdrawals are eligibility events inside this model. They are not payments.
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
    round_trips: int = 0
    bars_in_market: int = 0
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
    """Return the invented gross withdrawal, or 0 when the rules refuse it."""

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
    above_floor = equity - floor - 1
    gross = min(above_buffer, above_floor)
    if gross < profile.min_withdrawal:
        return 0
    return gross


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
    them. The account clock starts on the first session it is allowed to trade.
    """

    if not sessions:
        raise ValueError("sessions are required")
    if start_session < 0 or start_session >= len(sessions):
        raise ValueError("start_session is outside the path")
    stop = len(sessions) if end_session is None else end_session
    if stop <= start_session or stop > len(sessions):
        raise ValueError("end_session is outside the path")
    symbols = tuple(instruments)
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
    pending = _targets(strategy, history, book, symbols, profile)
    snapshots: dict[int, Snapshot] = {}
    remaining = set(horizons)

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
        if not book.failed:
            _close_session(book, session.session_date, start_date, profile)
        next_date = sessions[index + 1].session_date if index + 1 < stop else None
        for horizon in sorted(remaining):
            if _horizon_due(session.session_date, next_date, start_date, horizon, book.failed):
                snapshots[horizon] = _snapshot(book, profile)
                remaining.remove(horizon)

    if remaining:
        missing = ", ".join(str(day) for day in sorted(remaining))
        raise RuntimeError(f"trial {trial_id} ended before horizon(s) {missing}")
    return TrialResult(
        trial_id=trial_id,
        snapshots=snapshots,
        terminal=_snapshot(book, profile),
        fills=book.fills,
        round_trips=book.round_trips,
        bars_in_market=book.bars_in_market,
        failure_reason=book.failure_reason,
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
        held_symbols: set[str] = set()
        for symbol in symbols:
            if _move_to(
                book,
                symbol,
                pending.get(symbol, 0),
                bars[symbol].open_ticks,
                instruments,
                cost,
                profile,
            ):
                held_symbols.add(symbol)
        open_marks = {symbol: bars[symbol].open_ticks for symbol in symbols}
        if _breach(book, open_marks, instruments, profile, "open"):
            _fail_flatten(book, open_marks, instruments, cost)
            book.bars_in_market += len(held_symbols)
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
                held_symbols.add(symbol)
                _realize_close(book, symbol, fill, instruments, cost)
        adverse = {
            symbol: bars[symbol].low_ticks if position.quantity > 0 else bars[symbol].high_ticks
            for symbol, position in book.positions.items()
        }
        if _breach(book, adverse, instruments, profile, "adverse"):
            for symbol in list(book.positions):
                held_symbols.add(symbol)
            _fail_flatten(book, adverse, instruments, cost)
            book.bars_in_market += len(held_symbols)
            return
        if bar_index == count - 1:
            for symbol in list(book.positions):
                position = book.positions[symbol]
                fill = slipped(bars[symbol].close_ticks, -position.quantity, cost.slippage_ticks)
                _realize_close(book, symbol, fill, instruments, cost)
                held_symbols.add(symbol)
        for position in book.positions.values():
            position.bars_open += 1
        book.bars_in_market += len(held_symbols)
        for symbol in symbols:
            history[symbol].append(bars[symbol])
        close_marks = {symbol: bars[symbol].close_ticks for symbol in symbols}
        _update_peak(book, _equity(book, close_marks, instruments), profile)
        pending.clear()
        pending.update(_targets(strategy, history, book, symbols, profile))


def _close_session(book: _Book, session_date: date, start_date: date, profile: AccountProfile) -> None:
    day_pnl = book.cash - book.day_start_equity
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
    book.gross_withdrawn += gross
    book.payouts.append(
        _Payout(
            day_index=_day_index(session_date, start_date),
            session_date=session_date,
            gross=gross,
            receipt=receipt,
        )
    )


def _move_to(
    book: _Book,
    symbol: str,
    target: int,
    raw_ticks: int,
    instruments: Mapping[str, Instrument],
    cost: CostModel,
    profile: AccountProfile,
) -> bool:
    current = book.positions[symbol].quantity if symbol in book.positions else 0
    if current == target:
        return current != 0
    changed = False
    if current != 0:
        fill = slipped(raw_ticks, -current, cost.slippage_ticks)
        _realize_close(book, symbol, fill, instruments, cost)
        changed = True
    if target != 0:
        _realize_open(book, symbol, target, raw_ticks, instruments, cost, profile)
        changed = True
    return changed


def _realize_open(
    book: _Book,
    symbol: str,
    quantity: int,
    raw_ticks: int,
    instruments: Mapping[str, Instrument],
    cost: CostModel,
    profile: AccountProfile,
) -> None:
    fill = slipped(raw_ticks, quantity, cost.slippage_ticks)
    tick_value = instruments[symbol].tick_value
    book.cash -= cost.commission
    book.variable_cost += cost.commission + cost.slippage_ticks * tick_value
    book.fills += 1
    stop = fill - profile.stop_ticks if quantity > 0 else fill + profile.stop_ticks
    book.positions[symbol] = _Position(symbol, quantity, fill, stop, 0)


def _realize_close(
    book: _Book,
    symbol: str,
    fill_ticks: int,
    instruments: Mapping[str, Instrument],
    cost: CostModel,
) -> None:
    position = book.positions.pop(symbol)
    tick_value = instruments[symbol].tick_value
    pnl = (fill_ticks - position.entry_ticks) * position.quantity * tick_value
    book.cash += pnl - cost.commission
    book.variable_cost += cost.commission + cost.slippage_ticks * tick_value
    book.fills += 1
    book.round_trips += 1


def _breach(
    book: _Book,
    marks: Mapping[str, int],
    instruments: Mapping[str, Instrument],
    profile: AccountProfile,
    where: str,
) -> bool:
    del where
    equity = _equity(book, marks, instruments)
    floor_hit = equity <= book.floor
    daily_hit = book.day_start_equity - equity >= profile.daily_loss_limit
    if not floor_hit and not daily_hit:
        return False
    book.failure_reason = "floor" if floor_hit else "daily_loss"
    return True


def _fail_flatten(
    book: _Book,
    marks: Mapping[str, int],
    instruments: Mapping[str, Instrument],
    cost: CostModel,
) -> None:
    for symbol in list(book.positions):
        position = book.positions[symbol]
        raw = marks.get(symbol, position.entry_ticks)
        fill = slipped(raw, -position.quantity, cost.slippage_ticks)
        _realize_close(book, symbol, fill, instruments, cost)
    book.failed = True


def _equity(book: _Book, marks: Mapping[str, int], instruments: Mapping[str, Instrument]) -> int:
    total = book.cash
    for symbol, position in book.positions.items():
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
        quantity={
            symbol: book.positions[symbol].quantity if symbol in book.positions else 0
            for symbol in symbols
        },
        bars_open={
            symbol: book.positions[symbol].bars_open if symbol in book.positions else 0
            for symbol in symbols
        },
    )
    desired = strategy.targets(history, view)
    return clip_quantities(
        {symbol: desired.get(symbol, 0) for symbol in symbols},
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
) -> bool:
    end = start_date + timedelta(days=horizon)
    if session_date >= end:
        return False
    if failed or next_date is None or next_date >= end:
        return True
    return False


def _day_index(day: date, start: date) -> int:
    return (day - start).days + 1


def _within_consistency(best_day: int, total_profit: int, ratio: float) -> bool:
    scale = 1_000_000
    limit = int(round(ratio * scale))
    return best_day * scale <= limit * total_profit
