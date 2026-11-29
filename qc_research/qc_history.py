"""Minute history reading and the individual-contract request.

Importing this module does not construct QuantBook and does not request history.
QuantBook is imported only when a history request runs.
"""
from qc_constants import (
    FROZEN_INDEX_CODES,
    HOLDOUT_START,
    REQUEST_END,
    REQUEST_MODE,
    REQUEST_START,
    SMOKE_END,
    SMOKE_START,
    SPECS,
)
from qc_clock import (
    _code,
    _date,
    _matches_expiry,
    _midnight,
    _minute,
    as_new_york,
    parse_contract,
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
    import AlgorithmImports
    loaded = AlgorithmImports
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

