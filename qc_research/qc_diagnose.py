"""Development calendar, coverage test, and aggregate trade diagnostics.

Importing this module does not construct QuantBook and does not request history.
"""
import math
import random
from datetime import date, timedelta

from qc_clock import _date, as_new_york
from qc_constants import CLOSED, COMMISSION, ROUND_TRIP_TICKS, SLIP_TICKS, STOP_TICKS, SYN
from qc_history import _active_window
from qc_session import View, _code, _decision, _fee, _half_spread, _interval, _pnl, stop_fill

DEV_START = "2025-12-01"
DEV_END = "2026-05-31"
EXCLUSIVE_END = "2026-06-01"
BLOCK = 5
DRAWS = 200

def development_calendar():
    """Weekdays from December 1, 2025 through May 31, 2026 that Phase 18 does not close."""

    start = date(2025, 12, 1)
    end = date(2026, 5, 31)
    closed = CLOSED
    found = []
    cursor = start
    while cursor <= end:
        if cursor.weekday() < 5 and cursor not in closed:
            found.append(cursor)
        cursor += timedelta(days=1)
    return tuple(found)


def assess_coverage(kept, rejected, minutes):
    """Complete means the kept set is exactly the development calendar.

    A raw print whose New York date is a CLOSED day inside December 1, 2025
    through May 31, 2026 is counted and then ignored for eligibility. It does
    not become a session. A CLOSED day outside that window, a weekend, or any
    other date stays outside and the slice stays partial.
    """

    expected = development_calendar()
    expected_set = set(expected)
    kept_set = set(kept)
    window_start = date(2025, 12, 1)
    window_end = date(2026, 5, 31)
    minute_counts = {}
    for bar in minutes:
        day = as_new_york(bar["end"]).date()
        minute_counts[day] = minute_counts.get(day, 0) + 1
    ignored_closed = []
    ignored_closed_minutes = 0
    outside = []
    for day in sorted(minute_counts):
        if day in expected_set:
            continue
        if window_start <= day <= window_end and day in CLOSED:
            ignored_closed.append(day)
            ignored_closed_minutes += minute_counts[day]
            continue
        outside.append(day)
    missing = sorted(expected_set - kept_set)
    extras = sorted(kept_set - expected_set)
    reasons = {}
    for item in rejected:
        reason = item.split(":", 1)[-1]
        reasons[reason] = reasons.get(reason, 0) + 1
    complete = (
        kept_set == expected_set
        and not missing
        and not extras
        and not outside
        and not rejected
    )
    return {
        "expected_dates": expected,
        "index_of": {day: index for index, day in enumerate(expected)},
        "kept_count": len(kept_set & expected_set),
        "expected_count": len(expected),
        "missing": missing,
        "extras": extras,
        "outside": outside,
        "ignored_closed": ignored_closed,
        "ignored_closed_minutes": ignored_closed_minutes,
        "rejected": list(rejected),
        "reasons": reasons,
        "status": "complete" if complete else "partial",
    }


def assert_development_bounds(start, end):
    """New-candidate history stays inside December 2025 through May 2026."""

    if start != date(2025, 12, 1) or end != date(2026, 5, 31):
        raise RuntimeError("new-candidate requests stay inside December 2025 through May 2026")
    if end >= date(2026, 6, 1) or start >= date(2026, 6, 1):
        raise RuntimeError("June through August are not loaded for a new candidate")
    if start >= date(2026, 9, 1) or end >= date(2026, 9, 1):
        raise RuntimeError("September through November are not loaded")


_WINDOW_KEYS = ("REQUEST_MODE", "REQUEST_START", "REQUEST_END", "HOLDOUT_START")


def _window_modules():
    import qc_constants
    import qc_history
    import qc_session
    return (qc_constants, qc_history, qc_session)


def snapshot_window():
    """Copy the request bounds so an authorized call can put them back."""

    saved = []
    for module in _window_modules():
        values = {
            key: getattr(module, key)
            for key in _WINDOW_KEYS
            if hasattr(module, key)
        }
        saved.append((module, values))
    return tuple(saved)


def restore_window(saved):
    """Put the request bounds back. Import does not leave a development window behind."""

    for module, values in saved:
        for key, value in values.items():
            setattr(module, key, value)


def lock_development_window():
    """Point the fetcher at December 2025 through May 2026. June 1 is exclusive."""

    import qc_constants
    import qc_history
    import qc_session
    for module in (qc_constants, qc_history, qc_session):
        if hasattr(module, "REQUEST_MODE"):
            module.REQUEST_MODE = "full"
        if hasattr(module, "REQUEST_START"):
            module.REQUEST_START = DEV_START
        if hasattr(module, "REQUEST_END"):
            module.REQUEST_END = DEV_END
        if hasattr(module, "HOLDOUT_START"):
            module.HOLDOUT_START = EXCLUSIVE_END
    start, end = _active_window()
    assert_development_bounds(start, end)
    if _date(EXCLUSIVE_END) != date(2026, 6, 1):
        raise RuntimeError("the exclusive end is June 1")
    return start, end


