"""Session gate, frozen rules, and the minute fill walker.

Importing this module does not construct QuantBook and does not request history.
"""
from qc_constants import (
    CHECK_MONTHS,
    CLOSED,
    COMMISSION,
    COST_TICKS,
    EARLY_CLOSE,
    ENTRY_DECISION_BAR,
    HOLD_CAP,
    LAST_BAR,
    OPEN_BAR,
    ROUND_TRIP_TICKS,
    INSPECT_MONTHS,
    PRIMARY,
    REQUEST_END,
    REQUEST_MODE,
    REQUEST_START,
    SLIP_TICKS,
    SMOKE_END,
    SMOKE_START,
    SPECS,
    STOP_TICKS,
    SYMBOL,
    SYN,
)
from qc_clock import (
    _accept_bar,
    _code,
    _count,
    _date,
    _minute,
    _valid_price,
    _zone,
    as_new_york,
    contract_for,
    expected_ends,
    in_rth,
)

def score_symbol(ticker, minutes, source, failures, request_mode, listings=None):
    spec = SPECS[ticker]
    notes = {}
    kept, rejected = prepare_sessions(minutes, spec, listings, notes)
    leaked = [day for day in kept if (day.year, day.month) >= (2026, 9)]
    if leaked:
        for day in leaked:
            del kept[day]
            rejected.append(day.isoformat() + ":holdout")
    expected = _expected_days(request_mode)
    partial = expected is not None and len(kept) < len(expected)
    if request_mode == "synthetic" or request_mode == "smoke":
        segments = [("smoke", tuple(sorted(kept)))]
    else:
        segments = [
            ("inspect", tuple(day for day in sorted(kept) if (day.year, day.month) in INSPECT_MONTHS)),
            ("check", tuple(day for day in sorted(kept) if (day.year, day.month) in CHECK_MONTHS)),
        ]
    index_of = None if expected is None else {day: index for index, day in enumerate(expected)}
    rules = (
        TrendBreak(PRIMARY),
        LateMicro("late-m30"),
        OrbHold("orb-hold"),
    )
    rows = []
    for segment, dates in segments:
        for rule in rules:
            base = walk(kept, dates, rule, spec, 1, index_of=index_of)
            stressed = walk(kept, dates, rule, spec, 2, index_of=index_of)
            quoted = walk(kept, dates, rule, spec, 1, quote=True, index_of=index_of)
            status = _status(dates, rejected, failures, base["round_trips"], partial)
            rows.append({
                "source": source,
                "symbol": ticker,
                "tick_dollars": spec["tick_dollars"],
                "segment": segment,
                "rule": rule.name,
                "role": "primary" if rule.name == PRIMARY and ticker == SYMBOL else "comparison",
                "decides": rule.name == PRIMARY and ticker == SYMBOL,
                "gross_usd": base["gross_usd"],
                "costs_usd": base["costs_usd"],
                "net_usd": base["net_usd"],
                "cost2x_net_usd": stressed["net_usd"],
                "quote_net_usd": quoted["net_usd"],
                "quote_fills": quoted["quote_fills"],
                "quote_fallbacks": quoted["quote_fallbacks"],
                "round_trips": base["round_trips"],
                "trades_per_week": base["trades_per_week"],
                "max_drawdown_usd": base["max_drawdown_usd"],
                "interval_low": base["interval_low"],
                "interval_high": base["interval_high"],
                "sessions": len(dates),
                "rejected_sessions": len(rejected),
                "expected_sessions": 0 if expected is None else len(expected),
                "data_status": status,
                "fail_closed": status in {"empty", "all_rejected", "request_failed", "holdout_leak", "partial"},
            })
    reason_text = ",".join(
        "{0}:{1}".format(name, count) for name, count in sorted(notes["reasons"].items())
    ) or "none"
    gate = (
        "session_gate symbol={0} filtered_contract={1} reasons={2} kept_sessions={3} "
        "raw_symbols={4}"
    ).format(
        ticker,
        notes["filtered_contract"],
        reason_text,
        len(kept),
        ",".join(item["raw"] + ":" + item["expiry"].isoformat() for item in (listings or [])) or "none",
    )
    return rows, gate


def _expected_days(request_mode):
    from datetime import timedelta

    if request_mode == "smoke":
        start, end = _date(SMOKE_START), _date(SMOKE_END)
    elif request_mode == "full":
        start, end = _date(REQUEST_START), _date(REQUEST_END)
    else:
        return None
    found = []
    cursor = start
    while cursor <= end:
        if cursor.weekday() < 5 and cursor not in CLOSED:
            found.append(cursor)
        cursor += timedelta(days=1)
    return found


