# Paste this whole file into one QuantConnect Research cell and run it.
# Leave AUTHORIZE_DEVELOPMENT false. That run uses an invented fixture and
# does not construct QuantBook. Set it true only in your own Research session,
# and only for December 1, 2025 through May 31, 2026. The exclusive end is
# June 1, 2026 00:00 America/New_York. June through August are not loaded.
# September through November are not loaded. COMPARE_MNQ stays false until
# the MES pass is finished. M2K, MYM, MGC, and MCL are not requested.
# Do not paste minute bars back into the repository. Printed lines are
# aggregates, not prices and not trades.
# This file was not executed inside QuantConnect. cloud_runtime_verified is false.
# The retrieval and coverage implementation is the Phase 18 cell, embedded
# below and checked by digest. That cell is not edited by this file.

from __future__ import annotations

import hashlib
import math
import random
from datetime import date, datetime, timedelta

# A compact paste cell can set these before this source runs. A direct run
# starts with both flags false.
try:
    AUTHORIZE_DEVELOPMENT
except NameError:
    AUTHORIZE_DEVELOPMENT = False
try:
    COMPARE_MNQ
except NameError:
    COMPARE_MNQ = False
DEV_START = "2025-12-01"
DEV_END = "2026-05-31"
EXCLUSIVE_END = "2026-06-01"
PHASE18_COMMIT = "88f0e741badaac62c6d2a3c3fee91346108f6cb1"
PHASE18_SHA256 = "1e7bceff491ec28854f18cfca0ac55526874c6d3c8f1eacf0761f627199c602e"
FROZEN_RULES = ("trend-break", "late-m30", "orb-hold")
HYPOTHESES = ("open-continue", "failed-break", "gap-continue", "midday-persist")
BOUNDED_VARIANT = "none"
BLOCK = 5
DRAWS = 200
# Round trip is two fills. Each fill is the provisional commission plus one tick.
# MES: 2 * (0.50 + 1.25) = 3.50 dollars = 2.8 ticks. MNQ: 2 * (0.50 + 0.50) = 4 ticks.
# The 6-tick threshold is above both. The stop is the frozen 8 ticks.
BREAKEVEN_TICKS = {"MES": 2.8, "MNQ": 4.0}
EVIDENCE_LOCK = (
    "net_usd > 0",
    "gross_usd > 0",
    "cost2x_net_usd >= 0",
    "block_interval_low > 0",
    "trades_per_week from 0.5 through 5",
    "busiest_month_share <= 0.5",
)

try:
    _PHASE18_BYTES
except NameError:
    _PHASE18_BYTES = None


def load_phase18():
    """Execute the frozen Phase 18 cell without running its smoke."""

    raw = _phase18_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != PHASE18_SHA256:
        raise RuntimeError("the notebook bytes are not the Phase 18 cell")
    text = raw.decode("utf-8")
    stripped = text.rstrip()
    if stripped.endswith("main()"):
        text = stripped[: -len("main()")].rstrip() + "\n"
    namespace = {"__name__": "phase18_frozen"}
    exec(text, namespace)
    return namespace


def _phase18_bytes():
    injected = globals().get("_PHASE18_BYTES")
    if injected:
        return injected
    path_type = __import__("pathlib").Path
    candidates = []
    if "__file__" in globals():
        candidates.append(path_type(__file__).resolve().parent / "qc_free_research.py")
    candidates.append(path_type("research/synthetic/templates/qc_free_research.py"))
    for path in candidates:
        if path.is_file():
            return path.read_bytes()
    raise RuntimeError("Phase 18 source is not available")


def development_calendar(nb):
    """Weekdays from December 1, 2025 through May 31, 2026 that Phase 18 does not close."""

    start = date(2025, 12, 1)
    end = date(2026, 5, 31)
    closed = nb["CLOSED"]
    found = []
    cursor = start
    while cursor <= end:
        if cursor.weekday() < 5 and cursor not in closed:
            found.append(cursor)
        cursor += timedelta(days=1)
    return tuple(found)


def assess_coverage(nb, kept, rejected, minutes):
    """Complete means the kept set is exactly the development calendar."""

    expected = development_calendar(nb)
    expected_set = set(expected)
    kept_set = set(kept)
    minute_days = set()
    for bar in minutes:
        minute_days.add(nb["as_new_york"](bar["end"]).date())
    outside = sorted(day for day in minute_days if day not in expected_set)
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


