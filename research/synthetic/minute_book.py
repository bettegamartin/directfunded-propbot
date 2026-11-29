"""Minute bars for a later free-tier study. This module does not fetch them.

A minute bar has an open, a high, a low, and a close. Those four prices are
not six traded prints, and this module does not invent the path between them.
A stop that the open has already crossed fills at the open. A stop that only
the low or the high crosses fills at that adverse extreme, because that
extreme was printed and the stop price in between was not.

MES is the micro S&P 500 contract. It is the equity-index micro that matches
the published first-half-hour hypothesis. The choice is not a fit to a
synthetic result. Tick size 0.25 and 1.25 dollars per tick are the standard
contract terms. Commission is provisional.

The last three months of a sample stay unread unless the caller releases
them. The primary name is trend-break.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from research.synthetic.book import OrbHold, TrendBreak
from research.synthetic.rth import SYN_M, LateMicro
from research.synthetic.types import Bar, StrategyView

NEW_YORK = ZoneInfo("America/New_York")
RTH_OPEN = time(9, 30)
RTH_CLOSE = time(16, 0)
TICK_SIZE = 0.25
TICK_DOLLARS = 1.25
# Provisional. Not a brokerage card and not a QuantConnect fee model.
COMMISSION_DOLLARS = 0.50
SLIPPAGE_TICKS = 1
PRIMARY = "trend-break"
COMPARISONS = ("late-m30", "orb-hold")
EARLY_CLOSES = {
    # Supplied research dates, not a complete exchange holiday book.
    date(2024, 11, 29): time(13, 0),
    date(2024, 12, 24): time(13, 0),
}


@dataclass(frozen=True)
class MinuteBar:
    """One exchange minute. ``end`` is timezone-aware."""

    contract: str
    end: datetime
    open: float
    high: float
    low: float
    close: float

    def check(self) -> None:
        if self.end.tzinfo is None:
            raise ValueError("minute end needs a timezone")
        prices = (self.open, self.high, self.low, self.close)
        if any(price <= 0 for price in prices):
            raise ValueError("minute price must be positive")
        if abs(self.open / TICK_SIZE - round(self.open / TICK_SIZE)) > 1e-9:
            raise ValueError("minute price is not a 0.25 tick")
        if self.high < max(self.open, self.close) or self.low > min(self.open, self.close):
            raise ValueError("minute high or low is impossible")


@dataclass(frozen=True)
class ContractMap:
    """A session and the contract already chosen for it. No volume is used."""

    session: date
    contract: str
    close_time: time


def contract_for(session: date) -> str:
    """Front quarterly expiry that is still at least eight days away.

    The expiry is the third Friday of March, June, September, or December.
    That date is known before the session. The roll does not use volume.
    """

    for expiry in _expiries(session.year) + _expiries(session.year + 1):
        if (expiry - session).days >= 8:
            month_code = {3: "H", 6: "M", 9: "U", 12: "Z"}[expiry.month]
            return f"MES{month_code}{expiry.year % 100:02d}"
    raise RuntimeError("no contract expiry follows this session")


def session_close(session: date) -> time:
    return EARLY_CLOSES.get(session, RTH_CLOSE)


def in_rth(moment: datetime, session: date) -> bool:
    local = moment.astimezone(NEW_YORK)
    if local.date() != session:
        return False
    close = session_close(session)
    stamp = local.time().replace(tzinfo=None)
    return RTH_OPEN < stamp <= close


def prepare_sessions(minutes: tuple[MinuteBar, ...]) -> tuple[dict[date, tuple[MinuteBar, ...]], tuple[str, ...]]:
    """Group a contract's own minutes. Missing minutes reject the session.

    Nothing is filled forward. A contract change starts a new series, so the
    roll price is not a trade.
    """

    if any(bar.contract == "" for bar in minutes):
        raise ValueError("a minute needs a contract id")
    ordered = tuple(sorted(minutes, key=lambda bar: (bar.end, bar.contract)))
    for left, right in zip(ordered, ordered[1:]):
        if right.end <= left.end and right.contract == left.contract:
            raise ValueError("minutes are not strictly increasing")
    by_session: dict[tuple[date, str], list[MinuteBar]] = {}
    for bar in ordered:
        bar.check()
        local_date = bar.end.astimezone(NEW_YORK).date()
        if not in_rth(bar.end, local_date):
            continue
        if bar.contract != contract_for(local_date):
            continue
        by_session.setdefault((local_date, bar.contract), []).append(bar)
    kept: dict[date, tuple[MinuteBar, ...]] = {}
    rejected: list[str] = []
    for (session, contract), bars in sorted(by_session.items()):
        if _complete(session, bars):
            kept[session] = tuple(bars)
        else:
            rejected.append(f"{session.isoformat()}:{contract}")
    return kept, tuple(rejected)


def split_year(sessions: tuple[date, ...]) -> dict[str, tuple[date, ...]]:
    """Six months, then three, then three. The last slice is the holdout."""

    ordered = tuple(sorted(set(sessions)))
    if not ordered:
        raise ValueError("no sessions")
    months = sorted({(item.year, item.month) for item in ordered})
    if len(months) < 12:
        raise ValueError("the sample does not cover twelve months")
    windows = {
        "inspect": set(months[:6]),
        "check": set(months[6:9]),
        "holdout": set(months[9:12]),
    }
    return {
        name: tuple(item for item in ordered if (item.year, item.month) in chosen)
        for name, chosen in windows.items()
    }


def run_research(
    minutes: tuple[MinuteBar, ...],
    *,
    release_holdout: bool = False,
    primary: str = PRIMARY,
    commission: float = COMMISSION_DOLLARS,
    slippage_ticks: int = SLIPPAGE_TICKS,
) -> dict[str, object]:
    """Aggregate dollars only. Holdout minutes are not scored unless released."""

    if primary != PRIMARY:
        raise ValueError("the primary name is trend-break")
    sessions, rejected = prepare_sessions(minutes)
    parts = split_year(tuple(sessions))
    scored = parts["inspect"] + parts["check"]
    if release_holdout:
        scored = scored + parts["holdout"]
    rules = {
        "trend-break": TrendBreak("trend-break"),
        "late-m30": LateMicro("late-m30"),
        "orb-hold": OrbHold("orb-hold"),
    }
    rows = []
    for name, rule in rules.items():
        result = _simulate(sessions, scored, rule, commission, slippage_ticks)
        doubled = _simulate(sessions, scored, rule, commission * 2, slippage_ticks * 2)
        result["cost2x_net_usd"] = doubled["net_usd"]
        result["role"] = "primary" if name == PRIMARY else "comparison"
        result["decides_the_pilot"] = name == PRIMARY
        rows.append(result)
    return {
        "unit": "USD",
        "schema_1_1": False,
        "symbol": "MES",
        "primary": PRIMARY,
        "release_holdout": release_holdout,
        "holdout_sessions": len(parts["holdout"]),
        "scored_sessions": len(scored),
        "rejected_sessions": rejected,
        "payout": "not_applied",
        "rows": rows,
        "bars_exported": 0,
    }


def stop_fill(open_price: float, low_price: float, high_price: float, side: int, stop: float) -> float | None:
    """Fill only at a printed price. The stop itself is not assumed to trade."""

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


def preflight() -> tuple[str, ...]:
    return (
        "Use a free QuantConnect organization in the browser. A phone browser is enough.",
        "Open Research. Paste research/synthetic/templates/qc_free_research.py into one cell.",
        "Leave AUTHORIZE_FREE_HISTORY false and run the cell. It must not request history.",
        "Read the aggregates. Do not copy minute bars into this public repository.",
        "Set the flag true only when you authorize one free MES minute request. This run does not.",
        "Do not start a live node, a paper node, or a paid data subscription.",
    )


def _complete(session: date, bars: list[MinuteBar]) -> bool:
    cursor = datetime.combine(session, RTH_OPEN, NEW_YORK) + timedelta(minutes=1)
    close = datetime.combine(session, session_close(session), NEW_YORK)
    expected = []
    while cursor <= close:
        expected.append(cursor)
        cursor += timedelta(minutes=1)
    ends = [bar.end.astimezone(NEW_YORK).replace(second=0, microsecond=0) for bar in bars]
    return ends == expected


def _simulate(sessions, scored, rule, commission: float, slippage_ticks: int) -> dict[str, object]:
    history: list[Bar] = []
    pending = 0
    position = 0
    entry = 0.0
    stop = 0.0
    gross = 0.0
    costs = 0.0
    trips = 0
    equity = 0.0
    peak = 0.0
    drawdown = 0.0
    contract = ""
    session_count = 0
    _last_price = 0.0
    for session in scored:
        bars = sessions[session]
        if bars[0].contract != contract:
            if position:
                gross += _dollars(position, entry, _last_price)
                costs += _fee(commission, slippage_ticks)
                trips += 1
            position = 0
            pending = 0
            history = []
            contract = bars[0].contract
        _last_price = bars[-1].close
        windows = _windows(bars)
        if windows is None:
            continue
        session_count += 1
        for index, window in enumerate(windows):
            first = window[0]
            if pending and position == 0:
                position = pending
                entry = first.open
                stop = entry - pending * 8 * TICK_SIZE
                costs += _fee(commission, slippage_ticks)
                pending = 0
            if position:
                for minute in window:
                    filled = stop_fill(minute.open, minute.low, minute.high, position, stop)
                    if filled is not None:
                        gross += _dollars(position, entry, filled)
                        costs += _fee(commission, slippage_ticks)
                        position = 0
                        trips += 1
                        break
                    equity_mark = equity + gross - costs
                    peak = max(peak, equity_mark)
                    drawdown = max(drawdown, peak - equity_mark)
            decision = _decision_bar(window, session, session_count - 1, index)
            history.append(decision)
            if index == len(windows) - 1:
                if position:
                    gross += _dollars(position, entry, window[-1].close)
                    costs += _fee(commission, slippage_ticks)
                    position = 0
                    trips += 1
                pending = 0
                continue
            view = StrategyView({SYN_M: position}, {SYN_M: 1 if position else 0})
            pending = rule.targets({SYN_M: tuple(history)}, view).get(SYN_M, 0)
        equity = gross - costs
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)
    net = gross - costs
    weeks = max(session_count / 5.0, 1.0)
    return {
        "rule": rule.name,
        "sessions": session_count,
        "gross_usd": gross,
        "net_usd": net,
        "per_trade_usd": (net / trips) if trips else 0.0,
        "trades_per_week": trips / weeks,
        "max_drawdown_usd": drawdown,
        "round_trips": trips,
    }


def _windows(bars: tuple[MinuteBar, ...]) -> tuple[tuple[MinuteBar, ...], ...] | None:
    if len(bars) % 30 != 0:
        return None
    return tuple(tuple(bars[index : index + 30]) for index in range(0, len(bars), 30))


def _decision_bar(window: tuple[MinuteBar, ...], session: date, session_index: int, bar_index: int) -> Bar:
    def ticks(price: float) -> int:
        return int(round(price / TICK_SIZE))

    bar = Bar(
        SYN_M,
        session,
        session_index,
        bar_index,
        ticks(window[0].open),
        ticks(max(item.high for item in window)),
        ticks(min(item.low for item in window)),
        ticks(window[-1].close),
    )
    bar.check()
    return bar


def _dollars(side: int, entry: float, exit_price: float) -> float:
    return side * (exit_price - entry) / TICK_SIZE * TICK_DOLLARS


def _fee(commission: float, slippage_ticks: int) -> float:
    return commission + slippage_ticks * TICK_DOLLARS


def _expiries(year: int) -> tuple[date, ...]:
    found = []
    for month in (3, 6, 9, 12):
        fridays = [day for day in range(1, 22) if date(year, month, day).weekday() == 4]
        found.append(date(year, month, fridays[2]))
    return tuple(found)


# Silence an unused import if a caller checks the zone at UTC.
_UTC = timezone.utc
