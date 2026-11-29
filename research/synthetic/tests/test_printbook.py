"""The print ledger and the fine shadow use the same fills."""

from __future__ import annotations

import unittest
from datetime import date

from research.synthetic.pathgen import SYN_M, Tape, fine_result, generate_tape, to_usd
from research.synthetic.printbook import STOP_REFERENCE, load_prints, run_print_account
from research.synthetic.types import AccountProfile, Bar, Session, StrategyView


class PrintBookTests(unittest.TestCase):
    def test_gap_through_stop_fills_at_the_print(self) -> None:
        result = run_print_account(_gap_tape(), _Hold(), _loose(), stop_ticks=5, slippage=0, commission=0)
        # Enter 100, next bar opens 90. The stop at 95 is not a print.
        self.assertEqual(result["gross_cents"], (90 - 100) * 125)
        self.assertEqual(result["stop_reference"], STOP_REFERENCE)
        self.assertEqual(result["round_trips"], 1)

    def test_reversal_closes_before_the_new_risk(self) -> None:
        result = run_print_account(_gap_tape(), _Reverse(), _loose(), stop_ticks=5, slippage=0, commission=0)
        # Long closes at 90, short opens at 90 and flattens at 90.
        self.assertEqual(result["gross_cents"], (90 - 100) * 125)
        self.assertEqual(result["round_trips"], 2)

    def test_floor_touch_does_not_keep_the_recovery(self) -> None:
        profile = _loose()
        profile = AccountProfile(**{**profile.__dict__, "drawdown": 200, "starting_equity": 10_000})
        result = run_print_account(_dip_tape(), _Hold(), profile, stop_ticks=None, slippage=0, commission=0)
        self.assertEqual(result["failure_reason"], "floor")
        # The breach print is 98, not the recovered 100.
        self.assertEqual(result["gross_cents"], (98 - 100) * 125)

    def test_withdrawal_debits_gross_and_counts_the_receipt(self) -> None:
        result = run_print_account(_profit_tape(), _Hold(), _paying(), stop_ticks=None, slippage=0, commission=0)
        self.assertEqual(result["payout_count"], 1)
        self.assertEqual(result["gross_receipts_cents"], 1_000)
        self.assertEqual(result["cash_cents"], 10_000)

    def test_shadow_and_account_match_when_nothing_binds(self) -> None:
        tape = generate_tape("zero", 95_000_001, 6)
        shadow = fine_result(tape, _HoldAfterOpen(), stop_ticks=8, slippage=1, commission=50)
        wide = AccountProfile(**{**_loose().__dict__, "starting_equity": 1_000_000, "drawdown": 900_000})
        account = run_print_account(tape, _HoldAfterOpen(), wide, stop_ticks=8, slippage=1, commission=50)
        self.assertEqual(account["net_cents"], shadow["net_cents"])
        self.assertEqual(account["gross_cents"], shadow["gross_cents"])
        self.assertEqual(to_usd(int(account["net_cents"])), shadow["net_usd"])

    def test_replay_file_is_local_and_synthetic(self) -> None:
        tape = load_prints(_fixture())
        self.assertEqual(tape.prints[0][0][0], 100)
        self.assertGreater(len(tape.prints[0][0]), 1)


class _Hold:
    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        del view
        if history[SYN_M][-1].bar_index == 0:
            return {SYN_M: 1}
        return {SYN_M: 1}


class _Reverse:
    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        del view
        if history[SYN_M][-1].bar_index == 0:
            return {SYN_M: 1}
        return {SYN_M: -1}


class _HoldAfterOpen:
    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        del view
        if history[SYN_M]:
            return {SYN_M: 1}
        return {}


def _loose() -> AccountProfile:
    return AccountProfile(
        "hand-loose",
        10_000,
        "static",
        9_000,
        False,
        0,
        10_000,
        99,
        1.0,
        0,
        1,
        0,
        0,
        80,
        0,
        5,
        1,
        1,
        retained_cushion=1,
        risk_gate=False,
        daily_loss_enabled=False,
    )


def _paying() -> AccountProfile:
    return AccountProfile(
        "hand-pay",
        10_000,
        "static",
        9_000,
        False,
        0,
        1,
        1,
        1.0,
        0,
        1,
        0,
        0,
        80,
        0,
        50,
        1,
        1,
        retained_cushion=1,
        risk_gate=False,
        daily_loss_enabled=False,
    )


def _gap_tape() -> Tape:
    first = (100, 100, 100, 100)
    second = (100, 100, 100, 100)
    third = (90, 90, 90, 90)
    return _tape((first, second, third))


def _dip_tape() -> Tape:
    first = (100, 100, 100, 100)
    second = (100, 98, 100, 100)
    return _tape((first, second))


def _profit_tape() -> Tape:
    first = (100, 100, 100, 100)
    second = (100, 105, 108, 110)
    return _tape((first, second))


def _tape(bars: tuple[tuple[int, ...], ...]) -> Tape:
    built = []
    for index, prices in enumerate(bars):
        bar = Bar(SYN_M, date(2024, 1, 2), 0, index, prices[0], max(prices), min(prices), prices[-1])
        bar.check()
        built.append(bar)
    session = Session(date(2024, 1, 2), 0, {SYN_M: tuple(built)})
    return Tape((session,), (bars,), ((),), 0)


def _fixture():
    from pathlib import Path

    return Path("research/synthetic/fixtures/synthetic_prints.fixture")


if __name__ == "__main__":
    unittest.main()
