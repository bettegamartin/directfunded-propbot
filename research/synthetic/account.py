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
class _Lot:
    quantity: int
    fill_ticks: int
    raw_ticks: int


@dataclass
class _Position:
    symbol: str
    quantity: int
    stop_ticks: int
    bars_open: int
    lots: list[_Lot] = field(default_factory=list)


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
    price_pnl: int = 0
    gross_trade_pnl: int = 0
    commission_paid: int = 0
    gate_refusals: int = 0
    flat_sessions: int = 0
    entry_requests: int = 0
    entry_blocks: int = 0
    blocks_after_trade: int = 0
    horizon_activity: dict[int, dict[str, int]] = field(default_factory=dict)
    failed: bool = False
    failure_reason: str | None = None
    floor_locked: bool = False
    cycle_price: int = 0
    cycle_cash_basis: int = 0
    cycle_best: int = 0
    day_price_pnl: int = 0
    pending_gross: int = 0
    pending_on: date | None = None
    payout_denied: int = 0
    idle_warnings: int = 0
    last_fill_date: date | None = None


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
        cycle_cash_basis=profile.starting_equity,
    )
    remaining = set(horizons)
    covers = {
        horizon: _series_covers(sessions, start_session, stop, start_date, horizon)
        for horizon in remaining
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
        book.day_price_pnl = book.price_pnl
        if profile.policy_id:
            from research.synthetic.policy import note_inactivity

            note_inactivity(book, session.session_date, start_date, profile.policy_id)
        if book.failed:
            book.session_pnls.append(book.cash - book.day_start_equity)
        else:
            fills_before = book.fills
            _run_session(
                session, book, history, pending, instruments, cost, profile, symbols, strategy
            )
            if book.failed:
                book.session_pnls.append(book.cash - book.day_start_equity)
                if profile.policy_id and book.pending_gross:
                    book.payout_denied += 1
                    book.pending_gross = 0
                    book.pending_on = None
            else:
                if book.fills != fills_before:
                    book.last_fill_date = session.session_date
                _close_session(book, session.session_date, start_date, profile)
                if book.fills == fills_before:
                    book.flat_sessions += 1
        _check_ledger(book, profile)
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
                book.horizon_activity[horizon] = _activity_snapshot(book, profile)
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
        price_pnl=book.price_pnl,
        gross_trade_pnl=book.gross_trade_pnl,
        commission_paid=book.commission_paid,
        gate_refusals=book.gate_refusals,
        flat_sessions=book.flat_sessions,
        entry_requests=book.entry_requests,
        entry_blocks=book.entry_blocks,
        blocks_after_trade=book.blocks_after_trade,
        terminal_capacity=_terminal_capacity(book, profile),
        horizon_activity=dict(book.horizon_activity),
        payout_denied=book.payout_denied,
        idle_warnings=book.idle_warnings,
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
        opens = {symbol: bars[symbol].open_ticks for symbol in symbols}
        if profile.intrabar_stop and _gap_stops(book, bars, instruments, cost, profile, held):
            book.bars_in_market += len(held)
            return
        if _apply_targets(book, pending, opens, instruments, cost, profile, symbols, held):
            book.bars_in_market += len(held)
            return
        for symbol in list(book.positions):
            if not profile.intrabar_stop:
                break
            position = book.positions[symbol]
            fill = resolve_intrabar_exit(
                position.quantity,
                bars[symbol],
                position.stop_ticks,
                None,
                cost.slippage_ticks,
            )
            if fill is None:
                continue
            held.add(symbol)
            raw_stop = fill + cost.slippage_ticks if position.quantity > 0 else fill - cost.slippage_ticks
            _close_qty(
                book,
                symbol,
                abs(position.quantity),
                raw_stop,
                fill,
                instruments,
                cost,
                profile,
                already_slipped=True,
            )
            if _fail_if_breach(book, _adverse_marks(book, bars), instruments, profile):
                _flatten_at(book, _adverse_marks(book, bars), instruments, cost, profile, held)
                book.bars_in_market += len(held)
                return
        adverse = _adverse_marks(book, bars)
        if book.positions and _fail_if_breach(book, adverse, instruments, profile):
            held.update(book.positions)
            _flatten_at(book, adverse, instruments, cost, profile, held)
            book.bars_in_market += len(held)
            return
        if profile.trail_mark == "intraday" and book.positions:
            _update_peak(book, _equity(book, _favorable_marks(book, bars), instruments), profile)
            closes = {symbol: bars[symbol].close_ticks for symbol in book.positions}
            if _fail_if_breach(book, closes, instruments, profile):
                held.update(book.positions)
                _flatten_at(book, closes, instruments, cost, profile, held)
                book.bars_in_market += len(held)
                return
        if bar_index == count - 1 and book.positions:
            for symbol in list(book.positions):
                held.add(symbol)
                raw = bars[symbol].close_ticks
                _close_qty(
                    book,
                    symbol,
                    abs(book.positions[symbol].quantity),
                    raw,
                    raw,
                    instruments,
                    cost,
                    profile,
                    already_slipped=False,
                )
                marks = {name: bars[name].close_ticks for name in book.positions}
                if _fail_if_breach(book, marks, instruments, profile):
                    _flatten_at(book, marks, instruments, cost, profile, held)
                    book.bars_in_market += len(held)
                    return
        for position in book.positions.values():
            position.bars_open += 1
        book.bars_in_market += len(held)
        for symbol in symbols:
            history[symbol].append(bars[symbol])
        close_marks = {symbol: bars[symbol].close_ticks for symbol in book.positions}
        if not profile.policy_id:
            _update_peak(book, _equity(book, close_marks, instruments), profile)
        pending.clear()
        pending.update(_targets(strategy, history, book, symbols, profile))


def _gap_stops(
    book: _Book,
    bars: Mapping[str, Bar],
    instruments: Mapping[str, Instrument],
    cost: CostModel,
    profile: AccountProfile,
    held: set[str],
) -> bool:
    """Honor an open that is already through a stop before any new target."""

    for symbol in list(book.positions):
        position = book.positions[symbol]
        opened = bars[symbol].open_ticks
        gapped = (position.quantity > 0 and opened <= position.stop_ticks) or (
            position.quantity < 0 and opened >= position.stop_ticks
        )
        if not gapped:
            continue
        held.add(symbol)
        _close_qty(
            book,
            symbol,
            abs(position.quantity),
            opened,
            opened,
            instruments,
            cost,
            profile,
            already_slipped=False,
        )
        if _fail_if_breach(book, _adverse_marks(book, bars), instruments, profile):
            _flatten_at(book, _adverse_marks(book, bars), instruments, cost, profile, held)
            return True
    return False


def _apply_targets(
    book: _Book,
    pending: Mapping[str, int],
    opens: Mapping[str, int],
    instruments: Mapping[str, Instrument],
    cost: CostModel,
    profile: AccountProfile,
    symbols: tuple[str, ...],
    held: set[str],
) -> bool:
    """Exits first, one fill at a time. A breach stops any further increase."""

    for symbol in symbols:
        current = _qty(book, symbol)
        target = pending.get(symbol, 0)
        if current == 0:
            continue
        if target != 0 and _sign(target) == _sign(current) and abs(target) >= abs(current):
            continue
        held.add(symbol)
        close_count = abs(current) if target == 0 or _sign(target) != _sign(current) else abs(current) - abs(target)
        _close_qty(
            book,
            symbol,
            close_count,
            opens[symbol],
            opens[symbol],
            instruments,
            cost,
            profile,
            already_slipped=False,
        )
        if _fail_if_breach(book, opens, instruments, profile):
            _flatten_at(book, opens, instruments, cost, profile, held)
            return True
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
                book.entry_requests += 1
                book.entry_blocks += 1
                book.gate_refusals += 1
                if book.fills > 0:
                    book.blocks_after_trade += 1
                break
            book.entry_requests += 1
            held.add(symbol)
            _open_one(book, symbol, step, opens[symbol], instruments, cost, profile)
            _note_exposure(book, profile)
            if _fail_if_breach(book, opens, instruments, profile):
                _flatten_at(book, opens, instruments, cost, profile, held)
                return True
    return book.failed


def _close_session(book: _Book, session_date: date, start_date: date, profile: AccountProfile) -> None:
    day_pnl = book.cash - book.day_start_equity
    book.session_pnls.append(day_pnl)
    if profile.policy_id:
        from research.synthetic.policy import settle_session

        settle_session(book, profile, session_date, start_date, _update_peak)
        return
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
    lot = _Lot(1, fill, raw_ticks)
    if symbol in book.positions:
        position = book.positions[symbol]
        position.lots.append(lot)
        position.quantity += step
        position.stop_ticks = _tight_stop(position, profile.stop_ticks)
    else:
        book.positions[symbol] = _Position(
            symbol,
            step,
            _stop_price(fill, step, profile.stop_ticks),
            0,
            [lot],
        )


def _close_qty(
    book: _Book,
    symbol: str,
    count: int,
    raw_ticks: int,
    fill_ticks: int,
    instruments: Mapping[str, Instrument],
    cost: CostModel,
    profile: AccountProfile,
    *,
    already_slipped: bool,
) -> None:
    position = book.positions[symbol]
    if count <= 0 or count > abs(position.quantity):
        raise RuntimeError("close quantity is outside the open position")
    side = -_sign(position.quantity)
    fill = fill_ticks if already_slipped else slipped(raw_ticks, side, cost.slippage_ticks)
    sign = _sign(position.quantity)
    tick_value = instruments[symbol].tick_value
    left = count
    price_pnl = 0
    gross_pnl = 0
    while left:
        lot = position.lots[0]
        take = min(left, lot.quantity)
        price_pnl += (fill - lot.fill_ticks) * sign * take * tick_value
        gross_pnl += (raw_ticks - lot.raw_ticks) * sign * take * tick_value
        lot.quantity -= take
        left -= take
        if lot.quantity == 0:
            position.lots.pop(0)
    commission = cost.commission * count
    book.price_pnl += price_pnl
    book.gross_trade_pnl += gross_pnl
    book.commission_paid += commission
    book.cash += price_pnl - commission
    book.variable_cost += commission + cost.slippage_ticks * tick_value * count
    book.fills += 1
    book.contracts += count
    position.quantity = sign * (abs(position.quantity) - count)
    if position.quantity == 0:
        book.round_trips += 1
        del book.positions[symbol]
    else:
        position.stop_ticks = _tight_stop(position, profile.stop_ticks)


def _charge(book: _Book, count: int, tick_value: int, cost: CostModel) -> None:
    commission = cost.commission * count
    book.cash -= commission
    book.commission_paid += commission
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
    daily_hit = profile.daily_loss_enabled and book.day_start_equity - equity >= profile.daily_loss_limit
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
    profile: AccountProfile,
    held: set[str],
) -> None:
    for symbol in list(book.positions):
        position = book.positions[symbol]
        held.add(symbol)
        raw = marks.get(symbol)
        if raw is None:
            raw = position.lots[-1].fill_ticks
        _close_qty(
            book,
            symbol,
            abs(position.quantity),
            raw,
            raw,
            instruments,
            cost,
            profile,
            already_slipped=False,
        )
    book.failed = True