def coverage_line(ticker, minutes, request_mode, listings=None):
    """Say whether 2026-08-31 was actually present. Do not call the window complete."""

    from datetime import date

    if request_mode == "synthetic":
        return "coverage symbol={0} aug31=not_applicable window=synthetic".format(ticker)
    spec = SPECS[ticker]
    kept, rejected = prepare_sessions(minutes, spec, listings)
    expected = _expected_days(request_mode) or []
    missing = [day for day in expected if day not in kept]
    aug31 = date(2026, 8, 31)
    if request_mode != "full":
        state = "outside_this_request"
    elif aug31 in kept:
        state = "present"
    else:
        state = "unconfirmed"
    shown = ",".join(day.isoformat() for day in missing[:8]) or "none"
    extra = max(len(missing) - 8, 0)
    return (
        "coverage symbol={0} expected={1} kept={2} missing={3} missing_dates={4} "
        "more={5} rejected={6} aug31={7} "
        "aug31_note=2026-08-28_17:00_is_Friday_futures_break_not_Monday_cash_close"
    ).format(ticker, len(expected), len(kept), len(missing), shown, extra, len(rejected), state)


def _status(dates, rejected, failures, trips, partial):
    if failures and not dates:
        return "request_failed"
    if any(item.endswith(":holdout") for item in rejected):
        return "holdout_leak"
    if not dates and rejected:
        return "all_rejected"
    if not dates:
        return "empty"
    if partial:
        return "partial"
    if trips == 0:
        return "no_trades"
    return "traded"


def prepare_sessions(minutes, spec, listings=None, notes=None):
    """Keep a cash session only when every expected minute is present once.

    A day-qualified symbol such as MES18U26 is the same contract as MESU26
    only when its month, year, and day agree with the expiry that selected
    it. Without that expiry, only the compact code from the session calendar
    is accepted. A wrong root, month, year, day, or roll is counted and dropped.
    """

    if notes is None:
        notes = {}
    notes["filtered_contract"] = 0
    notes["reasons"] = {}
    grouped = {}
    for bar in minutes:
        local = as_new_york(bar["end"])
        session = local.date()
        if session.weekday() >= 5 or session in CLOSED:
            continue
        if not in_rth(local, session):
            continue
        accepted, reason = _accept_bar(bar, session, spec["root"], listings)
        if accepted is None:
            notes["filtered_contract"] += 1
            notes["reasons"][reason] = notes["reasons"].get(reason, 0) + 1
            continue
        grouped.setdefault(session, []).append(accepted)
    kept = {}
    rejected = []
    for session, bars in sorted(grouped.items()):
        ordered = sorted(bars, key=lambda item: as_new_york(item["end"]))
        ends = [as_new_york(item["end"]).replace(second=0, microsecond=0) for item in ordered]
        if any(bar.get("conflict") for bar in ordered):
            _count(notes, "conflict")
            rejected.append(session.isoformat() + ":conflict")
            continue
        if len(ends) != len(set(ends)):
            _count(notes, "duplicate")
            rejected.append(session.isoformat() + ":duplicate")
            continue
        if any(not _valid_price(item, spec["tick"]) for item in ordered):
            _count(notes, "ohlc")
            rejected.append(session.isoformat() + ":ohlc")
            continue
        if ends != expected_ends(session):
            _count(notes, "incomplete")
            rejected.append(session.isoformat() + ":incomplete")
            continue
        kept[session] = tuple(ordered)
    return kept, rejected


