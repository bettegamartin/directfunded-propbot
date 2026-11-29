# Paste this entire file into one QuantConnect Research cell, then run the cell.
# Phone or desktop browser: free organization, Research, new notebook, paste, run.
# Leave AUTHORIZE_FREE_HISTORY false. That run does not construct QuantBook and
# does not request history. Set it true only when you authorize the months 1-9
# MES request below. COMPARE_MNQ stays false until that MES pass is finished.
# Do not copy minute bars out of the notebook. Cloud execution of this file
# has not been verified here.

AUTHORIZE_FREE_HISTORY = False
COMPARE_MNQ = False
PRIMARY = "trend-break"
SYMBOL = "MES"
COMPARISON_SYMBOL = "MNQ"

# Frozen before any history call. Months 1-9 are the only request.
# Months 10-12 are the holdout and are not fetched in this pass.
REQUEST_START = "2025-12-01"
REQUEST_END = "2026-08-31"
HOLDOUT_START = "2026-09-01"
HOLDOUT_END = "2026-11-28"

# Futures.Indices.MicroSP500EMini and Futures.Indices.MicroNASDAQ100EMini are
# the QuantConnect canonical names. MES and MNQ are the exchange tickers.
CANONICAL = {"MES": "MicroSP500EMini", "MNQ": "MicroNASDAQ100EMini"}
TICK = {"MES": 0.25, "MNQ": 0.25}
TICK_DOLLARS = {"MES": 1.25, "MNQ": 0.50}
# Commission is provisional, not a brokerage card.
COMMISSION = 0.50
SLIP_TICKS = 1


def main():
    report = run(AUTHORIZE_FREE_HISTORY)
    print(
        "unit=USD history_requested={0} history_requests={1} chain_requests={2} "
        "symbol={3} primary={4} scored_sessions={5} net_usd={6} "
        "trades={7} max_drawdown_usd={8} payout=not_applied".format(
            report["history_requested"],
            report["history_requests"],
            report["chain_requests"],
            report["symbol"],
            report["primary"],
            report["scored_sessions"],
            round(report["primary_net_usd"], 2),
            report["primary_trades"],
            round(report["primary_drawdown_usd"], 2),
        )
    )
    print("comparisons " + " ".join(
        "{0}={1}".format(row["rule"], round(row["net_usd"], 2)) for row in report["rows"]
    ))
    print(report["note"])
    print("qualified_trading_candidates=0")
    return 0


def run(authorize):
    if authorize:
        minutes, history_requests, chain_requests = fetch_free_history(SYMBOL)
        requested = True
    else:
        minutes = synthetic_minutes()
        history_requests = 0
        chain_requests = 0
        requested = False
    if COMPARE_MNQ and authorize:
        extra, extra_history, extra_chain = fetch_free_history(COMPARISON_SYMBOL)
        history_requests += extra_history
        chain_requests += extra_chain
    report = score(minutes)
    report["history_requested"] = requested
    report["history_requests"] = history_requests
    report["chain_requests"] = chain_requests
    report["compare_mnq"] = bool(COMPARE_MNQ and authorize)
    return report


def fetch_free_history(ticker):
    """Months 1-9 only. One history call per individual contract, not one total."""

    names = _qc()
    qb = names["QuantBook"]()
    qb.set_time_zone(getattr(names["TimeZones"], "NewYork", "America/New_York"))
    canonical = getattr(names["Futures"].Indices, CANONICAL[ticker])
    root = qb.add_future(canonical)
    from datetime import timedelta

    start = _date(REQUEST_START)
    end = _date(REQUEST_END)
    holdout = _date(HOLDOUT_START)
    if end >= holdout or start >= holdout:
        raise RuntimeError("the request window includes the holdout")
    minutes = []
    history_requests = 0
    chain_requests = 0
    cursor = start
    while cursor <= end:
        chain_requests += 1
        listed = list(qb.future_chain_provider.get_future_contract_list(root.symbol, _noon(cursor)))
        front = _front_contract(listed, cursor)
        if front is None:
            cursor = cursor + timedelta(days=1)
            continue
        expiry = _expiry(front)
        span_end = end if expiry is None else min(end, expiry - timedelta(days=8))
        if span_end < cursor or span_end >= holdout or cursor >= holdout:
            raise RuntimeError("refusing a history request that touches the holdout")
        qb.add_future_contract(front, fill_forward=False)
        try:
            payload = qb.history(front, _noon(cursor), _noon(span_end), names["Resolution"].MINUTE)
        except Exception as error:
            print("history failed for {0}: {1}. No paid fallback.".format(getattr(front, "value", front), error))
            history_requests += 1
            cursor = span_end + timedelta(days=1)
            continue
        history_requests += 1
        converted = bars_from_history(payload, getattr(front, "value", ticker))
        if not converted:
            print("empty minute history for {0}. No paid fallback.".format(getattr(front, "value", front)))
        minutes.extend(converted)
        cursor = span_end + timedelta(days=1)
    return minutes, history_requests, chain_requests


