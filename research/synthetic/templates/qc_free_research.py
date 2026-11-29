# Paste this whole file into one QuantConnect Research cell and run it.
# Leave AUTHORIZE_FREE_HISTORY false. That run does not construct QuantBook.
# Set it true only in your own Research session. REQUEST_MODE "smoke" asks
# only for 2026-08-17 through 2026-08-21. Set REQUEST_MODE to "full" for
# 2025-12-01 through 2026-08-31. September through November are not requested.
# COMPARE_MNQ stays false until the MES pass is finished. Do not paste minute
# bars back into the repository. The printed lines are counts, not prices.
# If the chain is empty, which is what FuturesListings.listed_contracts did on
# the free account, the documented constructor is
# SymbolRepresentation.parse_future_symbol("MESZ25"). Symbol.create_future
# is Symbol.create_future(ticker, Market.CME, expiry). This file does not
# invent that expiry: June 19, 2026 is a Friday and a holiday, so a third
# Friday is not assumed. The contract identity is the month code.
# A last stamp of 2026-08-28 17:00 does not include Monday 2026-08-31.
# 17:00 is the futures day-session break in the QuantConnect hours model
# (09:30-17:00), not the 16:00 cash close. Coverage is not complete.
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

REQUEST_MODE = "smoke"
REQUEST_START = "2025-12-01"
REQUEST_END = "2026-08-31"
SMOKE_START = "2026-08-17"
SMOKE_END = "2026-08-21"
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
# Month codes the free account already found for the index micros.
# Not a continuous adjusted series and not an invented expiration date.
FROZEN_INDEX_CODES = ("Z25", "H26", "M26", "U26")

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
        "history_requests={1} chain_requests={2} quote_requests={3} "
        "request_mode={4} primary={5} qualified_trading_candidates=0 "
        "payout=not_applied bars_exported=0".format(
            report["history_requested"],
            report["history_requests"],
            report["chain_requests"],
            report["quote_requests"],
            report["request_mode"],
            PRIMARY,
        )
    )
    for item in report["preflight"]:
        print(_format_preflight(item))
    for item in report.get("gates", []):
        print(item)
    for item in report["coverage"]:
        print(item)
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
        preflight = []
        gates = []
        history_requests = 0
        chain_requests = 0
        quote_requests = 0
        by_ticker = {}
        for ticker in tickers:
            fetched = fetch_free_history(ticker)
            history_requests += fetched["history_requests"]
            chain_requests += fetched["chain_requests"]
            quote_requests += fetched["quote_requests"]
            preflight.append(fetched["preflight"])
            by_ticker[ticker] = fetched
            scored, gate = score_symbol(
                ticker,
                fetched["minutes"],
                source="history",
                failures=fetched["failures"],
                request_mode=REQUEST_MODE,
                listings=fetched["listings"],
            )
            rows.extend(scored)
            gates.append(gate)
        return {
            "history_requested": True,
            "history_requests": history_requests,
            "chain_requests": chain_requests,
            "quote_requests": quote_requests,
            "request_mode": REQUEST_MODE,
            "preflight": preflight,
            "gates": gates,
            "coverage": [
                coverage_line(ticker, by_ticker[ticker]["minutes"], REQUEST_MODE, by_ticker[ticker]["listings"])
                for ticker in tickers
            ],
            "rows": rows,
            "note": _note(),
        }
    minutes = synthetic_minutes()
    rows, gate = score_symbol(SYMBOL, minutes, source="synthetic", failures=0, request_mode="synthetic")
    return {
        "history_requested": False,
        "history_requests": 0,
        "chain_requests": 0,
        "quote_requests": 0,
        "request_mode": "synthetic",
        "preflight": [_empty_preflight(minutes, "synthetic")],
        "gates": [gate],
        "coverage": [coverage_line(SYMBOL, minutes, "synthetic")],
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
        "The signal thresholds are the frozen tick counts, not a fit to these dollars. "
        "A quoted half-spread replaces the one-tick slip on that fill and is not added to it. "
        "The fixed-cost net is unchanged. No minute bar is exported. "
        "An empty chain uses the month code, not a guessed expiration. "
        "Monday 2026-08-31 is unconfirmed."
    )