def walk(kept, dates, rule, spec, multiple, quote=False, index_of=None):
    """Fill the frozen target on the next minute open. A flat target exits.

    A new contract flattens at the previous contract's last close and drops
    the prior bars. The new open is not a profit or a loss. quote=True
    replaces the fixed one-tick slip with half the prior minute's bid/ask
    spread when that quote exists. It does not add the two costs.
    index_of maps a session to its place among expected weekdays. A missing
    weekday is a hole, so the next session does not use the older close as
    its prior close. A weekend is not a hole.
    """

    history = []
    pending = 0
    position = 0
    bars_open = 0
    entry = 0.0
    stop = 0.0
    gross = 0.0
    costs = 0.0
    trips = 0
    peak = 0.0
    drawdown = 0.0
    session_nets = []
    contract = ""
    last_close = None
    ordinal = 0
    previous = None
    quote_fills = 0
    quote_fallbacks = 0
    next_ordinal = 0
    tick = spec["tick"]
    tick_dollars = spec["tick_dollars"]

    def cost(prior):
        nonlocal quote_fills, quote_fallbacks
        if not quote:
            return _fee(tick_dollars, multiple)
        slip = _half_spread(prior, tick, tick_dollars)
        if slip is None:
            quote_fallbacks += 1
            return _fee(tick_dollars, multiple)
        quote_fills += 1
        return (COMMISSION * multiple) + (slip * multiple)

    def mark(equity):
        nonlocal peak, drawdown
        if equity > peak:
            peak = equity
        if peak - equity > drawdown:
            drawdown = peak - equity

    for session in dates:
        minutes = kept[session]
        this_contract = _code(minutes[0]["contract"])
        if this_contract != contract:
            if position and last_close is not None:
                gross += _pnl(position, entry, last_close, tick, tick_dollars)
                costs += cost(previous)
                trips += 1
                position = 0
            pending = 0
            history = []
            bars_open = 0
            contract = this_contract
        if index_of is not None:
            session_ordinal = index_of[session]
        else:
            session_ordinal = next_ordinal
            next_ordinal += 1
        last_close = minutes[-1]["close"]
        windows = [minutes[index:index + 30] for index in range(0, len(minutes), 30)]
        start_net = gross - costs
        for index, window in enumerate(windows):
            if pending != position:
                if position:
                    gross += _pnl(position, entry, window[0]["open"], tick, tick_dollars)
                    costs += cost(previous)
                    trips += 1
                    position = 0
                    bars_open = 0
                if pending:
                    position = pending
                    entry = window[0]["open"]
                    stop = entry - position * STOP_TICKS * tick
                    costs += cost(previous)
                    bars_open = 0
            if position:
                for minute in window:
                    adverse = minute["low"] if position > 0 else minute["high"]
                    mark(gross + _pnl(position, entry, adverse, tick, tick_dollars) - costs)
                    filled = stop_fill(minute["open"], minute["low"], minute["high"], position, stop)
                    if filled is not None:
                        gross += _pnl(position, entry, filled, tick, tick_dollars)
                        costs += cost(previous)
                        position = 0
                        bars_open = 0
                        trips += 1
                        previous = minute
                        break
                    previous = minute
                else:
                    bars_open += 1
            previous = window[-1]
            history.append(_decision(window, session_ordinal, index, tick))
            if index == len(windows) - 1:
                if position:
                    gross += _pnl(position, entry, window[-1]["close"], tick, tick_dollars)
                    costs += cost(window[-1])
                    position = 0
                    bars_open = 0
                    trips += 1
                pending = 0
                mark(gross - costs)
                continue
            view = View({SYN: position}, {SYN: bars_open})
            pending = int(rule.targets({SYN: tuple(history)}, view).get(SYN, 0))
        session_nets.append((gross - costs) - start_net)
    low, high = _interval(session_nets)
    weeks = (len(dates) / 5.0) if dates else 0.0
    return {
        "gross_usd": gross,
        "costs_usd": costs,
        "net_usd": gross - costs,
        "round_trips": trips,
        "trades_per_week": (trips / weeks) if weeks else 0.0,
        "max_drawdown_usd": drawdown,
        "interval_low": low,
        "interval_high": high,
        "quote_fills": quote_fills,
        "quote_fallbacks": quote_fallbacks,
    }


class View:
    def __init__(self, quantity, bars_open):
        self.quantity = quantity
        self.bars_open = bars_open


class TrendBreak:
    """Break a compressed prior session, one bar after the break closes."""

    def __init__(self, name):
        self.name = name

    def targets(self, history, view):
        bars = history.get(SYN, ())
        last = _last(bars)
        if last is None or last.bar_index >= LAST_BAR:
            return {SYN: 0}
        found = _break(bars, last.session_index)
        if found is None:
            return {SYN: 0}
        break_index, direction = found
        held = view.quantity.get(SYN, 0)
        if held == direction:
            return {SYN: direction}
        if held == 0 and last.bar_index == break_index:
            return {SYN: direction}
        return {SYN: 0}


class OrbHold:
    """Opening-range expansion. Hold until the cost-sized target, eight bars, or the close."""

    def __init__(self, name):
        self.name = name

    def targets(self, history, view):
        bars = history.get(SYN, ())
        last = _last(bars)
        if last is None or last.bar_index >= LAST_BAR:
            return {SYN: 0}
        found = _orb(bars, last.session_index)
        if found is None:
            return {SYN: 0}
        entry_index, direction, target_ticks = found
        if _reached(bars, last.session_index, entry_index, direction, target_ticks):
            return {SYN: 0}
        held = view.quantity.get(SYN, 0)
        if held == direction and view.bars_open.get(SYN, 0) < HOLD_CAP:
            return {SYN: direction}
        if held == 0 and last.bar_index == entry_index:
            return {SYN: direction}
        return {SYN: 0}


