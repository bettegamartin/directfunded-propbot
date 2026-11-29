"""Print-clock account. The same fills as the fine shadow, then the policy.

``fine_result`` never applied a floor or a payout. ``path_account`` turned the
intrabar stop off and still reserved a 16-tick stop that was not an order.
This ledger places the stop on the raw entry print. Slippage is cash, not a
second price. A print through that stop is the fill. A wick is not used.

Six prints in a 30-minute bar are not a bid and an ask, and they cannot test
a 10-second hold. Futureify's contract cap and second payout are unknown.
Nothing here is provider eligibility.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from research.synthetic.account import payout_gross
from research.synthetic.pathgen import (
    COMMISSION_CENTS,
    MICRO_TICK_CENTS,
    SYN_M,
    Tape,
    to_usd,
)
from research.synthetic.policy import note_inactivity, settle_session
from research.synthetic.types import AccountProfile, Bar, Session, StrategyView

STOP_REFERENCE = "raw_print"
# The stop is raw_entry ± stop_ticks. The slipped price is not the anchor.


@dataclass
class _Fill:
    gross: int
    receipt: int
    session_date: date


@dataclass
class Ledger:
    cash: int
    peak: int
    floor: int
    day_start_equity: int
    qty: int = 0
    entry: int = 0
    payouts: list[_Fill] = field(default_factory=list)
    gross_withdrawn: int = 0
    best_day: int = 0
    qualifying_days: int = 0
    commission_paid: int = 0
    gross_trade: int = 0
    round_trips: int = 0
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
    price_pnl: int = 0
    gate_refusals: int = 0

    @property
    def positions(self) -> dict:
        return {}


def run_print_account(
    tape: Tape,
    strategy: object,
    profile: AccountProfile,
    *,
    stop_ticks: int | None,
    slippage: int = 1,
    commission: int = COMMISSION_CENTS,
    tick_value: int = MICRO_TICK_CENTS,
) -> dict[str, int | str | None]:
    """Walk prints, then the session policy. Stop reference is the raw print."""

    book = Ledger(
        cash=profile.starting_equity,
        peak=profile.starting_equity,
        floor=profile.starting_equity - profile.drawdown,
        day_start_equity=profile.starting_equity,
        cycle_cash_basis=profile.starting_equity,
    )
    history: list[Bar] = []
    pending = 0
    bars_open = 0
    start = tape.sessions[0].session_date if tape.sessions else date(2024, 1, 2)
    for session_index, session in enumerate(tape.sessions):
        if book.failed:
            break
        if profile.policy_id:
            note_inactivity(book, session.session_date, start, profile.policy_id)
        if book.failed:
            break
        book.day_start_equity = book.cash
        book.day_price_pnl = book.price_pnl
        series = session.bars[SYN_M]
        for bar_index, bar in enumerate(series):
            prices = tape.prints[session_index][bar_index]
            pending, bars_open = _bar(
                book,
                prices,
                pending,
                bars_open,
                bar_index == len(series) - 1,
                profile,
                stop_ticks,
                slippage,
                commission,
                tick_value,
                session.session_date,
            )
            if book.failed:
                break
            history.append(bar)
            if bar_index == len(series) - 1:
                pending = 0
                bars_open = 0
                continue
            if book.qty:
                bars_open += 1
            view = StrategyView({SYN_M: book.qty}, {SYN_M: bars_open})
            pending = strategy.targets({SYN_M: tuple(history)}, view).get(SYN_M, 0)
            pending = _clip(pending, profile)
        if book.failed:
            break
        _close_session(book, profile, session.session_date, start)
    net = book.gross_trade - book.commission_paid
    return {
        "gross_cents": book.gross_trade,
        "net_cents": net,
        "commission_cents": book.commission_paid,
        "cash_cents": book.cash,
        "net_cash_cents": book.cash + book.gross_withdrawn - profile.starting_equity - profile.activation_fee,
        "round_trips": book.round_trips,
        "payout_count": len(book.payouts),
        "gross_receipts_cents": sum(item.receipt for item in book.payouts),
        "failed": int(book.failed),
        "failure_reason": book.failure_reason,
        "stop_reference": STOP_REFERENCE,
    }


def run_print_dollars(
    tape: Tape,
    strategy: object,
    profile: AccountProfile,
    *,
    stop_ticks: int | None,
    slippage: int = 1,
    commission: int = COMMISSION_CENTS,
) -> dict[str, object]:
    raw = run_print_account(
        tape,
        strategy,
        profile,
        stop_ticks=stop_ticks,
        slippage=slippage,
        commission=commission,
    )
    return {
        "unit": "USD",
        "schema_1_1": False,
        "stop_reference": STOP_REFERENCE,
        "gross_usd": to_usd(int(raw["gross_cents"])),
        "net_usd": to_usd(int(raw["net_cents"])),
        "net_cash_usd": to_usd(int(raw["net_cash_cents"])),
        "receipts_usd": to_usd(int(raw["gross_receipts_cents"])),
        "round_trips": raw["round_trips"],
        "payout_count": raw["payout_count"],
        "failed": raw["failed"],
        "failure_reason": raw["failure_reason"],
        "net_cents": raw["net_cents"],
        "gross_cents": raw["gross_cents"],
    }


def load_prints(path: Path) -> Tape:
    """Read a local print file. This does not fetch a market."""

    with path.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    required = {"timestamp", "symbol", "price", "session_index", "bar_index", "print_index", "decision_close"}
    if not rows or not required <= set(rows[0]):
        raise ValueError("print file is missing the decision and execution columns")
    sessions: dict[int, dict[int, list[tuple[int, int, str]]]] = {}
    dates: dict[int, date] = {}
    for row in rows:
        if row["symbol"] != SYN_M:
            raise ValueError("this replay fixture is SYN-M only")
        session_index = int(row["session_index"])
        bar_index = int(row["bar_index"])
        stamp = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00"))
        dates.setdefault(session_index, stamp.date())
        sessions.setdefault(session_index, {}).setdefault(bar_index, []).append(
            (int(row["print_index"]), int(row["price"]), row["decision_close"])
        )
    built_sessions = []
    built_prints = []
    for session_index in sorted(sessions):
        bars = []
        prints = []
        for bar_index in sorted(sessions[session_index]):
            ordered = [item for item in sorted(sessions[session_index][bar_index])]
            prices = tuple(price for _index, price, _flag in ordered)
            if ordered[-1][2] not in {"1", "true", "True"}:
                raise ValueError("a decision bar has no closing print")
            bar = Bar(SYN_M, dates[session_index], session_index, bar_index, prices[0], max(prices), min(prices), prices[-1])
            bar.check()
            bars.append(bar)
            prints.append(prices)
        built_sessions.append(Session(dates[session_index], session_index, {SYN_M: tuple(bars)}))
        built_prints.append(tuple(prints))
    return Tape(tuple(built_sessions), tuple(built_prints), tuple(() for _item in built_prints), 0)


def _bar(
    book: Ledger,
    prices: tuple[int, ...],
    pending: int,
    bars_open: int,
    session_close: bool,
    profile: AccountProfile,
    stop_ticks: int | None,
    slippage: int,
    commission: int,
    tick_value: int,
    session_date: date,
) -> tuple[int, int]:
    if pending != book.qty and not book.failed:
        if book.qty:
            _exit(book, prices[0], slippage, commission, tick_value, session_date)
            if _broke(book, prices[0], tick_value, profile):
                return 0, 0
        if pending and _room(book, pending, profile, stop_ticks, slippage, commission, tick_value):
            _enter(book, pending, prices[0], slippage, commission, tick_value, session_date)
            bars_open = 0
        elif pending:
            book.gate_refusals += 1
    for price in prices:
        if book.qty and stop_ticks is not None and _through(book.qty, book.entry, price, stop_ticks):
            _exit(book, price, slippage, commission, tick_value, session_date)
            pending = 0
            if _broke(book, price, tick_value, profile):
                return 0, 0
            break
        if _broke(book, price, tick_value, profile):
            return 0, 0
    if session_close and book.qty:
        _exit(book, prices[-1], slippage, commission, tick_value, session_date)
    if _broke(book, prices[-1], tick_value, profile):
        return 0, 0
    return (0 if session_close else pending), bars_open


def _through(qty: int, entry: int, price: int, stop_ticks: int | None) -> bool:
    if stop_ticks is None or qty == 0:
        return False
    if qty > 0:
        return price <= entry - stop_ticks
    return price >= entry + stop_ticks


def _exit(book: Ledger, price: int, slippage: int, commission: int, tick_value: int, session_date: date) -> None:
    move = book.qty * (price - book.entry) * tick_value
    cost = _fee(book.qty, slippage, commission, tick_value)
    book.gross_trade += move
    book.price_pnl += move
    book.commission_paid += cost
    book.cash += move - cost
    book.qty = 0
    book.entry = 0
    book.round_trips += 1
    book.last_fill_date = session_date


def _enter(book: Ledger, qty: int, price: int, slippage: int, commission: int, tick_value: int, session_date: date) -> None:
    book.qty = qty
    book.entry = price
    cost = _fee(qty, slippage, commission, tick_value)
    book.commission_paid += cost
    book.cash -= cost
    book.last_fill_date = session_date


def _fee(qty: int, slippage: int, commission: int, tick_value: int) -> int:
    return abs(qty) * (commission + slippage * tick_value)


def _equity(book: Ledger, mark: int, tick_value: int) -> int:
    if book.qty == 0:
        return book.cash
    return book.cash + book.qty * (mark - book.entry) * tick_value


def _broke(book: Ledger, mark: int, tick_value: int, profile: AccountProfile) -> bool:
    """Fail on this print. A later print in the bar cannot restore the account."""

    if _equity(book, mark, tick_value) > book.floor:
        return False
    if book.qty:
        _exit(book, mark, 0, 0, tick_value, book.last_fill_date or date(2024, 1, 2))
    book.failed = True
    book.failure_reason = "floor"
    return True


def _room(
    book: Ledger,
    qty: int,
    profile: AccountProfile,
    stop_ticks: int | None,
    slippage: int,
    commission: int,
    tick_value: int,
) -> bool:
    if abs(qty) > profile.max_contracts_per_symbol or abs(qty) > profile.max_contracts_total:
        return False
    if not profile.risk_gate or stop_ticks is None:
        return True
    # Reserve the stop that this fill will actually place. No hypothetical order.
    risk = abs(qty) * stop_ticks * tick_value + _fee(qty, slippage, commission, tick_value)
    capacity = book.cash - book.floor - profile.retained_cushion
    return risk <= capacity


def _clip(qty: int, profile: AccountProfile) -> int:
    cap = min(profile.max_contracts_per_symbol, profile.max_contracts_total)
    if qty > cap:
        return cap
    if qty < -cap:
        return -cap
    return qty


def _close_session(book: Ledger, profile: AccountProfile, session_date: date, start: date) -> None:
    day = book.cash - book.day_start_equity
    if day > book.best_day:
        book.best_day = day
    if not profile.policy_id and day >= profile.qualifying_day_profit:
        book.qualifying_days += 1
    if profile.policy_id:
        settle_session(book, profile, session_date, start, _peak)
        return
    last = book.payouts[-1].session_date if book.payouts else None
    gross = payout_gross(
        equity=book.cash,
        starting=profile.starting_equity,
        floor=book.floor,
        gross_withdrawn=book.gross_withdrawn,
        best_day=book.best_day,
        qualifying_days=book.qualifying_days,
        day_index=(session_date - start).days,
        days_since_payout=None if last is None else (session_date - last).days,
        profile=profile,
    )
    if gross:
        receipt = gross * profile.trader_split_percent // 100
        book.cash -= gross
        book.gross_withdrawn += gross
        book.payouts.append(_Fill(gross, receipt, session_date))
    _peak(book, book.cash, profile)


def _peak(book: Ledger, equity: int, profile: AccountProfile) -> None:
    if equity > book.peak and profile.floor_mode == "trailing" and not book.floor_locked:
        book.peak = equity
        book.floor = max(book.floor, equity - profile.drawdown)
