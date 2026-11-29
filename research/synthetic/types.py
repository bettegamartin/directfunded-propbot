"""Shared types for the offline synthetic prototype.

A future approved adapter can build ``Session`` values from local data.
This module does not read files, accounts, or market feeds.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Mapping, Protocol, Sequence


@dataclass(frozen=True)
class Instrument:
    """Invented instrument metadata. Not a listed contract."""

    symbol: str
    tick_size: float
    tick_value: int
    currency: str
    session_label: str
    note: str


@dataclass(frozen=True)
class Bar:
    """One completed bar on an integer tick grid."""

    symbol: str
    session_date: date
    session_index: int
    bar_index: int
    open_ticks: int
    high_ticks: int
    low_ticks: int
    close_ticks: int

    def check(self) -> None:
        if min(self.open_ticks, self.high_ticks, self.low_ticks, self.close_ticks) < 1:
            raise ValueError(f"non-positive tick on {self.symbol} {self.session_date}")
        if self.high_ticks < max(self.open_ticks, self.close_ticks):
            raise ValueError(f"high below open/close on {self.symbol} {self.session_date}")
        if self.low_ticks > min(self.open_ticks, self.close_ticks):
            raise ValueError(f"low above open/close on {self.symbol} {self.session_date}")


@dataclass(frozen=True)
class Session:
    """One invented weekday session. Bars are aligned across symbols."""

    session_date: date
    session_index: int
    bars: Mapping[str, tuple[Bar, ...]]


@dataclass(frozen=True)
class CostModel:
    """Per-fill commission and adverse slippage, in invented units."""

    name: str
    commission: int
    slippage_ticks: int

    def scaled(self, multiplier: int, name: str) -> CostModel:
        if multiplier < 1:
            raise ValueError("cost multiplier must be positive")
        return CostModel(
            name=name,
            commission=self.commission * multiplier,
            slippage_ticks=self.slippage_ticks * multiplier,
        )


@dataclass(frozen=True)
class AccountProfile:
    """Invented single-account profile. Not a provider rulebook.

    ``floor_mode`` is ``static`` or ``trailing``. A trailing floor ratchets
    with the close-equity peak and does not fall when equity or a withdrawal
    falls. ``lock_at_start`` stops that ratchet at the starting balance.
    The activation fee is external cash. It is not deducted from equity.
    No replacement account is opened after failure.

    ``trail_mark`` ``close`` ratchets the trailing floor from close equity only.
    ``intraday`` may ratchet from the favorable extreme only after that bar's
    adverse extreme has been tested against the prior floor. A gap through the
    stop is not limited to ``stop_ticks``. ``retained_cushion`` is the currency
    that a withdrawal must leave above the floor. ``risk_gate`` refuses an
    added contract whose modeled stop risk does not fit in the remaining cushion.
    """

    name: str
    starting_equity: int
    floor_mode: str
    drawdown: int
    lock_at_start: bool
    daily_loss_limit: int
    qualifying_day_profit: int
    qualifying_days_required: int
    consistency_ratio: float
    payout_buffer: int
    min_withdrawal: int
    min_days_before_first: int
    min_days_between: int
    trader_split_percent: int
    activation_fee: int
    stop_ticks: int
    max_contracts_per_symbol: int
    max_contracts_total: int
    trail_mark: str = "close"
    retained_cushion: int = 1
    risk_gate: bool = False
    policy_id: str = ""
    daily_loss_enabled: bool = True
    intrabar_stop: bool = True

    def __post_init__(self) -> None:
        if self.floor_mode not in {"static", "trailing"}:
            raise ValueError("floor_mode must be static or trailing")
        if self.trail_mark not in {"close", "intraday"}:
            raise ValueError("trail_mark must be close or intraday")
        if not 0 <= self.trader_split_percent <= 100:
            raise ValueError("trader split percent must be from 0 to 100")
        if self.drawdown < 0 or self.starting_equity <= self.drawdown:
            raise ValueError("drawdown must leave a positive static floor")
        if self.retained_cushion < 1:
            raise ValueError("retained_cushion must leave at least one currency unit above the floor")
        if self.stop_ticks < 0 or self.daily_loss_limit < 0:
            raise ValueError("stop and daily loss cannot be negative")
        if self.max_contracts_per_symbol < 0 or self.max_contracts_total < 0:
            raise ValueError("contract caps cannot be negative")
        if not 0 <= self.consistency_ratio <= 1:
            raise ValueError("consistency ratio must be from 0 to 1")
        if not isinstance(self.risk_gate, bool):
            raise ValueError("risk_gate must be a boolean")
        if not isinstance(self.intrabar_stop, bool):
            raise ValueError("intrabar_stop must be a boolean")


@dataclass(frozen=True)
class StrategyView:
    """Position state the signal may read. It has no future bars."""

    quantity: Mapping[str, int]
    bars_open: Mapping[str, int]


class Strategy(Protocol):
    """Completed-bar signal. Returned quantities are desired positions."""

    name: str

    def targets(
        self,
        history: Mapping[str, Sequence[Bar]],
        view: StrategyView,
    ) -> dict[str, int]:
        """Desired contracts after ``history``. Execution is the caller's job."""


@dataclass(frozen=True)
class Snapshot:
    """Account state at a calendar horizon or at the end of a slice."""

    failed_before_payout: bool
    failed_after_payout: bool
    payout_count: int
    first_payout_day: int | None
    gross_payout: int
    net_cash: int
    variable_cost: int
    cushion: int

    @property
    def paid(self) -> bool:
        return self.payout_count > 0

    @property
    def surviving(self) -> bool:
        return not self.failed_before_payout and not self.paid


@dataclass(frozen=True)
class TrialResult:
    trial_id: str
    snapshots: Mapping[int, Snapshot]
    terminal: Snapshot
    fills: int
    round_trips: int
    bars_in_market: int
    failure_reason: str | None
    contracts: int = 0
    max_gross_contracts: int = 0
    start_session: int = 0
    session_pnls: tuple[int, ...] = ()
    price_pnl: int = 0
    gross_trade_pnl: int = 0
    commission_paid: int = 0
    gate_refusals: int = 0
    flat_sessions: int = 0
    entry_requests: int = 0
    entry_blocks: int = 0
    blocks_after_trade: int = 0
    terminal_capacity: int = 0
    horizon_activity: dict[int, dict[str, int]] | None = None
    payout_denied: int = 0
    idle_warnings: int = 0
