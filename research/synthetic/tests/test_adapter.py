"""Local bar-file contract. The rows are synthetic text, not a market file."""

from __future__ import annotations

import unittest
from datetime import datetime

from research.synthetic.adapter import load_bars

HEADER = "timestamp,symbol,open,high,low,close,tick_size,contract_id,roll_date,timezone,source,retrieved_on"
AS_OF = datetime.fromisoformat("2024-01-02T16:00:00-05:00")


def _row(symbol: str, stamp: str, close: str = "100.5", roll: str = "2024-03-15") -> str:
    return (
        f"{stamp},{symbol},100,101,99,{close},0.5,SYN-{symbol}-202403,{roll},"
        "America/New_York,synthetic-fixture,2026-11-28"
    )


class AdapterTests(unittest.TestCase):
    def test_valid_file_converts_ticks_and_keeps_only_completed_bars(self) -> None:
        text = "\n".join(
            [
                HEADER,
                _row("A", "2024-01-02T14:30:00-05:00"),
                _row("B", "2024-01-02T14:30:00-05:00", close="100"),
                _row("A", "2024-01-02T14:35:00-05:00"),
                _row("B", "2024-01-02T14:35:00-05:00", close="100"),
                _row("A", "2024-01-02T16:05:00-05:00"),
                _row("B", "2024-01-02T16:05:00-05:00", close="100"),
            ]
        )
        loaded = load_bars(text, AS_OF)
        self.assertEqual(loaded.provenance["rows_kept"], 4)
        self.assertEqual(loaded.provenance["dropped_after_as_of"], 2)
        self.assertEqual(len(loaded.sessions), 1)
        self.assertEqual(loaded.sessions[0].bars["A"][0].close_ticks, 201)
        self.assertEqual(loaded.sessions[0].bars["B"][0].close_ticks, 200)
        self.assertEqual(loaded.provenance["source"], "synthetic-fixture")

    def test_malformed_rows_are_rejected(self) -> None:
        cases = [
            _row("A", "2024-01-02T14:30:00"),
            _row("A", "2024-01-02T14:30:00+00:00"),
            _row("A", "2024-01-02T14:30:00-05:00", close="100.25"),
            _row("A", "2024-01-02T14:30:00-05:00", roll="2024-01-02"),
            _row("A", "2024-01-02T14:30:00-05:00").replace("synthetic-fixture", "https://example.test/bars"),
        ]
        for row in cases:
            with self.subTest(row=row):
                with self.assertRaises(ValueError):
                    load_bars("\n".join([HEADER, row, _row("B", row.split(",")[0])]), AS_OF)

    def test_a_one_sided_session_is_a_gap(self) -> None:
        text = "\n".join(
            [
                HEADER,
                _row("A", "2024-01-02T14:30:00-05:00"),
                _row("B", "2024-01-02T14:30:00-05:00", close="100"),
                _row("A", "2024-01-02T14:35:00-05:00"),
            ]
        )
        with self.assertRaises(ValueError):
            load_bars(text, AS_OF)


if __name__ == "__main__":
    unittest.main()