def fetch_free_history(ticker):
    """One typed minute request per individual contract. The end is exclusive.

    Each request runs from local midnight through the next local midnight so
    the cash open and the cash close are both inside it. The exclusive end
    never passes the holdout midnight. A QuoteBar request is added only when
    the trade payload has no bid and ask.
    """

    from datetime import timedelta

    names = _qc()
    qb = names["QuantBook"]()
    zone = getattr(names["TimeZones"], "NewYork", "America/New_York")
    qb.set_time_zone(zone)
    canonical = getattr(names["Futures"].Indices, SPECS[ticker]["canonical"])
    root = qb.add_future(canonical)
    start, end = _active_window()
    holdout = _date(HOLDOUT_START)
    minutes = []
    listings = []
    seen_listings = set()
    history_requests = 0
    quote_requests = 0
    chain_requests = 0
    failures = 0
    contracts = []
    kinds = []
    timezones = []
    trade_rows = 0
    quote_rows = 0
    duplicate_rows = 0
    missing_trade_rows = 0
    spreads = []
    cursor = start
    while cursor <= end:
        chain_requests += 1
        listed = _chain(qb, root, _midnight(cursor))
        if not listed:
            listed = _direct_symbols(names, SPECS[ticker]["root"])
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
        identity = _code(getattr(symbol, "value", symbol))
        parsed, parse_reason = parse_contract(identity, SPECS[ticker]["root"])
        if expiry is None or parsed is None or not _matches_expiry(parsed, expiry):
            failures += 1
            print("refusing {0}: {1}. No paid fallback.".format(identity, parse_reason or "expiry_mismatch"))
            cursor = span_end + timedelta(days=1)
            continue
        contracts.append(identity + ":" + expiry.isoformat())
        key = (parsed["canonical"], expiry.isoformat())
        if key not in seen_listings:
            listings.append({
                "canonical": parsed["canonical"],
                "raw": identity,
                "expiry": expiry,
                "root": parsed["root"],
            })
            seen_listings.add(key)
        qb.add_future_contract(symbol, fill_forward=False)
        payload = _typed_history(qb, names.get("TradeBar"), symbol, request_start, request_end, names["Resolution"].MINUTE)
        history_requests += 1
        if isinstance(payload, Exception):
            failures += 1
            print("history failed for {0}: {1}. No paid fallback.".format(identity, payload))
            cursor = span_end + timedelta(days=1)
            continue
        converted, info = read_history(payload, identity)
        _absorb(kinds, timezones, info)
        trade_rows += info["trade_rows"]
        quote_rows += info["quote_rows"]
        duplicate_rows += info["duplicate_rows"]
        missing_trade_rows += info["missing_trade_rows"]
        spreads.extend(info["spreads"])
        if info["quote_rows"] == 0 and names.get("QuoteBar") is not None:
            quote_payload = _typed_history(
                qb, names["QuoteBar"], symbol, request_start, request_end, names["Resolution"].MINUTE
            )
            quote_requests += 1
            history_requests += 1
            if isinstance(quote_payload, Exception):
                print("quote history failed for {0}: {1}. No paid fallback.".format(identity, quote_payload))
            else:
                quoted, quote_info = read_history(quote_payload, identity)
                _absorb(kinds, timezones, quote_info)
                _merge_quotes(converted, quoted)
                quote_rows += quote_info["quote_rows"]
                spreads.extend(_spreads(converted, SPECS[ticker]["tick"]))
        converted = [row for row in converted if row.get("open") is not None]
        if not converted:
            failures += 1
            print("empty minute history for {0}. No paid fallback.".format(identity))
        minutes.extend(converted)
        cursor = span_end + timedelta(days=1)
    return {
        "minutes": minutes,
        "history_requests": history_requests,
        "quote_requests": quote_requests,
        "chain_requests": chain_requests,
        "failures": failures,
        "listings": listings,
        "preflight": _preflight(
            contracts, trade_rows, quote_rows, duplicate_rows, missing_trade_rows,
            kinds, timezones, spreads, REQUEST_MODE,
        ),
    }


def _qc():
    try:
        return {
            "QuantBook": QuantBook,
            "Futures": Futures,
            "Resolution": Resolution,
            "TimeZones": TimeZones,
            "TradeBar": TradeBar,
            "QuoteBar": QuoteBar,
            "Symbol": Symbol,
            "Market": Market,
            "SymbolRepresentation": SymbolRepresentation,
        }
    except NameError:
        loaded = __import__("AlgorithmImports")
        return {
            "QuantBook": loaded.QuantBook,
            "Futures": loaded.Futures,
            "Resolution": loaded.Resolution,
            "TimeZones": loaded.TimeZones,
            "TradeBar": getattr(loaded, "TradeBar", None),
            "QuoteBar": getattr(loaded, "QuoteBar", None),
            "Symbol": getattr(loaded, "Symbol", None),
            "Market": getattr(loaded, "Market", None),
            "SymbolRepresentation": getattr(loaded, "SymbolRepresentation", None),
        }