class LateMicro:
    """Last half-hour only, after bar 11 has closed. The sign is prior close to that first close."""

    def __init__(self, name):
        self.name = name

    def targets(self, history, view):
        del view
        return {SYN: _late_sign(history.get(SYN, ())), "SYN-N": 0}


def _break(bars, session_index):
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


def _compressed(bars, session_index):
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


def _orb(bars, session_index):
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


def _reached(bars, session_index, entry_index, direction, target):
    current = [bar for bar in bars if bar.session_index == session_index and bar.bar_index == entry_index]
    last = _last([bar for bar in bars if bar.session_index == session_index])
    if not current or last is None or last.bar_index <= entry_index:
        return False
    start = current[0].close_ticks
    if direction > 0:
        return last.close_ticks - start >= target
    return start - last.close_ticks >= target


def _late_sign(bars):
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


def _half_hour(bars, session_index):
    current = [bar for bar in bars if bar.session_index == session_index]
    opening = _at(current, OPEN_BAR)
    prior = _prior_close(bars, session_index)
    if opening is None or prior is None:
        return None
    return opening.close_ticks - prior


def _prior_range(bars, session_index):
    prior = [bar for bar in bars if bar.session_index == session_index - 1]
    if not prior:
        return 0
    return max(bar.high_ticks for bar in prior) - min(bar.low_ticks for bar in prior)


def _prior_close(bars, session_index):
    prior = [bar for bar in bars if bar.session_index == session_index - 1]
    if not prior:
        return None
    return prior[-1].close_ticks


def _at(bars, bar_index):
    for bar in bars:
        if bar.bar_index == bar_index:
            return bar
    return None


def _last(bars):
    if not bars:
        return None
    return bars[-1]


def _sign(value):
    if value > 0:
        return 1
    if value < 0:
        return -1
    return 0


def stop_fill(open_price, low_price, high_price, side, stop):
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


def _decision(window, session_index, bar_index, tick):
    def ticks(price):
        return int(round(price / tick))

    class Bar:
        pass

    bar = Bar()
    bar.session_index = session_index
    bar.bar_index = bar_index
    bar.open_ticks = ticks(window[0]["open"])
    bar.high_ticks = ticks(max(item["high"] for item in window))
    bar.low_ticks = ticks(min(item["low"] for item in window))
    bar.close_ticks = ticks(window[-1]["close"])
    return bar


def _pnl(side, entry, exit_price, tick, tick_dollars):
    return side * (exit_price - entry) / tick * tick_dollars


def _fee(tick_dollars, multiple):
    return (COMMISSION + SLIP_TICKS * tick_dollars) * multiple


def _half_spread(minute, tick, tick_dollars):
    """Half the prior minute's bid/ask close. Missing or crossed quotes are not a fill."""

    if not minute:
        return None
    bid = minute.get("bid")
    ask = minute.get("ask")
    if bid is None or ask is None or not (ask > bid > 0) or tick <= 0:
        return None
    return ((ask - bid) / 2.0) / tick * tick_dollars


def _interval(values):
    import math

    count = len(values)
    if count < 2:
        return None, None
    mean = sum(values) / count
    variance = sum((item - mean) ** 2 for item in values) / (count - 1)
    width = 1.96 * math.sqrt(variance / count)
    return mean - width, mean + width


def synthetic_minutes():
    """Two invented cash sessions. The second opening close is eight ticks above the prior close."""

    from datetime import date

    first = _session(date(2024, 1, 16), 5000.0, 5000.0, 5000.0)
    second = _session(date(2024, 1, 17), 5000.0, 5002.0, 5003.0)
    return first + second


def _session(session, prior_level, opening_close, last_close):
    from datetime import datetime, timedelta

    zone = _zone()
    contract = contract_for(session, "MES")
    cursor = datetime(session.year, session.month, session.day, 9, 31, tzinfo=zone)
    close = datetime(session.year, session.month, session.day, 16, 0, tzinfo=zone)
    found = []
    index = 0
    while cursor <= close:
        price = prior_level
        high = price + 0.25
        low = price - 0.25
        end_price = price
        if index == 29:
            end_price = opening_close
            high = max(high, opening_close + 0.25)
            low = min(low, prior_level - 0.25)
        if index >= 360:
            price = opening_close
            end_price = opening_close
            high = opening_close + 0.25
            low = opening_close - 0.25
        if index == 389:
            end_price = last_close
            high = max(high, last_close + 0.25)
        found.append(_minute(contract, cursor, price, high, low, end_price))
        cursor += timedelta(minutes=1)
        index += 1
    return found


