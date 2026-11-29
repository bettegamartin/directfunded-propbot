"""Fill order for a stop that is known at the entry open.

Importing this module does not construct QuantBook and does not request history.
The minute path matches the frozen diagnose walker when the planner returns 8.
A stop fills at the open when the open has crossed it, otherwise at the printed
extreme. That extreme is not a path of trades inside the minute. The stop price
is stored at the entry and is not replaced by a later bar.
"""

import math

from qc_constants import COMMISSION, SLIP_TICKS, SYN
from qc_diagnose import block_interval
from qc_session import View, _code, _decision, _fee, _half_spread, _interval, _pnl, stop_fill
from qc_variant_rules import allow_entry


def walk(kept, dates, rule, spec, planner, multiple=1, quote=False, index_of=None):
    """Score one arm. planner returns tick distance, or None to skip the entry."""

    history = []
    pending = 0
    position = 0
    bars_open = 0
    entry = 0.0
    stop = 0.0
    planned_ticks = 0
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
    trades = []
    skipped_cap = 0
    skipped_room = 0
    gap_loss = 0.0
    planned_risk = 0.0
    signal_bar = None
    signal_session = None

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
        nonlocal trips, mae_sum, mfe_sum, open_cost, gap_loss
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
        extra = 0.0
        if reason == "stop":
            if side > 0:
                extra = max(0.0, (stop - filled_price) / tick) * tick_dollars * multiple
            else:
                extra = max(0.0, (filled_price - stop) / tick) * tick_dollars * multiple
            gap_loss += extra
        trades.append({
            "session": session,
            "signal_bar": signal_bar,
            "side": side,
            "planned_ticks": planned_ticks,
            "gross": pnl,
            "net": trip_net,
            "exit": reason,
            "gap_loss": extra,
        })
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

    side = 0
    filled_price = 0.0
    for session in dates:
        minutes = kept[session]
        this_contract = _code(minutes[0]["contract"])
        if this_contract != contract:
            if position and last_close is not None:
                pnl = _pnl(position, entry, last_close, tick, tick_dollars)
                close_cost = cost(previous)
                gross += pnl
                costs += close_cost
                filled_price = last_close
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
                    filled_price = window[0]["open"]
                    remember("signal", session, pnl, close_cost)
                    position = 0
                    bars_open = 0
                if pending:
                    opened = _open_position(
                        rule, history, pending, window[0]["open"], tick, spec, planner,
                    )
                    if opened is None:
                        if not allow_entry(rule.name, history, pending, window[0]["open"], tick):
                            skipped_room += 1
                        else:
                            skipped_cap += 1
                    else:
                        position = pending
                        side = position
                        entry = window[0]["open"]
                        planned_ticks = opened
                        stop = entry - position * opened * tick
                        signal_bar = history[-1].bar_index if history else None
                        signal_session = session
                        open_cost = cost(previous)
                        costs += open_cost
                        bars_open = 0
                        mae = 0.0
                        mfe = 0.0
                        planned_risk += opened * tick_dollars * multiple
                        directions["long" if position > 0 else "short"] += 1
                        buckets[_bucket(index)] += 1
                        regimes[_regime(history, session_ordinal)] += 1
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
                        filled_price = filled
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
                    filled_price = window[-1]["close"]
                    remember("session", session, pnl, close_cost)
                    position = 0
                    bars_open = 0
                pending = 0
                mark(gross - costs)
                continue
            view = View({SYN: position}, {SYN: bars_open})
            pending = int(rule.targets({SYN: tuple(history)}, view).get(SYN, 0))
        session_nets.append((gross - costs) - start_net)
        monthly[month]["net"] += session_nets[-1]
    low, high = _interval(session_nets)
    weeks = (len(dates) / 5.0) if dates else 0.0
    net = gross - costs
    if abs((commission + slip) - costs) > 1e-9 or abs(net - (gross - costs)) > 1e-9:
        raise RuntimeError("diagnostic dollars do not reconcile")
    if abs(sum(direction_net.values()) - net) > 1e-6 or abs(sum(exit_net.values()) - net) > 1e-6:
        raise RuntimeError("attributed dollars do not reconcile")
    if not all(math.isfinite(value) for value in (gross, costs, net, commission, slip, gap_loss)):
        raise RuntimeError("diagnostic dollars are not finite")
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
        "block_low": None if interval is None else interval[0],
        "block_high": None if interval is None else interval[1],
        "quote_fills": quote_fills,
        "quote_fallbacks": quote_fallbacks,
        "quote_coverage": (
            None if quote_fills + quote_fallbacks == 0 else quote_fills / (quote_fills + quote_fallbacks)
        ),
        "exits": exits,
        "exit_net": exit_net,
        "directions": directions,
        "direction_net": direction_net,
        "buckets": buckets,
        "regimes": regimes,
        "monthly": monthly,
        "session_nets": session_nets,
        "trades": trades,
        "skipped_cap": skipped_cap,
        "skipped_room": skipped_room,
        "stop_gap_loss_usd": gap_loss,
        "planned_risk_usd": planned_risk,
        "signal_session": signal_session,
    }


def _open_position(rule, history, side, entry, tick, spec, planner):
    if not allow_entry(rule.name, history, side, entry, tick):
        return None
    ticks = planner(history, side, entry, tick, spec)
    if ticks is None or ticks < 1:
        return None
    return int(ticks)


def _bucket(index):
    if index <= 1:
        return "open"
    if index <= 8:
        return "midday"
    return "close"


def _regime(history, session_ordinal):
    from qc_constants import ROUND_TRIP_TICKS

    current = [bar for bar in history if bar.session_index == session_ordinal]
    prior = [bar for bar in history if bar.session_index == session_ordinal - 1]
    if not current or not prior:
        return "no_prior"
    gap = current[0].open_ticks - prior[-1].close_ticks
    if abs(gap) >= ROUND_TRIP_TICKS:
        return "gap_large"
    return "gap_small"