def _qc():
    try:
        return {
            "QuantBook": QuantBook,
            "Futures": Futures,
            "Resolution": Resolution,
            "TimeZones": TimeZones,
        }
    except NameError:
        loaded = __import__("AlgorithmImports")
        return {
            "QuantBook": loaded.QuantBook,
            "Futures": loaded.Futures,
            "Resolution": loaded.Resolution,
            "TimeZones": loaded.TimeZones,
        }


def _front_contract(listed, day):
    best = None
    best_expiry = None
    for symbol in listed:
        expiry = _expiry(symbol)
        if expiry is None or (expiry - day).days < 8:
            continue
        if best_expiry is None or expiry < best_expiry:
            best = symbol
            best_expiry = expiry
    return best


def _expiry(symbol):
    raw = getattr(getattr(symbol, "id", None), "date", None)
    if raw is None:
        raw = getattr(symbol, "expiry", None)
    if raw is None:
        return None
    return raw.date() if hasattr(raw, "date") else raw


def bars_from_history(payload, contract):
    """TradeBar.EndTime is the minute close. A frame index is the minute open."""

    from datetime import timedelta

    if payload is None:
        return []
    if isinstance(payload, (list, tuple)):
        rows = []
        for bar in payload:
            end = getattr(bar, "EndTime", None)
            if end is None and getattr(bar, "Time", None) is not None:
                end = bar.Time + timedelta(minutes=1)
            if end is None:
                continue
            rows.append(_minute(contract, end, bar.Open, bar.High, bar.Low, bar.Close))
        return rows
    if getattr(payload, "empty", False):
        return []
    if not hasattr(payload, "iterrows"):
        return []
    rows = []
    for key, row in payload.iterrows():
        stamp = key[-1] if isinstance(key, tuple) else key
        end = stamp + timedelta(minutes=1)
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
        return row[name]
    except Exception:
        return getattr(row, name)


def score(minutes):
    grouped = {}
    for bar in minutes:
        grouped.setdefault((bar["session"], bar["contract"]), []).append(bar)
    rows = []
    for name in (PRIMARY, "late-m30", "orb-hold"):
        rows.append(_simulate(grouped, name))
    primary = [row for row in rows if row["rule"] == PRIMARY][0]
    return {
        "symbol": SYMBOL,
        "comparison_symbol": COMPARISON_SYMBOL,
        "primary": PRIMARY,
        "primary_net_usd": primary["net_usd"],
        "primary_trades": primary["round_trips"],
        "primary_drawdown_usd": primary["max_drawdown_usd"],
        "scored_sessions": primary["sessions"],
        "rows": rows,
        "qualified_trading_candidates": [],
        "note": (
            "A minute has four prices, not a traded path. The stop fills at the open "
            "when the open has crossed it, otherwise at the printed extreme, not at the "
            "stop price in between. That is a research fill, not a live working order. "
            "trend-break on MES is the only decision. late-m30 and orb-hold are reported "
            "and are not used to change it. MNQ is a later comparison. Months 10-12 are "
            "not requested. Other micros wait."
        ),
    }


