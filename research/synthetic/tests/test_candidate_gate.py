"""Candidate gate and minute-account fixtures. No market request is made."""

from __future__ import annotations

import hashlib
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from research.synthetic.account import payout_gross
from research.synthetic.candidate_gate import (
    FROZEN_COMMIT,
    PHASE16_COMMIT,
    PHASE18_COMMIT,
    PHASE18_SHA256,
    block_interval,
    evaluate,
    next_action,
    source_identity,
)
from research.synthetic.minute_account import fictional_profile, run_minute_account, shadow
from research.synthetic.types import AccountProfile

NOTEBOOK = Path("research/synthetic/templates/qc_free_research.py")


class GateTests(unittest.TestCase):
    def test_source_identity_matches_the_pinned_notebook(self) -> None:
        found = source_identity(NOTEBOOK)
        self.assertEqual(found["commit"], FROZEN_COMMIT)
        self.assertEqual(FROZEN_COMMIT, PHASE18_COMMIT)
        self.assertNotEqual(FROZEN_COMMIT, PHASE16_COMMIT)
        self.assertEqual(found["sha256"], PHASE18_SHA256)
        self.assertEqual(found["sha256"], hashlib.sha256(NOTEBOOK.read_bytes()).hexdigest())
        self.assertEqual(found["bound"], "true")
        self.assertEqual(found["name"], "phase18-notebook")

    def test_partial_and_holdout_are_not_scored_as_zero(self) -> None:
        partial = evaluate(_record(coverage="partial"))
        self.assertEqual(partial["status"], "not_scored")
        self.assertIsNone(partial["net_usd"])
        holdout = evaluate(_record(months=("2026-09",)))
        self.assertIn("September through November are not read", holdout["reasons"])

    def test_fixture_and_smoke_are_not_market_evidence(self) -> None:
        fixture = evaluate(_record())
        self.assertEqual(fixture["status"], "not_market_evidence")
        self.assertEqual(fixture["payout"], "not_applied")
        smoke = evaluate(_record(data_kind="authorized_history", request_mode="smoke", segment="smoke"))
        self.assertEqual(smoke["status"], "not_market_evidence")

    def test_validation_stays_locked_and_exploratory(self) -> None:
        unlocked = evaluate(_record(
            data_kind="authorized_history",
            request_mode="full",
            segment="validation",
            months=("2026-06", "2026-07"),
            selection_locked=False,
        ))
        self.assertEqual(unlocked["status"], "not_scored")
        exploratory = evaluate(_record(
            data_kind="authorized_history",
            request_mode="full",
            segment="validation",
            symbol="MNQ",
            months=("2026-06",),
            selection_locked=True,
        ))
        self.assertEqual(exploratory["status"], "exploratory_only")
        self.assertEqual(exploratory["role"], "exploratory")
        primary = evaluate(_record(
            data_kind="authorized_history",
            request_mode="full",
            segment="validation",
            months=("2026-08",),
            selection_locked=True,
            gross_usd=-2.0,
            costs_usd=0.0,
            net_usd=-2.0,
        ))
        self.assertEqual(primary["status"], "validation_reported")
        self.assertFalse(primary["selection_changed"])
        self.assertIn("selection stays", next_action(primary))
        weak = evaluate(_record(data_kind="authorized_history", gross_usd=-3.0, costs_usd=0.0, net_usd=-3.0))
        self.assertEqual(weak["status"], "development_only")
        self.assertIn("Do not scale", next_action(weak))

    def test_stale_and_unbound_digests_are_refused(self) -> None:
        stale = evaluate(_record(source_identity={
            "commit": PHASE16_COMMIT,
            "sha256": PHASE18_SHA256,
            "bound": "true",
            "name": "phase18-notebook",
        }))
        self.assertEqual(stale["status"], "not_scored")
        self.assertIsNone(stale["net_usd"])
        invented = evaluate(_record(source_identity={
            "commit": PHASE18_COMMIT,
            "sha256": "0" * 64,
            "bound": "true",
        }))
        self.assertEqual(invented["status"], "not_scored")
        self.assertIn("bound pair", " ".join(invented["reasons"]))
        mismatch = evaluate(_record(net_usd=5.0))
        self.assertEqual(mismatch["status"], "not_scored")
        self.assertIn("gross minus costs", " ".join(mismatch["reasons"]))
        missing = evaluate(_record(coverage={"status": "complete", "expected": 4, "kept": 3}))
        self.assertEqual(missing["status"], "not_scored")
        self.assertIn("expected session count", " ".join(missing["reasons"]))
        leaked = evaluate(_record(
            family="development_slate",
            months=("2026-06",),
            segment="validation",
            data_kind="authorized_history",
            request_mode="full",
        ))
        self.assertEqual(leaked["status"], "not_scored")
        self.assertIn("not an independent check", " ".join(leaked["reasons"]))
        odd = evaluate(_record(net_usd=float("nan")))
        self.assertEqual(odd["status"], "not_scored")
        from research.synthetic.candidate_gate import (
            COMPACT,
            PHASE19_COMMIT,
            PHASE19_SHA256,
            PHASE20_SHA256,
            RUNNER,
        )
        runner = source_identity(RUNNER)
        self.assertEqual(runner["bound"], "true")
        self.assertEqual(runner["name"], "phase20-runner")
        self.assertEqual(runner["sha256"], PHASE20_SHA256)
        self.assertNotEqual(runner["commit"], PHASE18_COMMIT)
        self.assertNotEqual(runner["commit"], PHASE19_COMMIT)
        self.assertNotEqual(runner["sha256"], PHASE18_SHA256)
        self.assertNotEqual(runner["sha256"], PHASE19_SHA256)
        compact = source_identity(COMPACT)
        self.assertEqual(compact["name"], "phase20-compact")
        self.assertEqual(compact["bound"], "true")
        stale_runner = evaluate(_record(source_identity={
            "commit": PHASE19_COMMIT,
            "sha256": PHASE20_SHA256,
            "bound": "true",
        }))
        self.assertEqual(stale_runner["status"], "not_scored")
        historical = evaluate(_record(source_identity={
            "commit": PHASE19_COMMIT,
            "sha256": PHASE19_SHA256,
            "bound": "true",
        }))
        self.assertEqual(historical["status"], "not_market_evidence")

    def test_block_interval_moves_in_blocks(self) -> None:
        interval = block_interval([1.0, 1.0, 1.0, 1.0], draws=20)
        self.assertIsNotNone(interval)
        self.assertAlmostEqual(interval[0], 1.0)
        self.assertAlmostEqual(interval[1], 1.0)
        self.assertIsNone(block_interval([1.0]))


