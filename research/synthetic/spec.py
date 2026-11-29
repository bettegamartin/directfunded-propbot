"""Frozen invented assumptions for the synthetic prototype.

Every number in this module was chosen before any experiment result was
read. Nothing here is a listed contract, a provider rule, or a calibrated
market distribution. Do not retune these values to change a ranking.
"""

from __future__ import annotations

from datetime import date

from research.synthetic.types import AccountProfile, CostModel, Instrument

SCHEMA_SIMULATOR_VERSION = "synthetic-walker-2"
REPORT_ID = "synthetic-eval-v2"
CURRENCY = "USD"

PRIMARY_SYMBOL = "SYN-A"
SECOND_SYMBOL = "SYN-B"

# Tuesday so the first session is not a weekend. The date is a label.
SERIES_START = date(2024, 1, 2)
REPEAT_CALENDAR_DAYS = 180
CHRONO_CALENDAR_DAYS = 360
BARS_PER_SESSION = 6
HORIZONS = (30, 60, 90, 180)

# Original published run. CHRONO_SEED sits inside this range. That overlap is
# kept only so the corrected walker can be compared on the same paths. New
# development and evaluation ranges are disjoint from each other and from it.
BASELINE_REPEAT_SEEDS = tuple(range(20_261_128, 20_261_128 + 16))
BASELINE_CHRONO_SEED = 20_261_128
REPEAT_SEEDS = BASELINE_REPEAT_SEEDS
CHRONO_SEED = BASELINE_CHRONO_SEED
DEV_SEEDS = tuple(range(30_000_001, 30_000_033))
EVAL_SEEDS = tuple(range(40_000_001, 40_000_257))
EVAL_CHRONO_SEED = 39_000_001
# Published seeds above are development evidence only. v3 holdout uses a new range.
V3_DEV_SEEDS = tuple(range(50_000_001, 50_000_033))
V3_HOLDOUT_SEEDS = tuple(range(60_000_001, 60_000_257))
V3_POLICY_SEEDS = tuple(range(60_000_001, 60_000_065))
V4_HOLDOUT_SEEDS = tuple(range(80_000_001, 80_000_257))
V4_LADDER_SEEDS = tuple(range(81_000_001, 81_000_033))
V4_POLICY_SEEDS = tuple(range(82_000_001, 82_000_065))
# Session study. Disjoint from every published range above.
SESSION_DEV_SEEDS = tuple(range(83_000_001, 83_000_017))
SESSION_EVAL_SEEDS = tuple(range(84_000_001, 84_000_257))
SESSION_POLICY_SEEDS = tuple(range(85_000_001, 85_000_033))
# 13-bar RTH study. Disjoint from the coarse session seeds above.
RTH_DEV_SEEDS = tuple(range(86_000_001, 86_000_017))
RTH_EVAL_SEEDS = tuple(range(87_000_001, 87_000_257))
RTH_POLICY_SEEDS = tuple(range(88_000_001, 88_000_065))
RTH_SHADOW_SEEDS = tuple(range(89_000_001, 89_000_033))
# Cents book. Disjoint from the phase 8 RTH seeds.
BOOK_DEV_SEEDS = tuple(range(90_000_001, 90_000_017))
BOOK_EVAL_SEEDS = tuple(range(91_000_001, 91_000_129))
BOOK_SIZE_SEEDS = tuple(range(92_000_001, 92_000_065))
BOOK_POLICY_SEEDS = tuple(range(93_000_001, 93_000_065))
# Path-first study. Disjoint from the cents-book seeds.
PATH_DEV_SEEDS = tuple(range(94_000_001, 94_000_017))
PATH_EVAL_SEEDS = tuple(range(95_000_001, 95_000_129))
PATH_POLICY_SEEDS = tuple(range(96_000_001, 96_000_065))
CHRONO_STRIDE = 15
# Enter a fresh trend only when the completed lookback move is at least this
# many ticks. Chosen before any development result. Not a fitted threshold.
VOL_ENTRY_TICKS = 24

REGIME_SESSIONS = 10
MIXED_RHO = 0.6
NULL_RHO = 0.0
BASE_VOL_TICKS = 8
TREND_DRIFT_TICKS = 1
RANGE_PULL = 0.35
VOLATILE_SCALE = 2
GAP_TICKS = 8
VOLATILE_GAP_PROBABILITY = 0.15
ADVERSE_GAP_TICKS = 12
ADVERSE_VOL_SCALE = 2
ADVERSE_EXTRA_WICK = 18
ADVERSE_WICK_PROBABILITY = 0.35
INTRASESSION_GAP_PROBABILITY = {
    "trend": 0.0,
    "range": 0.0,
    "volatile": 0.10,
    "adverse": 0.25,
    "null": 0.0,
}

TREND_LOOKBACK = 20
BREAKOUT_LENGTH = 20
BREAKOUT_MAX_HOLD = 10
MEANREV_LOOKBACK = 20
MEANREV_MAX_HOLD = 10

