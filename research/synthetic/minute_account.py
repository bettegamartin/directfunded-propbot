"""Minute fills on a fictional account. This is not a provider ledger.

The shadow uses the same open, stop, and flatten order as the pinned
notebook walk. A minute has four prices. The adverse extreme is a worst
case, not a claim that the low printed before the close. A later close
does not restore a floor that the extreme already crossed.
"""

from __future__ import annotations

from research.synthetic.account import payout_gross
from research.synthetic.types import AccountProfile

COMMISSION = 0.50
SLIP_TICKS = 1
STOP_TICKS = 8


def shadow(kept: dict, dates: tuple, rule: object, spec: dict, multiple: int = 1) -> dict[str, float | int]:
    """Unconstrained dollar shadow. No floor, no payout, no quote substitution."""

    gross, costs, trips = _walk(kept, dates, rule, spec, multiple, account=None)
    return {
        "gross_usd": gross / 100.0,
        "costs_usd": costs / 100.0,
        "net_usd": (gross - costs) / 100.0,
        "round_trips": trips,
    }


def run_minute_account(
    kept: dict,
    dates: tuple,
    rule: object,
    spec: dict,
    profile: AccountProfile,
) -> dict[str, int | bool | str | None]:
    """Same fills, then a fictional floor, cushion, and withdrawal."""

    book = _Book(profile)
    _walk(kept, dates, rule, spec, 1, account=book)
    return {
        "cash_cents": book.cash,
        "failed": book.failed,
        "failure_reason": book.failure_reason,
        "gate_refusals": book.gate_refusals,
        "payout_count": len(book.payouts),
        "gross_withdrawn_cents": book.gross_withdrawn,
        "receipt_cents": sum(item[1] for item in book.payouts),
        "round_trips": book.trips,
        "payout": "hypothetical_fixture",
        "provider_eligibility": False,
    }


def fictional_profile() -> AccountProfile:
    """Small invented account. Not a Tradeify or Futureify rule."""

    return AccountProfile(
        name="fictional-minute",
        starting_equity=10_000,
        floor_mode="static",
        drawdown=2_000,
        lock_at_start=False,
        daily_loss_limit=0,
        qualifying_day_profit=1,
        qualifying_days_required=1,
        consistency_ratio=1.0,
        payout_buffer=0,
        min_withdrawal=1,
        min_days_before_first=0,
        min_days_between=0,
        trader_split_percent=80,
        activation_fee=0,
        stop_ticks=STOP_TICKS,
        max_contracts_per_symbol=1,
        max_contracts_total=1,
        retained_cushion=100,
        risk_gate=True,
        daily_loss_enabled=False,
        intrabar_stop=True,
    )


class _Book:
    def __init__(self, profile: AccountProfile) -> None:
        self.profile = profile
        self.cash = profile.starting_equity
        self.floor = profile.starting_equity - profile.drawdown
        self.failed = False
        self.failure_reason: str | None = None
        self.gate_refusals = 0
        self.gross_withdrawn = 0
        self.best_day = 0
        self.qualifying_days = 0
        self.payouts: list[tuple[int, int]] = []
        self.trips = 0
        self.day_pnl = 0
        self.start_date = None
        self.last_payout = None


