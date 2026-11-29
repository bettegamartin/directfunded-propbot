# Paste this whole file into one QuantConnect Research cell and run it.
# Leave AUTHORIZE_FREE_HISTORY false. That run does not construct QuantBook.
# Set it true only in your own Research session, and only for the frozen
# 2025-12-01 through 2026-08-31 MES request. COMPARE_MNQ stays false until
# that MES pass is finished. Do not paste minute bars back into the repository.
# This file was not executed inside QuantConnect. cloud_runtime_verified is false.
#
# Clock: the official history tables stamp the row at the bar close
# (09:31 is the first cash minute, 16:00 is the last, and an early close is
# 13:00). TradeBar.end_time is that close. A frame index is that same stamp.
# This file does not add a minute to either one.
# https://www.quantconnect.com/docs/v2/writing-algorithms/historical-data/history-requests
# https://www.quantconnect.com/services/inspector?type=T:QuantConnect.Data.Market.TradeBar&language=python

AUTHORIZE_FREE_HISTORY = False
COMPARE_MNQ = False
PRIMARY = "trend-break"
SYMBOL = "MES"
COMPARISON_SYMBOL = "MNQ"

REQUEST_START = "2025-12-01"
REQUEST_END = "2026-08-31"
HOLDOUT_START = "2026-09-01"
HOLDOUT_END = "2026-11-28"
INSPECT_MONTHS = (
    (2025, 12),
    (2026, 1),
    (2026, 2),
    (2026, 3),
    (2026, 4),
    (2026, 5),
)
CHECK_MONTHS = ((2026, 6), (2026, 7), (2026, 8))

# Frozen signal constants. They are the phase 9 / phase 8 thresholds, not a
# fee estimated from MES dollars.
SYN = "SYN-M"
OPEN_BAR = 0
LAST_BAR = 12
ENTRY_DECISION_BAR = 11
ROUND_TRIP_TICKS = 6
COST_TICKS = 3
HOLD_CAP = 8
STOP_TICKS = 8

# MES is $1.25 per 0.25 point. MNQ is $0.50 per 0.25 point. Commission is
# provisional and is not a brokerage card.
SPECS = {
    "MES": {
        "canonical": "MicroSP500EMini",
        "root": "MES",
        "tick": 0.25,
        "tick_dollars": 1.25,
    },
    "MNQ": {
        "canonical": "MicroNASDAQ100EMini",
        "root": "MNQ",
        "tick": 0.25,
        "tick_dollars": 0.50,
    },
}
COMMISSION = 0.50
SLIP_TICKS = 1

# Cash-session window of the frozen half-hour hypothesis. Globex is longer
# and is not the session under test. Closures below are the weekday US
# holidays named on the CME holiday calendar retrieved 2026-11-29. Christmas
# Eve uses the 13:00 cash close already used for 2024-12-24 in this study.
# The page does not label a separate MES early-close row, so no 12:15 CT
# product close is encoded.
CLOSED = {
    __import__("datetime").date(2025, 12, 25),
    __import__("datetime").date(2026, 1, 1),
    __import__("datetime").date(2026, 1, 19),
    __import__("datetime").date(2026, 2, 16),
    __import__("datetime").date(2026, 4, 3),
    __import__("datetime").date(2026, 5, 25),
    __import__("datetime").date(2026, 6, 19),
    __import__("datetime").date(2026, 7, 3),
}
EARLY_CLOSE = {
    __import__("datetime").date(2024, 11, 29): __import__("datetime").time(13, 0),
    __import__("datetime").date(2024, 12, 24): __import__("datetime").time(13, 0),
    __import__("datetime").date(2025, 12, 24): __import__("datetime").time(13, 0),
}


def main():
    report = run(AUTHORIZE_FREE_HISTORY)
    print(
        "unit=USD cloud_runtime_verified=False history_requested={0} "
        "history_requests={1} chain_requests={2} primary={3} "
        "qualified_trading_candidates=0 payout=not_applied".format(
            report["history_requested"],
            report["history_requests"],
            report["chain_requests"],
            PRIMARY,
        )
    )
    for row in report["rows"]:
        print(_format_row(row))
    print(report["note"])
    return 0


