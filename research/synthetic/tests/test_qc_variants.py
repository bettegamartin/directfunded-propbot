"""Preregistered stop variants. No market request is made."""

from __future__ import annotations

import ast
import hashlib
import subprocess
import sys
import unittest
from datetime import date, datetime, time, timedelta
from pathlib import Path

QC = Path(__file__).resolve().parents[3] / "qc_research"
if str(QC) not in sys.path:
    sys.path.insert(0, str(QC))

from qc_clock import _minute, _zone, contract_for
from qc_constants import ROUND_TRIP_TICKS, SPECS, STOP_TICKS
from qc_diagnose import assess_coverage, development_calendar, diagnose
from qc_hypotheses import make_rules
from qc_report import fixture_minutes
from qc_session import OrbHold, prepare_sessions
from qc_variant_rules import (
    FAILED_BREAK_HOLD,
    GapFade,
    allow_entry,
    arms,
    fixed_eight,
    risk_cap_ticks,
    structure_stop,
)
from qc_variant_walk import walk
import qc_history
import qc_variant_entry
import variant_cell

from research.synthetic.tests.test_qc_cell import FAKE

PHASE22 = {
    "qc_clock.py": "f12f68935bcbffe8097db0e67938003268837128cda3a377bdf4b05c030a760c",
    "qc_constants.py": "9414ea5dc50bfc7942f3d54ce1f51ed3dcb0e51fb3f8a985bb1e18b7a3e64364",
    "qc_diagnose.py": "a187256f0be1d26db2beae8c6625ba64f77a6e34353bb6218f8669ff0f0a2002",
    "qc_history.py": "2490a3ece0f06069d20ed99b443d6fdc981cd017470dd7059c6077fe5bac8a13",
    "qc_hypotheses.py": "e3431ea195aa8b006b34a0e26e8d087e14ab0923041cc248fa537ae7849b58b5",
    "qc_report.py": "72d70a0fbdf292e0958fbc3d64f2346e64dfb44c03aaf0ae18f608bb917a026e",
    "qc_session.py": "ccded7fc494d033242663d8528f0efeb8bb8fad9e410385ab76d9985815e25da",
    "research_entry.py": "58de2e6ed082c43a9349bf262475b4ab68ce9a6e3afe93a7cf73e52232c45a23",
}
FORBIDDEN = {"exec", "eval", "compile", "__import__"}
FORBIDDEN_MODULES = {"zlib", "base64", "binascii", "subprocess", "importlib", "pickle", "marshal", "urllib", "requests", "httpx", "socket"}


def _bars(session, price, contract, close=time(16, 0), mutate=None):
    zone = _zone()
    cursor = datetime(session.year, session.month, session.day, 9, 31, tzinfo=zone)
    end = datetime(session.year, session.month, session.day, close.hour, close.minute, tzinfo=zone)
    found = []
    index = 0
    while cursor <= end:
        open_price, high, low, close_price = price, price + 0.25, price - 0.25, price
        if mutate is not None:
            open_price, high, low, close_price = mutate(index, open_price, high, low, close_price)
        found.append(_minute(contract, cursor, open_price, high, low, close_price))
        cursor += timedelta(minutes=1)
        index += 1
    return found