class AccountTests(unittest.TestCase):
    def test_shadow_matches_the_pinned_notebook(self) -> None:
        notebook = {}
        exec(NOTEBOOK.read_text(), notebook)
        minutes = notebook["synthetic_minutes"]()
        spec = notebook["SPECS"]["MES"]
        kept, _rejected = notebook["prepare_sessions"](minutes, spec)
        dates = tuple(sorted(kept))
        rule = notebook["LateMicro"]("late-m30")
        theirs = notebook["walk"](kept, dates, rule, spec, 1)
        ours = shadow(kept, dates, rule, spec)
        self.assertAlmostEqual(ours["gross_usd"], theirs["gross_usd"])
        self.assertAlmostEqual(ours["costs_usd"], theirs["costs_usd"])
        self.assertAlmostEqual(ours["net_usd"], theirs["net_usd"])
        self.assertEqual(ours["round_trips"], theirs["round_trips"])

    def test_intraday_floor_is_not_erased_by_the_close(self) -> None:
        kept, dates = _one_day(low=99.0, close=100.0, later_open=100.0)
        profile = AccountProfile(
            name="tight-floor",
            starting_equity=10_000,
            floor_mode="static",
            drawdown=400,
            lock_at_start=False,
            daily_loss_limit=0,
            qualifying_day_profit=10_000,
            qualifying_days_required=9,
            consistency_ratio=1.0,
            payout_buffer=0,
            min_withdrawal=1,
            min_days_before_first=99,
            min_days_between=99,
            trader_split_percent=80,
            activation_fee=0,
            stop_ticks=8,
            max_contracts_per_symbol=1,
            max_contracts_total=1,
            retained_cushion=100,
            risk_gate=False,
            daily_loss_enabled=False,
        )
        result = run_minute_account(kept, dates, _EnterThenFlat(), _spec(), profile)
        self.assertTrue(result["failed"])
        self.assertEqual(result["failure_reason"], "intraday_floor")
        self.assertLess(result["cash_cents"], 9_600)
        self.assertEqual(result["provider_eligibility"], False)

    def test_pending_risk_can_refuse_the_open(self) -> None:
        kept, dates = _one_day(low=99.75, close=100.0, later_open=100.0)
        profile = fictional_profile()
        profile = AccountProfile(
            name="tight-room",
            starting_equity=10_000,
            floor_mode="static",
            drawdown=500,
            lock_at_start=False,
            daily_loss_limit=0,
            qualifying_day_profit=1,
            qualifying_days_required=1,
            consistency_ratio=1.0,
            payout_buffer=0,
            min_withdrawal=1,
            min_days_before_first=0,
            min_days_between=0,
            trader_split_percent=80,
            activation_fee=0,
            stop_ticks=8,
            max_contracts_per_symbol=1,
            max_contracts_total=1,
            retained_cushion=400,
            risk_gate=True,
            daily_loss_enabled=False,
        )
        result = run_minute_account(kept, dates, _EnterThenFlat(), _spec(), profile)
        self.assertEqual(result["gate_refusals"], 1)
        self.assertEqual(result["round_trips"], 0)
        self.assertEqual(result["cash_cents"], 10_000)
        del profile

    def test_withdrawal_matches_the_shared_payout_rule(self) -> None:
        kept, dates = _one_day(low=99.75, close=100.0, later_open=102.0)
        profile = fictional_profile()
        result = run_minute_account(kept, dates, _EnterThenFlat(), _spec(), profile)
        equity = 10_000 + 650
        expected = payout_gross(
            equity=equity,
            starting=10_000,
            floor=8_000,
            gross_withdrawn=0,
            best_day=650,
            qualifying_days=1,
            day_index=0,
            days_since_payout=None,
            profile=profile,
        )
        self.assertEqual(expected, 650)
        self.assertEqual(result["gross_withdrawn_cents"], 650)
        self.assertEqual(result["receipt_cents"], 520)
        self.assertEqual(result["cash_cents"], 10_000)
        self.assertEqual(result["payout"], "hypothetical_fixture")