def _simulate(grouped, rule):
    pending = 0
    position = 0
    entry = 0.0
    stop = 0.0
    gross = 0.0
    costs = 0.0
    trips = 0
    peak = 0.0
    drawdown = 0.0
    history = []
    contract = ""
    sessions = 0
    tick = TICK[SYMBOL]
    for key in sorted(grouped):
        session, this_contract = key
        bars = sorted(grouped[key], key=lambda item: item["end"])
        if this_contract != contract:
            if position:
                gross += (bars[0]["open"] - entry) * position / tick * TICK_DOLLARS[SYMBOL]
                costs += _fee()
                trips += 1
            position = 0
            pending = 0
            history = []
            contract = this_contract
        windows = _windows(bars)
        if not windows:
            continue
        sessions += 1
        for index, window in enumerate(windows):
            if pending and position == 0:
                position = pending
                entry = window[0]["open"]
                stop = entry - position * 8 * tick
                costs += _fee()
                pending = 0
            if position:
                for minute in window:
                    filled = _stop(minute, position, stop)
                    if filled is not None:
                        gross += (filled - entry) * position / tick * TICK_DOLLARS[SYMBOL]
                        costs += _fee()
                        position = 0
                        trips += 1
                        break
            if index == len(windows) - 1:
                if position:
                    gross += (window[-1]["close"] - entry) * position / tick * TICK_DOLLARS[SYMBOL]
                    costs += _fee()
                    position = 0
                    trips += 1
                pending = 0
            else:
                pending = _signal(rule, history, window, index, len(windows))
            history.append(window)
        equity = gross - costs
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)
    net = gross - costs
    return {
        "rule": rule,
        "sessions": sessions,
        "gross_usd": gross,
        "net_usd": net,
        "per_trade_usd": (net / trips) if trips else 0.0,
        "round_trips": trips,
        "max_drawdown_usd": drawdown,
        "decides": rule == PRIMARY,
    }


def _signal(rule, history, window, index, count):
    if rule == "late-m30":
        if count == 13 and index == 11 and history:
            first = history[0]
            move = first[-1]["close"] - first[0]["open"]
            if move > 0:
                return 1
            if move < 0:
                return -1
        return 0
    if rule == "orb-hold":
        if not history or index == 0:
            return 0
        opening = history[0]
        high = max(item["high"] for item in opening)
        low = min(item["low"] for item in opening)
        close = window[-1]["close"]
        if close > high:
            return 1
        if close < low:
            return -1
        return 0
    if not history:
        return 0
    prior = history[-1]
    prior_high = max(item["high"] for item in prior)
    prior_low = min(item["low"] for item in prior)
    close = window[-1]["close"]
    if close > prior_high:
        return 1
    if close < prior_low:
        return -1
    return 0


def _stop(minute, side, stop):
    if side > 0:
        if minute["open"] <= stop:
            return minute["open"]
        if minute["low"] <= stop:
            return minute["low"]
        return None
    if minute["open"] >= stop:
        return minute["open"]
    if minute["high"] >= stop:
        return minute["high"]
    return None


def _windows(bars):
    if len(bars) < 30 or len(bars) % 30 != 0:
        return []
    return [bars[index:index + 30] for index in range(0, len(bars), 30)]


def _fee():
    return COMMISSION + SLIP_TICKS * TICK_DOLLARS[SYMBOL]


def synthetic_minutes():
    """Invented minutes. Not a market."""

    from datetime import date, datetime, timedelta
    from zoneinfo import ZoneInfo

    zone = ZoneInfo("America/New_York")
    found = []
    for month in (1, 2):
        session = date(2024, month, 16)
        moment = datetime(session.year, session.month, session.day, 9, 31, tzinfo=zone)
        close = datetime(session.year, session.month, session.day, 16, 0, tzinfo=zone)
        while moment <= close:
            found.append(_minute("MESH24", moment, 5000.0, 5000.25, 4999.75, 5000.0))
            moment += timedelta(minutes=1)
    return found


def _minute(contract, end, open_price, high, low, close):
    from datetime import datetime

    if isinstance(end, datetime) and end.tzinfo is None:
        from datetime import timezone
        end = end.replace(tzinfo=timezone.utc)
    session = end.date()
    return {
        "contract": contract,
        "end": end,
        "session": session,
        "open": float(open_price),
        "high": float(high),
        "low": float(low),
        "close": float(close),
    }


def _date(text):
    from datetime import date
    year, month, day = text.split("-")
    return date(int(year), int(month), int(day))


def _noon(day):
    from datetime import datetime
    return datetime(day.year, day.month, day.day, 12, 0)


# A Research cell executes this file in the notebook kernel, not as __main__.
main()