def lock_development_window(nb):
    """Point the frozen fetcher at the development window. June is the exclusive end."""

    nb["REQUEST_MODE"] = "full"
    nb["REQUEST_START"] = DEV_START
    nb["REQUEST_END"] = DEV_END
    nb["HOLDOUT_START"] = EXCLUSIVE_END
    start, end = nb["_active_window"]()
    assert_development_bounds(start, end)
    if nb["_date"](nb["HOLDOUT_START"]) != date(2026, 6, 1):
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


def make_rules(nb):
    """Four mechanisms. None of them is a threshold edit of the frozen three."""

    syn = nb["SYN"]
    last_bar = nb["LAST_BAR"]
    cost_ticks = nb["COST_TICKS"]
    round_trip = nb["ROUND_TRIP_TICKS"]
    hold_cap = nb["HOLD_CAP"]

    def last(bars):
        return nb["_last"](bars)

    def at(bars, index):
        return nb["_at"](bars, index)

    def sign(value):
        return nb["_sign"](value)

    class OpenContinue:
        """Opening-imbalance continuation for the next two hours.

        The sign is the prior close to the first half-hour close, the same
        causal print late-m30 reads, but the trade is opened on the next bar
        and flattened after bar 4 closes. It does not wait for the last
        half-hour. One entry. The gap itself is not the fill.
        """

        name = "open-continue"

        def targets(self, history, view):
            bars = history.get(syn, ())
            current = last(bars)
            if current is None or current.bar_index >= last_bar:
                return {syn: 0}
            held = view.quantity.get(syn, 0)
            if held and current.bar_index < 4:
                return {syn: held}
            if held or current.bar_index != 0:
                return {syn: 0}
            drive = nb["_half_hour"](bars, current.session_index)
            if drive is None or abs(drive) < round_trip:
                return {syn: 0}
            return {syn: sign(drive)}

    class FailedBreak:
        """Fade a break of the prior session that closes back inside.

        trend-break follows a break and requires a compressed prior session.
        This fades the failure, does not require compression, and does not
        use the opening bar. One entry. The target is the prior close. The
        time stop is the frozen eight-bar cap.
        """

        name = "failed-break"

        def targets(self, history, view):
            bars = history.get(syn, ())
            current = last(bars)
            if current is None or current.bar_index >= last_bar:
                return {syn: 0}
            found = _failure(bars, current.session_index)
            held = view.quantity.get(syn, 0)
            if held:
                if current.bar_index < hold_cap and found is not None and not _reached(current, found):
                    return {syn: held}
                return {syn: 0}
            if found is None or current.bar_index != found[0]:
                return {syn: 0}
            return {syn: found[1]}

    def _failure(bars, session_index):
        prior = [bar for bar in bars if bar.session_index == session_index - 1]
        current = [bar for bar in bars if bar.session_index == session_index]
        if not prior or not current:
            return None
        hi = max(bar.high_ticks for bar in prior)
        lo = min(bar.low_ticks for bar in prior)
        prior_close = prior[-1].close_ticks
        broke_up = False
        broke_down = False
        for bar in current:
            if bar.bar_index == 0:
                continue
            if bar.high_ticks >= hi + cost_ticks:
                broke_up = True
            if bar.low_ticks <= lo - cost_ticks:
                broke_down = True
            if broke_up and bar.close_ticks <= hi:
                return bar.bar_index, -1, prior_close
            if broke_down and bar.close_ticks >= lo:
                return bar.bar_index, 1, prior_close
        return None

    def _reached(current, found):
        _index, direction, prior_close = found
        if direction < 0:
            return current.close_ticks <= prior_close
        return current.close_ticks >= prior_close

    class GapContinue:
        """One trade with an overnight gap that already clears the round-trip cost.

        The signal is the opening bar's open against the prior close. The fill
        is the next open, so the gap print itself is not profit. Flat after
        bar 4 closes, or sooner if the close has traveled one gap from the
        opening print. No re-entry. This is not a second entry after a stop.
        """

        name = "gap-continue"

        def targets(self, history, view):
            bars = history.get(syn, ())
            current = last(bars)
            if current is None or current.bar_index >= last_bar:
                return {syn: 0}
            found = _gap(bars, current.session_index)
            held = view.quantity.get(syn, 0)
            if held:
                if current.bar_index < 4 and found is not None and not _gap_done(bars, current, found):
                    return {syn: held}
                return {syn: 0}
            if found is None or current.bar_index != 0:
                return {syn: 0}
            return {syn: found[0]}

    def _gap(bars, session_index):
        current = [bar for bar in bars if bar.session_index == session_index]
        opening = at(current, 0)
        prior = nb["_prior_close"](bars, session_index)
        if opening is None or prior is None:
            return None
        gap = opening.open_ticks - prior
        if abs(gap) < round_trip:
            return None
        return sign(gap), abs(gap), opening.open_ticks

    def _gap_done(bars, current, found):
        direction, size, origin = found
        if current.bar_index == 0:
            return False
        if direction > 0:
            return current.close_ticks - origin >= size
        return origin - current.close_ticks >= size

    class MiddayPersist:
        """Enter only when the first four half-hours agree, then hold to the close.

        Each of those closes must clear the frozen 3-tick cost from the
        session open, and they must share a sign. One entry, at bar 4's open.
        orb-hold enters from an opening-range break. This waits for four
        completed half-hours and does not use the prior session.
        """

        name = "midday-persist"

        def targets(self, history, view):
            bars = history.get(syn, ())
            current = last(bars)
            if current is None or current.bar_index >= last_bar:
                return {syn: 0}
            held = view.quantity.get(syn, 0)
            if held:
                return {syn: held}
            if current.bar_index != 3:
                return {syn: 0}
            direction = _agreement(bars, current.session_index)
            if direction == 0:
                return {syn: 0}
            return {syn: direction}

    def _agreement(bars, session_index):
        current = [bar for bar in bars if bar.session_index == session_index]
        opening = at(current, 0)
        if opening is None:
            return 0
        signs = []
        for index in range(4):
            bar = at(current, index)
            if bar is None:
                return 0
            move = bar.close_ticks - opening.open_ticks
            if abs(move) < cost_ticks:
                return 0
            signs.append(sign(move))
        if len(set(signs)) != 1:
            return 0
        return signs[0]

    return (
        OpenContinue(),
        FailedBreak(),
        GapContinue(),
        MiddayPersist(),
    )


