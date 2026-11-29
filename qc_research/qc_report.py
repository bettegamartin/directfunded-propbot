"""Fixture, evidence screen, and the development run.

Importing this module does not construct QuantBook and does not request history.
"""
from datetime import date, datetime, timedelta

from qc_clock import _date, _zone, contract_for
from qc_constants import SPECS
from qc_diagnose import (
    assess_coverage,
    development_calendar,
    diagnose,
    lock_development_window,
    restore_window,
    snapshot_window,
)
from qc_history import fetch_free_history
from qc_hypotheses import make_rules
from qc_session import LateMicro, OrbHold, TrendBreak, _minute, prepare_sessions, walk

DEV_START = "2025-12-01"
DEV_END = "2026-05-31"
EXCLUSIVE_END = "2026-06-01"
FROZEN_RULES = ("trend-break", "late-m30", "orb-hold")
HYPOTHESES = ("open-continue", "failed-break", "gap-continue", "midday-persist")
BOUNDED_VARIANT = "none"
BREAKEVEN_TICKS = {"MES": 2.8, "MNQ": 4.0}
EVIDENCE_LOCK = (
    "net_usd > 0",
    "gross_usd > 0",
    "cost2x_net_usd >= 0",
    "block_interval_low > 0",
    "trades_per_week from 0.5 through 5",
    "busiest_month_share <= 0.5",
)

def fixture_minutes():
    """Four invented December 2025 sessions. Prices are hand-set, not a market."""

    def build(session, fill):
        zone = _zone()
        contract = contract_for(session, "MES")
        cursor = datetime(session.year, session.month, session.day, 9, 31, tzinfo=zone)
        found = []
        for index in range(390):
            open_price, high, low, close = fill(index)
            found.append(_minute(contract, cursor, open_price, high, low, close))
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


def _rules():
    frozen = (
        TrendBreak("trend-break"),
        LateMicro("late-m30"),
        OrbHold("orb-hold"),
    )
    return frozen + make_rules()


def _walk_matches(kept, dates, rule, spec, index_of):
    for multiple in (1, 2):
        mine = diagnose(kept, dates, rule, spec, multiple, index_of=index_of)
        theirs = walk(kept, dates, rule, spec, multiple, index_of=index_of)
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


def _score_kept(ticker, kept, dates, source, status, expected_count, index_of, coverage):
    spec = SPECS[ticker]
    rows = []
    scored_ok = status == "complete" and dates
    for rule in _rules():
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
        if not _walk_matches(kept, dates, rule, spec, index_of):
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
        base = diagnose(kept, dates, rule, spec, 1, index_of=index_of)
        stressed = diagnose(kept, dates, rule, spec, 2, index_of=index_of)
        quoted = diagnose(kept, dates, rule, spec, 1, quote=True, index_of=index_of)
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
    ignored = coverage.get("ignored_closed", [])
    ignored_dates = ",".join(day.isoformat() for day in ignored[:8]) or "none"
    reasons = ",".join(
        "{0}:{1}".format(name, count) for name, count in sorted(coverage["reasons"].items())
    ) or "none"
    return (
        "coverage symbol={0} status={1} expected={2} kept={3} missing={4} "
        "missing_dates={5} more={6} extras={7} extra_dates={8} outside={9} "
        "outside_dates={10} rejected={11} reasons={12} "
        "ignored_closed={13} ignored_closed_dates={14} ignored_closed_minutes={15}"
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
        len(ignored),
        ignored_dates,
        coverage.get("ignored_closed_minutes", 0),
    )


def run(authorize, compare=False):
    """Score the frozen three and the four new names. Fixture unless authorized."""

    calendar = development_calendar()
    if not authorize:
        minutes = fixture_minutes()
        kept, rejected = prepare_sessions(minutes, SPECS["MES"])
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
            "MES", kept, dates, "fixture", status, 4, index_of, coverage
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
    if compare:
        tickers.append("MNQ")
    rows = []
    requests = 0
    lines = []
    kept_counts = []
    saved = snapshot_window()
    try:
        return _authorized(tickers, rows, requests, lines, kept_counts, calendar)
    finally:
        restore_window(saved)


def _authorized(tickers, rows, requests, lines, kept_counts, calendar):
    mes_status = None
    for ticker in tickers:
        if ticker != "MES" and mes_status != "complete":
            continue
        lock_development_window()
        fetched = fetch_free_history(ticker)
        requests += fetched["history_requests"]
        if fetched["failures"]:
            coverage = assess_coverage({}, ["request_failed"], fetched["minutes"])
            coverage["status"] = "request_failed"
            if ticker == "MES":
                mes_status = coverage["status"]
            lines.append(_coverage_text(ticker, coverage))
            rows.extend(_score_kept(
                ticker, {}, (), "history", "request_failed",
                coverage["expected_count"], coverage["index_of"], coverage,
            ))
            kept_counts.append(0)
            continue
        kept, rejected = prepare_sessions(
            fetched["minutes"], SPECS[ticker], fetched["listings"]
        )
        coverage = assess_coverage(kept, rejected, fetched["minutes"])
        if ticker == "MES":
            mes_status = coverage["status"]
        lines.append(_coverage_text(ticker, coverage))
        kept_counts.append(coverage["kept_count"])
        if coverage["status"] != "complete":
            rows.extend(_score_kept(
                ticker, {}, (), "history", "partial",
                coverage["expected_count"], coverage["index_of"], coverage,
            ))
            continue
        dates = coverage["expected_dates"]
        rows.extend(_score_kept(
            ticker, kept, dates, "history", "complete",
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


def main(authorize=False, compare=False):
    """Print aggregates. The default arguments do not request history."""

    report = run(authorize, compare)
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