def run(authorize):
    """Score MES, and MNQ only when both flags are on. Each symbol keeps its own dollars."""

    if authorize:
        tickers = [SYMBOL]
        if COMPARE_MNQ:
            tickers.append(COMPARISON_SYMBOL)
        rows = []
        history_requests = 0
        chain_requests = 0
        for ticker in tickers:
            minutes, history_count, chain_count, failures = fetch_free_history(ticker)
            history_requests += history_count
            chain_requests += chain_count
            rows.extend(score_symbol(ticker, minutes, source="history", failures=failures))
        return {
            "history_requested": True,
            "history_requests": history_requests,
            "chain_requests": chain_requests,
            "rows": rows,
            "note": _note(),
        }
    rows = score_symbol(SYMBOL, synthetic_minutes(), source="synthetic", failures=0)
    return {
        "history_requested": False,
        "history_requests": 0,
        "chain_requests": 0,
        "rows": rows,
        "note": _note(),
    }


def _note():
    return (
        "MES trend-break is the only decision. late-m30 and orb-hold are comparisons. "
        "MNQ is scored only when COMPARE_MNQ is true, and it is not used to change the decision. "
        "No market is ranked. Months 10-12 are not requested. A minute is four prices. "
        "The stop fills at the open when the open has crossed it, otherwise at the printed "
        "extreme. That is not a live working order. Empty history is not a no-trade result. "
        "The signal thresholds are the frozen tick counts, not a fit to these dollars."
    )


def fetch_free_history(ticker):
    """One typed minute request per individual contract. The end is exclusive.

    Each request runs from local midnight through the next local midnight so
    the cash open and the cash close are both inside it. The exclusive end
    never passes the holdout midnight.
    """

    from datetime import timedelta

    names = _qc()
    qb = names["QuantBook"]()
    zone = getattr(names["TimeZones"], "NewYork", "America/New_York")
    qb.set_time_zone(zone)
    canonical = getattr(names["Futures"].Indices, SPECS[ticker]["canonical"])
    root = qb.add_future(canonical)
    start = _date(REQUEST_START)
    end = _date(REQUEST_END)
    holdout = _date(HOLDOUT_START)
    if end >= holdout or start >= holdout:
        raise RuntimeError("the request window includes the holdout")
    minutes = []
    history_requests = 0
    chain_requests = 0
    failures = 0
    cursor = start
    while cursor <= end:
        chain_requests += 1
        listed = _chain(qb, root, _midnight(cursor))
        front = _front_contract(listed, cursor)
        if front is None:
            cursor = cursor + timedelta(days=1)
            continue
        expiry = _expiry(front)
        span_end = end if expiry is None else min(end, expiry - timedelta(days=8))
        if span_end >= holdout:
            span_end = holdout - timedelta(days=1)
        if span_end < cursor:
            break
        request_start = _midnight(cursor)
        request_end = _midnight(span_end + timedelta(days=1))
        holdout_midnight = _midnight(holdout)
        if request_end > holdout_midnight:
            request_end = holdout_midnight
        if request_start >= holdout_midnight or request_end > holdout_midnight:
            raise RuntimeError("refusing a history request that touches the holdout")
        symbol = _symbol_of(front)
        qb.add_future_contract(symbol, fill_forward=False)
        payload = _typed_history(qb, names.get("TradeBar"), symbol, request_start, request_end, names["Resolution"].MINUTE)
        history_requests += 1
        if isinstance(payload, Exception):
            failures += 1
            print("history failed for {0}: {1}. No paid fallback.".format(getattr(symbol, "value", symbol), payload))
        else:
            converted = bars_from_history(payload, getattr(symbol, "value", ticker))
            if not converted:
                failures += 1
                print("empty minute history for {0}. No paid fallback.".format(getattr(symbol, "value", symbol)))
            minutes.extend(converted)
        cursor = span_end + timedelta(days=1)
    return minutes, history_requests, chain_requests, failures


def _qc():
    try:
        return {
            "QuantBook": QuantBook,
            "Futures": Futures,
            "Resolution": Resolution,
            "TimeZones": TimeZones,
            "TradeBar": TradeBar,
        }
    except NameError:
        loaded = __import__("AlgorithmImports")
        return {
            "QuantBook": loaded.QuantBook,
            "Futures": loaded.Futures,
            "Resolution": loaded.Resolution,
            "TimeZones": loaded.TimeZones,
            "TradeBar": getattr(loaded, "TradeBar", None),
        }