def diagnose(nb, kept, dates, rule, spec, multiple=1, quote=False, index_of=None):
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
    syn = nb["SYN"]

    def cost(prior):
        nonlocal quote_fills, quote_fallbacks, commission, slip
        commission += nb["COMMISSION"] * multiple
        if not quote:
            slip += nb["SLIP_TICKS"] * tick_dollars * multiple
            return nb["_fee"](tick_dollars, multiple)
        half = nb["_half_spread"](prior, tick, tick_dollars)
        if half is None:
            quote_fallbacks += 1
            slip += nb["SLIP_TICKS"] * tick_dollars * multiple
            return nb["_fee"](tick_dollars, multiple)
        quote_fills += 1
        slip += half * multiple
        return (nb["COMMISSION"] * multiple) + (half * multiple)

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
        if abs(gap) >= nb["ROUND_TRIP_TICKS"]:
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
        this_contract = nb["_code"](minutes[0]["contract"])
        if this_contract != contract:
            if position and last_close is not None:
                pnl = nb["_pnl"](position, entry, last_close, tick, tick_dollars)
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
                    pnl = nb["_pnl"](position, entry, window[0]["open"], tick, tick_dollars)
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
                    stop = entry - position * nb["STOP_TICKS"] * tick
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
                    mark(gross + nb["_pnl"](position, entry, adverse, tick, tick_dollars) - costs)
                    filled = nb["stop_fill"](minute["open"], minute["low"], minute["high"], position, stop)
                    if filled is not None:
                        pnl = nb["_pnl"](position, entry, filled, tick, tick_dollars)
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
            history.append(nb["_decision"](window, session_ordinal, index, tick))
            if index == len(windows) - 1:
                if position:
                    pnl = nb["_pnl"](position, entry, window[-1]["close"], tick, tick_dollars)
                    close_cost = cost(window[-1])
                    gross += pnl
                    costs += close_cost
                    remember("session", session, pnl, close_cost)
                    position = 0
                    bars_open = 0
                pending = 0
                mark(gross - costs)
                continue
            view = nb["View"]({syn: position}, {syn: bars_open})
            pending = int(rule.targets({syn: tuple(history)}, view).get(syn, 0))
        session_nets.append((gross - costs) - start_net)
        monthly[month]["net"] += session_nets[-1]
    low, high = nb["_interval"](session_nets)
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


