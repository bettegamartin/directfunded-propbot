"""Locked plan for symbols that are not the MES pilot.

Nothing here requests history or changes a decision. The equity cash-close
hypothesis is not treated as evidence for gold or crude oil.
"""

from __future__ import annotations

PRIMARY = ("MES", "trend-break")
RULES = ("trend-break", "late-m30", "orb-hold")

# Six symbols times three frozen rules. These are exploratory and correlated.
# The selection stays locked. September through November 2026 stay unread.
EXPLORATORY_COMBINATIONS = 18

SYMBOLS = {
    "MES": {
        "family": "equity-index",
        "market": "CME",
        "tick": 0.25,
        "dollars_per_point": 5.0,
        "tick_dollars": 1.25,
        "cycle": "quarterly",
        "codes": ("Z25", "H26", "M26", "U26"),
        "session": "cash 09:30-16:00 America/New_York",
        "role": "confirmatory primary",
    },
    "MNQ": {
        "family": "equity-index",
        "market": "CME",
        "tick": 0.25,
        "dollars_per_point": 2.0,
        "tick_dollars": 0.50,
        "cycle": "quarterly",
        "codes": ("Z25", "H26", "M26", "U26"),
        "session": "cash 09:30-16:00 America/New_York",
        "role": "predeclared comparison",
    },
    "M2K": {
        "family": "equity-index",
        "market": "CME",
        "tick": 0.10,
        "dollars_per_point": 5.0,
        "tick_dollars": 0.50,
        "cycle": "quarterly",
        "codes": ("Z25", "H26", "M26", "U26"),
        "session": "cash 09:30-16:00 America/New_York",
        "role": "not requested",
    },
    "MYM": {
        "family": "equity-index",
        "market": "CBOT",
        "tick": 1.0,
        "dollars_per_point": 0.50,
        "tick_dollars": 0.50,
        "cycle": "quarterly",
        "codes": ("Z25", "H26", "M26", "U26"),
        "session": "cash 09:30-16:00 America/New_York",
        "role": "not requested",
    },
    "MGC": {
        "family": "metal",
        "market": "COMEX",
        "tick": 0.10,
        "dollars_per_point": 10.0,
        "tick_dollars": 1.0,
        "cycle": "not the equity quarterlies",
        "codes": (),
        "session": "not the equity cash close",
        "role": "needs its own preregistered hypothesis",
    },
    "MCL": {
        "family": "energy",
        "market": "NYMEX",
        "tick": 0.01,
        "dollars_per_point": 100.0,
        "tick_dollars": 1.0,
        "cycle": "monthly",
        "codes": (),
        "session": "not the equity cash close",
        "role": "needs its own preregistered hypothesis",
    },
}


def plan() -> dict[str, object]:
    return {
        "primary": PRIMARY,
        "rules": RULES,
        "combinations": len(SYMBOLS) * len(RULES),
        "holdout": "2026-09-01 through 2026-11-28 is not requested",
        "symbols": SYMBOLS,
        "note": (
            "MES trend-break is the only confirmatory name. The other 17 "
            "looks are exploratory and correlated. Gold and crude do not "
            "inherit the equity cash-close claim. No request is made here."
        ),
    }