def _chain(qb, root, as_of):
    try:
        provider = getattr(qb, "future_chain_provider", None)
        if provider is not None and hasattr(provider, "get_future_contract_list"):
            return list(provider.get_future_contract_list(root.symbol, as_of))
        if hasattr(qb, "set_start_date"):
            qb.set_start_date(as_of.year, as_of.month, as_of.day)
        return list(qb.future_chain(root.symbol))
    except Exception:
        return []


def _direct_symbols(names, root):
    """Build MESZ25-style symbols when the chain is empty.

    SymbolRepresentation.parse_future_symbol is the documented constructor
    and does not take an expiration date. Symbol.create_future(ticker,
    Market.CME, expiry) is only used when that expiry is already known.
    A missing expiry is not replaced with a third Friday.
    """

    built = []
    parser = names.get("SymbolRepresentation")
    for code in FROZEN_INDEX_CODES:
        ticker = root + code
        symbol = None
        if parser is not None and hasattr(parser, "parse_future_symbol"):
            try:
                symbol = parser.parse_future_symbol(ticker)
            except Exception:
                symbol = None
        if symbol is None:
            symbol = _create_future_symbol(names, ticker, None)
        if symbol is not None:
            built.append(symbol)
    return built


def _create_future_symbol(names, ticker, expiry):
    """Symbol.create_future(ticker, Market.CME, expiry). expiry is not invented."""

    if expiry is None:
        return None
    symbol_type = names.get("Symbol")
    market = names.get("Market")
    if symbol_type is None or market is None or not hasattr(symbol_type, "create_future"):
        return None
    venue = getattr(market, "CME", None)
    if venue is None:
        return None
    from datetime import datetime

    moment = datetime(expiry.year, expiry.month, expiry.day)
    return symbol_type.create_future(ticker, venue, moment)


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
    """Trade rows only. A .NET enumerable is iterable and is not a list or a frame."""

    minutes, _info = read_history(payload, contract)
    return [row for row in minutes if row.get("open") is not None]


def read_history(payload, contract):
    """Read trades, and quotes when the same payload already carries them.

    TradeBar.end_time, QuoteBar.end_time, and a frame time are the minute
    close. The history tables stamp 09:31 and 16:00. A missing trade price
    is dropped. A missing quote stays missing. Duplicate ends are counted
    once. Nothing here is written out as a bar.
    """

    info = {
        "trade_rows": 0,
        "quote_rows": 0,
        "duplicate_rows": 0,
        "missing_trade_rows": 0,
        "kinds": [],
        "timezones": [],
        "spreads": [],
    }
    if payload is None or isinstance(payload, Exception):
        return [], info
    if getattr(payload, "empty", False) and hasattr(payload, "iterrows"):
        info["kinds"].append("frame")
        return [], info
    if hasattr(payload, "iterrows"):
        info["kinds"].append("frame")
        return _from_frame(payload, contract, info)
    if isinstance(payload, (str, bytes)) or not hasattr(payload, "__iter__"):
        return [], info
    kind = "TradeBar"
    rows = []
    seen = {}
    for bar in payload:
        if getattr(bar, "is_fill_forward", False):
            continue
        end = _bar_end(bar)
        if end is None:
            info["missing_trade_rows"] += 1
            continue
        info["timezones"].append(_zone_label(end))
        bid, ask = _bar_quote(bar)
        if bid is not None or ask is not None:
            info["quote_rows"] += 1
            kind = "QuoteBar" if _number(getattr(bar, "open", None)) is None else "TradeBar"
        trade = _trade_fields(bar)
        if trade is None and (bid is not None or ask is not None):
            kind = "QuoteBar"
            _store_quote(seen, rows, contract, end, bid, ask, info)
            continue
        if trade is None:
            info["missing_trade_rows"] += 1
            continue
        _store_trade(seen, rows, contract, end, trade, bid, ask, info)
    if kind not in info["kinds"]:
        info["kinds"].append(kind)
    info["spreads"] = _spreads(rows, 0.25)
    return rows, info