def fixture_minutes(nb):
    """Four invented December 2025 sessions. Prices are hand-set, not a market."""

    def build(session, fill):
        zone = nb["_zone"]()
        contract = nb["contract_for"](session, "MES")
        cursor = datetime(session.year, session.month, session.day, 9, 31, tzinfo=zone)
        found = []
        for index in range(390):
            open_price, high, low, close = fill(index)
            found.append(nb["_minute"](contract, cursor, open_price, high, low, close))
            cursor += timedelta(minutes=1)
        return found

    def flat(index, price=5000.0):
        del index
        return price, price + 0.25, price - 0.25, price

    def wide(index):
        if index == 10:
            return 5000.0, 5002.5, 4999.75, 5000.0
        return flat(index)

    def gap(index):
        if index == 0:
            return 5001.5, 5001.75, 5001.25, 5001.5
        if index < 29:
            return 5001.0, 5001.25, 5000.75, 5001.0
        if index == 29:
            return 5000.25, 5000.5, 4999.75, 5000.0
        if 60 <= index < 90:
            return 5001.5, 5001.75, 5001.25, 5001.5
        return flat(index)

    def drive(index):
        if index < 29:
            return flat(index)
        if index == 29:
            return 5001.25, 5001.75, 5001.0, 5001.5
        return flat(index)

    def failed(index):
        if index == 40:
            return 5001.5, 5002.5, 5001.25, 5001.5
        return flat(index)

    days = (
        (date(2025, 12, 1), wide),
        (date(2025, 12, 2), gap),
        (date(2025, 12, 3), drive),
        (date(2025, 12, 4), failed),
    )
    minutes = []
    for session, fill in days:
        minutes.extend(build(session, fill))
    return minutes


def _rules(nb):
    frozen = (
        nb["TrendBreak"]("trend-break"),
        nb["LateMicro"]("late-m30"),
        nb["OrbHold"]("orb-hold"),
    )
    return frozen + make_rules(nb)


def _walk_matches(nb, kept, dates, rule, spec, index_of):
    for multiple in (1, 2):
        mine = diagnose(nb, kept, dates, rule, spec, multiple, index_of=index_of)
        theirs = nb["walk"](kept, dates, rule, spec, multiple, index_of=index_of)
        if mine["round_trips"] != theirs["round_trips"]:
            return False
        for key in ("gross_usd", "costs_usd", "net_usd", "max_drawdown_usd"):
            if abs(mine[key] - theirs[key]) > 1e-9:
                return False
    return True


def _screen(row):
    """Numeric flags only. A pass is not a selection and not a qualification."""

    reasons = []
    if not row.get("scored"):
        reasons.append("coverage is not complete")
        return reasons
    if not (row["gross_usd"] > 0):
        reasons.append("gross_usd > 0")
    if not (row["net_usd"] > 0):
        reasons.append("net_usd > 0")
    if not (row["cost2x_net_usd"] >= 0):
        reasons.append("cost2x_net_usd >= 0")
    if row["block_low"] is None or not (row["block_low"] > 0):
        reasons.append("block_interval_low > 0")
    if not (0.5 <= row["trades_per_week"] <= 5):
        reasons.append("trades_per_week from 0.5 through 5")
    counts = [item["trades"] for item in row["monthly"].values()]
    total = sum(counts)
    share = (max(counts) / total) if total else 1.0
    if total == 0 or share > 0.5:
        reasons.append("busiest_month_share <= 0.5")
    return reasons


