"""Frozen hypotheses for a later tape. Not a qualified strategy.

The names below are ready to test on a real session file. They are not
profitable candidates. A negative synthetic net per trade is a reason to
measure the market, not a reason to stop the research and not a reason to
buy an account.
"""

from __future__ import annotations

from research.synthetic.pathgen import (
    COMMISSION_CENTS,
    MICRO_TICK_CENTS,
    research_rules,
)
from research.synthetic.printbook import STOP_REFERENCE

# One trailing year of minute bars, in order. About 250 sessions.
# Six months to inspect the frozen sign, three months to check, three months untouched.
SPLIT = ("months_1_to_6_inspect", "months_7_to_9_check", "months_10_to_12_untouched")

SHORTLIST = {
    "qualified_trading_candidates": [],
    "ready_to_test": [
        {
            "name": "trend-break",
            "role": "primary",
            "why": "Lowest weak-world net loss among the frozen rules, and a positive result when the opening bar is faded. That contrast is the question, not a fitted edge.",
        },
        {
            "name": "late-m30",
            "role": "primary",
            "why": "The published first-half-hour versus last-half-hour hypothesis. The synthetic weak effect did not survive costs.",
        },
        {
            "name": "orb-hold",
            "role": "comparison",
            "why": "Opening-range comparison. Kept so the primary rules are not judged alone.",
        },
    ],
    "secondary_diagnostic": {
        "name": "gap-hold",
        "warning": "Earlier positive null results came from filling a stop at a price the path did not trade. Do not treat a gap fade as clean until the fill is a print.",
    },
    "session": {
        "window": "13 bars of 30 minutes, decision at the last print of the bar, fill on a later print",
        "clock": "provisional invented regular session, not a verified exchange calendar",
        "roll": "provisional: two segments, the price jump is not profit, no stitch",
        "symbol": "one liquid future, not chosen here and not SYN-M",
    },
    "costs": {
        "commission_cents_per_fill": COMMISSION_CENTS,
        "slippage_ticks": 1,
        "tick_cents": MICRO_TICK_CENTS,
        "status": "provisional invented micro-like unit, not a brokerage card and not MES",
        "stop_reference": STOP_REFERENCE,
    },
    "free_data": {
        "source": "QuantConnect free tier minute history, one trailing year, not downloaded",
        "split": list(SPLIT),
        "holdout": "the last three months stay unread until the sign and the check are frozen",
        "multiplicity": "three primary names. One is declared before the untouched months are scored.",
        "minimum_sample": "about 250 sessions is small. A wide interval is a no-go, not a soft pass.",
        "activity": "report trades per week. Do not force a trade to meet a count.",
    },
    "decision": {
        "no_go": "Untouched-month net per trade is negative, or its interval covers a loss larger than one round trip.",
        "continue": "Only a longer authorized sample, or the predeclared second symbol. Not an account purchase.",
        "not_a_purchase_signal": True,
    },
    "forward_fallback": (
        "If no minute file is authorized, the same replay can be pointed at a later local print file "
        "the user supplies. This repository will not download it and will not open a paper order."
    ),
    "authorization_needed_later": (
        "A local file with its own calendar, tick value, and roll cut, or a QuantConnect research login "
        "the user starts. Neither is available in this run."
    ),
    "prints_are_not_a_quote": (
        "Six prints in a bar are not a bid and an ask. The Tradeify 10-second hold cannot be measured. "
        "Futureify's contract cap and second payout are unknown."
    ),
}


def frozen_names() -> tuple[str, ...]:
    names = tuple(item["name"] for item in SHORTLIST["ready_to_test"])
    known = {rule.name for rule in research_rules()}
    missing = [name for name in names if name not in known]
    if missing:
        raise RuntimeError(f"shortlist names are not in the frozen rules: {missing}")
    return names