def _field(row, name):
    try:
        value = row[name]
    except Exception:
        value = getattr(row, name, None)
    return value


def _from_frame(payload, contract, info):
    rows = []
    seen = {}
    has_quote = False
    for key, row in payload.iterrows():
        if _field(row, "is_fill_forward") is True or _field(row, "isfillforward") is True:
            continue
        stamp = key[-1] if isinstance(key, tuple) else key
        end = _number_time(_field(row, "end_time"))
        if end is None:
            end = _number_time(_field(row, "endtime"))
        if end is None:
            end = _number_time(stamp)
        if end is None:
            info["missing_trade_rows"] += 1
            continue
        info["timezones"].append(_zone_label(end))
        bid = _first_number(row, ("bidclose", "bid_close"))
        ask = _first_number(row, ("askclose", "ask_close"))
        if bid is not None or ask is not None:
            has_quote = True
            info["quote_rows"] += 1
        trade = (
            _number(_field(row, "open")),
            _number(_field(row, "high")),
            _number(_field(row, "low")),
            _number(_field(row, "close")),
        )
        if any(price is None for price in trade):
            info["missing_trade_rows"] += 1
            if bid is not None or ask is not None:
                _store_quote(seen, rows, contract, end, bid, ask, info)
            continue
        _store_trade(seen, rows, contract, end, trade, bid, ask, info)
    if has_quote and "mixed" not in info["kinds"]:
        info["kinds"].append("mixed")
    info["spreads"] = _spreads(rows, 0.25)
    return rows, info


def _store_trade(seen, rows, contract, end, trade, bid, ask, info):
    local = as_new_york(end).replace(second=0, microsecond=0)
    key = (_code(contract), local)
    if key in seen:
        current = seen[key]
        if current.get("open") is None:
            current["open"] = trade[0]
            current["high"] = trade[1]
            current["low"] = trade[2]
            current["close"] = trade[3]
            if current.get("bid") is None and bid is not None:
                current["bid"] = bid
                current["ask"] = ask
            info["trade_rows"] += 1
            return
        info["duplicate_rows"] += 1
        same = (
            current.get("open"),
            current.get("high"),
            current.get("low"),
            current.get("close"),
        ) == trade
        if not same:
            current["conflict"] = True
            info["conflicts"] = info.get("conflicts", 0) + 1
            return
        if current.get("bid") is None and bid is not None:
            current["bid"] = bid
            current["ask"] = ask
        return
    minute = _minute(contract, local, trade[0], trade[1], trade[2], trade[3])
    minute["bid"] = bid
    minute["ask"] = ask
    minute["conflict"] = False
    seen[key] = minute
    rows.append(minute)
    info["trade_rows"] += 1


def _store_quote(seen, rows, contract, end, bid, ask, info):
    del info
    local = as_new_york(end).replace(second=0, microsecond=0)
    key = (_code(contract), local)
    if key in seen:
        current = seen[key]
        if current.get("bid") is None:
            current["bid"] = bid
            current["ask"] = ask
        return
    minute = {
        "contract": _code(contract),
        "end": local,
        "open": None,
        "high": None,
        "low": None,
        "close": None,
        "bid": bid,
        "ask": ask,
    }
    seen[key] = minute
    rows.append(minute)


def _merge_quotes(trades, quotes):
    by_end = {}
    for bar in quotes:
        by_end[(bar["contract"], as_new_york(bar["end"]).replace(second=0, microsecond=0))] = bar
    for bar in trades:
        key = (bar["contract"], as_new_york(bar["end"]).replace(second=0, microsecond=0))
        quote = by_end.get(key)
        if quote is None or bar.get("bid") is not None:
            continue
        bar["bid"] = quote.get("bid")
        bar["ask"] = quote.get("ask")


def _bar_end(bar):
    end = getattr(bar, "end_time", None)
    if end is None:
        end = getattr(bar, "EndTime", None)
    return end


def _trade_fields(bar):
    trade = (
        _number(getattr(bar, "open", None)),
        _number(getattr(bar, "high", None)),
        _number(getattr(bar, "low", None)),
        _number(getattr(bar, "close", None)),
    )
    if any(price is None for price in trade):
        return None
    return trade


def _bar_quote(bar):
    bid_bar = getattr(bar, "bid", None)
    ask_bar = getattr(bar, "ask", None)
    bid = _number(getattr(bid_bar, "close", None)) if bid_bar is not None else None
    ask = _number(getattr(ask_bar, "close", None)) if ask_bar is not None else None
    return bid, ask