SYN_A = Instrument(
    symbol=PRIMARY_SYMBOL,
    tick_size=1.0,
    tick_value=5,
    currency=CURRENCY,
    session_label="invented-weekday-6x60m",
    note=(
        "Invented instrument SYN-A. Tick size is one invented price unit and "
        "tick value is 5 invented currency units. This is not a listed future."
    ),
)
SYN_B = Instrument(
    symbol=SECOND_SYMBOL,
    tick_size=1.0,
    tick_value=5,
    currency=CURRENCY,
    session_label="invented-weekday-6x60m",
    note=(
        "Invented instrument SYN-B, used only as the diversification partner. "
        "It is not a listed future and is not a calibrated correlate of SYN-A."
    ),
)
INSTRUMENTS = {SYN_A.symbol: SYN_A, SYN_B.symbol: SYN_B}
START_TICKS = {PRIMARY_SYMBOL: 5_000, SECOND_SYMBOL: 4_000}

BASE_COST = CostModel(name="base", commission=2, slippage_ticks=1)
COST_MULTIPLIER = 2

ACCOUNT = AccountProfile(
    name="invented-single-account-v1",
    starting_equity=50_000,
    floor_mode="trailing",
    drawdown=2_000,
    lock_at_start=False,
    daily_loss_limit=750,
    qualifying_day_profit=150,
    qualifying_days_required=5,
    consistency_ratio=0.40,
    payout_buffer=250,
    min_withdrawal=100,
    min_days_before_first=14,
    min_days_between=14,
    trader_split_percent=80,
    activation_fee=100,
    stop_ticks=16,
    max_contracts_per_symbol=1,
    max_contracts_total=2,
    trail_mark="close",
    retained_cushion=16 * 5 * 2,
    risk_gate=False,
)

# Same invented rules, plus the stop-risk entry gate. Gap loss beyond the stop
# is still not reserved.
GATED_ACCOUNT = AccountProfile(
    name="invented-risk-gate-v2",
    starting_equity=ACCOUNT.starting_equity,
    floor_mode=ACCOUNT.floor_mode,
    drawdown=ACCOUNT.drawdown,
    lock_at_start=ACCOUNT.lock_at_start,
    daily_loss_limit=ACCOUNT.daily_loss_limit,
    qualifying_day_profit=ACCOUNT.qualifying_day_profit,
    qualifying_days_required=ACCOUNT.qualifying_days_required,
    consistency_ratio=ACCOUNT.consistency_ratio,
    payout_buffer=ACCOUNT.payout_buffer,
    min_withdrawal=ACCOUNT.min_withdrawal,
    min_days_before_first=ACCOUNT.min_days_before_first,
    min_days_between=ACCOUNT.min_days_between,
    trader_split_percent=ACCOUNT.trader_split_percent,
    activation_fee=ACCOUNT.activation_fee,
    stop_ticks=ACCOUNT.stop_ticks,
    max_contracts_per_symbol=ACCOUNT.max_contracts_per_symbol,
    max_contracts_total=ACCOUNT.max_contracts_total,
    trail_mark="close",
    retained_cushion=ACCOUNT.retained_cushion,
    risk_gate=True,
)

POLICY_ID = "synthetic-single-account-fee"
POLICY_SUMMARY = (
    "Invented profile: one activation fee is retained and the failed account "
    "is not replaced."
)
ASSUMPTIONS_BASE = "assumptions-base-v1"
ASSUMPTIONS_COST2X = "assumptions-cost2x-v1"
ASSUMPTIONS_TRADEIFY = "assumptions-tradeify-25k-v1"
ASSUMPTIONS_FUTUREIFY = "assumptions-futureify-25k-v1"
ASSUMPTIONS_SESSION = "assumptions-session-v1"
ASSUMPTIONS_RTH = "assumptions-rth-v1"
ASSUMPTIONS_BOOK = "assumptions-book-v1"
ASSUMPTIONS_BOOK_2X = "assumptions-book-cost2x-v1"
ASSUMPTIONS_TEXT = {
    ASSUMPTIONS_BASE: (
        "Corrected walker: commission and slippage are charged per contract. "
        "Trailing floor uses the close. Withdrawals leave a 160-unit reserve "
        "above the floor. A gap beyond the stop is not reserved. Means are per initial trial."
    ),
    ASSUMPTIONS_COST2X: (
        "Corrected walker with doubled per-contract commission and slippage. "
        "The activation fee stays 100. The 160-unit reserve and close-mark "
        "trailing floor are unchanged. Means are per initial trial."
    ),
    ASSUMPTIONS_TRADEIFY: (
        "Public Tradeify Lightning 25k pages retrieved 2026-11-28. End-of-day "
        "trail, no daily-loss limit, listed price 345 subtracted from simulated "
        "receipts. Unstated rules stay fail-closed. This is not a Tradeify bot."
    ),
    ASSUMPTIONS_FUTUREIFY: (
        "Public Futureify Direct 25k pages retrieved 2026-11-28. End-of-day "
        "trail, no daily-loss limit, listed price 395 subtracted from simulated "
        "receipts. A second payout cycle is not stated and is refused."
    ),
    ASSUMPTIONS_SESSION: (
        "Six 30-minute buckets stand in for an open, a first half-hour, a middle, "
        "and a last half-hour. SYN-A and SYN-B are invented. A null loss falsifies "
        "an unconditional edge. It is not required to be profitable."
    ),
    ASSUMPTIONS_RTH: (
        "Thirteen 30-minute buckets. The first and the last are each one half-hour. "
        "SYN-M is an invented micro-like unit, one currency unit per tick, not MES. "
        "A null loss is expected. Provider cash is a conditional model, not a payment."
    ),
    ASSUMPTIONS_BOOK: (
        "Every integer is one cent. One dollar is 100 cents. The schema code stays USD. "
        "SYN-M here is 125 cents per tick, an invented micro-like unit, not MES. "
        "A null loss is expected. Scaling does not create an edge."
    ),
    ASSUMPTIONS_BOOK_2X: (
        "Cents book with doubled commission and slippage. The activation fee stays "
        "10000 cents. Tick value stays 125 cents. A null loss is expected."
    ),
    "assumptions-book-wide-v1": (
        "Wide book. Tick value is 1250 cents, ten micro ticks. Commission is 500 cents "
        "per fill. Not a listed mini. The schema code USD is the cent unit."
    ),
}

