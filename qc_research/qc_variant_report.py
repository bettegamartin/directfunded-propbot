"""Development report for the three stop variants.

Importing this module does not construct QuantBook and does not request history.
The evidence screen is the existing screen. Nothing in this file selects a rule.
September through November are not requested. MNQ is deferred until a later review.
"""

from qc_constants import SPECS
from qc_diagnose import (
    assess_coverage,
    development_calendar,
    lock_development_window,
    restore_window,
    snapshot_window,
)
from qc_history import fetch_free_history
from qc_report import _coverage_text, _money, _screen, fixture_minutes
from qc_session import prepare_sessions
from qc_variant_rules import CANDIDATES, arms
from qc_variant_walk import walk

DEV_START = "2025-12-01"
DEV_END = "2026-05-31"
EXCLUSIVE_END = "2026-06-01"


def score(kept, dates, index_of, spec):
    """One pass over the same sessions. The 8-tick arms are comparisons."""

    results = []
    for arm in arms():
        base = walk(kept, dates, arm["rule"], spec, arm["planner"], 1, False, index_of)
        stressed = walk(kept, dates, arm["rule"], spec, arm["planner"], 2, False, index_of)
        quoted = walk(kept, dates, arm["rule"], spec, arm["planner"], 1, True, index_of)
        results.append({
            "name": arm["name"],
            "candidate": arm["candidate"],
            "base": base,
            "stressed": stressed,
            "quoted": quoted,
        })
    by_name = {item["name"]: item for item in results}
    pairs = (
        ("failed-break-stop", "failed-break"),
        ("orb-hold-stop", "orb-hold"),
        ("gap-fade", "gap-fade-stop8"),
    )
    matched = []
    for candidate, baseline in pairs:
        matched.append(_matched(candidate, baseline, by_name))
    return results, matched


def run(authorize):
    """Fixture unless authorize is true. The authorized book is MES only."""

    calendar = development_calendar()
    if not authorize:
        minutes = fixture_minutes()
        kept, rejected = prepare_sessions(minutes, SPECS["MES"])
        dates = tuple(sorted(kept))
        index_of = {day: index for index, day in enumerate(dates)}
        results, matched = score(kept, dates, index_of, SPECS["MES"])
        return {
            "history_requested": False,
            "history_requests": 0,
            "calendar": len(calendar),
            "kept": len(dates),
            "expected": 4,
            "coverage_lines": [
                "coverage symbol=MES status=fixture expected=4 kept={0}".format(len(dates)),
            ],
            "rows": [_row(item, "fixture", len(dates), True) for item in results],
            "matched": matched,
            "rejected": rejected,
        }
    saved = snapshot_window()
    try:
        lock_development_window()
        fetched = fetch_free_history("MES")
    finally:
        restore_window(saved)
    if fetched["failures"]:
        coverage = assess_coverage({}, ["request_failed"], fetched["minutes"])
        coverage["status"] = "request_failed"
        return _refused(calendar, fetched, coverage)
    kept, rejected = prepare_sessions(fetched["minutes"], SPECS["MES"], fetched["listings"])
    coverage = assess_coverage(kept, rejected, fetched["minutes"])
    if coverage["status"] != "complete":
        return _refused(calendar, fetched, coverage)
    dates = coverage["expected_dates"]
    results, matched = score(kept, dates, coverage["index_of"], SPECS["MES"])
    return {
        "history_requested": True,
        "history_requests": fetched["history_requests"],
        "calendar": len(calendar),
        "kept": coverage["kept_count"],
        "expected": coverage["expected_count"],
        "coverage_lines": [_coverage_text("MES", coverage)],
        "rows": [_row(item, "development", coverage["expected_count"], True) for item in results],
        "matched": matched,
        "rejected": rejected,
    }