def _chain(qb, root, as_of):
    provider = getattr(qb, "future_chain_provider", None)
    if provider is not None and hasattr(provider, "get_future_contract_list"):
        return list(provider.get_future_contract_list(root.symbol, as_of))
    if hasattr(qb, "set_start_date"):
        qb.set_start_date(as_of.year, as_of.month, as_of.day)
    return list(qb.future_chain(root.symbol))


def _typed_history(qb, trade_bar, symbol, start, end, resolution):
    """Prefer TradeBar.end_time. Do not switch to tick or a paid dataset."""

    history = qb.history
    if trade_bar is not None and hasattr(history, "__getitem__"):
        try:
            return history[trade_bar](symbol, start, end, resolution)
        except Exception as error:
            typed_error = error
        else:
            typed_error = None
    else:
        typed_error = None
    try:
        if trade_bar is not None:
            return history(trade_bar, symbol, start, end, resolution)
        return history(symbol, start, end, resolution)
    except Exception as error:
        return typed_error or error


def _front_contract(listed, day):
    best = None
    best_expiry = None
    for item in listed:
        expiry = _expiry(item)
        if expiry is None or expiry.month not in (3, 6, 9, 12):
            continue
        if (expiry - day).days < 8:
            continue
        if best_expiry is None or expiry < best_expiry:
            best = item
            best_expiry = expiry
    return best


def _symbol_of(item):
    return getattr(item, "symbol", item)


def _expiry(item):
    raw = getattr(item, "expiry", None)
    if raw is None:
        raw = getattr(getattr(item, "id", None), "date", None)
    if raw is None and getattr(item, "symbol", None) is not None:
        raw = getattr(getattr(item.symbol, "id", None), "date", None)
    if raw is None:
        return None
    return raw.date() if hasattr(raw, "hour") else raw


def bars_from_history(payload, contract):
    """TradeBar.end_time is the minute close. A frame time is that same close.

    The history-request tables show 09:31 and 16:00, not the bar open. Adding
    one minute would move every cash bar. A bar with no end stamp is dropped.
    """

    if payload is None or isinstance(payload, Exception):
        return []
    if isinstance(payload, (list, tuple)):
        rows = []
        for bar in payload:
            if getattr(bar, "is_fill_forward", False):
                continue
            end = getattr(bar, "end_time", None)
            if end is None:
                end = getattr(bar, "EndTime", None)
            if end is None:
                continue
            rows.append(_minute(contract, end, bar.open, bar.high, bar.low, bar.close))
        return rows
    if getattr(payload, "empty", False) or not hasattr(payload, "iterrows"):
        return []
    rows = []
    for key, row in payload.iterrows():
        if _field(row, "is_fill_forward") is True:
            continue
        stamp = key[-1] if isinstance(key, tuple) else key
        end = _field(row, "end_time")
        if end is None:
            end = _field(row, "endtime")
        if end is None:
            end = stamp
        if end is None:
            continue
        rows.append(_minute(
            contract,
            end,
            _field(row, "open"),
            _field(row, "high"),
            _field(row, "low"),
            _field(row, "close"),
        ))
    return rows


def _field(row, name):
    try:
        value = row[name]
    except Exception:
        value = getattr(row, name, None)
    return value


def score_symbol(ticker, minutes, source, failures):
    spec = SPECS[ticker]
    kept, rejected = prepare_sessions(minutes, spec)
    leaked = [day for day in kept if (day.year, day.month) >= (2026, 9)]
    if leaked:
        for day in leaked:
            del kept[day]
            rejected.append(day.isoformat() + ":holdout")
    if source == "synthetic":
        segments = [("smoke", tuple(sorted(kept)))]
    else:
        segments = [
            ("inspect", tuple(day for day in sorted(kept) if (day.year, day.month) in INSPECT_MONTHS)),
            ("check", tuple(day for day in sorted(kept) if (day.year, day.month) in CHECK_MONTHS)),
        ]
    rules = (
        TrendBreak(PRIMARY),
        LateMicro("late-m30"),
        OrbHold("orb-hold"),
    )
    rows = []
    for segment, dates in segments:
        for rule in rules:
            base = walk(kept, dates, rule, spec, 1)
            stressed = walk(kept, dates, rule, spec, 2)
            status = _status(dates, rejected, failures, base["round_trips"])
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
                "round_trips": base["round_trips"],
                "trades_per_week": base["trades_per_week"],
                "max_drawdown_usd": base["max_drawdown_usd"],
                "interval_low": base["interval_low"],
                "interval_high": base["interval_high"],
                "sessions": len(dates),
                "rejected_sessions": len(rejected),
                "data_status": status,
                "fail_closed": status in {"empty", "all_rejected", "request_failed", "holdout_leak"},
            })
    return rows


