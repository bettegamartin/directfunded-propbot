"""Development runner fixtures. No market request is made."""

from __future__ import annotations

import hashlib
import random
import subprocess
import sys
import unittest
from datetime import date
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
        raw = __import__("binascii").a2b_base64(self.ns["_EMBEDDED"].encode("ascii"))
        self.assertEqual(hashlib.sha256(raw).hexdigest(), PHASE18_SHA256)
        self.assertEqual(raw, NOTEBOOK.read_bytes())
        self.assertEqual(self.ns["PHASE18_SHA256"], PHASE18_SHA256)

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

    def test_authorized_history_stops_at_june(self) -> None:
        blank = Path("/tmp") / ("qc-develop-auth-" + str(random.randrange(1_000_000_000)))
        blank.mkdir()
        log = blank / "calls.txt"
        log.write_text("")
        (blank / "AlgorithmImports.py").write_text(FAKE)
        cell = blank / "cell.py"
        cell.write_text(CELL.read_text().replace("AUTHORIZE_DEVELOPMENT = False", "AUTHORIZE_DEVELOPMENT = True", 1))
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
