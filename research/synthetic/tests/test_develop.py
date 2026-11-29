"""Development runner fixtures. No market request is made."""

from __future__ import annotations

import hashlib
import random
import subprocess
import sys
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

from research.synthetic.candidate_gate import PHASE18_SHA256, block_interval
from research.synthetic.tests.test_qc_cell import FAKE

CELL = Path("research/synthetic/templates/qc_develop.py").resolve()
NOTEBOOK = Path("research/synthetic/templates/qc_free_research.py").resolve()


def _load():
    namespace = {"__name__": "qc_develop_under_test"}
    text = CELL.read_text()
    stripped = text.rstrip()
    if stripped.endswith("main()"):
        text = stripped[: -len("main()")].rstrip() + "\n"
    exec(text, namespace)
    return namespace


class DevelopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ns = _load()

    def test_embed_is_the_phase18_notebook(self) -> None:
        nb = self.ns["load_phase18"]()
        raw = self.ns["_phase18_bytes"]()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), PHASE18_SHA256)
        self.assertEqual(raw, NOTEBOOK.read_bytes())
        self.assertIn("prepare_sessions", nb)
        self.assertIn("walk", nb)

    def test_default_fixture_requests_nothing(self) -> None:
        blank = Path("/tmp") / ("qc-develop-" + str(random.randrange(1_000_000_000)))
        blank.mkdir()
        env = subprocess.os.environ.copy()
        env["PYTHONPATH"] = ""
        proc = subprocess.run(
            [sys.executable, str(CELL)],
            cwd=blank,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        text = proc.stdout
        self.assertIn("history_requested=False", text)
        self.assertIn("history_requests=0", text)
        self.assertIn("development_window=2025-12-01:2026-05-31", text)
        self.assertIn("exclusive_end=2026-06-01T00:00 America/New_York", text)
        self.assertIn("qualified_trading_candidates=0", text)
        self.assertIn("bounded_variant=none", text)
        self.assertIn("frozen_pairs=6", text)
        self.assertIn("m2k=not_requested", text)
        self.assertIn("mgc=unregistered", text)
        self.assertIn("kept=4 expected=4", text)
        self.assertNotIn("symbol=MNQ", text)
        for name in ("trend-break", "late-m30", "orb-hold", "open-continue", "failed-break", "gap-continue", "midday-persist"):
            self.assertIn("rule=" + name, text)
        self.assertIn("rule=open-continue", text)
        self.assertIn("buckets=close:0,midday:0,open:1", text)
        self.assertIn("rule=late-m30", text)
        self.assertIn("buckets=close:1,midday:0,open:0", text)
        self.assertIn("rule=gap-continue", text)
        self.assertIn("regimes=gap_large:1,gap_small:0,no_prior:0", text)
        self.assertIn("rule=failed-break", text)
        self.assertIn("buckets=close:0,midday:1,open:0", text)
        self.assertIn("loss_class=cost_erosion", text)
        self.assertIn("net_usd=-3.50", text)
        self.assertIn("gross_usd=0.00", text)

    def test_rules_match_the_frozen_walk_and_stay_distinct(self) -> None:
        nb = self.ns["load_phase18"]()
        minutes = self.ns["fixture_minutes"](nb)
        kept, rejected = nb["prepare_sessions"](minutes, nb["SPECS"]["MES"])
        self.assertEqual(rejected, [])
        dates = tuple(sorted(kept))
        self.assertEqual(len(dates), 4)
        found = {}
        for rule in self.ns["_rules"](nb):
            row = self.ns["diagnose"](nb, kept, dates, rule, nb["SPECS"]["MES"], 1)
            other = nb["walk"](kept, dates, rule, nb["SPECS"]["MES"], 1)
            stressed = self.ns["diagnose"](nb, kept, dates, rule, nb["SPECS"]["MES"], 2)
            stressed_walk = nb["walk"](kept, dates, rule, nb["SPECS"]["MES"], 2)
            self.assertEqual(row["round_trips"], other["round_trips"])
            self.assertAlmostEqual(row["gross_usd"], other["gross_usd"])
            self.assertAlmostEqual(row["costs_usd"], other["costs_usd"])
            self.assertAlmostEqual(row["net_usd"], other["net_usd"])
            self.assertAlmostEqual(stressed["net_usd"], stressed_walk["net_usd"])
            self.assertAlmostEqual(row["commission_usd"] + row["slip_usd"], row["costs_usd"])
            self.assertAlmostEqual(row["net_usd"], row["gross_usd"] - row["costs_usd"])
            found[rule.name] = row
        self.assertEqual(found["open-continue"]["round_trips"], 1)
        self.assertEqual(found["open-continue"]["buckets"]["open"], 1)
        self.assertEqual(found["late-m30"]["buckets"]["close"], 1)
        self.assertEqual(found["gap-continue"]["regimes"]["gap_large"], 1)
        self.assertEqual(found["failed-break"]["buckets"]["midday"], 1)
        self.assertEqual(found["midday-persist"]["round_trips"], 0)
        self.assertEqual(found["trend-break"]["round_trips"], 0)
        self.assertEqual(found["orb-hold"]["round_trips"], 0)
        self.assertEqual(found["gap-continue"]["loss_class"], "cost_erosion")
        self.assertAlmostEqual(found["gap-continue"]["gross_usd"], 0.0)
        self.assertAlmostEqual(found["gap-continue"]["net_usd"], -3.5)
        interval = block_interval(found["gap-continue"]["session_nets"])
        self.assertEqual(interval, (found["gap-continue"]["block_low"], found["gap-continue"]["block_high"]))

    def test_coverage_is_the_exact_development_calendar(self) -> None:
        nb = self.ns["load_phase18"]()
        calendar = self.ns["development_calendar"](nb)
        self.assertEqual(len(calendar), 124)
        self.assertEqual(calendar[0], date(2025, 12, 1))
        self.assertEqual(calendar[-1], date(2026, 5, 29))
        self.assertNotIn(date(2025, 12, 25), calendar)
        self.assertNotIn(date(2026, 1, 1), calendar)
        self.assertNotIn(date(2026, 6, 1), calendar)
        self.assertNotIn(date(2026, 9, 1), calendar)
        full = {day: () for day in calendar}
        complete = self.ns["assess_coverage"](nb, full, [], [])
        self.assertEqual(complete["status"], "complete")
        self.assertEqual(complete["expected_count"], 124)
        self.assertEqual(complete["kept_count"], 124)
        missing_day = calendar[10]
        dropped = {day: () for day in calendar if day != missing_day}
        one = self.ns["assess_coverage"](nb, dropped, [], [])
        self.assertEqual(one["status"], "partial")
        self.assertIn(missing_day, one["missing"])
        self.assertEqual(one["expected_count"], 124)
        january = {day: () for day in calendar if day.month != 1}
        month = self.ns["assess_coverage"](nb, january, [], [])
        self.assertEqual(month["status"], "partial")
        self.assertTrue(all(day.month == 1 for day in month["missing"]))
        self.assertGreater(len(month["missing"]), 15)
        zone = nb["_zone"]()
        june = date(2026, 6, 2)
        early = date(2025, 11, 28)
        extra = dict(full)
        extra[june] = ()
        outside_minutes = [{
            "end": datetime(2025, 11, 28, 10, 0, tzinfo=zone),
        }, {
            "end": datetime(2026, 8, 3, 10, 0, tzinfo=zone),
        }, {
            "end": datetime(2026, 9, 15, 10, 0, tzinfo=zone),
        }]
        wrong = self.ns["assess_coverage"](nb, extra, ["2026-01-02:incomplete"], outside_minutes)
        self.assertEqual(wrong["status"], "partial")
        self.assertIn(june, wrong["extras"])
        self.assertIn(early, wrong["outside"])
        self.assertIn(date(2026, 8, 3), wrong["outside"])
        self.assertIn(date(2026, 9, 15), wrong["outside"])
        self.assertEqual(wrong["reasons"].get("incomplete"), 1)
        other = self.ns["assess_coverage"](nb, dropped, [], [])
        self.assertNotEqual(other["kept_count"], complete["kept_count"])
        self.assertEqual(other["expected_count"], complete["expected_count"])

    def test_frozen_rules_match_the_phase18_walker_on_hard_paths(self) -> None:
        from datetime import time

        nb = self.ns["load_phase18"]()
        zone = nb["_zone"]()

        def session_bars(session, price, contract, close=time(16, 0), mutate=None):
            cursor = datetime(session.year, session.month, session.day, 9, 31, tzinfo=zone)
            end = datetime(session.year, session.month, session.day, close.hour, close.minute, tzinfo=zone)
            found = []
            index = 0
            while cursor <= end:
                open_price, high, low, close_price = price, price + 0.25, price - 0.25, price
                if mutate is not None:
                    open_price, high, low, close_price = mutate(index, open_price, high, low, close_price)
                found.append(nb["_minute"](contract, cursor, open_price, high, low, close_price))
                cursor += timedelta(minutes=1)
                index += 1
            return found

        class _Enter:
            name = "enter"

            def targets(self, history, view):
                del view
                last = history["SYN-M"][-1]
                if last.bar_index == 0:
                    return {"SYN-M": 1}
                return {"SYN-M": 0}

        stop_day = date(2025, 12, 2)
        stop_bars = session_bars(
            stop_day,
            5000.0,
            "MESZ25",
            mutate=lambda index, open_price, high, low, close_price: (
                (5000.0, 5000.25, 4997.5, 4998.0) if index == 40 else (open_price, high, low, close_price)
            ),
        )
        kept = {stop_day: tuple(stop_bars)}
        dates = (stop_day,)
        index_of = {stop_day: 0}
        self.assertTrue(self.ns["_walk_matches"](nb, kept, dates, _Enter(), nb["SPECS"]["MES"], index_of))
        stopped = self.ns["diagnose"](nb, kept, dates, _Enter(), nb["SPECS"]["MES"], 1, index_of=index_of)
        walked = nb["walk"](kept, dates, _Enter(), nb["SPECS"]["MES"], 1, index_of=index_of)
        self.assertGreater(stopped["exits"]["stop"], 0)
        self.assertAlmostEqual(stopped["net_usd"], walked["net_usd"])
        self.assertLess(stopped["net_usd"], 0)

        first = date(2025, 12, 10)
        second = date(2025, 12, 12)
        self.assertNotEqual(nb["contract_for"](first, "MES"), nb["contract_for"](second, "MES"))
        roll_kept = {
            first: tuple(session_bars(first, 5000.0, nb["contract_for"](first, "MES"))),
            second: tuple(session_bars(second, 5200.0, nb["contract_for"](second, "MES"))),
        }
        roll_dates = (first, second)
        roll_index = {first: 0, second: 2}
        for rule in self.ns["_rules"](nb):
            self.assertTrue(self.ns["_walk_matches"](nb, roll_kept, roll_dates, rule, nb["SPECS"]["MES"], roll_index))
        combined = nb["walk"](roll_kept, roll_dates, nb["LateMicro"]("late-m30"), nb["SPECS"]["MES"], 1, index_of=roll_index)
        alone = nb["walk"]({second: roll_kept[second]}, (second,), nb["LateMicro"]("late-m30"), nb["SPECS"]["MES"], 1)
        self.assertEqual(combined["round_trips"], alone["round_trips"])

        gap_first = date(2025, 12, 1)
        gap_second = date(2025, 12, 3)
        gap_kept = {
            gap_first: tuple(session_bars(gap_first, 5000.0, "MESZ25")),
            gap_second: tuple(session_bars(gap_second, 5100.0, "MESZ25")),
        }
        hole = {gap_first: 0, gap_second: 2}
        adjacent = None
        holed = self.ns["diagnose"](
            nb, gap_kept, (gap_first, gap_second), nb["LateMicro"]("late-m30"), nb["SPECS"]["MES"], 1, index_of=hole
        )
        bridged = self.ns["diagnose"](
            nb, gap_kept, (gap_first, gap_second), nb["LateMicro"]("late-m30"), nb["SPECS"]["MES"], 1, index_of=adjacent
        )
        self.assertTrue(self.ns["_walk_matches"](
            nb, gap_kept, (gap_first, gap_second), nb["LateMicro"]("late-m30"), nb["SPECS"]["MES"], hole
        ))
        self.assertNotEqual(holed["round_trips"], bridged["round_trips"])

        early = date(2025, 12, 24)
        prior = date(2025, 12, 23)
        early_kept = {
            prior: tuple(session_bars(prior, 5000.0, nb["contract_for"](prior, "MES"))),
            early: tuple(session_bars(early, 5000.0, nb["contract_for"](early, "MES"), close=time(13, 0))),
        }
        prepared, rejected = nb["prepare_sessions"](
            early_kept[prior] + early_kept[early], nb["SPECS"]["MES"]
        )
        self.assertEqual(rejected, [])
        self.assertIn(early, prepared)
        self.assertLess(len(prepared[early]), 390)
        early_dates = (prior, early)
        early_index = {prior: 0, early: 1}
        for rule in self.ns["_rules"](nb):
            self.assertTrue(self.ns["_walk_matches"](
                nb, prepared, early_dates, rule, nb["SPECS"]["MES"], early_index
            ))

    def test_new_requests_cannot_enter_june_or_the_holdout(self) -> None:
        self.ns["assert_development_bounds"](date(2025, 12, 1), date(2026, 5, 31))
        with self.assertRaises(RuntimeError):
            self.ns["assert_development_bounds"](date(2025, 12, 1), date(2026, 6, 1))
        with self.assertRaises(RuntimeError):
            self.ns["assert_development_bounds"](date(2025, 12, 1), date(2026, 8, 31))
        with self.assertRaises(RuntimeError):
            self.ns["assert_development_bounds"](date(2026, 9, 1), date(2026, 11, 28))
        nb = self.ns["load_phase18"]()
        start, end = self.ns["lock_development_window"](nb)
        self.assertEqual(start.isoformat(), "2025-12-01")
        self.assertEqual(end.isoformat(), "2026-05-31")
        self.assertEqual(nb["HOLDOUT_START"], "2026-06-01")

    def test_compact_cell_matches_the_canonical_fixture(self) -> None:
        import ast

        compact = Path("research/synthetic/templates/qc_develop_compact.py")
        text = compact.read_text()
        self.assertLess(len(text), 45000)
        self.assertNotIn("import research", text)
        tree = ast.parse(text)
        imports = [node for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))]
        self.assertEqual(imports, [])
        blank = Path("/tmp") / ("qc-compact-" + str(random.randrange(1_000_000_000)))
        blank.mkdir()
        env = subprocess.os.environ.copy()
        env["PYTHONPATH"] = ""
        compact_proc = subprocess.run(
            [sys.executable, str(compact.resolve())],
            cwd=blank,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        canonical = subprocess.run(
            [sys.executable, str(CELL)],
            cwd=blank,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(compact_proc.returncode, 0, compact_proc.stderr)
        self.assertEqual(canonical.returncode, 0, canonical.stderr)
        self.assertTrue(compact_proc.stdout.startswith("compact_ok "))
        self.assertIn("uncompressed=99298", compact_proc.stdout)
        self.assertEqual(len(text), 34788)
        self.assertIn(PHASE18_SHA256, compact_proc.stdout)
        self.assertEqual(compact_proc.stdout.split("\n", 1)[1], canonical.stdout)
        self.assertIn("history_requested=False", compact_proc.stdout)
        self.assertIn("history_requests=0", compact_proc.stdout)

    def test_authorized_history_stops_at_june(self) -> None:
        blank = Path("/tmp") / ("qc-develop-auth-" + str(random.randrange(1_000_000_000)))
        blank.mkdir()
        log = blank / "calls.txt"
        log.write_text("")
        (blank / "AlgorithmImports.py").write_text(FAKE)
        cell = blank / "cell.py"
        source = Path("research/synthetic/templates/qc_develop_compact.py").read_text()
        cell.write_text(source.replace("AUTHORIZE_DEVELOPMENT = False", "AUTHORIZE_DEVELOPMENT = True", 1))
        env = subprocess.os.environ.copy()
        env["PYTHONPATH"] = str(blank)
        env["QC_CALL_LOG"] = str(log)
        proc = subprocess.run(
            [sys.executable, str(cell)],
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
        self.assertIn("status=partial", proc.stdout)
        self.assertNotIn("data_status=complete", proc.stdout)
        self.assertNotIn("data_status=development", proc.stdout)
        self.assertNotIn("symbol=MNQ", proc.stdout)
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
        self.assertNotIn("2026-08-", proc.stdout)
        self.assertNotIn("2026-09-", proc.stdout)


if __name__ == "__main__":
    unittest.main()