def _score_kept(nb, ticker, kept, dates, source, status, expected_count, index_of, coverage):
    spec = nb["SPECS"][ticker]
    rows = []
    scored_ok = status == "complete" and dates
    for rule in _rules(nb):
        family = "frozen" if rule.name in FROZEN_RULES else "development_slate"
        if not scored_ok:
            row = {
                "source": source,
                "symbol": ticker,
                "rule": rule.name,
                "family": family,
                "scored": False,
                "data_status": status,
                "fail_closed": True,
                "sessions": 0,
                "expected_sessions": expected_count,
                "coverage": coverage,
            }
            row["screen_reasons"] = _screen(row)
            row["selected"] = False
            rows.append(row)
            continue
        if not _walk_matches(nb, kept, dates, rule, spec, index_of):
            row = {
                "source": source,
                "symbol": ticker,
                "rule": rule.name,
                "family": family,
                "scored": False,
                "data_status": "parity_failed",
                "fail_closed": True,
                "sessions": 0,
                "expected_sessions": expected_count,
                "coverage": coverage,
            }
            row["screen_reasons"] = ["walker parity failed"]
            row["selected"] = False
            rows.append(row)
            continue
        base = diagnose(nb, kept, dates, rule, spec, 1, index_of=index_of)
        stressed = diagnose(nb, kept, dates, rule, spec, 2, index_of=index_of)
        quoted = diagnose(nb, kept, dates, rule, spec, 1, quote=True, index_of=index_of)
        row = {
            "source": source,
            "symbol": ticker,
            "rule": rule.name,
            "family": family,
            "scored": True,
            "data_status": "fixture" if source == "fixture" else "development",
            "fail_closed": False,
            "sessions": len(dates),
            "expected_sessions": expected_count,
            "coverage": coverage,
            "gross_usd": base["gross_usd"],
            "commission_usd": base["commission_usd"],
            "slip_usd": base["slip_usd"],
            "costs_usd": base["costs_usd"],
            "net_usd": base["net_usd"],
            "cost2x_net_usd": stressed["net_usd"],
            "quote_net_usd": quoted["net_usd"],
            "quote_coverage": quoted["quote_coverage"],
            "round_trips": base["round_trips"],
            "trades_per_week": base["trades_per_week"],
            "avg_gross_usd": base["avg_gross_usd"],
            "avg_net_usd": base["avg_net_usd"],
            "mean_mae_usd": base["mean_mae_usd"],
            "mean_mfe_usd": base["mean_mfe_usd"],
            "max_drawdown_usd": base["max_drawdown_usd"],
            "block_low": base["block_low"],
            "block_high": base["block_high"],
            "loss_class": base["loss_class"],
            "exits": base["exits"],
            "exit_net": base["exit_net"],
            "directions": base["directions"],
            "direction_net": base["direction_net"],
            "buckets": base["buckets"],
            "regimes": base["regimes"],
            "monthly": base["monthly"],
            "session_nets": base["session_nets"],
        }
        row["screen_reasons"] = _screen(row)
        row["selected"] = False
        rows.append(row)
    return rows


def _coverage_text(symbol, coverage):
    shown = ",".join(day.isoformat() for day in coverage["missing"][:8]) or "none"
    extra_days = ",".join(day.isoformat() for day in coverage["extras"][:4]) or "none"
    outside = ",".join(day.isoformat() for day in coverage["outside"][:4]) or "none"
    reasons = ",".join(
        "{0}:{1}".format(name, count) for name, count in sorted(coverage["reasons"].items())
    ) or "none"
    return (
        "coverage symbol={0} status={1} expected={2} kept={3} missing={4} "
        "missing_dates={5} more={6} extras={7} extra_dates={8} outside={9} "
        "outside_dates={10} rejected={11} reasons={12}"
    ).format(
        symbol,
        coverage["status"],
        coverage["expected_count"],
        coverage["kept_count"],
        len(coverage["missing"]),
        shown,
        max(len(coverage["missing"]) - 8, 0),
        len(coverage["extras"]),
        extra_days,
        len(coverage["outside"]),
        outside,
        len(coverage["rejected"]),
        reasons,
    )