def _risk_allows(
    book: _Book,
    symbol: str,
    marks: Mapping[str, int],
    instruments: Mapping[str, Instrument],
    cost: CostModel,
    profile: AccountProfile,
) -> bool:
    """Stop risk must fit in both the floor reserve and the daily-loss room.

    Existing risk is the distance from the current mark to the stop, not the
    original entry-to-stop distance. A gap beyond the stop is not covered.
    """

    if not profile.risk_gate:
        return True
    equity = _equity(book, marks, instruments)
    capacity = equity - _binding_level(book, profile) - profile.retained_cushion
    if capacity <= 0:
        return False
    existing = 0
    for held, position in book.positions.items():
        existing += _mark_risk(position, marks[held], instruments[held].tick_value, cost)
    return existing + _new_contract_risk(symbol, marks[symbol], instruments, cost, profile) <= capacity


def _binding_level(book: _Book, profile: AccountProfile) -> int:
    if not profile.daily_loss_enabled:
        return book.floor
    daily_line = book.day_start_equity - profile.daily_loss_limit
    return max(book.floor, daily_line)


def _mark_risk(position: _Position, mark: int, tick_value: int, cost: CostModel) -> int:
    quantity = abs(position.quantity)
    if position.quantity > 0:
        ticks = max(0, mark - position.stop_ticks)
    else:
        ticks = max(0, position.stop_ticks - mark)
    exit_cost = quantity * (cost.commission + cost.slippage_ticks * tick_value)
    return ticks * quantity * tick_value + exit_cost