def block_interval(values, block=BLOCK, draws=DRAWS, seed=1):
    """Moving-block bootstrap. The same draw rule as the evidence gate."""

    count = len(values)
    if count < 2:
        return None
    width = max(1, min(block, count))
    rng = random.Random(seed)
    means = []
    for _draw in range(draws):
        sample = []
        while len(sample) < count:
            start = rng.randrange(0, count - width + 1)
            sample.extend(values[start:start + width])
        sample = sample[:count]
        means.append(sum(sample) / count)
    means.sort()
    low = means[int(0.025 * (draws - 1))]
    high = means[min(draws - 1, int(0.975 * (draws - 1)))]
    return low, high


def diagnose(kept, dates, rule, spec, multiple=1, quote=False, index_of=None):
    """The frozen fill order, plus aggregate attribution.

    A minute has four prices. Adverse and favorable marks use the printed
    high and low. They are not a tick path inside the minute. A stop still
    fills at the open when the open has crossed it, otherwise at the printed
    extreme.
    """

    history = []
    pending = 0
    position = 0
    bars_open = 0
    entry = 0.0
    stop = 0.0
    gross = 0.0
    costs = 0.0
    commission = 0.0
    slip = 0.0
    trips = 0
    peak = 0.0
    drawdown = 0.0
    session_nets = []
    contract = ""
    last_close = None
    previous = None
    quote_fills = 0
    quote_fallbacks = 0
    next_ordinal = 0
    tick = spec["tick"]
    tick_dollars = spec["tick_dollars"]
    mae = 0.0
    mfe = 0.0
    mae_sum = 0.0
    mfe_sum = 0.0
    exits = {"stop": 0, "signal": 0, "session": 0, "roll": 0}
    exit_net = {"stop": 0.0, "signal": 0.0, "session": 0.0, "roll": 0.0}
    directions = {"long": 0, "short": 0}
    direction_net = {"long": 0.0, "short": 0.0}
    open_cost = 0.0
    buckets = {"open": 0, "midday": 0, "close": 0}
    regimes = {"gap_large": 0, "gap_small": 0, "no_prior": 0}
    monthly = {}
    side = 0
    syn = SYN

    def cost(prior):
        nonlocal quote_fills, quote_fallbacks, commission, slip
        commission += COMMISSION * multiple
        if not quote:
            slip += SLIP_TICKS * tick_dollars * multiple
            return _fee(tick_dollars, multiple)
        half = _half_spread(prior, tick, tick_dollars)
        if half is None:
            quote_fallbacks += 1
            slip += SLIP_TICKS * tick_dollars * multiple
            return _fee(tick_dollars, multiple)
        quote_fills += 1
        slip += half * multiple
        return (COMMISSION * multiple) + (half * multiple)

    def mark(equity):
        nonlocal peak, drawdown
        if equity > peak:
            peak = equity
        if peak - equity > drawdown:
            drawdown = peak - equity

    def remember(reason, session, pnl, close_cost):
        nonlocal trips, mae_sum, mfe_sum, open_cost
        trips += 1
        exits[reason] += 1
        trip_net = pnl - open_cost - close_cost
        exit_net[reason] += trip_net
        name = "long" if side > 0 else "short"
        direction_net[name] += trip_net
        mae_sum += mae
        mfe_sum += mfe
        month = "{0:04d}-{1:02d}".format(session.year, session.month)
        bucket = monthly.setdefault(month, {"trades": 0, "net": 0.0})
        bucket["trades"] += 1
        open_cost = 0.0

    def excursion(minute):
        nonlocal mae, mfe
        if position > 0:
            adverse = entry - minute["low"]
            favor = minute["high"] - entry
        else:
            adverse = minute["high"] - entry
            favor = entry - minute["low"]
        mae = max(mae, adverse)
        mfe = max(mfe, favor)

    def regime(session_ordinal):
        current = [bar for bar in history if bar.session_index == session_ordinal]
        prior = [bar for bar in history if bar.session_index == session_ordinal - 1]
        if not current or not prior:
            return "no_prior"
        gap = current[0].open_ticks - prior[-1].close_ticks
        if abs(gap) >= ROUND_TRIP_TICKS:
            return "gap_large"
        return "gap_small"

    def bucket_name(index):
        if index <= 1:
            return "open"
        if index <= 8:
            return "midday"
        return "close"

    for session in dates:
        minutes = kept[session]
        this_contract = _code(minutes[0]["contract"])
        if this_contract != contract:
            if position and last_close is not None:
                pnl = _pnl(position, entry, last_close, tick, tick_dollars)
                close_cost = cost(previous)
                gross += pnl
                costs += close_cost
                remember("roll", session, pnl, close_cost)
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
        month = "{0:04d}-{1:02d}".format(session.year, session.month)
        monthly.setdefault(month, {"trades": 0, "net": 0.0})
        for index, window in enumerate(windows):
            if pending != position:
                if position:
                    pnl = _pnl(position, entry, window[0]["open"], tick, tick_dollars)
                    close_cost = cost(previous)
                    gross += pnl
                    costs += close_cost
                    remember("signal", session, pnl, close_cost)
                    position = 0
                    bars_open = 0
                if pending:
                    position = pending
                    side = position
                    entry = window[0]["open"]
                    stop = entry - position * STOP_TICKS * tick
                    open_cost = cost(previous)
                    costs += open_cost
                    bars_open = 0
                    mae = 0.0
                    mfe = 0.0
                    directions["long" if position > 0 else "short"] += 1
                    buckets[bucket_name(index)] += 1
                    regimes[regime(session_ordinal)] += 1
            if position:
                for minute in window:
                    excursion(minute)
                    adverse = minute["low"] if position > 0 else minute["high"]
                    mark(gross + _pnl(position, entry, adverse, tick, tick_dollars) - costs)
                    filled = stop_fill(minute["open"], minute["low"], minute["high"], position, stop)
                    if filled is not None:
                        pnl = _pnl(position, entry, filled, tick, tick_dollars)
                        close_cost = cost(previous)
                        gross += pnl
                        costs += close_cost
                        remember("stop", session, pnl, close_cost)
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
                    pnl = _pnl(position, entry, window[-1]["close"], tick, tick_dollars)
                    close_cost = cost(window[-1])
                    gross += pnl
                    costs += close_cost
                    remember("session", session, pnl, close_cost)
                    position = 0
                    bars_open = 0
                pending = 0
                mark(gross - costs)
                continue
            view = View({syn: position}, {syn: bars_open})
            pending = int(rule.targets({syn: tuple(history)}, view).get(syn, 0))
        session_nets.append((gross - costs) - start_net)
        monthly[month]["net"] += session_nets[-1]
    low, high = _interval(session_nets)
    weeks = (len(dates) / 5.0) if dates else 0.0
    net = gross - costs
    attributed = sum(direction_net.values())
    if abs((commission + slip) - costs) > 1e-9 or abs(net - (gross - costs)) > 1e-9:
        raise RuntimeError("diagnostic dollars do not reconcile")
    if abs(attributed - net) > 1e-6 or abs(sum(exit_net.values()) - net) > 1e-6:
        raise RuntimeError("attributed dollars do not reconcile")
    if not all(math.isfinite(value) for value in (gross, costs, net, commission, slip)):
        raise RuntimeError("diagnostic dollars are not finite")
    if gross < 0:
        loss_class = "gross_negative"
    elif net < 0:
        loss_class = "cost_erosion"
    else:
        loss_class = "net_nonnegative"
    interval = block_interval(session_nets)
    return {
        "gross_usd": gross,
        "costs_usd": costs,
        "commission_usd": commission,
        "slip_usd": slip,
        "net_usd": net,
        "round_trips": trips,
        "trades_per_week": (trips / weeks) if weeks else 0.0,
        "avg_gross_usd": None if trips == 0 else gross / trips,
        "avg_net_usd": None if trips == 0 else net / trips,
        "mean_mae_usd": None if trips == 0 else (mae_sum / tick) * tick_dollars / trips,
        "mean_mfe_usd": None if trips == 0 else (mfe_sum / tick) * tick_dollars / trips,
        "max_drawdown_usd": drawdown,
        "interval_low": low,
        "interval_high": high,
        "block_low": None if interval is None else interval[0],
        "block_high": None if interval is None else interval[1],
        "quote_fills": quote_fills,
        "quote_fallbacks": quote_fallbacks,
        "exits": exits,
        "exit_net": exit_net,
        "directions": directions,
        "direction_net": direction_net,
        "quote_coverage": (
            None if quote_fills + quote_fallbacks == 0 else quote_fills / (quote_fills + quote_fallbacks)
        ),
        "buckets": buckets,
        "regimes": regimes,
        "monthly": monthly,
        "loss_class": loss_class,
        "session_nets": session_nets,
        "side_check": side,
    }


