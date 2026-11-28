"""Hand-calculated provider-profile cases. Prices are scripted."""

from __future__ import annotations

import unittest
from datetime import date

from research.synthetic.account import run_trial
from research.synthetic.policy import acceptance_lines, futureify_spec, source_catalog, spec_for, tradeify_spec
from research.synthetic.policy import futureify_conditional_spec, provider_profile
from research.synthetic.spec import PRIMARY_SYMBOL, SYN_A
from research.synthetic.tests.support import make_cost, make_profile, make_sessions
from research.synthetic.types import Bar, Session, StrategyView


class _Long:
    name = "long"

    def targets(self, history: object, view: StrategyView) -> dict[str, int]:
        del history, view
        return {PRIMARY_SYMBOL: 1}


class _Flat:
    name = "flat"

    def targets(self, history: object, view: StrategyView) -> dict[str, int]:
        del history, view
        return {PRIMARY_SYMBOL: 0}


class PolicyTests(unittest.TestCase):
    def test_catalog_keeps_unstated_rules_out_of_the_verified_subset(self) -> None:
        catalog = source_catalog()
        statuses = [
            rule["status"]
            for page in catalog["pages"]
            for rule in page["rules"]
        ]
        self.assertIn("unknown", " ".join(acceptance_lines()).lower())
        self.assertIn("NO-GO", " ".join(acceptance_lines()))
        self.assertIn("not_stated", statuses)
        self.assertIn("fail_closed", statuses)
        self.assertIn("unevaluable", statuses)
        self.assertEqual(futureify_spec().subsequent, "blocked")
        self.assertNotEqual(spec_for("futureify-direct-25k").policy_id, futureify_conditional_spec().policy_id)

    def test_tradeify_three_requests_debit_gross_and_leave_the_locked_floor(self) -> None:
        deltas = (60, 60, 60, 60, 60, 0, 50, 50, 50, 50, 0, 50, 50, 50, 50, 0)
        result = self._walk(tradeify_spec().policy_id, deltas)
        self.assertIsNone(result.failure_reason)
        self.assertEqual(result.terminal.payout_count, 3)
        self.assertEqual(result.terminal.gross_payout, 3000)
        self.assertEqual(result.terminal.net_cash, 2700 - 345)
        self.assertEqual(result.payout_denied, 0)
        self.assertEqual(result.terminal.cushion, 400)

    def test_exact_consistency_passes_and_a_larger_day_does_not(self) -> None:
        paid = self._walk(tradeify_spec().policy_id, (60, 60, 60, 60, 60, 0))
        blocked = self._walk(tradeify_spec().policy_id, (160, 40, 40, 40, 40))
        self.assertEqual(paid.terminal.payout_count, 1)
        self.assertEqual(paid.terminal.net_cash, 900 - 345)
        self.assertEqual(blocked.terminal.payout_count, 0)
        self.assertEqual(blocked.terminal.net_cash, -345)

    def test_tradeify_goal_ignores_commission_and_futureify_cash_does_not(self) -> None:
        deltas = (60, 60, 60, 60, 60, 0)
        tradeify = self._walk(tradeify_spec().policy_id, deltas, commission=2)
        futureify = self._walk(futureify_spec().policy_id, deltas, commission=2)
        self.assertEqual(tradeify.terminal.payout_count, 1)
        self.assertEqual(futureify.terminal.payout_count, 0)

    def test_pending_loss_denies_without_a_debit(self) -> None:
        result = self._walk(tradeify_spec().policy_id, (60, 60, 60, 60, 60, -40))
        self.assertIsNone(result.failure_reason)
        self.assertEqual(result.terminal.payout_count, 0)
        self.assertEqual(result.payout_denied, 1)
        self.assertEqual(result.price_pnl, 1300)

    def test_pending_floor_touch_denies_and_fails(self) -> None:
        result = self._walk(tradeify_spec().policy_id, (60, 60, 60, 60, 60, -280))
        self.assertEqual(result.failure_reason, "floor")
        self.assertEqual(result.terminal.payout_count, 0)
        self.assertEqual(result.payout_denied, 1)

    def test_intraday_touch_fails_and_a_smaller_dip_does_not(self) -> None:
        touched = self._bars(tradeify_spec().policy_id, [[(5000, 5100, 4800, 5100)]])
        held = self._bars(tradeify_spec().policy_id, [[(5000, 5100, 4920, 5100)]])
        self.assertEqual(touched.failure_reason, "floor")
        self.assertIsNone(held.failure_reason)
        self.assertEqual(held.terminal.payout_count, 0)

    def test_eod_floor_does_not_rise_until_the_session_ends(self) -> None:
        rows = [[(5000, 5400, 5000, 5400), (5400, 5400, 5000, 5400)]]
        eod = self._bars(tradeify_spec().policy_id, rows)
        invented = run_trial(
            make_sessions(PRIMARY_SYMBOL, rows),
            {PRIMARY_SYMBOL: SYN_A},
            make_cost(),
            make_profile(
                starting_equity=25_000,
                floor_mode="trailing",
                drawdown=1_000,
                daily_loss_limit=100_000,
                stop_ticks=100_000,
                trail_mark="close",
                qualifying_days_required=99,
            ),
            _Long(),
            horizons=(),
        )
        self.assertIsNone(eod.failure_reason)
        self.assertEqual(invented.failure_reason, "floor")

    def test_futureify_first_payout_locks_at_the_start_and_blocks_a_second(self) -> None:
        first = self._walk(futureify_spec().policy_id, (60, 60, 60, 60, 60, 0))
        later = self._walk(futureify_spec().policy_id, (60, 60, 60, 60, 60, 0, 60, 60, 0))
        conditional = self._walk(
            futureify_conditional_spec().policy_id,
            (60, 60, 60, 60, 60, 0, 60, 60, 0),
        )
        self.assertEqual(first.terminal.payout_count, 1)
        self.assertEqual(first.terminal.gross_payout, 1000)
        self.assertEqual(first.terminal.net_cash, 900 - 395)
        self.assertEqual(first.terminal.cushion, 500)
        self.assertEqual(later.terminal.payout_count, 1)
        self.assertEqual(conditional.terminal.payout_count, 2)

    def test_futureify_closes_after_21_calendar_days_and_tradeify_only_warns(self) -> None:
        closed = self._gap(futureify_spec().policy_id, date(2024, 1, 23))
        still_open = self._gap(futureify_spec().policy_id, date(2024, 1, 22))
        warned = self._gap(futureify_spec().policy_id, date(2024, 1, 16))
        quiet = self._gap(futureify_spec().policy_id, date(2024, 1, 15))
        traded_too_late = self._gap(futureify_spec().policy_id, date(2024, 1, 23), trade=True)
        tradeify_quiet = self._gap(tradeify_spec().policy_id, date(2024, 1, 8))
        tradeify = self._gap(tradeify_spec().policy_id, date(2024, 1, 9))
        self.assertEqual(closed.failure_reason, "inactivity")
        self.assertEqual(traded_too_late.failure_reason, "inactivity")
        self.assertIsNone(still_open.failure_reason)
        self.assertGreaterEqual(still_open.idle_warnings, 1)
        self.assertIsNone(warned.failure_reason)
        self.assertGreaterEqual(warned.idle_warnings, 1)
        self.assertEqual(quiet.idle_warnings, 0)
        self.assertEqual(tradeify_quiet.idle_warnings, 0)
        self.assertIsNone(tradeify.failure_reason)
        self.assertGreaterEqual(tradeify.idle_warnings, 1)

    def test_lock_does_not_lower_a_higher_floor(self) -> None:
        from types import SimpleNamespace

        from research.synthetic.policy import _lock, settle_session

        book = SimpleNamespace(floor=26_000, floor_locked=False)
        _lock(book, tradeify_spec())
        self.assertEqual(book.floor, 26_000)
        self.assertTrue(book.floor_locked)
        settling = SimpleNamespace(
            price_pnl=2_000,
            day_price_pnl=2_000,
            cash=27_000,
            day_start_equity=27_000,
            cycle_best=0,
            floor=26_000,
            floor_locked=False,
            pending_gross=0,
            pending_on=None,
            payouts=[],
            gross_withdrawn=0,
            cycle_price=0,
            cycle_cash_basis=25_000,
            payout_denied=0,
            failed=False,
            failure_reason=None,
        )
        settle_session(
            settling,
            provider_profile(tradeify_spec(), stop_ticks=100_000),
            date(2024, 1, 2),
            date(2024, 1, 2),
            lambda *_args: None,
        )
        self.assertEqual(settling.floor, 26_000)

    def test_approval_day_does_not_open_the_next_request(self) -> None:
        tradeify = self._walk(tradeify_spec().policy_id, (60, 60, 60, 60, 60, 60, 0))
        futureify = self._walk(futureify_conditional_spec().policy_id, (240,) + (60,) * 12 + (0, 0))
        self.assertEqual(tradeify.terminal.payout_count, 1)
        self.assertEqual(futureify.terminal.payout_count, 1)

    def test_five_receipts_are_not_a_repeat_flag(self) -> None:
        deltas = (60, 60, 60, 60, 60, 0) + (50, 50, 50, 50, 0) * 4
        result = self._walk(tradeify_spec().policy_id, deltas)
        self.assertEqual(result.terminal.payout_count, 5)
        self.assertEqual(result.terminal.gross_payout, 5_000)
        self.assertEqual(result.terminal.net_cash, 5 * 900 - 345)
        self.assertGreaterEqual(result.terminal.payout_count, 2)
        self.assertNotEqual(result.terminal.payout_count, 2)
        self.assertEqual(result.terminal.cushion, 400)

    def _walk(self, policy_id: str, deltas: tuple[int, ...], commission: int = 0):
        price = 5000
        rows = []
        for delta in deltas:
            close = price + delta
            rows.append([(price, max(price, close), min(price, close), close)])
            price = close
        return self._bars(policy_id, rows, commission)

    def _bars(self, policy_id: str, rows: list, commission: int = 0):
        return run_trial(
            make_sessions(PRIMARY_SYMBOL, rows),
            {PRIMARY_SYMBOL: SYN_A},
            make_cost(commission=commission),
            provider_profile(spec_for(policy_id), stop_ticks=100_000),
            _Long(),
            horizons=(),
        )

    def _gap(self, policy_id: str, second: date, trade: bool = False):
        sessions = []
        for index, day in enumerate((date(2024, 1, 2), second)):
            bar = Bar(PRIMARY_SYMBOL, day, index, 0, 5000, 5000, 5000, 5000)
            bar.check()
            sessions.append(Session(day, index, {PRIMARY_SYMBOL: (bar,)}))
        return run_trial(
            tuple(sessions),
            {PRIMARY_SYMBOL: SYN_A},
            make_cost(),
            provider_profile(spec_for(policy_id), stop_ticks=100_000),
            _Long() if trade else _Flat(),
            horizons=(),
        )


if __name__ == "__main__":
    unittest.main()
