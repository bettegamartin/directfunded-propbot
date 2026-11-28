"""Local bar-file contract. The rows are synthetic text, not a market file."""

from __future__ import annotations

import unittest
from datetime import date, datetime, timezone
from decimal import Decimal

from research.synthetic.account import run_trial
from research.synthetic.adapter import ContractSpec, SessionWindow, load_bars
from research.synthetic.policy import provider_profile, tradeify_spec
from research.synthetic.spec import PRIMARY_SYMBOL
from research.synthetic.tests.support import make_cost
from research.synthetic.types import StrategyView

HEADER = (
    "timestamp,timestamp_kind,symbol,open,high,low,close,tick_size,tick_value,"
    "contract_id,session_id,interval_seconds,timezone,source,retrieved_on"
)
AS_OF = datetime.fromisoformat("2024-01-02T16:00:00-05:00")


def _window(
    session_id: str,
    session_date: date,
    start: datetime,
    end: datetime,
    interval: int = 300,
    kind: str = "regular",
    timestamp_kind: str = "end",
) -> SessionWindow:
    return SessionWindow(session_id, session_date, start, end, interval, timestamp_kind, kind)


def _contract(symbol: str, contract: str, tick: str = "0.5", value: int = 5, roll: datetime | None = None) -> ContractSpec:
    return ContractSpec(symbol, contract, Decimal(tick), value, roll)


def _row(
    symbol: str,
    stamp: str,
    session: str,
    close: str = "100.5",
    tick: str = "0.5",
    value: str = "5",
    contract: str | None = None,
    interval: str = "300",
    kind: str = "end",
    open_: str = "100",
    high: str = "101",
    low: str = "99",
) -> str:
    contract = contract or f"SYN-{symbol}-202403"
    return (
        f"{stamp},{kind},{symbol},{open_},{high},{low},{close},{tick},{value},{contract},"
        f"{session},{interval},America/New_York,synthetic-fixture,2026-11-28"
    )


def _load(text: str, calendar: tuple[SessionWindow, ...], contracts: tuple[ContractSpec, ...], as_of: datetime = AS_OF):
    return load_bars("\n".join([HEADER, *text.splitlines()]), as_of, calendar, contracts)


class _Long:
    name = "long"

    def targets(self, history: object, view: StrategyView) -> dict[str, int]:
        del history, view
        return {PRIMARY_SYMBOL: 1}


class AdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.window = _window(
            "RTH-2024-01-02",
            date(2024, 1, 2),
            datetime.fromisoformat("2024-01-02T19:25:00+00:00"),
            datetime.fromisoformat("2024-01-02T19:35:00+00:00"),
        )
        self.contracts = (
            _contract("A", "SYN-A-202403"),
            _contract("B", "SYN-B-202403"),
        )

    def test_valid_file_converts_ticks_and_keeps_metadata(self) -> None:
        text = "\n".join(
            [
                _row("A", "2024-01-02T14:30:00-05:00", "RTH-2024-01-02"),
                _row("B", "2024-01-02T14:30:00-05:00", "RTH-2024-01-02", close="100"),
                _row("A", "2024-01-02T14:35:00-05:00", "RTH-2024-01-02"),
                _row("B", "2024-01-02T14:35:00-05:00", "RTH-2024-01-02", close="100"),
            ]
        )
        loaded = _load(text, (self.window,), self.contracts)
        self.assertEqual(loaded.provenance["rows_kept"], 4)
        self.assertEqual(loaded.sessions[0].bars["A"][0].close_ticks, 201)
        self.assertEqual(loaded.sessions[0].bars["B"][0].close_ticks, 200)
        self.assertEqual(loaded.instruments[0].tick_value, 5)
        self.assertEqual(loaded.segments[0].contract_id, "SYN-A-202403")
        self.assertFalse(loaded.provenance["stitched"])

    def test_equal_counts_with_offset_timestamps_are_rejected(self) -> None:
        window = _window(
            "RTH-2024-01-02",
            date(2024, 1, 2),
            datetime.fromisoformat("2024-01-02T19:29:00+00:00"),
            datetime.fromisoformat("2024-01-02T19:36:00+00:00"),
            interval=60,
        )
        text = "\n".join(
            [
                _row("A", "2024-01-02T14:30:00-05:00", "RTH-2024-01-02", interval="60"),
                _row("A", "2024-01-02T14:35:00-05:00", "RTH-2024-01-02", interval="60"),
                _row("B", "2024-01-02T14:31:00-05:00", "RTH-2024-01-02", interval="60", close="100"),
                _row("B", "2024-01-02T14:36:00-05:00", "RTH-2024-01-02", interval="60", close="100"),
            ]
        )
        with self.assertRaisesRegex(ValueError, "not aligned"):
            _load(text, (window,), self.contracts)

    def test_duplicate_backward_and_missing_bars_are_rejected(self) -> None:
        duplicate = "\n".join(
            [
                _row("A", "2024-01-02T14:30:00-05:00", "RTH-2024-01-02"),
                _row("A", "2024-01-02T14:30:00-05:00", "RTH-2024-01-02"),
            ]
        )
        backward = "\n".join(
            [
                _row("A", "2024-01-02T14:35:00-05:00", "RTH-2024-01-02"),
                _row("A", "2024-01-02T14:30:00-05:00", "RTH-2024-01-02"),
            ]
        )
        interior = _window(
            "RTH-2024-01-02",
            date(2024, 1, 2),
            datetime.fromisoformat("2024-01-02T19:25:00+00:00"),
            datetime.fromisoformat("2024-01-02T19:40:00+00:00"),
        )
        missing_interior = "\n".join(
            [
                _row("A", "2024-01-02T14:30:00-05:00", "RTH-2024-01-02"),
                _row("A", "2024-01-02T14:40:00-05:00", "RTH-2024-01-02"),
            ]
        )
        later = _window(
            "RTH-2024-01-03",
            date(2024, 1, 3),
            datetime.fromisoformat("2024-01-03T19:25:00+00:00"),
            datetime.fromisoformat("2024-01-03T19:35:00+00:00"),
        )
        missing_session = "\n".join(
            [
                _row("A", "2024-01-03T14:30:00-05:00", "RTH-2024-01-03"),
                _row("A", "2024-01-03T14:35:00-05:00", "RTH-2024-01-03"),
            ]
        )
        with self.assertRaisesRegex(ValueError, "duplicate"):
            _load(duplicate, (self.window,), (_contract("A", "SYN-A-202403"),))
        with self.assertRaisesRegex(ValueError, "disorder"):
            _load(backward, (self.window,), (_contract("A", "SYN-A-202403"),))
        with self.assertRaisesRegex(ValueError, "interior"):
            _load(missing_interior, (interior,), (_contract("A", "SYN-A-202403"),), datetime.fromisoformat("2024-01-02T16:00:00-05:00"))
        with self.assertRaisesRegex(ValueError, "missing session"):
            _load(
                missing_session,
                (self.window, later),
                (_contract("A", "SYN-A-202403"),),
                datetime.fromisoformat("2024-01-03T16:00:00-05:00"),
            )

    def test_a_partial_session_is_not_given_an_invented_close(self) -> None:
        window = _window(
            "RTH-2024-01-02",
            date(2024, 1, 2),
            datetime.fromisoformat("2024-01-02T19:25:00+00:00"),
            datetime.fromisoformat("2024-01-02T19:40:00+00:00"),
        )
        text = "\n".join(
            [
                _row("A", "2024-01-02T14:30:00-05:00", "RTH-2024-01-02"),
                _row("A", "2024-01-02T14:35:00-05:00", "RTH-2024-01-02"),
            ]
        )
        with self.assertRaisesRegex(ValueError, "no completed session"):
            _load(text, (window,), (_contract("A", "SYN-A-202403"),), datetime.fromisoformat("2024-01-02T14:36:00-05:00"))

    def test_bad_ticks_dst_holiday_and_early_close(self) -> None:
        with self.assertRaisesRegex(ValueError, "tick size"):
            _load(
                _row("A", "2024-01-02T14:30:00-05:00", "RTH-2024-01-02", tick="0.25"),
                (self.window,),
                (_contract("A", "SYN-A-202403"),),
            )
        with self.assertRaisesRegex(ValueError, "not finite"):
            _load(
                _row("A", "2024-01-02T14:30:00-05:00", "RTH-2024-01-02", close="NaN"),
                (self.window,),
                (_contract("A", "SYN-A-202403"),),
            )
        dst = _window(
            "DST-2024-03-10",
            date(2024, 3, 10),
            datetime.fromisoformat("2024-03-10T07:25:00+00:00"),
            datetime.fromisoformat("2024-03-10T07:30:00+00:00"),
        )
        with self.assertRaisesRegex(ValueError, "offset"):
            _load(
                _row("A", "2024-03-10T03:30:00-05:00", "DST-2024-03-10"),
                (dst,),
                (_contract("A", "SYN-A-202403"),),
                datetime.fromisoformat("2024-03-10T12:00:00-04:00"),
            )
        holiday = _window(
            "HOL-2024-01-01",
            date(2024, 1, 1),
            datetime.fromisoformat("2024-01-01T14:30:00+00:00"),
            datetime.fromisoformat("2024-01-01T15:00:00+00:00"),
            kind="holiday",
        )
        with self.assertRaisesRegex(ValueError, "holiday"):
            _load(
                _row("A", "2024-01-01T10:00:00-05:00", "HOL-2024-01-01"),
                (holiday,),
                (_contract("A", "SYN-A-202403"),),
                datetime.fromisoformat("2024-01-01T16:00:00-05:00"),
            )
        early = _window(
            "EARLY-2024-01-02",
            date(2024, 1, 2),
            datetime.fromisoformat("2024-01-02T17:55:00+00:00"),
            datetime.fromisoformat("2024-01-02T18:00:00+00:00"),
            kind="early_close",
        )
        with self.assertRaisesRegex(ValueError, "outside"):
            _load(
                _row("A", "2024-01-02T13:05:00-05:00", "EARLY-2024-01-02"),
                (early,),
                (_contract("A", "SYN-A-202403"),),
            )

    def test_overnight_session_uses_the_session_id_not_the_bar_date(self) -> None:
        window = _window(
            "ON-2024-01-03",
            date(2024, 1, 3),
            datetime.fromisoformat("2024-01-02T23:00:00+00:00"),
            datetime.fromisoformat("2024-01-03T01:00:00+00:00"),
            interval=3600,
            kind="overnight",
        )
        text = "\n".join(
            [
                _row("A", "2024-01-02T19:00:00-05:00", "ON-2024-01-03", interval="3600", tick="1", open_="100", high="101", low="99", close="100"),
                _row("A", "2024-01-02T20:00:00-05:00", "ON-2024-01-03", interval="3600", tick="1", open_="100", high="101", low="99", close="101"),
            ]
        )
        loaded = _load(
            text,
            (window,),
            (_contract("A", "SYN-A-202403", tick="1"),),
            datetime.fromisoformat("2024-01-03T12:00:00-05:00"),
        )
        self.assertEqual(len(loaded.sessions), 1)
        self.assertEqual(loaded.sessions[0].session_date, date(2024, 1, 3))
        self.assertEqual(loaded.sessions[0].bars["A"][0].session_date, date(2024, 1, 3))

    def test_rollover_is_not_stitched_into_profit(self) -> None:
        first = _window(
            "H-2024-01-02",
            date(2024, 1, 2),
            datetime.fromisoformat("2024-01-02T19:25:00+00:00"),
            datetime.fromisoformat("2024-01-02T19:35:00+00:00"),
        )
        second = _window(
            "M-2024-01-02",
            date(2024, 1, 2),
            datetime.fromisoformat("2024-01-02T19:35:00+00:00"),
            datetime.fromisoformat("2024-01-02T19:45:00+00:00"),
        )
        boundary = datetime.fromisoformat("2024-01-02T19:35:00+00:00")
        contracts = (
            _contract(PRIMARY_SYMBOL, "SYN-A-H", tick="1", roll=boundary),
            _contract(PRIMARY_SYMBOL, "SYN-A-M", tick="1"),
        )
        text = "\n".join(
            [
                _row(PRIMARY_SYMBOL, "2024-01-02T14:30:00-05:00", "H-2024-01-02", contract="SYN-A-H", tick="1", open_="100", high="110", low="100", close="110"),
                _row(PRIMARY_SYMBOL, "2024-01-02T14:35:00-05:00", "H-2024-01-02", contract="SYN-A-H", tick="1", open_="110", high="120", low="110", close="120"),
                _row(PRIMARY_SYMBOL, "2024-01-02T14:40:00-05:00", "M-2024-01-02", contract="SYN-A-M", tick="1", open_="40", high="45", low="40", close="45"),
                _row(PRIMARY_SYMBOL, "2024-01-02T14:45:00-05:00", "M-2024-01-02", contract="SYN-A-M", tick="1", open_="45", high="50", low="45", close="50"),
            ]
        )
        loaded = _load(text, (first, second), contracts)
        with self.assertRaisesRegex(ValueError, "not one price series"):
            _ = loaded.sessions
        self.assertEqual(len(loaded.segments), 2)
        first_pnl = _pnl(loaded.segments[0].sessions, loaded.instruments[0])
        second_pnl = _pnl(loaded.segments[1].sessions, loaded.instruments[1])
        self.assertEqual(first_pnl, 20 * 5)
        self.assertEqual(second_pnl, 10 * 5)
        overlap = "\n".join(
            [
                _row(PRIMARY_SYMBOL, "2024-01-02T14:30:00-05:00", "H-2024-01-02", contract="SYN-A-H", tick="1", open_="100", high="110", low="100", close="110"),
                _row(PRIMARY_SYMBOL, "2024-01-02T14:35:00-05:00", "H-2024-01-02", contract="SYN-A-H", tick="1", open_="110", high="120", low="110", close="120"),
                _row(PRIMARY_SYMBOL, "2024-01-02T14:35:00-05:00", "H-2024-01-02", contract="SYN-A-M", tick="1", open_="40", high="40", low="40", close="40"),
                _row(PRIMARY_SYMBOL, "2024-01-02T14:40:00-05:00", "M-2024-01-02", contract="SYN-A-M", tick="1", open_="40", high="45", low="40", close="45"),
                _row(PRIMARY_SYMBOL, "2024-01-02T14:45:00-05:00", "M-2024-01-02", contract="SYN-A-M", tick="1", open_="45", high="50", low="45", close="50"),
            ]
        )
        with self.assertRaisesRegex(ValueError, "unsupported roll"):
            _load(overlap, (first, second), contracts)

    def test_adapter_walks_into_a_hand_calculated_policy_state(self) -> None:
        window = _window(
            "RTH-2024-01-02",
            date(2024, 1, 2),
            datetime.fromisoformat("2024-01-02T19:25:00+00:00"),
            datetime.fromisoformat("2024-01-02T19:35:00+00:00"),
        )
        text = "\n".join(
            [
                _row(PRIMARY_SYMBOL, "2024-01-02T14:30:00-05:00", "RTH-2024-01-02", contract="SYN-A-H", tick="1", open_="100", high="110", low="100", close="110"),
                _row(PRIMARY_SYMBOL, "2024-01-02T14:35:00-05:00", "RTH-2024-01-02", contract="SYN-A-H", tick="1", open_="110", high="120", low="110", close="120"),
            ]
        )
        loaded = _load(text, (window,), (_contract(PRIMARY_SYMBOL, "SYN-A-H", tick="1"),))
        result = run_trial(
            loaded.sessions,
            {item.symbol: item for item in loaded.instruments},
            make_cost(),
            provider_profile(tradeify_spec(), stop_ticks=100_000),
            _Long(),
            horizons=(),
        )
        self.assertEqual(result.price_pnl, 100)
        self.assertEqual(result.terminal.payout_count, 0)
        self.assertEqual(result.terminal.net_cash, -345)
        self.assertEqual(result.terminal.cushion, 1_000)
        self.assertIsNone(result.failure_reason)


def _pnl(sessions, instrument) -> int:
    result = run_trial(
        sessions,
        {instrument.symbol: instrument},
        make_cost(),
        provider_profile(tradeify_spec(), stop_ticks=100_000),
        _Long(),
        horizons=(),
    )
    return result.price_pnl


if __name__ == "__main__":
    unittest.main()