def _status(dates, rejected, failures, trips):
    if failures and not dates:
        return "request_failed"
    if any(item.endswith(":holdout") for item in rejected):
        return "holdout_leak"
    if not dates and rejected:
        return "all_rejected"
    if not dates:
        return "empty"
    if trips == 0:
        return "no_trades"
    return "traded"


def prepare_sessions(minutes, spec):
    """Keep a cash session only when every expected minute is present once."""

    grouped = {}
    for bar in minutes:
        local = as_new_york(bar["end"])
        session = local.date()
        if session.weekday() >= 5 or session in CLOSED:
            continue
        if not in_rth(local, session):
            continue
        if _code(bar["contract"]) != contract_for(session, spec["root"]):
            continue
        grouped.setdefault(session, []).append(bar)
    kept = {}
    rejected = []
    for session, bars in sorted(grouped.items()):
        ordered = sorted(bars, key=lambda item: as_new_york(item["end"]))
        ends = [as_new_york(item["end"]).replace(second=0, microsecond=0) for item in ordered]
        if len(ends) != len(set(ends)):
            rejected.append(session.isoformat() + ":duplicate")
            continue
        if any(not _valid_price(item, spec["tick"]) for item in ordered):
            rejected.append(session.isoformat() + ":ohlc")
            continue
        if ends != expected_ends(session):
            rejected.append(session.isoformat() + ":incomplete")
            continue
        kept[session] = tuple(ordered)
    return kept, rejected