def _new_contract_risk(
    symbol: str,
    mark: int,
    instruments: Mapping[str, Instrument],
    cost: CostModel,
    profile: AccountProfile,
) -> int:
    tick_value = instruments[symbol].tick_value
    # The sign is not known here; distance is stop_ticks plus the adverse slippage
    # from the raw mark to the fill, which is the same for long and short.
    ticks = profile.stop_ticks + cost.slippage_ticks
    exit_cost = cost.commission + cost.slippage_ticks * tick_value
    entry_cost = cost.commission + cost.slippage_ticks * tick_value
    return ticks * tick_value + exit_cost + entry_cost


def _equity(book: _Book, marks: Mapping[str, int], instruments: Mapping[str, Instrument]) -> int:
    total = book.cash
    for symbol, position in book.positions.items():
        if symbol not in marks:
            raise RuntimeError(f"missing mark for open position {symbol}")
        sign = _sign(position.quantity)
        tick_value = instruments[symbol].tick_value
        for lot in position.lots:
            total += (marks[symbol] - lot.fill_ticks) * sign * lot.quantity * tick_value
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
    end_session: int,
    start_date: date,
    horizon: int,
) -> bool:
    """Coverage uses only ``[start_session, end_session)``, not bars past the cut."""

    problem = _calendar_problem(sessions, start_session, end_session, start_date, horizon)
    if problem == "missing sessions":
        raise ValueError("missing sessions inside the supplied horizon window")
    return problem is None


