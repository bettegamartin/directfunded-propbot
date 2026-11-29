"""Bar builders for synthetic walker tests."""

from __future__ import annotations

from datetime import date, timedelta

from research.synthetic.types import AccountProfile, Bar, CostModel, Session


def make_profile(**overrides: object) -> AccountProfile:
    values: dict[str, object] = {
        "name": "test-profile",
        "starting_equity": 10_000,
        "floor_mode": "static",
        "drawdown": 2_000,
        "lock_at_start": False,
        "daily_loss_limit": 100_000,
        "qualifying_day_profit": 100,
        "qualifying_days_required": 1,
        "consistency_ratio": 1.0,
        "payout_buffer": 100,
        "min_withdrawal": 50,
        "min_days_before_first": 1,
        "min_days_between": 1,
        "trader_split_percent": 80,
        "activation_fee": 100,
        "stop_ticks": 100_000,
        "max_contracts_per_symbol": 1,
        "max_contracts_total": 2,
    }
    values.update(overrides)
    return AccountProfile(**values)  # type: ignore[arg-type]


def make_cost(commission: int = 0, slippage_ticks: int = 0) -> CostModel:
    return CostModel("test-cost", commission, slippage_ticks)


def make_sessions(
    symbol: str,
    rows_by_day: list[list[tuple[int, int, int, int]]],
    start: date = date(2024, 1, 2),
    second_symbol: str | None = None,
    second_rows: list[list[tuple[int, int, int, int]]] | None = None,
) -> tuple[Session, ...]:
    sessions = []
    for index, rows in enumerate(rows_by_day):
        day = start + timedelta(days=index)
        bars = {
            symbol: tuple(
                Bar(symbol, day, index, bar_index, *ohlc)
                for bar_index, ohlc in enumerate(rows)
            )
        }
        if second_symbol is not None:
            extra = second_rows[index] if second_rows is not None else rows
            bars[second_symbol] = tuple(
                Bar(second_symbol, day, index, bar_index, *ohlc)
                for bar_index, ohlc in enumerate(extra)
            )
        for series in bars.values():
            for item in series:
                item.check()
        sessions.append(Session(day, index, bars))
    return tuple(sessions)
