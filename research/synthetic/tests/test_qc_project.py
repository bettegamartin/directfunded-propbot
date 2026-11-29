"""Readable Research project. No market request is made."""

from __future__ import annotations

import ast
import hashlib
import subprocess
import sys
import unittest
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

QC = Path(__file__).resolve().parents[3] / "qc_research"
if str(QC) not in sys.path:
    sys.path.insert(0, str(QC))

from qc_clock import _minute, _zone, contract_for
from qc_constants import CLOSED, SPECS
from qc_diagnose import (
    assert_development_bounds,
    assess_coverage,
    development_calendar,
    diagnose,
    lock_development_window,
    restore_window,
    snapshot_window,
)
from qc_hypotheses import make_rules
from qc_report import (
    FROZEN_RULES,
    HYPOTHESES,
    _coverage_text,
    _rules,
    _score_kept,
    _walk_matches,
    fixture_minutes,
    run,
)
from qc_session import LateMicro, prepare_sessions, walk
import qc_history
import qc_report
import research_cell
import research_entry

from research.synthetic.tests.test_qc_cell import FAKE

NOTEBOOK = Path("research/synthetic/templates/qc_free_research.py").resolve()
CANONICAL = Path("research/synthetic/templates/qc_develop.py").resolve()
FORBIDDEN_CALLS = {"exec", "eval", "compile", "__import__"}
FORBIDDEN_MODULES = {
    "zlib",
    "base64",
    "binascii",
    "subprocess",
    "importlib",
    "pickle",
    "marshal",
    "urllib",
    "requests",
    "httpx",
    "socket",
}
FIELDS = ("gross_usd", "costs_usd", "net_usd", "round_trips", "max_drawdown_usd")


def _notebook():
    text = NOTEBOOK.read_text()
    stripped = text.rstrip()
    if stripped.endswith("main()"):
        text = stripped[: -len("main()")].rstrip() + "\n"
    namespace = {"__name__": "phase18_readable_parity"}
    exec(text, namespace)
    return namespace


def _blank(name: str) -> Path:
    import random

    path = Path("/tmp") / (name + "-" + str(random.randrange(1_000_000_000)))
    path.mkdir()
    return path


class ReadableProjectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.nb = _notebook()

    def test_modules_are_ordinary_source_under_the_file_limits(self) -> None:
        files = sorted(QC.glob("*.py"))
        names = [path.name for path in files]
        self.assertEqual(
            names,
            [
                "qc_clock.py",
                "qc_constants.py",
                "qc_diagnose.py",
                "qc_history.py",
                "qc_hypotheses.py",
                "qc_report.py",
                "qc_session.py",
                "qc_variant_entry.py",
                "qc_variant_report.py",
                "qc_variant_rules.py",
                "qc_variant_walk.py",
                "research_cell.py",
                "research_entry.py",
                "variant_cell.py",
            ],
        )
        for path in files:
            text = path.read_text()
            self.assertLess(len(text), 25000, path.name)
            self.assertLess(len(text.encode()), 32768, path.name)
            self._assert_static(path, text)

    def test_import_prints_nothing_and_does_not_load_quantbook(self) -> None:
        blank = _blank("qc-import")
        env = subprocess.os.environ.copy()
        env["PYTHONPATH"] = str(QC)
        env["QC_CALL_LOG"] = str(blank / "unused.txt")
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                "import qc_constants, qc_clock, qc_history, qc_session, "
                "qc_hypotheses, qc_diagnose, qc_report, research_entry, research_cell; "
                "import sys; "
                "assert 'AlgorithmImports' not in sys.modules; "
                "assert research_entry.AUTHORIZE_DEVELOPMENT is False; "
                "assert research_entry.COMPARE_MNQ is False; "
                "assert qc_history.REQUEST_MODE == 'smoke'",
            ],
            cwd=blank,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertFalse((blank / "unused.txt").exists())

    def test_cell_is_four_readable_lines(self) -> None:
        self.assertEqual(
            research_cell.CELL,
            "import research_entry\n"
            "research_entry.AUTHORIZE_DEVELOPMENT = False\n"
            "research_entry.COMPARE_MNQ = False\n"
            "research_entry.main()\n",
        )
        self.assertNotIn("exec", research_cell.CELL)
        self.assertNotIn("zlib", research_cell.CELL)

    def test_default_fixture_matches_the_phase20_runner(self) -> None:
        blank = _blank("qc-readable")
        env = subprocess.os.environ.copy()
        env["PYTHONPATH"] = str(QC)
        readable = subprocess.run(
            [sys.executable, "-c", "import research_entry; research_entry.main()"],
            cwd=blank,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        canonical_env = subprocess.os.environ.copy()
        canonical_env["PYTHONPATH"] = ""
        canonical = subprocess.run(
            [sys.executable, str(CANONICAL)],
            cwd=blank,
            env=canonical_env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(readable.returncode, 0, readable.stderr)
        self.assertEqual(canonical.returncode, 0, canonical.stderr)
        self.assertEqual(readable.stdout, canonical.stdout)
        self.assertIn("history_requested=False", readable.stdout)
        self.assertIn("calendar=124", readable.stdout)
        self.assertIn("qualified_trading_candidates=0", readable.stdout)
        self.assertNotIn("symbol=MNQ", readable.stdout)
        for name in FROZEN_RULES + HYPOTHESES:
            self.assertIn("rule=" + name, readable.stdout)
        self.assertEqual(readable.stdout.count("selected=False"), 7)
        self.assertIn("gross_usd=0.00", readable.stdout)
        self.assertIn("net_usd=-3.50", readable.stdout)
        self.assertIn("max_drawdown_usd=3.50", readable.stdout)

    def test_fixture_rows_match_the_phase18_walker(self) -> None:
        report = run(False)
        self.assertFalse(report["history_requested"])
        self.assertEqual(report["calendar"], 124)
        self.assertEqual(len(report["rows"]), 7)
        kept, rejected = prepare_sessions(fixture_minutes(), SPECS["MES"])
        dates = tuple(sorted(kept))
        self.assertEqual(rejected, [])
        found = {}
        for rule in _rules():
            row = diagnose(kept, dates, rule, SPECS["MES"], 1)
            other = self.nb["walk"](kept, dates, rule, SPECS["MES"], 1)
            stressed = diagnose(kept, dates, rule, SPECS["MES"], 2)
            stressed_walk = self.nb["walk"](kept, dates, rule, SPECS["MES"], 2)
            for field in FIELDS:
                self.assertEqual(row[field], other[field], rule.name + " " + field)
            self.assertEqual(stressed["net_usd"], stressed_walk["net_usd"])
            self.assertEqual(row["net_usd"], row["gross_usd"] - row["costs_usd"])
            found[rule.name] = row
        self.assertEqual(found["gap-continue"]["round_trips"], 1)
        self.assertEqual(found["late-m30"]["round_trips"], 1)
        self.assertEqual(found["open-continue"]["round_trips"], 1)
        self.assertEqual(found["failed-break"]["round_trips"], 1)
        self.assertEqual(found["trend-break"]["round_trips"], 0)
        self.assertEqual(found["orb-hold"]["round_trips"], 0)
        self.assertEqual(found["midday-persist"]["round_trips"], 0)
        self.assertEqual([rule.name for rule in make_rules()], list(HYPOTHESES))
        for row in report["rows"]:
            self.assertFalse(row["selected"])
            self.assertTrue(row["screen_reasons"])

    def test_coverage_calendar_and_hard_paths(self) -> None:
        calendar = development_calendar()
        self.assertEqual(len(calendar), 124)
        self.assertEqual(calendar[0], date(2025, 12, 1))
        self.assertEqual(calendar[-1], date(2026, 5, 29))
        self.assertNotIn(date(2025, 12, 25), calendar)
        self.assertNotIn(date(2026, 6, 1), calendar)
        self.assertNotIn(date(2026, 9, 1), calendar)
        full = {day: () for day in calendar}
        complete = assess_coverage(full, [], [])
        self.assertEqual(complete["status"], "complete")
        self.assertEqual(complete["expected_count"], 124)
        missing_day = calendar[10]
        dropped = {day: () for day in calendar if day != missing_day}
        one = assess_coverage(dropped, [], [])
        self.assertEqual(one["status"], "partial")
        self.assertEqual(one["missing"], [missing_day])
        self.assertEqual(one["expected_count"], 124)
        january = {day: () for day in calendar if day.month != 1}
        month = assess_coverage(january, [], [])
        self.assertEqual(month["status"], "partial")
        self.assertGreater(len(month["missing"]), 15)
        self.assertTrue(all(day.month == 1 for day in month["missing"]))
        zone = _zone()
        extra = dict(full)
        extra[date(2026, 6, 2)] = ()
        outside = assess_coverage(extra, ["2026-01-02:incomplete"], [
            {"end": datetime(2025, 11, 28, 10, 0, tzinfo=zone)},
            {"end": datetime(2026, 8, 3, 10, 0, tzinfo=zone)},
            {"end": datetime(2026, 9, 15, 10, 0, tzinfo=zone)},
        ])
        self.assertEqual(outside["status"], "partial")
        self.assertIn(date(2026, 6, 2), outside["extras"])
        self.assertIn(date(2026, 8, 3), outside["outside"])
        self.assertIn(date(2026, 9, 15), outside["outside"])
        self.assertEqual(outside["reasons"].get("incomplete"), 1)

        def bars(session, price, contract, close=time(16, 0), mutate=None):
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

        class _Enter:
            name = "enter"

            def targets(self, history, view):
                del view
                if history["SYN-M"][-1].bar_index == 0:
                    return {"SYN-M": 1}
                return {"SYN-M": 0}

        stop_day = date(2025, 12, 2)
        stop_kept = {stop_day: tuple(bars(
            stop_day, 5000.0, "MESZ25",
            mutate=lambda index, open_price, high, low, close_price: (
                (5000.0, 5000.25, 4997.5, 4998.0) if index == 40 else (open_price, high, low, close_price)
            ),
        ))}
        self.assertTrue(_walk_matches(stop_kept, (stop_day,), _Enter(), SPECS["MES"], {stop_day: 0}))
        stopped = diagnose(stop_kept, (stop_day,), _Enter(), SPECS["MES"], 1, index_of={stop_day: 0})
        walked = self.nb["walk"](stop_kept, (stop_day,), _Enter(), SPECS["MES"], 1, index_of={stop_day: 0})
        self.assertGreater(stopped["exits"]["stop"], 0)
        self.assertEqual(stopped["net_usd"], walked["net_usd"])
        self.assertLess(stopped["net_usd"], 0)

        first, second = date(2025, 12, 10), date(2025, 12, 12)
        self.assertNotEqual(contract_for(first, "MES"), contract_for(second, "MES"))
        roll_kept = {
            first: tuple(bars(first, 5000.0, contract_for(first, "MES"))),
            second: tuple(bars(second, 5200.0, contract_for(second, "MES"))),
        }
        roll_index = {first: 0, second: 2}
        for rule in _rules():
            self.assertTrue(_walk_matches(roll_kept, (first, second), rule, SPECS["MES"], roll_index))
            other = self.nb["walk"](roll_kept, (first, second), rule, SPECS["MES"], 1, index_of=roll_index)
            mine = walk(roll_kept, (first, second), rule, SPECS["MES"], 1, index_of=roll_index)
            self.assertEqual(mine["round_trips"], other["round_trips"])
            self.assertEqual(mine["gross_usd"], other["gross_usd"])

        gap_kept = {
            date(2025, 12, 1): tuple(bars(date(2025, 12, 1), 5000.0, "MESZ25")),
            date(2025, 12, 3): tuple(bars(date(2025, 12, 3), 5100.0, "MESZ25")),
        }
        hole = {date(2025, 12, 1): 0, date(2025, 12, 3): 2}
        holed = diagnose(gap_kept, tuple(gap_kept), LateMicro("late-m30"), SPECS["MES"], 1, index_of=hole)
        bridged = diagnose(gap_kept, tuple(gap_kept), LateMicro("late-m30"), SPECS["MES"], 1, index_of=None)
        self.assertNotEqual(holed["round_trips"], bridged["round_trips"])
        self.assertEqual(
            holed["round_trips"],
            self.nb["walk"](gap_kept, tuple(gap_kept), self.nb["LateMicro"]("late-m30"), SPECS["MES"], 1, index_of=hole)["round_trips"],
        )

        early, prior = date(2025, 12, 24), date(2025, 12, 23)
        self.assertEqual(contract_for(early, "MES"), "MESH26")
        prepared, rejected = prepare_sessions(
            bars(prior, 5000.0, contract_for(prior, "MES"))
            + bars(early, 5000.0, contract_for(early, "MES"), close=time(13, 0)),
            SPECS["MES"],
        )
        self.assertEqual(rejected, [])
        self.assertLess(len(prepared[early]), 390)
        early_index = {prior: 0, early: 1}
        for rule in _rules():
            self.assertTrue(_walk_matches(prepared, (prior, early), rule, SPECS["MES"], early_index))
            mine = diagnose(prepared, (prior, early), rule, SPECS["MES"], 1, index_of=early_index)
            other = self.nb["walk"](prepared, (prior, early), rule, SPECS["MES"], 1, index_of=early_index)
            self.assertEqual(mine["max_drawdown_usd"], other["max_drawdown_usd"])
            self.assertEqual(mine["net_usd"], other["net_usd"])

    def test_in_window_closed_raw_dates_do_not_fail_a_complete_calendar(self) -> None:
        calendar = development_calendar()
        self.assertEqual(len(calendar), 124)
        zone = _zone()
        kept = {day: () for day in calendar}
        closed_inside = (
            date(2025, 12, 25),
            date(2026, 1, 1),
            date(2026, 1, 19),
            date(2026, 2, 16),
            date(2026, 4, 3),
            date(2026, 5, 25),
        )
        for day in closed_inside:
            self.assertIn(day, CLOSED)
            self.assertNotIn(day, calendar)
        raw = []
        for day in closed_inside:
            raw.append({"end": datetime(day.year, day.month, day.day, 10, 0, tzinfo=zone)})
            raw.append({"end": datetime(day.year, day.month, day.day, 10, 1, tzinfo=zone)})
        raw.append({"end": datetime(2026, 1, 19, 18, 0, tzinfo=timezone.utc)})
        covered = assess_coverage(kept, [], raw)
        self.assertEqual(covered["status"], "complete")
        self.assertEqual(covered["expected_count"], 124)
        self.assertEqual(covered["outside"], [])
        self.assertEqual(covered["extras"], [])
        self.assertEqual(covered["missing"], [])
        self.assertEqual(covered["ignored_closed"], list(closed_inside))
        self.assertEqual(covered["ignored_closed_minutes"], 13)
        self.assertIn(date(2026, 1, 19), covered["ignored_closed"])
        self.assertIn(date(2026, 2, 16), covered["ignored_closed"])
        self.assertIn(date(2026, 5, 25), covered["ignored_closed"])
        text = _coverage_text("MES", covered)
        self.assertIn("status=complete", text)
        self.assertIn("expected=124", text)
        self.assertIn("ignored_closed=6", text)
        self.assertIn("ignored_closed_minutes=13", text)
        self.assertIn("2026-01-19", text)
        self.assertIn("2026-02-16", text)
        self.assertIn("2026-05-25", text)

        clean_minutes = fixture_minutes()
        dirty_minutes = list(clean_minutes) + raw
        clean_kept, clean_rejected = prepare_sessions(clean_minutes, SPECS["MES"])
        dirty_kept, dirty_rejected = prepare_sessions(dirty_minutes, SPECS["MES"])
        self.assertEqual(clean_rejected, [])
        self.assertEqual(dirty_rejected, [])
        self.assertEqual(set(clean_kept), set(dirty_kept))
        for day in closed_inside:
            self.assertNotIn(day, dirty_kept)
        dates = tuple(sorted(clean_kept))
        for rule in _rules():
            clean = diagnose(clean_kept, dates, rule, SPECS["MES"], 1)
            dirty = diagnose(dirty_kept, dates, rule, SPECS["MES"], 1)
            for field in FIELDS:
                self.assertEqual(clean[field], dirty[field], rule.name + " " + field)

        june = assess_coverage(kept, [], raw + [
            {"end": datetime(2026, 6, 19, 10, 0, tzinfo=zone)},
        ])
        self.assertEqual(june["status"], "partial")
        self.assertIn(date(2026, 6, 19), june["outside"])
        self.assertNotIn(date(2026, 6, 19), june["ignored_closed"])
        self.assertEqual(june["expected_count"], 124)
        weekend = assess_coverage(kept, [], raw + [
            {"end": datetime(2026, 1, 17, 10, 0, tzinfo=zone)},
        ])
        self.assertEqual(weekend["status"], "partial")
        self.assertIn(date(2026, 1, 17), weekend["outside"])
        self.assertEqual(date(2026, 1, 17).weekday(), 5)
        extra_kept = dict(kept)
        extra_kept[date(2026, 1, 19)] = raw[:1]
        extra = assess_coverage(extra_kept, [], raw)
        self.assertEqual(extra["status"], "partial")
        self.assertIn(date(2026, 1, 19), extra["extras"])
        missing_day = calendar[10]
        dropped = {day: () for day in calendar if day != missing_day}
        missing = assess_coverage(dropped, [], raw)
        self.assertEqual(missing["status"], "partial")
        self.assertEqual(missing["missing"], [missing_day])
        self.assertEqual(missing["expected_count"], 124)
        rejected = assess_coverage(kept, ["2026-01-02:conflict"], raw)
        self.assertEqual(rejected["status"], "partial")
        refused = _score_kept(
            "MES", {}, (), "history", "partial",
            june["expected_count"], june["index_of"], june,
        )
        self.assertEqual(len(refused), 7)
        for row in refused:
            self.assertEqual(row["expected_sessions"], 124)
            self.assertFalse(row["scored"])
            self.assertFalse(row["selected"])
        self.assertIn("ignored_closed=6", _coverage_text("MES", june))
        self.assertIn("outside=1", _coverage_text("MES", june))
        self.assertIn("2026-06-19", _coverage_text("MES", june))

    def test_failed_closed_coverage_still_blocks_mnq(self) -> None:
        calls = []
        zone = _zone()

        def fake_fetch(ticker):
            calls.append(ticker)
            return {
                "history_requests": 1,
                "failures": 0,
                "minutes": [{"end": datetime(2026, 6, 19, 10, 0, tzinfo=zone)}],
                "listings": [],
            }

        def fake_prepare(minutes, spec, listings=None):
            del minutes, spec, listings
            return {day: () for day in development_calendar()}, []

        original_fetch = qc_report.fetch_free_history
        original_prepare = qc_report.prepare_sessions
        qc_report.fetch_free_history = fake_fetch
        qc_report.prepare_sessions = fake_prepare
        try:
            report = run(True, compare=True)
        finally:
            qc_report.fetch_free_history = original_fetch
            qc_report.prepare_sessions = original_prepare
        self.assertEqual(calls, ["MES"])
        self.assertEqual(qc_history.REQUEST_MODE, "smoke")
        self.assertTrue(report["coverage_lines"])
        self.assertIn("status=partial", report["coverage_lines"][0])
        self.assertIn("ignored_closed=0", report["coverage_lines"][0])
        self.assertIn("2026-06-19", report["coverage_lines"][0])
        self.assertTrue(all(row["expected_sessions"] == 124 for row in report["rows"]))
        self.assertTrue(all(row["scored"] is False for row in report["rows"]))
        self.assertNotIn("MNQ", "".join(report["coverage_lines"]))

    def test_window_lock_restores_the_smoke_bounds(self) -> None:
        assert_development_bounds(date(2025, 12, 1), date(2026, 5, 31))
        for start, end in (
            (date(2025, 12, 1), date(2026, 6, 1)),
            (date(2025, 12, 1), date(2026, 8, 31)),
            (date(2026, 9, 1), date(2026, 11, 28)),
        ):
            with self.assertRaises(RuntimeError):
                assert_development_bounds(start, end)
        saved = snapshot_window()
        try:
            start, end = lock_development_window()
            self.assertEqual(start.isoformat(), "2025-12-01")
            self.assertEqual(end.isoformat(), "2026-05-31")
            self.assertEqual(qc_history.HOLDOUT_START, "2026-06-01")
        finally:
            restore_window(saved)
        self.assertEqual(qc_history.REQUEST_MODE, "smoke")
        self.assertEqual(qc_history.HOLDOUT_START, "2026-09-01")

    def test_authorized_history_is_mes_only_and_stops_at_june(self) -> None:
        blank = _blank("qc-auth")
        log = blank / "calls.txt"
        log.write_text("")
        (blank / "AlgorithmImports.py").write_text(FAKE)
        (blank / "drive.py").write_text(
            "import research_entry\n"
            "research_entry.AUTHORIZE_DEVELOPMENT = True\n"
            "research_entry.COMPARE_MNQ = False\n"
            "research_entry.main()\n"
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
        calls = log.read_text()
        self.assertIn("history_requested=True", proc.stdout)
        self.assertIn("scored=False", proc.stdout)
        self.assertIn("data_status=partial", proc.stdout)
        self.assertIn("expected_sessions=124", proc.stdout)
        self.assertNotIn("symbol=MNQ", proc.stdout)
        self.assertNotIn("NASDAQ", calls)
        histories = [line for line in calls.splitlines() if line.startswith("history ")]
        self.assertTrue(histories)
        for line in histories:
            start = line.split()[2]
            end = line.split()[3]
            self.assertGreaterEqual(start[:10], "2025-12-01")
            self.assertLess(start[:10], "2026-06-01")
            self.assertLessEqual(end[:10], "2026-06-01")
            self.assertNotIn("2026-08", line)
            self.assertNotIn("2026-09", line)

    def test_mnq_is_requested_only_after_a_complete_mes_pass(self) -> None:
        calls = []

        def fake_fetch(ticker):
            calls.append(ticker)
            return {"history_requests": 1, "failures": 0, "minutes": [], "listings": []}

        def fake_assess(kept, rejected, minutes):
            del kept, rejected, minutes
            complete = calls == ["MES"]
            return {
                "status": "complete" if complete else "partial",
                "expected_count": 124,
                "kept_count": 124 if complete else 0,
                "index_of": {},
                "expected_dates": (),
                "missing": [],
                "extras": [],
                "outside": [],
                "rejected": [],
                "reasons": {},
            }

        original_fetch = qc_report.fetch_free_history
        original_assess = qc_report.assess_coverage
        qc_report.fetch_free_history = fake_fetch
        qc_report.assess_coverage = fake_assess
        try:
            skipped = run(True, compare=True)
            self.assertEqual(calls, ["MES", "MNQ"])
            self.assertTrue(all(row["selected"] is False for row in skipped["rows"]))
            calls.clear()
            run(True, compare=False)
            self.assertEqual(calls, ["MES"])
            calls.clear()
            qc_report.assess_coverage = lambda kept, rejected, minutes: {
                "status": "partial",
                "expected_count": 124,
                "kept_count": 0,
                "index_of": {},
                "expected_dates": (),
                "missing": [],
                "extras": [],
                "outside": [],
                "rejected": [],
                "reasons": {},
            }
            run(True, compare=True)
            self.assertEqual(calls, ["MES"])
        finally:
            qc_report.fetch_free_history = original_fetch
            qc_report.assess_coverage = original_assess
        self.assertEqual(qc_history.REQUEST_MODE, "smoke")
        self.assertEqual(qc_history.HOLDOUT_START, "2026-09-01")

    def _assert_static(self, path: Path, text: str) -> None:
        tree = ast.parse(text)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self.assertNotIn(node.func.id, FORBIDDEN_CALLS, path.name)
            modules = []
            if isinstance(node, ast.Import):
                modules = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module.split(".")[0]]
            for name in modules:
                self.assertNotIn(name, FORBIDDEN_MODULES, path.name)
                if name == "AlgorithmImports":
                    self.assertEqual(path.name, "qc_history.py")
                    self.assertEqual(self._enclosing_function(tree, node), "_qc")
        for stmt in tree.body:
            self.assertFalse(
                isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call),
                path.name,
            )

    def _enclosing_function(self, tree: ast.AST, target: ast.AST) -> str:
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and target in ast.walk(node):
                return node.name
        return ""


class ManifestTests(unittest.TestCase):
    def test_manifest_hashes_match_the_files(self) -> None:
        manifest = (QC / "MANIFEST.md").read_text()
        for path in sorted(QC.glob("*.py")):
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            row = "| `{0}` | {1} | {2} | `{3}` |".format(
                path.name, len(data.decode()), len(data), digest
            )
            self.assertIn(row, manifest)


if __name__ == "__main__":
    unittest.main()
