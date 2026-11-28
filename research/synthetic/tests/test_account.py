"""Account-rule tests. Prices and rules in these tests are scripted."""

from __future__ import annotations

import unittest
from dataclasses import replace

from research.synthetic.account import payout_gross, run_trial
from research.synthetic.spec import ACCOUNT, BASE_COST, PRIMARY_SYMBOL, SECOND_SYMBOL, SYN_A, SYN_B
from research.synthetic.tests.support import make_cost, make_profile, make_sessions
from research.synthetic.types import StrategyView


class _Fixed:
    def __init__(self, targets: dict[str, int]) -> None:
        self.name = "fixed"
        self._targets = targets

    def targets(self, history: object, view: StrategyView) -> dict[str, int]:
        del history, view
        return dict(self._targets)


class _Lengths:
    def __init__(self) -> None:
        self.name = "lengths"
        self.seen: list[int] = []

    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        del view
        self.seen.append(len(history[PRIMARY_SYMBOL]))
        return {PRIMARY_SYMBOL: 0}


class AccountTests(unittest.TestCase):
    def test_exact_floor_breach_and_a_tick_inside_survives(self) -> None:
        profile = make_profile(floor_mode="static", drawdown=2_000, daily_loss_limit=100_000)
        instruments = {PRIMARY_SYMBOL: SYN_A}
        breach = make_sessions(PRIMARY_SYMBOL, [[(1000, 1000, 600, 1000)]])
        inside = make_sessions(PRIMARY_SYMBOL, [[(1000, 1000, 601, 1000)]])
        failed = run_trial(
            breach, instruments, make_cost(), profile, _Fixed({PRIMARY_SYMBOL: 1}), horizons=()
        )
        survived = run_trial(
            inside, instruments, make_cost(), profile, _Fixed({PRIMARY_SYMBOL: 1}), horizons=()
        )
        self.assertTrue(failed.terminal.failed_before_payout)
        self.assertEqual(failed.failure_reason, "floor")
        self.assertEqual(failed.terminal.cushion, 0)
        self.assertFalse(survived.terminal.failed_before_payout)
        self.assertEqual(survived.terminal.cushion, 10_000 - (10_000 - 2_000))

    def test_intraday_adverse_mark_ignores_a_later_recovery(self) -> None:
        profile = make_profile()
        instruments = {PRIMARY_SYMBOL: SYN_A}
        sessions = make_sessions(PRIMARY_SYMBOL, [[(1000, 1000, 600, 1000)]])
        result = run_trial(
            sessions, instruments, make_cost(), profile, _Fixed({PRIMARY_SYMBOL: 1}), horizons=()
        )
        self.assertTrue(result.terminal.failed_before_payout)
        self.assertEqual(result.terminal.net_cash, -profile.activation_fee)

    def test_daily_loss_limit_fails_on_an_exact_touch(self) -> None:
        profile = make_profile(drawdown=9_000, daily_loss_limit=500)
        instruments = {PRIMARY_SYMBOL: SYN_A}
        exact = make_sessions(PRIMARY_SYMBOL, [[(1000, 1000, 900, 1000)]])
        shy = make_sessions(PRIMARY_SYMBOL, [[(1000, 1000, 901, 1000)]])
        failed = run_trial(
            exact, instruments, make_cost(), profile, _Fixed({PRIMARY_SYMBOL: 1}), horizons=()
        )
        survived = run_trial(
            shy, instruments, make_cost(), profile, _Fixed({PRIMARY_SYMBOL: 1}), horizons=()
        )
        self.assertEqual(failed.failure_reason, "daily_loss")
        self.assertIsNone(survived.failure_reason)

    def test_consistency_and_buffer_block_before_the_split_is_applied(self) -> None:
        blocked = payout_gross(
            equity=11_000,
            starting=10_000,
            floor=8_000,
            gross_withdrawn=0,
            best_day=1_000,
            qualifying_days=5,
            day_index=20,
            days_since_payout=None,
            profile=make_profile(consistency_ratio=0.4, qualifying_days_required=5),
        )
        allowed = payout_gross(
            equity=12_500,
            starting=10_000,
            floor=8_000,
            gross_withdrawn=0,
            best_day=1_000,
            qualifying_days=5,
            day_index=20,
            days_since_payout=None,
            profile=make_profile(consistency_ratio=0.4, qualifying_days_required=5),
        )
        tight_floor = payout_gross(
            equity=10_050,
            starting=10_000,
            floor=10_040,
            gross_withdrawn=0,
            best_day=50,
            qualifying_days=1,
            day_index=20,
            days_since_payout=None,
            profile=make_profile(payout_buffer=0, min_withdrawal=20, consistency_ratio=1.0),
        )
        self.assertEqual(blocked, 0)
        self.assertEqual(allowed, 12_500 - 10_000 - 100)
        self.assertEqual(tight_floor, 0)

    def test_payout_timing_split_and_a_second_withdrawal(self) -> None:
        profile = make_profile(min_days_before_first=1, min_days_between=1)
        instruments = {PRIMARY_SYMBOL: SYN_A}
        early = make_sessions(PRIMARY_SYMBOL, [[(100, 200, 100, 200)]])
        too_soon = run_trial(
            early,
            instruments,
            make_cost(),
            replace(profile, min_days_before_first=5),
            _Fixed({PRIMARY_SYMBOL: 1}),
            horizons=(),
        )
        paid = run_trial(
            make_sessions(
                PRIMARY_SYMBOL,
                [[(100, 200, 100, 200)], [(200, 300, 200, 300)]],
            ),
            instruments,
            make_cost(),
            profile,
            _Fixed({PRIMARY_SYMBOL: 1}),
            horizons=(),
        )
        self.assertEqual(too_soon.terminal.payout_count, 0)
        self.assertEqual(too_soon.terminal.net_cash, -100)
        self.assertEqual(paid.terminal.payout_count, 2)
        self.assertEqual(paid.terminal.first_payout_day, 1)
        self.assertEqual(paid.terminal.gross_payout, 900)
        self.assertEqual(paid.terminal.net_cash, 720 - 100)

    def test_trailing_floor_fails_where_the_static_floor_survives(self) -> None:
        instruments = {PRIMARY_SYMBOL: SYN_A}
        sessions = make_sessions(
            PRIMARY_SYMBOL,
            [[(100, 200, 100, 200)], [(200, 200, 110, 110)]],
        )
        common = dict(qualifying_days_required=99, drawdown=400, daily_loss_limit=100_000)
        trailing = run_trial(
            sessions,
            instruments,
            make_cost(),
            make_profile(floor_mode="trailing", **common),
            _Fixed({PRIMARY_SYMBOL: 1}),
            horizons=(),
        )
        static = run_trial(
            sessions,
            instruments,
            make_cost(),
            make_profile(floor_mode="static", **common),
            _Fixed({PRIMARY_SYMBOL: 1}),
            horizons=(),
        )
        self.assertEqual(trailing.failure_reason, "floor")
        self.assertIsNone(static.failure_reason)

    def test_failure_after_payout_does_not_open_a_replacement(self) -> None:
        profile = make_profile(
            floor_mode="trailing",
            drawdown=500,
            qualifying_days_required=1,
            min_days_before_first=1,
            payout_buffer=100,
        )
        instruments = {PRIMARY_SYMBOL: SYN_A}
        sessions = make_sessions(
            PRIMARY_SYMBOL,
            [
                [(100, 200, 100, 200)],
                [(200, 200, 180, 180)],
                [(180, 5_000, 180, 5_000)],
            ],
        )
        result = run_trial(
            sessions, instruments, make_cost(), profile, _Fixed({PRIMARY_SYMBOL: 1}), horizons=()
        )
        self.assertEqual(result.terminal.payout_count, 1)
        self.assertTrue(result.terminal.failed_after_payout)
        self.assertFalse(result.terminal.failed_before_payout)
        self.assertEqual(result.fills, 4)
        self.assertEqual(result.terminal.net_cash, 320 - 100)
        self.assertNotEqual(result.terminal.cushion, profile.starting_equity)

    def test_two_symbols_share_one_floor_and_the_cap_drops_the_extra(self) -> None:
        profile = make_profile(max_contracts_per_symbol=1, max_contracts_total=2)
        instruments = {PRIMARY_SYMBOL: SYN_A, SECOND_SYMBOL: SYN_B}
        sessions = make_sessions(
            PRIMARY_SYMBOL,
            [[(1000, 1000, 600, 1000)]],
            second_symbol=SECOND_SYMBOL,
            second_rows=[[(1000, 2_000, 1000, 2_000)]],
        )
        result = run_trial(
            sessions,
            instruments,
            make_cost(),
            profile,
            _Fixed({PRIMARY_SYMBOL: 1, SECOND_SYMBOL: 1}),
            horizons=(),
        )
        self.assertTrue(result.terminal.failed_before_payout)
        self.assertEqual(result.round_trips, 2)
        capped = run_trial(
            sessions,
            instruments,
            make_cost(),
            replace(profile, max_contracts_total=1),
            _Fixed({PRIMARY_SYMBOL: 5, SECOND_SYMBOL: 5}),
            horizons=(),
        )
        self.assertEqual(capped.round_trips, 1)

    def test_session_flatten_reenters_next_session_and_a_gap_fills_at_the_open(self) -> None:
        instruments = {PRIMARY_SYMBOL: SYN_A}
        flat = make_sessions(
            PRIMARY_SYMBOL,
            [[(100, 100, 100, 100)], [(100, 100, 100, 100)]],
        )
        flattened = run_trial(
            flat,
            instruments,
            make_cost(),
            make_profile(),
            _Fixed({PRIMARY_SYMBOL: 1}),
            horizons=(),
        )
        self.assertEqual(flattened.fills, 4)
        self.assertEqual(flattened.round_trips, 2)
        gapped = make_sessions(
            PRIMARY_SYMBOL,
            [[(100, 100, 100, 100), (70, 70, 70, 70)]],
        )
        stopped = run_trial(
            gapped,
            instruments,
            make_cost(),
            make_profile(stop_ticks=16),
            _Fixed({PRIMARY_SYMBOL: 1}),
            horizons=(),
        )
        self.assertEqual(stopped.terminal.cushion, 10_000 - 150 - (10_000 - 2_000))

    def test_doubled_costs_worsen_the_same_path_and_no_trade_pays_only_the_fee(self) -> None:
        instruments = {PRIMARY_SYMBOL: SYN_A}
        sessions = make_sessions(PRIMARY_SYMBOL, [[(100, 100, 100, 100)]])
        base = run_trial(
            sessions,
            instruments,
            make_cost(2, 1),
            make_profile(),
            _Fixed({PRIMARY_SYMBOL: 1}),
            horizons=(),
        )
        doubled = run_trial(
            sessions,
            instruments,
            make_cost(4, 2),
            make_profile(),
            _Fixed({PRIMARY_SYMBOL: 1}),
            horizons=(),
        )
        quiet = run_trial(
            sessions, instruments, BASE_COST, ACCOUNT, _Fixed({}), horizons=()
        )
        self.assertEqual(base.terminal.variable_cost, 14)
        self.assertEqual(doubled.terminal.variable_cost, 28)
        self.assertEqual(base.terminal.cushion - doubled.terminal.cushion, 14)
        self.assertEqual(base.terminal.net_cash, doubled.terminal.net_cash)
        self.assertEqual(quiet.fills, 0)
        self.assertEqual(quiet.terminal.net_cash, -ACCOUNT.activation_fee)
        self.assertEqual(quiet.terminal.cushion, ACCOUNT.drawdown)
        self.assertTrue(quiet.terminal.surviving)

    def test_signals_see_only_bars_that_have_already_closed(self) -> None:
        recorder = _Lengths()
        sessions = make_sessions(
            PRIMARY_SYMBOL,
            [[(10, 11, 10, 11), (11, 12, 11, 12)], [(12, 13, 12, 13)]],
        )
        run_trial(
            sessions,
            {PRIMARY_SYMBOL: SYN_A},
            make_cost(),
            make_profile(),
            recorder,
            horizons=(),
        )
        self.assertEqual(recorder.seen, [0, 1, 2, 3])

    def test_stop_fill_that_leaves_zero_exposure_still_breaches(self) -> None:
        profile = make_profile(drawdown=1_000, stop_ticks=200, daily_loss_limit=100_000)
        result = run_trial(
            make_sessions(PRIMARY_SYMBOL, [[(1000, 1000, 800, 1000)]]),
            {PRIMARY_SYMBOL: SYN_A},
            make_cost(),
            profile,
            _Fixed({PRIMARY_SYMBOL: 1}),
            horizons=(),
        )
        self.assertEqual(result.failure_reason, "floor")
        self.assertEqual(result.round_trips, 1)
        self.assertEqual(result.terminal.cushion, 0)

    def test_session_flatten_cost_is_checked_before_payout(self) -> None:
        profile = make_profile(drawdown=100, daily_loss_limit=100_000, qualifying_days_required=99)
        result = run_trial(
            make_sessions(PRIMARY_SYMBOL, [[(100, 100, 100, 100)]]),
            {PRIMARY_SYMBOL: SYN_A},
            make_cost(commission=50),
            profile,
            _Fixed({PRIMARY_SYMBOL: 1}),
            horizons=(),
        )
        self.assertEqual(result.failure_reason, "floor")
        self.assertEqual(result.terminal.payout_count, 0)

    def test_concurrent_adverse_marks_are_combined(self) -> None:
        profile = make_profile(drawdown=1_000, daily_loss_limit=100_000)
        both = run_trial(
            make_sessions(
                PRIMARY_SYMBOL,
                [[(1000, 1000, 880, 1000)]],
                second_symbol=SECOND_SYMBOL,
                second_rows=[[(1000, 1000, 880, 1000)]],
            ),
            {PRIMARY_SYMBOL: SYN_A, SECOND_SYMBOL: SYN_B},
            make_cost(),
            profile,
            _Fixed({PRIMARY_SYMBOL: 1, SECOND_SYMBOL: 1}),
            horizons=(),
        )
        one = run_trial(
            make_sessions(PRIMARY_SYMBOL, [[(1000, 1000, 880, 1000)]]),
            {PRIMARY_SYMBOL: SYN_A},
            make_cost(),
            profile,
            _Fixed({PRIMARY_SYMBOL: 1}),
            horizons=(),
        )
        self.assertEqual(both.failure_reason, "floor")
        self.assertIsNone(one.failure_reason)

    def test_transfer_closes_before_it_opens_and_never_exceeds_the_cap(self) -> None:
        class _Switch:
            name = "switch"

            def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
                del view
                if len(history[PRIMARY_SYMBOL]) < 1:
                    return {PRIMARY_SYMBOL: 1}
                return {SECOND_SYMBOL: 1}

        profile = make_profile(max_contracts_per_symbol=1, max_contracts_total=1)
        result = run_trial(
            make_sessions(
                PRIMARY_SYMBOL,
                [[(100, 100, 100, 100), (100, 100, 100, 100)]],
                second_symbol=SECOND_SYMBOL,
                second_rows=[[(100, 100, 100, 100), (100, 100, 100, 100)]],
            ),
            {PRIMARY_SYMBOL: SYN_A, SECOND_SYMBOL: SYN_B},
            make_cost(),
            profile,
            _Switch(),
            horizons=(),
        )
        self.assertEqual(result.max_gross_contracts, 1)
        self.assertEqual(result.round_trips, 2)

    def test_commission_scales_with_contracts(self) -> None:
        profile = make_profile(max_contracts_per_symbol=2, max_contracts_total=2)
        result = run_trial(
            make_sessions(PRIMARY_SYMBOL, [[(100, 100, 100, 100)]]),
            {PRIMARY_SYMBOL: SYN_A},
            make_cost(commission=3),
            profile,
            _Fixed({PRIMARY_SYMBOL: 2}),
            horizons=(),
        )
        self.assertEqual(result.contracts, 4)
        self.assertEqual(result.terminal.variable_cost, 12)
        self.assertEqual(result.terminal.cushion, 2_000 - 12)

    def test_payout_reserve_is_the_configured_cushion_not_one_unit(self) -> None:
        gross = payout_gross(
            equity=12_000,
            starting=10_000,
            floor=11_000,
            gross_withdrawn=0,
            best_day=2_000,
            qualifying_days=1,
            day_index=20,
            days_since_payout=None,
            profile=make_profile(
                payout_buffer=0,
                min_withdrawal=1,
                retained_cushion=500,
                consistency_ratio=1.0,
            ),
        )
        self.assertEqual(gross, 500)

    def test_net_receipt_is_the_split_and_the_account_is_debited_the_gross(self) -> None:
        profile = make_profile(min_days_before_first=1)
        result = run_trial(
            make_sessions(PRIMARY_SYMBOL, [[(100, 200, 100, 200)]]),
            {PRIMARY_SYMBOL: SYN_A},
            make_cost(),
            profile,
            _Fixed({PRIMARY_SYMBOL: 1}),
            horizons=(),
        )
        receipt = result.terminal.net_cash + profile.activation_fee
        self.assertEqual(receipt, result.terminal.gross_payout * 80 // 100)
        self.assertLess(receipt, result.terminal.gross_payout)

    def test_intraday_trailing_uses_a_favorable_wick_only_after_the_adverse_check(self) -> None:
        ambiguous = make_sessions(PRIMARY_SYMBOL, [[(100, 200, 90, 100)]])
        common = dict(floor_mode="trailing", drawdown=400, daily_loss_limit=100_000, qualifying_days_required=99)
        intraday_same_bar = run_trial(
            ambiguous,
            {PRIMARY_SYMBOL: SYN_A},
            make_cost(),
            make_profile(trail_mark="intraday", **common),
            _Fixed({PRIMARY_SYMBOL: 1}),
            horizons=(),
        )
        close_same_bar = run_trial(
            ambiguous,
            {PRIMARY_SYMBOL: SYN_A},
            make_cost(),
            make_profile(trail_mark="close", **common),
            _Fixed({PRIMARY_SYMBOL: 1}),
            horizons=(),
        )
        later = make_sessions(
            PRIMARY_SYMBOL,
            [[(100, 200, 100, 100), (100, 100, 60, 100)]],
        )
        intraday = run_trial(
            later,
            {PRIMARY_SYMBOL: SYN_A},
            make_cost(),
            make_profile(trail_mark="intraday", **common),
            _Fixed({PRIMARY_SYMBOL: 1}),
            horizons=(),
        )
        close_mark = run_trial(
            later,
            {PRIMARY_SYMBOL: SYN_A},
            make_cost(),
            make_profile(trail_mark="close", **common),
            _Fixed({PRIMARY_SYMBOL: 1}),
            horizons=(),
        )
        self.assertEqual(intraday_same_bar.failure_reason, "floor")
        self.assertIsNone(close_same_bar.failure_reason)
        self.assertEqual(intraday.failure_reason, "floor")
        self.assertIsNone(close_mark.failure_reason)

    def test_incomplete_horizon_and_misaligned_bars_are_rejected(self) -> None:
        with self.assertRaises(RuntimeError):
            run_trial(
                make_sessions(PRIMARY_SYMBOL, [[(100, 100, 100, 100)]]),
                {PRIMARY_SYMBOL: SYN_A},
                make_cost(),
                make_profile(),
                _Fixed({}),
                horizons=(30,),
            )
        broken = make_sessions(
            PRIMARY_SYMBOL,
            [[(100, 100, 100, 100), (100, 100, 100, 100)]],
            second_symbol=SECOND_SYMBOL,
            second_rows=[[(100, 100, 100, 100)]],
        )
        with self.assertRaises(ValueError):
            run_trial(
                broken,
                {PRIMARY_SYMBOL: SYN_A, SECOND_SYMBOL: SYN_B},
                make_cost(),
                make_profile(),
                _Fixed({}),
                horizons=(),
            )

    def test_risk_gate_skips_an_entry_that_does_not_fit_and_can_size_down(self) -> None:
        refused = run_trial(
            make_sessions(PRIMARY_SYMBOL, [[(100, 100, 100, 100)]]),
            {PRIMARY_SYMBOL: SYN_A},
            make_cost(),
            make_profile(
                risk_gate=True,
                drawdown=50,
                stop_ticks=100,
                retained_cushion=1,
                daily_loss_limit=100_000,
            ),
            _Fixed({PRIMARY_SYMBOL: 1}),
            horizons=(),
        )
        sized = run_trial(
            make_sessions(PRIMARY_SYMBOL, [[(100, 100, 100, 100)]]),
            {PRIMARY_SYMBOL: SYN_A},
            make_cost(),
            make_profile(
                risk_gate=True,
                drawdown=800,
                stop_ticks=100,
                retained_cushion=1,
                max_contracts_per_symbol=2,
                max_contracts_total=2,
                daily_loss_limit=100_000,
            ),
            _Fixed({PRIMARY_SYMBOL: 2}),
            horizons=(),
        )
        self.assertEqual(refused.contracts, 0)
        self.assertIsNone(refused.failure_reason)
        self.assertEqual(sized.contracts, 2)
        self.assertLessEqual(sized.max_gross_contracts, 1)

    def test_a_fill_that_breaches_does_not_open_another_contract(self) -> None:
        result = run_trial(
            make_sessions(PRIMARY_SYMBOL, [[(100, 100, 100, 100)]]),
            {PRIMARY_SYMBOL: SYN_A},
            make_cost(commission=150),
            make_profile(drawdown=100, max_contracts_per_symbol=2, max_contracts_total=2),
            _Fixed({PRIMARY_SYMBOL: 2}),
            horizons=(),
        )
        self.assertEqual(result.failure_reason, "floor")
        self.assertEqual(result.max_gross_contracts, 1)
        self.assertEqual(result.contracts, 2)

    def test_open_gap_is_closed_before_a_new_symbol_is_added(self) -> None:
        class _Shift:
            name = "shift"

            def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
                del view
                if len(history.get(PRIMARY_SYMBOL, ())) == 0:
                    return {PRIMARY_SYMBOL: 1}
                return {SECOND_SYMBOL: 1}

        result = run_trial(
            make_sessions(
                PRIMARY_SYMBOL,
                [[(1000, 1000, 1000, 1000), (700, 700, 700, 700)]],
                second_symbol=SECOND_SYMBOL,
                second_rows=[[(1000, 1000, 1000, 1000), (1000, 1000, 1000, 1000)]],
            ),
            {PRIMARY_SYMBOL: SYN_A, SECOND_SYMBOL: SYN_B},
            make_cost(),
            make_profile(drawdown=1_000, stop_ticks=16, daily_loss_limit=100_000),
            _Shift(),
            horizons=(),
        )
        self.assertEqual(result.failure_reason, "floor")
        self.assertEqual(result.contracts, 2)
        self.assertEqual(result.max_gross_contracts, 1)
        self.assertEqual(result.price_pnl, (700 - 1000) * 5)

    def test_multiple_entries_use_exact_lot_pnl(self) -> None:
        class _Scale:
            name = "scale"

            def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
                del view
                if len(history.get(PRIMARY_SYMBOL, ())) == 0:
                    return {PRIMARY_SYMBOL: 1}
                return {PRIMARY_SYMBOL: 2}

        result = run_trial(
            make_sessions(
                PRIMARY_SYMBOL,
                [[(100, 100, 100, 100), (101, 110, 101, 110)]],
            ),
            {PRIMARY_SYMBOL: SYN_A},
            make_cost(),
            make_profile(max_contracts_per_symbol=2, max_contracts_total=2, stop_ticks=10_000),
            _Scale(),
            horizons=(),
        )
        self.assertEqual(result.price_pnl, ((110 - 100) + (110 - 101)) * 5)
        self.assertEqual(result.commission_paid, 0)
        self.assertEqual(
            result.terminal.cushion,
            2_000 + result.price_pnl,
        )

    def test_risk_budget_uses_daily_loss_and_mark_to_stop(self) -> None:
        refused = run_trial(
            make_sessions(PRIMARY_SYMBOL, [[(100, 100, 100, 100)]]),
            {PRIMARY_SYMBOL: SYN_A},
            make_cost(),
            make_profile(
                risk_gate=True,
                drawdown=5_000,
                daily_loss_limit=30,
                stop_ticks=20,
                retained_cushion=1,
            ),
            _Fixed({PRIMARY_SYMBOL: 1}),
            horizons=(),
        )

        class _AddAfterRally:
            name = "add"

            def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
                del view
                if len(history.get(PRIMARY_SYMBOL, ())) == 0:
                    return {PRIMARY_SYMBOL: 1}
                return {PRIMARY_SYMBOL: 2}

        rallied = run_trial(
            make_sessions(
                PRIMARY_SYMBOL,
                [[(100, 300, 100, 300), (300, 300, 300, 300)]],
            ),
            {PRIMARY_SYMBOL: SYN_A},
            make_cost(),
            make_profile(
                risk_gate=True,
                floor_mode="static",
                drawdown=400,
                daily_loss_limit=100_000,
                stop_ticks=50,
                retained_cushion=1,
                max_contracts_per_symbol=2,
                max_contracts_total=2,
            ),
            _AddAfterRally(),
            horizons=(),
        )
        self.assertEqual(refused.contracts, 0)
        self.assertEqual(rallied.max_gross_contracts, 1)
        self.assertEqual(rallied.gate_refusals, 1)

    def test_end_session_does_not_borrow_later_bars_and_gaps_are_rejected(self) -> None:
        from datetime import date, timedelta

        from research.synthetic.market import session_dates
        from research.synthetic.types import Bar, Session

        dates = session_dates(date(2024, 1, 2), 180)
        sessions = []
        for index, day in enumerate(dates):
            bar = Bar(PRIMARY_SYMBOL, day, index, 0, 100, 100, 100, 100)
            sessions.append(Session(day, index, {PRIMARY_SYMBOL: (bar,)}))
        with self.assertRaises(RuntimeError):
            run_trial(
                tuple(sessions),
                {PRIMARY_SYMBOL: SYN_A},
                make_cost(),
                make_profile(),
                _Fixed({}),
                end_session=8,
                horizons=(30,),
            )
        hole = [
            Session(
                date(2024, 1, 2),
                0,
                {PRIMARY_SYMBOL: (Bar(PRIMARY_SYMBOL, date(2024, 1, 2), 0, 0, 100, 100, 100, 100),)},
            ),
            Session(
                date(2024, 1, 20),
                1,
                {PRIMARY_SYMBOL: (Bar(PRIMARY_SYMBOL, date(2024, 1, 20), 1, 0, 100, 100, 100, 100),)},
            ),
        ]
        with self.assertRaises(ValueError):
            run_trial(
                tuple(hole),
                {PRIMARY_SYMBOL: SYN_A},
                make_cost(),
                make_profile(),
                _Fixed({}),
                horizons=(30,),
            )
        boundary = date(2024, 1, 2)
        covered_day = boundary + timedelta(days=7)
        covered = [
            Session(
                boundary,
                0,
                {PRIMARY_SYMBOL: (Bar(PRIMARY_SYMBOL, boundary, 0, 0, 100, 100, 100, 100),)},
            ),
            Session(
                covered_day,
                1,
                {PRIMARY_SYMBOL: (Bar(PRIMARY_SYMBOL, covered_day, 1, 0, 100, 100, 100, 100),)},
            ),
        ]
        # Horizon 10 ends on 2024-01-12. The second session is four days earlier and
        # the two dates are more than three days apart, so this is a missing session.
        with self.assertRaises(ValueError):
            run_trial(
                tuple(covered),
                {PRIMARY_SYMBOL: SYN_A},
                make_cost(),
                make_profile(),
                _Fixed({}),
                horizons=(10,),
            )

    def test_ledger_matches_price_pnl_charges_and_withdrawals(self) -> None:
        result = run_trial(
            make_sessions(PRIMARY_SYMBOL, [[(100, 200, 100, 200)]]),
            {PRIMARY_SYMBOL: SYN_A},
            make_cost(),
            make_profile(min_days_before_first=1),
            _Fixed({PRIMARY_SYMBOL: 1}),
            horizons=(),
        )
        self.assertEqual(result.price_pnl, 500)
        self.assertEqual(result.commission_paid, 0)
        self.assertEqual(result.gross_trade_pnl, 500)
        receipt = result.terminal.gross_payout * 80 // 100
        self.assertEqual(result.terminal.net_cash, receipt - 100)
        self.assertEqual(sum(result.session_pnls) - result.terminal.gross_payout, result.price_pnl - result.terminal.gross_payout)


if __name__ == "__main__":
    unittest.main()