class VariantTests(unittest.TestCase):
    def test_phase22_bytes_are_unchanged(self) -> None:
        for name, digest in PHASE22.items():
            data = (QC / name).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), digest, name)
            self.assertLess(len(data), 32768)

    def test_new_modules_are_static_and_small(self) -> None:
        for name in (
            "qc_variant_rules.py",
            "qc_variant_walk.py",
            "qc_variant_report.py",
            "qc_variant_entry.py",
            "variant_cell.py",
        ):
            text = (QC / name).read_text()
            self.assertLess(len(text), 25000, name)
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    self.assertNotIn(node.func.id, FORBIDDEN, name)
                modules = []
                if isinstance(node, ast.Import):
                    modules = [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    modules = [node.module.split(".")[0]]
                for module in modules:
                    self.assertNotIn(module, FORBIDDEN_MODULES, name)
                    self.assertNotEqual(module, "AlgorithmImports", name)

    def test_import_does_not_request_history(self) -> None:
        blank = Path("/tmp") / "qc-variant-import"
        blank.mkdir(exist_ok=True)
        env = subprocess.os.environ.copy()
        env["PYTHONPATH"] = str(QC)
        proc = subprocess.run(
            [sys.executable, "-c",
             "import qc_variant_entry, qc_variant_rules, qc_variant_walk, variant_cell, sys; "
             "assert 'AlgorithmImports' not in sys.modules; "
             "assert qc_variant_entry.AUTHORIZE_DEVELOPMENT is False"],
            cwd=blank,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertIn("AUTHORIZE_DEVELOPMENT = False", variant_cell.CELL)

    def test_fixed_stop_matches_the_frozen_walker(self) -> None:
        kept, rejected = prepare_sessions(fixture_minutes(), SPECS["MES"])
        self.assertEqual(rejected, [])
        dates = tuple(sorted(kept))
        rules = {rule.name: rule for rule in make_rules()}
        rules["orb-hold"] = OrbHold("orb-hold")
        for name in ("failed-break", "orb-hold", "gap-continue", "open-continue"):
            rule = rules[name]
            frozen = diagnose(kept, dates, rule, SPECS["MES"], 1)
            mine = walk(kept, dates, rule, SPECS["MES"], fixed_eight)
            self.assertEqual(mine["gross_usd"], frozen["gross_usd"])
            self.assertEqual(mine["costs_usd"], frozen["costs_usd"])
            self.assertEqual(mine["net_usd"], frozen["net_usd"])
            self.assertEqual(mine["round_trips"], frozen["round_trips"])
            self.assertEqual(mine["max_drawdown_usd"], frozen["max_drawdown_usd"])
            self.assertEqual(mine["exits"], frozen["exits"])
            self.assertAlmostEqual(mine["net_usd"], mine["gross_usd"] - mine["costs_usd"])
            stressed = walk(kept, dates, rule, SPECS["MES"], fixed_eight, multiple=2)
            frozen_stress = diagnose(kept, dates, rule, SPECS["MES"], 2)
            self.assertEqual(stressed["net_usd"], frozen_stress["net_usd"])

    def test_failed_break_hold_is_the_session_index(self) -> None:
        self.assertIn("bar_index", FAILED_BREAK_HOLD)
        rule = {item.name: item for item in make_rules()}["failed-break"]
        prior = _bar(0, 0, 100, 90, 95)
        current = [_bar(1, index, 100, 90, 100) for index in range(1, 6)]
        current.append(_bar(1, 6, 104, 99, 100))
        history = {"SYN-M": tuple([prior] + current)}
        self.assertEqual(rule.targets(history, _view(0, 0))["SYN-M"], -1)
        held = {"SYN-M": tuple([prior] + current + [_bar(1, 7, 101, 99, 100)])}
        self.assertEqual(rule.targets(held, _view(-1, 1))["SYN-M"], -1)
        flat = {"SYN-M": tuple([prior] + current + [_bar(1, 7, 101, 99, 100), _bar(1, 8, 101, 99, 100)])}
        self.assertEqual(rule.targets(flat, _view(-1, 2))["SYN-M"], 0)

    def test_gap_fade_is_not_the_old_gap_rules(self) -> None:
        fade = GapFade()
        continuation = _gap_history(10, 12)
        self.assertEqual(fade.targets(continuation, _view(0, 0))["SYN-M"], 0)
        rejected = _gap_history(10, 4)
        self.assertEqual(fade.targets(rejected, _view(0, 0))["SYN-M"], -1)
        later = {"SYN-M": rejected["SYN-M"] + (_bar(1, 2, 110, 100, 104),)}
        self.assertEqual(fade.targets(later, _view(0, 0))["SYN-M"], 0)
        self.assertEqual(risk_cap_ticks(SPECS["MES"]), 12)
        wide = structure_stop("orb-hold-stop", (_open_range(40),), -1, 100.0, 0.25, SPECS["MES"])
        self.assertIsNone(wide)
        tight = structure_stop("orb-hold-stop", (_open_range(4),), -1, 100.0, 0.25, SPECS["MES"])
        self.assertEqual(tight, 5)

    def test_gap_fade_entry_requires_directional_target_room(self) -> None:
        for name in ("gap-fade", "gap-fade-stop8"):
            for side in (-1, 1):
                history = _gap_history(-side * 10, -side * 4)["SYN-M"]
                for room, expected in ((ROUND_TRIP_TICKS, True),
                                       (ROUND_TRIP_TICKS - 1, False),
                                       (0, False), (-20, False)):
                    entry = (100 - side * room) * 0.25
                    self.assertEqual(allow_entry(name, history, side, entry, 0.25),
                                     expected, (name, side, room))
                self.assertFalse(allow_entry(name, history, 0, 25.0, 0.25))

    def test_variant_report_prints_numeric_aggregates(self) -> None:
        from qc_variant_report import run, _format, _format_matched
        result = run(False)
        self.assertFalse(result["history_requested"])
        self.assertEqual(len(result["rows"]), 6)
        for row in result["rows"]:
            line = _format(row)
            for field in ("block_low_usd_per_session=", "block_high_usd_per_session=",
                          "quote_net_usd=", "exit_net_usd=", "direction_net_usd=",
                          "planned_risk_sum_usd="):
                self.assertIn(field, line)
        for item in result["matched"]:
            line = _format_matched(item)
            self.assertIn("candidate_only=", line)
            self.assertIn("baseline_only=", line)

    def test_stop_gap_cap_and_causal_stop(self) -> None:
        session = date(2025, 12, 2)
        contract = "MESZ25"

        def mutate(index, open_price, high, low, close_price):
            if index == 31:
                return (4999.0, 4999.25, 4998.75, 4999.0)
            return (open_price, high, low, close_price)

        kept = {session: tuple(_bars(session, 5000.0, contract, mutate=mutate))}
        probe = _Probe()
        hit = walk(kept, (session,), probe, SPECS["MES"], lambda *args: 2)
        wide = walk(kept, (session,), probe, SPECS["MES"], fixed_eight)
        self.assertEqual(hit["exits"]["stop"], 1)
        self.assertEqual(wide["exits"]["stop"], 0)
        self.assertGreater(hit["stop_gap_loss_usd"], 0.0)
        self.assertEqual(hit["trades"][0]["planned_ticks"], 2)
        later = dict(kept)
        def later_mutate(index, open_price, high, low, close_price):
            if index == 31:
                return (4999.0, 4999.25, 4998.75, 4999.0)
            if index == 80:
                return (5100.0, 5100.0, 4900.0, 5050.0)
            return (open_price, high, low, close_price)
        later[session] = tuple(_bars(session, 5000.0, contract, mutate=later_mutate))
        again = walk(later, (session,), probe, SPECS["MES"], lambda *args: 2)
        self.assertEqual(again["trades"][0]["planned_ticks"], hit["trades"][0]["planned_ticks"])
        self.assertGreater(wide["round_trips"], 0)
        self.assertEqual(STOP_TICKS, 8)
        prior = _bar(0, 12, 402, 398, 401)
        opening = _bar(1, 0, 412, 402, 406)
        opening.open_ticks = 411
        near = allow_entry("gap-fade", (prior, opening), -1, 100.25, 0.25)
        far = allow_entry("gap-fade", (prior, opening), -1, 102.0, 0.25)
        self.assertFalse(near)
        self.assertTrue(far)

    def test_roll_early_close_holiday_and_missing_day(self) -> None:
        first, second = date(2025, 12, 10), date(2025, 12, 12)
        self.assertNotEqual(contract_for(first, "MES"), contract_for(second, "MES"))
        roll = {
            first: tuple(_bars(first, 5000.0, contract_for(first, "MES"))),
            second: tuple(_bars(second, 5200.0, contract_for(second, "MES"))),
        }
        rule = OrbHold("orb-hold")
        frozen = diagnose(roll, (first, second), rule, SPECS["MES"], 1, index_of={first: 0, second: 2})
        mine = walk(roll, (first, second), rule, SPECS["MES"], fixed_eight, index_of={first: 0, second: 2})
        self.assertEqual(mine["net_usd"], frozen["net_usd"])
        self.assertEqual(mine["round_trips"], frozen["round_trips"])
        early, prior = date(2025, 12, 24), date(2025, 12, 23)
        prepared, rejected = prepare_sessions(
            _bars(prior, 5000.0, contract_for(prior, "MES"))
            + _bars(early, 5000.0, contract_for(early, "MES"), close=time(13, 0)),
            SPECS["MES"],
        )
        self.assertEqual(rejected, [])
        self.assertLess(len(prepared[early]), 390)
        early_dates = (prior, early)
        early_index = {prior: 0, early: 1}
        frozen_early = diagnose(prepared, early_dates, rule, SPECS["MES"], 1, index_of=early_index)
        mine_early = walk(prepared, early_dates, rule, SPECS["MES"], fixed_eight, index_of=early_index)
        self.assertEqual(mine_early["net_usd"], frozen_early["net_usd"])
        self.assertEqual(mine_early["gross_usd"], frozen_early["gross_usd"])
        calendar = development_calendar()
        self.assertEqual(len(calendar), 124)
        raw = []
        zone = _zone()
        for day in (date(2026, 1, 19), date(2026, 2, 16), date(2026, 5, 25)):
            raw.append({"end": datetime(day.year, day.month, day.day, 10, 0, tzinfo=zone)})
        covered = assess_coverage({day: () for day in calendar}, [], raw)
        self.assertEqual(covered["status"], "complete")
        self.assertIn(date(2026, 1, 19), covered["ignored_closed"])
        self.assertNotIn(date(2026, 6, 19), covered["ignored_closed"])
        june = assess_coverage({day: () for day in calendar}, [], raw + [
            {"end": datetime(2026, 6, 19, 10, 0, tzinfo=zone)},
        ])
        self.assertEqual(june["status"], "partial")
        self.assertEqual(june["expected_count"], 124)
        weekend = assess_coverage({day: () for day in calendar}, [], raw + [
            {"end": datetime(2026, 1, 17, 10, 0, tzinfo=zone)},
        ])
        self.assertIn(date(2026, 1, 17), weekend["outside"])
        missing = calendar[10]
        dropped = {day: () for day in calendar if day != missing}
        partial = assess_coverage(dropped, [], raw)
        self.assertEqual(partial["status"], "partial")
        self.assertEqual(partial["expected_count"], 124)

    def test_authorized_history_stays_inside_may(self) -> None:
        import random
        blank = Path("/tmp") / ("qc-variant-auth-" + str(random.randrange(1_000_000_000)))
        blank.mkdir()
        log = blank / "calls.txt"
        log.write_text("")
        (blank / "AlgorithmImports.py").write_text(FAKE)
        (blank / "drive.py").write_text(
            "import qc_variant_entry\n"
            "qc_variant_entry.AUTHORIZE_DEVELOPMENT = True\n"
            "qc_variant_entry.main()\n"
        )
        env = subprocess.os.environ.copy()
        env["PYTHONPATH"] = str(blank) + ":" + str(QC)
        env["QC_CALL_LOG"] = str(log)
        proc = subprocess.run(
            [sys.executable, str(blank / "drive.py")],
            cwd=blank,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("history_requested=True", proc.stdout)
        self.assertIn("mnq=deferred", proc.stdout)
        self.assertIn("expected_sessions=124", proc.stdout)
        self.assertIn("scored=False", proc.stdout)
        self.assertNotIn("NASDAQ", log.read_text())
        self.assertNotIn("symbol=MNQ", proc.stdout)
        for line in log.read_text().splitlines():
            if not line.startswith("history "):
                continue
            self.assertLessEqual(line.split()[3][:10], "2026-06-01")
            self.assertNotIn("2026-09", line)
        self.assertEqual(qc_history.REQUEST_MODE, "smoke")
        self.assertEqual(qc_history.HOLDOUT_START, "2026-09-01")


def _bar(session_index, bar_index, high, low, close):
    class Bar:
        pass

    bar = Bar()
    bar.session_index = session_index
    bar.bar_index = bar_index
    bar.high_ticks = high
    bar.low_ticks = low
    bar.close_ticks = close
    bar.open_ticks = close
    return bar


def _open_gap(gap, close_offset):
    bar = _bar(1, 0, max(100, 100 + gap), min(100, 100 + gap), 100 + close_offset)
    bar.open_ticks = 100 + gap
    return bar


def _gap_history(gap, close_offset):
    prior = _bar(0, 12, 101, 99, 100)
    return {"SYN-M": (prior, _open_gap(gap, close_offset))}


class _Probe:
    name = "probe"

    def targets(self, history, view):
        last = history["SYN-M"][-1]
        held = view.quantity.get("SYN-M", 0)
        if held:
            return {"SYN-M": held}
        if last.bar_index == 0:
            return {"SYN-M": 1}
        return {"SYN-M": 0}


class _View:
    def __init__(self, quantity, bars_open):
        self.quantity = {"SYN-M": quantity}
        self.bars_open = {"SYN-M": bars_open}


def _view(quantity, bars_open):
    return _View(quantity, bars_open)


def _open_range(width):
    bar = _bar(1, 0, 400 + width, 400, 400)
    bar.open_ticks = 400
    return bar