def _walk(kept, dates, rule, spec, multiple: int, account: _Book | None) -> tuple[int, int, int]:
    history: list[object] = []
    pending = 0
    position = 0
    bars_open = 0
    entry = 0.0
    stop = 0.0
    gross = 0
    costs = 0
    trips = 0
    contract = ""
    last_close = None
    previous = None
    next_ordinal = 0
    tick = spec["tick"]
    tick_cents = int(round(spec["tick_dollars"] * 100))
    fee = int(round((COMMISSION * 100) + SLIP_TICKS * tick_cents)) * multiple

    def add(pnl: int, charge: int) -> None:
        nonlocal gross, costs, trips
        gross += pnl
        costs += charge
        trips += 1
        if account is not None:
            account.cash += pnl - charge
            account.day_pnl += pnl - charge
            account.trips += 1

    for session in dates:
        if account is not None and account.failed:
            break
        minutes = kept[session]
        this_contract = str(minutes[0]["contract"])
        if this_contract != contract:
            if position and last_close is not None:
                add(_pnl(position, entry, last_close, tick, tick_cents), fee)
                position = 0
            pending = 0
            history = []
            bars_open = 0
            contract = this_contract
        session_ordinal = next_ordinal
        next_ordinal += 1
        last_close = minutes[-1]["close"]
        if account is not None:
            account.day_pnl = 0
            if account.start_date is None:
                account.start_date = session
        windows = [minutes[index:index + 30] for index in range(0, len(minutes), 30)]
        if any(len(window) != 30 for window in windows):
            raise ValueError("a minute session must be complete 30-minute windows")
        for index, window in enumerate(windows):
            if pending != position:
                if position:
                    add(_pnl(position, entry, window[0]["open"], tick, tick_cents), fee)
                    position = 0
                    bars_open = 0
                if pending and _allowed(account, pending, tick_cents, fee):
                    position = pending
                    entry = window[0]["open"]
                    stop = entry - position * STOP_TICKS * tick
                    costs += fee
                    if account is not None:
                        account.cash -= fee
                        account.day_pnl -= fee
                    bars_open = 0
                elif pending and account is not None:
                    account.gate_refusals += 1
            if position and account is not None and _adverse_fail(account, position, entry, window, tick, tick_cents):
                position = 0
                pending = 0
                bars_open = 0
                break
            if position:
                for minute in window:
                    filled = _stop(minute["open"], minute["low"], minute["high"], position, stop)
                    if filled is not None:
                        add(_pnl(position, entry, filled, tick, tick_cents), fee)
                        position = 0
                        bars_open = 0
                        previous = minute
                        break
                    previous = minute
                else:
                    bars_open += 1
            previous = window[-1]
            history.append(_decision(window, session_ordinal, index, tick))
            if index == len(windows) - 1:
                if position:
                    add(_pnl(position, entry, window[-1]["close"], tick, tick_cents), fee)
                    position = 0
                    bars_open = 0
                pending = 0
                continue
            view = _View({ "SYN-M": position }, { "SYN-M": bars_open })
            pending = int(rule.targets({"SYN-M": tuple(history)}, view).get("SYN-M", 0))
        if account is not None and not account.failed:
            _settle(account, session)
        del previous
    return gross, costs, trips


def _allowed(account: _Book | None, pending: int, tick_cents: int, fee: int) -> bool:
    if account is None or not account.profile.risk_gate:
        return True
    risk = abs(pending) * STOP_TICKS * tick_cents + (2 * fee)
    room = account.cash - account.floor - account.profile.retained_cushion
    return risk <= room


def _adverse_fail(account: _Book, position: int, entry: float, window: list, tick: float, tick_cents: int) -> bool:
    for minute in window:
        adverse = minute["low"] if position > 0 else minute["high"]
        equity = account.cash + _pnl(position, entry, adverse, tick, tick_cents)
        if equity <= account.floor:
            account.cash += _pnl(position, entry, adverse, tick, tick_cents)
            account.failed = True
            account.failure_reason = "intraday_floor"
            return True
    return False


def _settle(account: _Book, session) -> None:
    if account.day_pnl >= account.profile.qualifying_day_profit:
        account.qualifying_days += 1
    if account.day_pnl > account.best_day:
        account.best_day = account.day_pnl
    start = account.start_date or session
    last = account.last_payout
    gross = payout_gross(
        equity=account.cash,
        starting=account.profile.starting_equity,
        floor=account.floor,
        gross_withdrawn=account.gross_withdrawn,
        best_day=account.best_day,
        qualifying_days=account.qualifying_days,
        day_index=(session - start).days,
        days_since_payout=None if last is None else (session - last).days,
        profile=account.profile,
    )
    if not gross:
        return
    receipt = gross * account.profile.trader_split_percent // 100
    account.cash -= gross
    account.gross_withdrawn += gross
    account.payouts.append((gross, receipt))
    account.last_payout = session


def _pnl(side: int, entry: float, exit_price: float, tick: float, tick_cents: int) -> int:
    return int(round(side * (exit_price - entry) / tick * tick_cents))


def _stop(open_price: float, low_price: float, high_price: float, side: int, stop: float) -> float | None:
    if side > 0:
        if open_price <= stop:
            return open_price
        if low_price <= stop:
            return low_price
        return None
    if open_price >= stop:
        return open_price
    if high_price >= stop:
        return high_price
    return None


def _decision(window: list, session_index: int, bar_index: int, tick: float) -> object:
    class Bar:
        pass

    bar = Bar()
    bar.session_index = session_index
    bar.bar_index = bar_index
    bar.open_ticks = int(round(window[0]["open"] / tick))
    bar.high_ticks = int(round(max(item["high"] for item in window) / tick))
    bar.low_ticks = int(round(min(item["low"] for item in window) / tick))
    bar.close_ticks = int(round(window[-1]["close"] / tick))
    return bar


class _View:
    def __init__(self, quantity: dict, bars_open: dict) -> None:
        self.quantity = quantity
        self.bars_open = bars_open