def _refused(calendar, fetched, coverage):
    rows = []
    for arm in arms():
        row = {
            "name": arm["name"],
            "candidate": arm["candidate"],
            "scored": False,
            "data_status": coverage["status"],
            "expected_sessions": coverage["expected_count"],
            "screen_reasons": ["coverage is not complete"],
            "selected": False,
        }
        rows.append(row)
    return {
        "history_requested": True,
        "history_requests": fetched["history_requests"],
        "calendar": len(calendar),
        "kept": coverage["kept_count"],
        "expected": coverage["expected_count"],
        "coverage_lines": [_coverage_text("MES", coverage)],
        "rows": rows,
        "matched": [],
        "rejected": coverage["rejected"],
    }


def _row(item, source, expected, scored):
    base = item["base"]
    row = {
        "name": item["name"],
        "candidate": item["candidate"],
        "source": source,
        "scored": scored,
        "data_status": source,
        "expected_sessions": expected,
        "gross_usd": base["gross_usd"],
        "costs_usd": base["costs_usd"],
        "net_usd": base["net_usd"],
        "cost2x_net_usd": item["stressed"]["net_usd"],
        "block_low": base["block_low"],
        "trades_per_week": base["trades_per_week"],
        "monthly": base["monthly"],
        "selected": False,
    }
    row["screen_reasons"] = _screen(row)
    row["detail"] = base
    row["quote_coverage"] = item["quoted"]["quote_coverage"]
    row["quote_net_usd"] = item["quoted"]["net_usd"]
    return row


def _matched(candidate, baseline, by_name):
    left = {(item["session"], item["signal_bar"], item["side"]): item for item in by_name[candidate]["base"]["trades"]}
    right = {(item["session"], item["signal_bar"], item["side"]): item for item in by_name[baseline]["base"]["trades"]}
    keys = sorted(set(left) & set(right), key=lambda item: (item[0], item[1], item[2]))
    both = [(left[key], right[key]) for key in keys]
    return {
        "candidate": candidate,
        "baseline": baseline,
        "count": len(both),
        "candidate_only": len(set(left) - set(right)),
        "baseline_only": len(set(right) - set(left)),
        "candidate_net": _mean(item[0]["net"] for item in both),
        "baseline_net": _mean(item[1]["net"] for item in both),
        "candidate_gross": _mean(item[0]["gross"] for item in both),
        "baseline_gross": _mean(item[1]["gross"] for item in both),
        "candidate_stops": sum(item[0]["exit"] == "stop" for item in both),
        "baseline_stops": sum(item[1]["exit"] == "stop" for item in both),
    }


def _mean(values):
    found = list(values)
    if not found:
        return None
    return sum(found) / len(found)


def main(authorize=False):
    """Print aggregates. The default does not request history."""

    report = run(authorize)
    print(
        "unit=USD cloud_runtime_verified=False history_requested={0} "
        "history_requests={1} development_window={2}:{3} "
        "exclusive_end={4}T00:00 America/New_York symbol=MES mnq=deferred "
        "qualified_trading_candidates=0 payout=not_applied bars_exported=0 "
        "kept={5} expected={6} calendar={7} candidates={8}".format(
            report["history_requested"],
            report["history_requests"],
            DEV_START,
            DEV_END,
            EXCLUSIVE_END,
            report["kept"],
            report["expected"],
            report["calendar"],
            ",".join(CANDIDATES),
        )
    )
    print(
        "protocol comparisons=3 multiplicity=3 validation=sealed-sep-nov-needs-separate-approval "
        "june_through_august=not_an_independent_check holdout_requested=False "
        "failed_break_hold=session_bar_index selected=False"
    )
    for line in report["coverage_lines"]:
        print(line)
    for row in report["rows"]:
        print(_format(row))
    for item in report["matched"]:
        print(_format_matched(item))
    print(
        "The matched lines compare the same entry only. A wider stop is not evidence. "
        "A negative continuation is not evidence for the opposite trade. "
        "June through August are not an independent check. "
        "September through November stay sealed until a separate approval. "
        "Nothing here is a payout or a reason to buy an account."
    )
    return 0