def run(authorize):
    """Score the frozen three and the four new names. Fixture unless authorized."""

    nb = load_phase18()
    calendar = development_calendar(nb)
    if not authorize:
        minutes = fixture_minutes(nb)
        kept, rejected = nb["prepare_sessions"](minutes, nb["SPECS"]["MES"])
        dates = tuple(sorted(kept))
        planted = tuple(dates)
        status = "complete" if len(dates) == 4 and not rejected else "partial"
        index_of = {day: index for index, day in enumerate(planted)}
        coverage = {
            "status": "fixture" if status == "complete" else "partial",
            "expected_count": 4,
            "kept_count": len(dates),
            "missing": [],
            "extras": [],
            "outside": [],
            "rejected": list(rejected),
            "reasons": {},
        }
        rows = _score_kept(
            nb, "MES", kept, dates, "fixture", status, 4, index_of, coverage
        )
        return {
            "history_requested": False,
            "history_requests": 0,
            "rows": rows,
            "kept": len(dates),
            "expected": 4,
            "calendar": len(calendar),
            "coverage_lines": ["coverage symbol=MES status=fixture expected=4 kept={0}".format(len(dates))],
            "note": _note(),
        }
    tickers = ["MES"]
    if COMPARE_MNQ:
        tickers.append("MNQ")
    rows = []
    requests = 0
    lines = []
    kept_counts = []
    for ticker in tickers:
        lock_development_window(nb)
        fetched = nb["fetch_free_history"](ticker)
        requests += fetched["history_requests"]
        if fetched["failures"]:
            coverage = assess_coverage(nb, {}, ["request_failed"], fetched["minutes"])
            coverage["status"] = "request_failed"
            lines.append(_coverage_text(ticker, coverage))
            rows.extend(_score_kept(
                nb, ticker, {}, (), "history", "request_failed",
                coverage["expected_count"], coverage["index_of"], coverage,
            ))
            kept_counts.append(0)
            continue
        kept, rejected = nb["prepare_sessions"](
            fetched["minutes"], nb["SPECS"][ticker], fetched["listings"]
        )
        coverage = assess_coverage(nb, kept, rejected, fetched["minutes"])
        lines.append(_coverage_text(ticker, coverage))
        kept_counts.append(coverage["kept_count"])
        if coverage["status"] != "complete":
            rows.extend(_score_kept(
                nb, ticker, {}, (), "history", "partial",
                coverage["expected_count"], coverage["index_of"], coverage,
            ))
            continue
        dates = coverage["expected_dates"]
        rows.extend(_score_kept(
            nb, ticker, kept, dates, "history", "complete",
            coverage["expected_count"], coverage["index_of"], coverage,
        ))
    return {
        "history_requested": True,
        "history_requests": requests,
        "rows": rows,
        "kept": kept_counts[0] if kept_counts else 0,
        "expected": len(calendar),
        "calendar": len(calendar),
        "coverage_lines": lines,
        "note": _note(),
    }


def _note():
    return (
        "The four names are predeclared mechanisms, not a fit and not a profit. "
        "open-continue follows the opening half-hour into the next two hours. "
        "failed-break fades a break that closes back inside the prior range. "
        "gap-continue takes one trade with a gap that clears the round-trip cost, "
        "filled on the next open. midday-persist enters only after four agreeing "
        "half-hours and holds to the close. "
        "No bounded variant of trend-break, late-m30, or orb-hold is registered. "
        "M2K and MYM share the equity cash session and stay unrequested. "
        "MGC and MCL are not equity-session hypotheses. "
        "June through August were already used by the frozen rules and are not "
        "an independent check. September through November stay locked. "
        "A fresh check is a later period this file has not requested, which "
        "waits on the calendar instead of reusing those months. "
        "A development pass can meet the evidence lock and still be wrong. "
        "Nothing here is a payout or a reason to buy an account."
    )


def _money(value):
    if value is None:
        return "na"
    return "{0:.2f}".format(value)


def _counts(mapping):
    return ",".join("{0}:{1}".format(key, mapping[key]) for key in sorted(mapping))


def _money_map(mapping):
    return ",".join(
        "{0}:{1}".format(key, _money(mapping[key])) for key in sorted(mapping)
    )


