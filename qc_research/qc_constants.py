"""Shared constants for the readable Research project.

Importing this module does not construct QuantBook and does not request history.
The values match the Phase 18 cell.
"""
from datetime import date, time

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
    date(2025, 12, 25),
    date(2026, 1, 1),
    date(2026, 1, 19),
    date(2026, 2, 16),
    date(2026, 4, 3),
    date(2026, 5, 25),
    date(2026, 6, 19),
    date(2026, 7, 3),
}
EARLY_CLOSE = {
    date(2024, 11, 29): time(13, 0),
    date(2024, 12, 24): time(13, 0),
    date(2025, 12, 24): time(13, 0),
}