def _calendar_problem(
    sessions: Sequence[Session],
    start_session: int,
    end_session: int,
    start_date: date,
    horizon: int,
) -> str | None:
    window = list(sessions[start_session:end_session])
    end = start_date + timedelta(days=horizon)
    if not window:
        return "horizon boundary not reached"
    relevant = [session for session in window if session.session_date < end]
    if not relevant:
        return "horizon boundary not reached"
    for earlier, later in zip(relevant, relevant[1:]):
        if (later.session_date - earlier.session_date).days > 3:
            return "missing sessions"
    last = relevant[-1].session_date
    reached = any(session.session_date >= end for session in window) or last >= end - timedelta(days=3)
    if not reached:
        return "horizon boundary not reached"
    return None


def _activity_snapshot(book: _Book, profile: AccountProfile) -> dict[str, int]:
    return {
        "gross_trade_pnl": book.gross_trade_pnl,
        "price_pnl": book.price_pnl,
        "commission_paid": book.commission_paid,
        "fills": book.fills,
        "round_trips": book.round_trips,
        "entry_requests": book.entry_requests,
        "entry_blocks": book.entry_blocks,
        "flat_sessions": book.flat_sessions,
        "blocks_after_trade": book.blocks_after_trade,
        "capacity": _terminal_capacity(book, profile),
    }


def _terminal_capacity(book: _Book, profile: AccountProfile) -> int:
    if book.failed:
        return 0
    return book.cash - _binding_level(book, profile) - profile.retained_cushion


def _check_ledger(book: _Book, profile: AccountProfile) -> None:
    trading = book.price_pnl - book.commission_paid
    if sum(book.session_pnls) != trading:
        raise RuntimeError("session pnl does not reconcile to price pnl minus commissions")
    if book.cash != profile.starting_equity + trading - book.gross_withdrawn:
        raise RuntimeError("terminal cash does not reconcile to pnl, charges, and withdrawals")
    receipts = sum(item.receipt for item in book.payouts)
    expected = sum(item.gross * profile.trader_split_percent // 100 for item in book.payouts)
    if receipts != expected:
        raise RuntimeError("receipts do not match the gross withdrawal split")


def _tight_stop(position: _Position, stop_ticks: int) -> int:
    sign = _sign(position.quantity)
    stops = [_stop_price(lot.fill_ticks, sign, stop_ticks) for lot in position.lots]
    if sign > 0:
        return max(stops)
    return min(stops)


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
