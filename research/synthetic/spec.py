"""Frozen invented assumptions for the synthetic prototype.

Every number in this module was chosen before any experiment result was
read. Nothing here is a listed contract, a provider rule, or a calibrated
market distribution. Do not retune these values to change a ranking.
"""

from __future__ import annotations

from datetime import date

from research.synthetic.types import AccountProfile, CostModel, Instrument

SCHEMA_SIMULATOR_VERSION = "synthetic-walker-1"
REPORT_ID = "synthetic-prototype-v1"
CURRENCY = "USD"

PRIMARY_SYMBOL = "SYN-A"
SECOND_SYMBOL = "SYN-B"

# Tuesday so the first session is not a weekend. The date is a label.
SERIES_START = date(2024, 1, 2)
REPEAT_CALENDAR_DAYS = 180
CHRONO_CALENDAR_DAYS = 360
BARS_PER_SESSION = 6
HORIZONS = (30, 60, 90, 180)

# Sixteen independent paths. The ids are seeds, not accounts.
REPEAT_SEEDS = tuple(range(20_261_128, 20_261_128 + 16))
CHRONO_SEED = 20_261_128
CHRONO_STRIDE = 15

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
)

POLICY_ID = "synthetic-single-account-fee"
POLICY_SUMMARY = (
    "Invented profile: one activation fee is retained and the failed account "
    "is not replaced."
)
ASSUMPTIONS_BASE = "assumptions-base-v1"
ASSUMPTIONS_COST2X = "assumptions-cost2x-v1"
ASSUMPTIONS_TEXT = {
    ASSUMPTIONS_BASE: (
        "Invented base cost: 2 currency units of commission and 1 tick of "
        "adverse slippage per fill. Fixed activation fee is 100 per trial. "
        "Costs below are means per initial trial."
    ),
    ASSUMPTIONS_COST2X: (
        "Invented stress: commission and adverse slippage are doubled. The "
        "activation fee stays 100. Costs below are means per initial trial."
    ),
}

COHORT_REPEAT_MIXED = "cohort-repeat-mixed-v1"
COHORT_CHRONO_MIXED = "cohort-chrono-mixed-v1"
COHORT_REPEAT_ADVERSE = "cohort-repeat-adverse-v1"
COHORT_REPEAT_NULL = "cohort-repeat-null-v1"
DATASET_REPEAT_MIXED = "dataset-synth-mixed-repeat-v1"
DATASET_CHRONO_MIXED = "dataset-synth-mixed-chrono-v1"
DATASET_REPEAT_ADVERSE = "dataset-synth-adverse-repeat-v1"
DATASET_REPEAT_NULL = "dataset-synth-null-repeat-v1"
