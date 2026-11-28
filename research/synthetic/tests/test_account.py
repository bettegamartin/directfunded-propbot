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


if __name__ == "__main__":
    unittest.main()