def _number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        if value != value:
            return None
    except Exception:
        return None
    try:
        return float(value)
    except Exception:
        return None


def _number_time(value):
    if value is None:
        return None
    try:
        if value != value:
            return None
    except Exception:
        return value
    return value


def _first_number(row, names):
    for name in names:
        value = _number(_field(row, name))
        if value is not None:
            return value
    folded = {}
    try:
        keys = list(row.keys())
    except Exception:
        keys = []
    for key in keys:
        folded[str(key).lower().replace("_", "")] = row[key]
    for name in names:
        value = _number(folded.get(name.replace("_", "")))
        if value is not None:
            return value
    return None


def _zone_label(moment):
    local = as_new_york(moment)
    if getattr(moment, "tzinfo", None) is None:
        return "naive_as_new_york"
    offset = local.utcoffset()
    hours = 0 if offset is None else int(offset.total_seconds() // 3600)
    return "America/New_York{0:+d}".format(hours)


def _spreads(rows, tick):
    found = []
    for bar in rows:
        bid = bar.get("bid")
        ask = bar.get("ask")
        if bid is None or ask is None or not (ask > bid > 0) or tick <= 0:
            continue
        found.append((ask - bid) / tick)
    return found


def _absorb(kinds, timezones, info):
    for kind in info["kinds"]:
        if kind not in kinds:
            kinds.append(kind)
    timezones.extend(info["timezones"])


def _preflight(contracts, trade_rows, quote_rows, duplicate_rows, missing_trade_rows, kinds, timezones, spreads, mode):
    mean = None
    median = None
    if spreads:
        mean = sum(spreads) / len(spreads)
        ordered = sorted(spreads)
        median = ordered[len(ordered) // 2]
    zone = timezones[0] if timezones else "none"
    return {
        "contracts": ",".join(contracts) if contracts else "none",
        "trade_rows": trade_rows,
        "quote_rows": quote_rows,
        "duplicate_rows": duplicate_rows,
        "missing_trade_rows": missing_trade_rows,
        "row_kinds": ",".join(kinds) if kinds else "none",
        "timezone": zone,
        "spread_count": len(spreads),
        "spread_mean_ticks": mean,
        "spread_median_ticks": median,
        "request_mode": mode,
        "bars_exported": 0,
    }


def _empty_preflight(minutes, mode):
    return _preflight(["synthetic"], len(minutes), 0, 0, 0, ["synthetic"], ["America/New_York"], [], mode)


def _format_preflight(item):
    def num(value):
        return "na" if value is None else "{0:.2f}".format(value)

    return (
        "preflight request_mode={mode} contracts={contracts} trade_rows={trades} "
        "quote_rows={quotes} duplicate_rows={duplicates} missing_trade_rows={missing} "
        "row_kinds={kinds} timezone={timezone} spread_count={count} "
        "spread_mean_ticks={mean} spread_median_ticks={median} bars_exported=0"
    ).format(
        mode=item["request_mode"],
        contracts=item["contracts"],
        trades=item["trade_rows"],
        quotes=item["quote_rows"],
        duplicates=item["duplicate_rows"],
        missing=item["missing_trade_rows"],
        kinds=item["row_kinds"],
        timezone=item["timezone"],
        count=item["spread_count"],
        mean=num(item["spread_mean_ticks"]),
        median=num(item["spread_median_ticks"]),
    )


def _active_window():
    if REQUEST_MODE == "full":
        start, end = _date(REQUEST_START), _date(REQUEST_END)
    elif REQUEST_MODE == "smoke":
        start, end = _date(SMOKE_START), _date(SMOKE_END)
    else:
        raise RuntimeError("REQUEST_MODE must be smoke or full")
    holdout = _date(HOLDOUT_START)
    if start >= holdout or end >= holdout or end < start:
        raise RuntimeError("the request window includes the holdout")
    if (start.year, start.month) >= (2026, 9) or (end.year, end.month) >= (2026, 9):
        raise RuntimeError("September through November are not requested")
    return start, end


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


def _count(notes, reason):
    notes["reasons"][reason] = notes["reasons"].get(reason, 0) + 1


def parse_contract(text, root):
    """Read a compact or day-qualified future code. Anything else is unknown.

    MESU26 and MES18U26 are both month U of 2026. The day, when present, is
    exactly two digits. The year is exactly two digits or exactly four.
    The month letter for these index contracts is H, M, U, or Z.
    """

    raw = _code(text)
    if not raw.startswith(root):
        if _known_root(raw) is not None:
            return None, "wrong_root"
        return None, "unknown"
    rest = raw[len(root):]
    if not rest:
        return None, "unknown"
    index = 0
    day = None
    if rest[0].isdigit():
        if len(rest) < 2 or not rest[1].isdigit():
            return None, "unknown"
        day = int(rest[:2])
        if day < 1 or day > 31:
            return None, "unknown"
        index = 2
    if index >= len(rest) or rest[index] not in "HMUZ":
        return None, "unknown"
    month = rest[index]
    year_text = rest[index + 1:]
    if len(year_text) == 2 and year_text.isdigit():
        year = 2000 + int(year_text)
    elif len(year_text) == 4 and year_text.isdigit() and 2000 <= int(year_text) <= 2099:
        year = int(year_text)
    else:
        return None, "unknown"
    return {
        "root": root,
        "month": month,
        "month_number": {"H": 3, "M": 6, "U": 9, "Z": 12}[month],
        "year": year,
        "day": day,
        "canonical": "{0}{1}{2:02d}".format(root, month, year % 100),
        "raw": raw,
    }, None


def _known_root(text):
    raw = _code(text)
    for root in ("MES", "MNQ", "M2K", "MYM", "MGC", "MCL"):
        if raw.startswith(root):
            return root
    return None


def _matches_expiry(parsed, expiry):
    if parsed["month_number"] != expiry.month or parsed["year"] != expiry.year:
        return False
    if parsed["day"] is not None and parsed["day"] != expiry.day:
        return False
    return True


def _active_listing(session, root, listings):
    eligible = [
        item for item in listings
        if item["root"] == root and (item["expiry"] - session).days >= 8
    ]
    if not eligible:
        return None
    return min(eligible, key=lambda item: item["expiry"])


def _accept_bar(bar, session, root, listings):
    parsed, reason = parse_contract(bar.get("contract", ""), root)
    if parsed is None:
        return None, reason
    if listings is None:
        if parsed["day"] is not None:
            return None, "unknown"
        expected, _ignored = parse_contract(contract_for(session, root), root)
        if parsed["canonical"] != expected["canonical"]:
            return None, _calendar_reason(parsed, expected)
        stamped = dict(bar)
        stamped["raw_symbol"] = bar["contract"]
        stamped["contract"] = parsed["canonical"]
        return stamped, None
    listing = _active_listing(session, root, listings)
    if listing is None:
        return None, "wrong_roll"
    if parsed["canonical"] != listing["canonical"]:
        return None, _listing_reason(parsed, listing)
    if not _matches_expiry(parsed, listing["expiry"]):
        return None, "wrong_day"
    stamped = dict(bar)
    stamped["raw_symbol"] = bar["contract"]
    stamped["contract"] = parsed["canonical"]
    stamped["expiry"] = listing["expiry"].isoformat()
    return stamped, None


def _calendar_reason(parsed, expected):
    if parsed["month"] != expected["month"]:
        return "wrong_month"
    if parsed["year"] != expected["year"]:
        return "wrong_year"
    return "wrong_roll"


def _listing_reason(parsed, listing):
    month = {"H": 3, "M": 6, "U": 9, "Z": 12}[parsed["month"]]
    if month != listing["expiry"].month:
        return "wrong_month"
    if parsed["year"] != listing["expiry"].year:
        return "wrong_year"
    return "wrong_roll"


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
        "net_usd={net} cost2x_net_usd={cost2x} quote_net_usd={quote_net} "
        "trades={trades} trades_per_week={per_week} "
        "max_drawdown_usd={drawdown} interval={low}:{high} sessions={sessions} "
        "expected_sessions={expected} rejected_sessions={rejected} "
        "data_status={status} fail_closed={fail}"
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
        quote_net=money(row["quote_net_usd"]),
        trades=row["round_trips"],
        per_week="{0:.2f}".format(row["trades_per_week"]),
        drawdown=money(row["max_drawdown_usd"]),
        low=money(row["interval_low"]),
        high=money(row["interval_high"]),
        sessions=row["sessions"],
        expected=row["expected_sessions"],
        rejected=row["rejected_sessions"],
        status=row["data_status"],
        fail=row["fail_closed"],
    )


# A Research cell executes this file in the notebook kernel, not as __main__.
main()