def frozen_config() -> dict[str, object]:
    """JSON-ready copy of the assumptions. The run does not rewrite this."""

    return {
        "simulator_version": SCHEMA_SIMULATOR_VERSION,
        "generator": {
            "mixed_rho": MIXED_RHO,
            "null_rho": NULL_RHO,
            "base_vol_ticks": BASE_VOL_TICKS,
            "trend_drift_ticks": TREND_DRIFT_TICKS,
            "range_pull": RANGE_PULL,
            "volatile_scale": VOLATILE_SCALE,
            "gap_ticks": GAP_TICKS,
            "adverse_gap_ticks": ADVERSE_GAP_TICKS,
            "adverse_extra_wick": ADVERSE_EXTRA_WICK,
            "adverse_wick_probability": ADVERSE_WICK_PROBABILITY,
            "regime_sessions": REGIME_SESSIONS,
            "bars_per_session": BARS_PER_SESSION,
            "series_start": SERIES_START.isoformat(),
            "repeat_calendar_days": REPEAT_CALENDAR_DAYS,
            "chrono_calendar_days": CHRONO_CALENDAR_DAYS,
        },
        "strategies": {
            "trend_lookback": TREND_LOOKBACK,
            "breakout_length": BREAKOUT_LENGTH,
            "breakout_max_hold": BREAKOUT_MAX_HOLD,
            "meanrev_lookback": MEANREV_LOOKBACK,
            "meanrev_max_hold": MEANREV_MAX_HOLD,
            "vol_entry_ticks": VOL_ENTRY_TICKS,
            "gated_names": sorted(("trend-gated", "diversify-gated", "trend-vol", "diversify-vol")),
        },
        "account": {
            "name": ACCOUNT.name,
            "starting_equity": ACCOUNT.starting_equity,
            "floor_mode": ACCOUNT.floor_mode,
            "trail_mark": ACCOUNT.trail_mark,
            "drawdown": ACCOUNT.drawdown,
            "daily_loss_limit": ACCOUNT.daily_loss_limit,
            "retained_cushion": ACCOUNT.retained_cushion,
            "payout_buffer": ACCOUNT.payout_buffer,
            "activation_fee": ACCOUNT.activation_fee,
            "trader_split_percent": ACCOUNT.trader_split_percent,
            "stop_ticks": ACCOUNT.stop_ticks,
            "risk_gate": ACCOUNT.risk_gate,
            "gap_risk": "not reserved; a gap can lose more than stop_ticks",
        },
        "gated_account_risk_gate": GATED_ACCOUNT.risk_gate,
        "seeds": {
            "baseline_repeat": list(BASELINE_REPEAT_SEEDS),
            "baseline_chrono": BASELINE_CHRONO_SEED,
            "baseline_overlap": "BASELINE_CHRONO_SEED is inside BASELINE_REPEAT_SEEDS and is not reused for evaluation",
            "development": list(DEV_SEEDS),
            "evaluation": [EVAL_SEEDS[0], EVAL_SEEDS[-1], len(EVAL_SEEDS)],
            "evaluation_chrono": EVAL_CHRONO_SEED,
        },
    }
COHORT_REPEAT_MIXED = "cohort-repeat-mixed-v1"
COHORT_CHRONO_MIXED = "cohort-chrono-mixed-v1"
COHORT_REPEAT_ADVERSE = "cohort-repeat-adverse-v1"
COHORT_REPEAT_NULL = "cohort-repeat-null-v1"
DATASET_REPEAT_MIXED = "dataset-synth-mixed-repeat-v1"
DATASET_CHRONO_MIXED = "dataset-synth-mixed-chrono-v1"
DATASET_REPEAT_ADVERSE = "dataset-synth-adverse-repeat-v1"
DATASET_REPEAT_NULL = "dataset-synth-null-repeat-v1"