def walk(kept, dates, rule, spec, multiple):
    """Fill the frozen target on the next minute open. A flat target exits.

    A new contract flattens at the previous contract's last close and drops
    the prior bars. The new open is not a profit or a loss.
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
    tick = spec["tick"]
    tick_dollars = spec["tick_dollars"]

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
                costs += _fee(tick_dollars, multiple)
                trips += 1
                position = 0
            pending = 0
            history = []
            bars_open = 0
            ordinal = 0
            contract = this_contract
        last_close = minutes[-1]["close"]
        windows = [minutes[index:index + 30] for index in range(0, len(minutes), 30)]
        start_net = gross - costs
        for index, window in enumerate(windows):
            if pending != position:
                if position:
                    gross += _pnl(position, entry, window[0]["open"], tick, tick_dollars)
                    costs += _fee(tick_dollars, multiple)
                    trips += 1
                    position = 0
                    bars_open = 0
                if pending:
                    position = pending
                    entry = window[0]["open"]
                    stop = entry - position * STOP_TICKS * tick
                    costs += _fee(tick_dollars, multiple)
                    bars_open = 0
            if position:
                for minute in window:
                    adverse = minute["low"] if position > 0 else minute["high"]
                    mark(gross + _pnl(position, entry, adverse, tick, tick_dollars) - costs)
                    filled = stop_fill(minute["open"], minute["low"], minute["high"], position, stop)
                    if filled is not None:
                        gross += _pnl(position, entry, filled, tick, tick_dollars)
                        costs += _fee(tick_dollars, multiple)
                        position = 0
                        bars_open = 0
                        trips += 1
                        break
                else:
                    bars_open += 1
            history.append(_decision(window, ordinal, index, tick))
            if index == len(windows) - 1:
                if position:
                    gross += _pnl(position, entry, window[-1]["close"], tick, tick_dollars)
                    costs += _fee(tick_dollars, multiple)
                    position = 0
                    bars_open = 0
                    trips += 1
                pending = 0
                mark(gross - costs)
                continue
            view = View({SYN: position}, {SYN: bars_open})
            pending = int(rule.targets({SYN: tuple(history)}, view).get(SYN, 0))
        ordinal += 1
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


def _minute(contract, end, open_price, high, low, close):
    return {
        "contract": _code(contract),
        "end": as_new_york(end),
        "open": float(open_price),
        "high": float(high),
        "low": float(low),
        "close": float(close),
    }


def as_new_york(moment):
    """A naive stamp is the New York clock, which is the algorithm time zone. It is not UTC."""

    zone = _zone()
    if moment.tzinfo is None:
        return moment.replace(tzinfo=zone)
    return moment.astimezone(zone)


def _zone():
    from zoneinfo import ZoneInfo

    return ZoneInfo("America/New_York")


def in_rth(moment, session):
    from datetime import datetime, time

    local = as_new_york(moment)
    if local.date() != session:
        return False
    stamp = local.timetz().replace(tzinfo=None)
    return time(9, 30) < stamp <= session_close(session)


def session_close(session):
    from datetime import time

    return EARLY_CLOSE.get(session, time(16, 0))


def expected_ends(session):
    from datetime import datetime, timedelta

    zone = _zone()
    cursor = datetime(session.year, session.month, session.day, 9, 31, tzinfo=zone)
    close = datetime(
        session.year,
        session.month,
        session.day,
        session_close(session).hour,
        session_close(session).minute,
        tzinfo=zone,
    )
    found = []
    while cursor <= close:
        found.append(cursor)
        cursor += timedelta(minutes=1)
    return found


def contract_for(session, root):
    for expiry in _expiries(session.year) + _expiries(session.year + 1):
        if (expiry - session).days >= 8:
            month_code = {3: "H", 6: "M", 9: "U", 12: "Z"}[expiry.month]
            return "{0}{1}{2:02d}".format(root, month_code, expiry.year % 100)
    raise RuntimeError("no contract expiry follows this session")


def _expiries(year):
    from datetime import date

    found = []
    for month in (3, 6, 9, 12):
        fridays = [day for day in range(1, 22) if date(year, month, day).weekday() == 4]
        found.append(date(year, month, fridays[2]))
    return tuple(found)


def _valid_price(bar, tick):
    prices = (bar["open"], bar["high"], bar["low"], bar["close"])
    if any(price <= 0 for price in prices):
        return False
    if bar["high"] + 1e-9 < max(bar["open"], bar["close"]):
        return False
    if bar["low"] - 1e-9 > min(bar["open"], bar["close"]):
        return False
    for price in prices:
        if abs(price / tick - round(price / tick)) > 1e-6:
            return False
    return True


def _code(text):
    return str(text).replace("/", "").replace(" ", "").upper()


def _date(text):
    from datetime import date

    year, month, day = text.split("-")
    return date(int(year), int(month), int(day))


def _midnight(day):
    from datetime import datetime

    return datetime(day.year, day.month, day.day, tzinfo=_zone())


def _format_row(row):
    def money(value):
        return "na" if value is None else "{0:.2f}".format(value)

    return (
        "source={source} symbol={symbol} tick_dollars={tick_dollars} segment={segment} "
        "rule={rule} role={role} decides={decides} gross_usd={gross} costs_usd={costs} "
        "net_usd={net} cost2x_net_usd={cost2x} trades={trades} trades_per_week={per_week} "
        "max_drawdown_usd={drawdown} interval={low}:{high} sessions={sessions} "
        "rejected_sessions={rejected} data_status={status} fail_closed={fail}"
    ).format(
        source=row["source"],
        symbol=row["symbol"],
        tick_dollars=row["tick_dollars"],
        segment=row["segment"],
        rule=row["rule"],
        role=row["role"],
        decides=row["decides"],
        gross=money(row["gross_usd"]),
        costs=money(row["costs_usd"]),
        net=money(row["net_usd"]),
        cost2x=money(row["cost2x_net_usd"]),
        trades=row["round_trips"],
        per_week="{0:.2f}".format(row["trades_per_week"]),
        drawdown=money(row["max_drawdown_usd"]),
        low=money(row["interval_low"]),
        high=money(row["interval_high"]),
        sessions=row["sessions"],
        rejected=row["rejected_sessions"],
        status=row["data_status"],
        fail=row["fail_closed"],
    )


# A Research cell executes this file in the notebook kernel, not as __main__.
main()