def _record(**overrides) -> dict:
    identity = source_identity(NOTEBOOK)
    record = {
        "source_identity": identity,
        "data_kind": "fixture",
        "request_mode": "full",
        "segment": "development",
        "symbol": "MES",
        "rule": "trend-break",
        "selection_locked": True,
        "coverage": {"status": "complete", "expected": 4, "kept": 4},
        "months": ("2025-12", "2026-01"),
        "session_nets": [1.0, -0.5, 0.25, -0.25],
        "gross_usd": 2.0,
        "costs_usd": 1.5,
        "net_usd": 0.5,
        "quote_net_usd": 0.25,
        "cost2x_net_usd": -1.0,
        "round_trips": 4,
        "max_drawdown_usd": 1.0,
        "quote_fills": 3,
        "quote_fallbacks": 1,
        "monthly_trades": {"2025-12": 3, "2026-01": 1},
    }
    record.update(overrides)
    if "coverage" in overrides and isinstance(overrides["coverage"], str):
        record["coverage"] = {"status": overrides["coverage"]}
    return record


def _spec() -> dict:
    return {"tick": 0.25, "tick_dollars": 1.25}


def _one_day(low: float, close: float, later_open: float) -> tuple[dict, tuple]:
    zone = ZoneInfo("America/New_York")
    session = date(2024, 1, 16)
    cursor = datetime(2024, 1, 16, 9, 31, tzinfo=zone)
    minutes = []
    for index in range(390):
        price = 100.0
        high = 100.25
        bar_low = 99.75
        end_price = 100.0
        if index == 30:
            bar_low = low
            end_price = close
            high = max(high, close)
        if index == 60:
            price = later_open
            end_price = later_open
            high = later_open + 0.25
            bar_low = later_open - 0.25
        minutes.append({
            "contract": "MESH24",
            "end": cursor,
            "open": price,
            "high": high,
            "low": bar_low,
            "close": end_price,
        })
        cursor += timedelta(minutes=1)
    return {session: minutes}, (session,)


class _EnterThenFlat:
    name = "enter-then-flat"

    def targets(self, history, view):
        del view
        last = history["SYN-M"][-1]
        if last.bar_index == 0:
            return {"SYN-M": 1}
        return {"SYN-M": 0}


if __name__ == "__main__":
    unittest.main()