def _format_row(row):
    reasons = ";".join(row["screen_reasons"]) or "none"
    if not row["scored"]:
        return (
            "source={source} symbol={symbol} rule={rule} family={family} "
            "scored=False data_status={status} fail_closed=True "
            "sessions={sessions} expected_sessions={expected} "
            "screen=fail selected=False reasons={reasons}"
        ).format(
            source=row["source"],
            symbol=row["symbol"],
            rule=row["rule"],
            family=row["family"],
            status=row["data_status"],
            sessions=row["sessions"],
            expected=row["expected_sessions"],
            reasons=reasons,
        )
    monthly = ",".join(
        "{0}:trades={1}:net={2}".format(
            month, row["monthly"][month]["trades"], _money(row["monthly"][month]["net"])
        )
        for month in sorted(row["monthly"])
    ) or "none"
    return (
        "source={source} symbol={symbol} rule={rule} family={family} scored=True "
        "data_status={status} fail_closed=False gross_usd={gross} commission_usd={commission} "
        "slip_usd={slip} costs_usd={costs} net_usd={net} cost2x_net_usd={cost2x} "
        "quote_net_usd={quote_net} quote_coverage={quote_coverage} trades={trades} trades_per_week={per_week} "
        "avg_gross_usd={avg_gross} avg_net_usd={avg_net} mean_mae_usd={mae} mean_mfe_usd={mfe} "
        "max_drawdown_usd={drawdown} block={low}:{high} loss_class={loss} "
        "exits={exits} exit_net={exit_net} directions={directions} direction_net={direction_net} "
        "buckets={buckets} regimes={regimes} "
        "monthly={monthly} sessions={sessions} expected_sessions={expected} "
        "screen={screen} selected=False reasons={reasons}"
    ).format(
        source=row["source"],
        symbol=row["symbol"],
        rule=row["rule"],
        family=row["family"],
        status=row["data_status"],
        gross=_money(row["gross_usd"]),
        commission=_money(row["commission_usd"]),
        slip=_money(row["slip_usd"]),
        costs=_money(row["costs_usd"]),
        net=_money(row["net_usd"]),
        cost2x=_money(row["cost2x_net_usd"]),
        quote_net=_money(row["quote_net_usd"]),
        trades=row["round_trips"],
        per_week="{0:.2f}".format(row["trades_per_week"]),
        avg_gross=_money(row["avg_gross_usd"]),
        avg_net=_money(row["avg_net_usd"]),
        mae=_money(row["mean_mae_usd"]),
        mfe=_money(row["mean_mfe_usd"]),
        drawdown=_money(row["max_drawdown_usd"]),
        low=_money(row["block_low"]),
        high=_money(row["block_high"]),
        loss=row["loss_class"],
        quote_coverage=_money(row["quote_coverage"]),
        exits=_counts(row["exits"]),
        exit_net=_money_map(row["exit_net"]),
        directions=_counts(row["directions"]),
        direction_net=_money_map(row["direction_net"]),
        buckets=_counts(row["buckets"]),
        regimes=_counts(row["regimes"]),
        monthly=monthly,
        sessions=row["sessions"],
        expected=row["expected_sessions"],
        screen="pass" if not row["screen_reasons"] else "fail",
        reasons=reasons,
    )


def main():
    report = run(AUTHORIZE_DEVELOPMENT)
    print(
        "unit=USD cloud_runtime_verified=False history_requested={0} "
        "history_requests={1} development_window={2}:{3} "
        "exclusive_end={4}T00:00 America/New_York primary_frozen=trend-break "
        "qualified_trading_candidates=0 payout=not_applied bars_exported=0 "
        "kept={5} expected={6} calendar={7}".format(
            report["history_requested"],
            report["history_requests"],
            DEV_START,
            DEV_END,
            EXCLUSIVE_END,
            report["kept"],
            report["expected"],
            report["calendar"],
        )
    )
    for line in report["coverage_lines"]:
        print(line)
    print(
        "manifest hypotheses={0} bounded_variant={1} frozen_pairs=6 "
        "breakeven_ticks_mes={2:.2f} breakeven_ticks_mnq={3:.0f} threshold_ticks=6 stop_ticks=8 "
        "m2k=not_requested mym=not_requested mgc=unregistered mcl=unregistered "
        "evidence_lock={4}".format(
            ",".join(HYPOTHESES),
            BOUNDED_VARIANT,
            BREAKEVEN_TICKS["MES"],
            BREAKEVEN_TICKS["MNQ"],
            ";".join(EVIDENCE_LOCK),
        )
    )
    for row in report["rows"]:
        print(_format_row(row))
    print(report["note"])
    return 0


main()