def _format(row):
    if not row["scored"]:
        return (
            "source=history symbol=MES rule={0} candidate={1} scored=False "
            "data_status={2} expected_sessions={3} selected=False reasons={4}"
        ).format(
            row["name"],
            str(row["candidate"]).lower(),
            row["data_status"],
            row["expected_sessions"],
            ";".join(row["screen_reasons"]),
        )
    detail = row["detail"]
    trips = detail["round_trips"]
    stop_rate = 0.0 if trips == 0 else detail["exits"]["stop"] / trips
    return (
        "source={0} symbol=MES rule={1} candidate={2} scored=True data_status={3} "
        "gross_usd={4} costs_usd={5} net_usd={6} cost2x_net_usd={7} "
        "gross_per_trade={8} net_per_trade={9} trades={10} trades_per_week={11} "
        "stop_rate={12} stop_gap_loss_usd={13} planned_risk_sum_usd={14} "
        "mean_mae_usd_minute_extreme={15} mean_mfe_usd_minute_extreme={16} "
        "max_drawdown_usd={17} quote_coverage={18} skipped_cap={19} skipped_room={20} "
        "exits={21} directions={22} monthly={23} expected_sessions={24} "
        "screen={25} selected=False reasons={26} "
        "block_low_usd_per_session={27} block_high_usd_per_session={28} "
        "quote_net_usd={29} exit_net_usd={30} direction_net_usd={31}"
    ).format(
        row["source"],
        row["name"],
        str(row["candidate"]).lower(),
        row["data_status"],
        _money(detail["gross_usd"]),
        _money(detail["costs_usd"]),
        _money(detail["net_usd"]),
        _money(row["cost2x_net_usd"]),
        _money(detail["avg_gross_usd"]),
        _money(detail["avg_net_usd"]),
        trips,
        "{0:.2f}".format(detail["trades_per_week"]),
        "{0:.2f}".format(stop_rate),
        _money(detail["stop_gap_loss_usd"]),
        _money(detail["planned_risk_usd"]),
        _money(detail["mean_mae_usd"]),
        _money(detail["mean_mfe_usd"]),
        _money(detail["max_drawdown_usd"]),
        _money(row["quote_coverage"]),
        detail["skipped_cap"],
        detail["skipped_room"],
        _counts(detail["exits"]),
        _counts(detail["directions"]),
        _months(detail["monthly"]),
        row["expected_sessions"],
        "pass" if not row["screen_reasons"] else "fail",
        ";".join(row["screen_reasons"]),
        _money(detail["block_low"]),
        _money(detail["block_high"]),
        _money(row["quote_net_usd"]),
        _money_map(detail["exit_net"]),
        _money_map(detail["direction_net"]),
    )


def _format_matched(item):
    return (
        "matched candidate={0} baseline={1} trades={2} "
        "candidate_gross_per_trade={3} baseline_gross_per_trade={4} "
        "candidate_net_per_trade={5} baseline_net_per_trade={6} "
        "candidate_stops={7} baseline_stops={8} "
        "candidate_only={9} baseline_only={10} selection=False"
    ).format(
        item["candidate"],
        item["baseline"],
        item["count"],
        _money(item["candidate_gross"]),
        _money(item["baseline_gross"]),
        _money(item["candidate_net"]),
        _money(item["baseline_net"]),
        item["candidate_stops"],
        item["baseline_stops"],
        item["candidate_only"],
        item["baseline_only"],
    )


def _counts(mapping):
    return ",".join("{0}:{1}".format(key, mapping[key]) for key in sorted(mapping))


def _money_map(mapping):
    return ",".join(
        "{0}:{1}".format(key, _money(mapping[key])) for key in sorted(mapping)
    )


def _months(mapping):
    if not mapping:
        return "none"
    return ",".join(
        "{0}:trades={1}:net={2}".format(key, mapping[key]["trades"], _money(mapping[key]["net"]))
        for key in sorted(mapping)
    )
