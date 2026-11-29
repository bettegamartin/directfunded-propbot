"""Minute research rules. No history request is made from these tests."""

from __future__ import annotations

import unittest
from datetime import date, datetime, timedelta

from research.synthetic.minute_book import (
    NEW_YORK,
    MinuteBar,
    RTH_OPEN,
    contract_for,
    in_rth,
    prepare_sessions,
    run_research,
    session_close,
    stop_fill,
)
from research.synthetic.templates.qc_free_research import AUTHORIZE_FREE_HISTORY, run_cell


class MinuteTests(unittest.TestCase):
    def test_authorization_defaults_off(self) -> None:
        self.assertFalse(AUTHORIZE_FREE_HISTORY)
        book = _FakeBook()
        report = run_cell(authorize=False, book=book)
        self.assertEqual(book.calls, [])
        self.assertFalse(report["history_requested"])
        self.assertEqual(report["payout"], "not_applied")
        self.assertEqual(report["bars_exported"], 0)
        self.assertEqual(report["primary"], "trend-break")
        self.assertGreater(report["holdout_sessions"], 0)
        self.assertLess(report["scored_sessions"], 12)

    def test_authorized_fake_book_is_minute_mes_only(self) -> None:
        book = _FakeBook()
        report = run_cell(authorize=True, book=book)
        self.assertEqual(book.calls[0], ("add_future", "MES", "minute"))
        self.assertEqual(book.calls[1][0], "history")
        self.assertFalse(report["release_holdout"])

    def test_ambiguous_stop_uses_the_printed_extreme(self) -> None:
        self.assertEqual(stop_fill(4999.0, 4997.5, 4999.5, 1, 4998.0), 4997.5)
        self.assertEqual(stop_fill(4990.0, 4989.0, 4991.0, 1, 4998.0), 4990.0)
        self.assertIsNone(stop_fill(5000.0, 4998.25, 5001.0, 1, 4998.0))

    def test_dst_and_roll_are_known_before_the_session(self) -> None:
        before = datetime(2024, 3, 8, 14, 30, tzinfo=NEW_YORK)
        after = datetime(2024, 3, 11, 13, 30, tzinfo=NEW_YORK)
        self.assertTrue(in_rth(before, date(2024, 3, 8)))
        self.assertTrue(in_rth(after, date(2024, 3, 11)))
        self.assertEqual(before.astimezone(NEW_YORK).utcoffset(), timedelta(hours=-5))
        self.assertEqual(after.astimezone(NEW_YORK).utcoffset(), timedelta(hours=-4))
        self.assertEqual(contract_for(date(2024, 3, 1)), "MESH24")
        self.assertEqual(contract_for(date(2024, 3, 8)), "MESM24")
        self.assertEqual(session_close(date(2024, 11, 29)), __import__("datetime").time(13, 0))

    def test_missing_minute_is_not_filled_forward(self) -> None:
        bars = list(_day(date(2024, 1, 16)))
        del bars[10]
        kept, rejected = prepare_sessions(tuple(bars))
        self.assertEqual(kept, {})
        self.assertTrue(rejected)

    def test_holdout_stays_unscored(self) -> None:
        minutes = []
        for month in range(1, 13):
            minutes.extend(_day(date(2024, month, 16)))
        hidden = run_research(tuple(minutes), release_holdout=False)
        opened = run_research(tuple(minutes), release_holdout=True)
        self.assertEqual(hidden["scored_sessions"], 9)
        self.assertEqual(opened["scored_sessions"], 12)
        self.assertNotIn("open", str(hidden["rows"]))


class _FakeBook:
    minute_resolution = "minute"

    def __init__(self) -> None:
        self.calls = []

    def add_future(self, ticker: str, resolution: str) -> None:
        self.calls.append(("add_future", ticker, resolution))

    def history(self, symbol: str, resolution: str):
        self.calls.append(("history", symbol, resolution))
        from research.synthetic.templates.qc_free_research import synthetic_minutes

        return synthetic_minutes()


def _day(session: date) -> tuple[MinuteBar, ...]:
    moment = datetime.combine(session, RTH_OPEN, NEW_YORK) + timedelta(minutes=1)
    close = datetime.combine(session, session_close(session), NEW_YORK)
    contract = contract_for(session)
    bars = []
    while moment <= close:
        bars.append(MinuteBar(contract, moment, 5000.0, 5000.25, 4999.75, 5000.0))
        moment += timedelta(minutes=1)
    return tuple(bars)


if __name__ == "__main__":
    unittest.main()
