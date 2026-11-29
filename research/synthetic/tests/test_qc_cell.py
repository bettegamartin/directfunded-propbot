"""The notebook cell runs with no repository on the path."""

from __future__ import annotations

import random
import subprocess
import sys
import unittest
from pathlib import Path

CELL = Path("research/synthetic/templates/qc_free_research.py").resolve()

FAKE = """import os
from datetime import datetime
from pathlib import Path

LOG = Path(os.environ["QC_CALL_LOG"])

def _log(line):
    LOG.write_text(LOG.read_text() + line + "\\n")

class Futures:
    class Indices:
        MicroSP500EMini = "MicroSP500EMini"
        MicroNASDAQ100EMini = "MicroNASDAQ100EMini"

class Resolution:
    MINUTE = "minute"
    TICK = "tick"

class TimeZones:
    NewYork = "America/New_York"

class Symbol:
    def __init__(self, value, expiry):
        self.value = value
        self.id = type("I", (), {"date": expiry})()

class QuantBook:
    def __init__(self):
        self.future_chain_provider = self
        self.symbol = Symbol("MES", datetime(2026, 3, 20))

    def set_time_zone(self, zone):
        _log("tz " + str(zone))

    def add_future(self, ticker):
        _log("add_future " + str(ticker))
        return self

    def get_future_contract_list(self, symbol, when):
        _log("chain " + when.date().isoformat())
        return [
            Symbol("MESZ25", datetime(2025, 12, 19)),
            Symbol("MESH26", datetime(2026, 3, 20)),
            Symbol("MESM26", datetime(2026, 6, 18)),
            Symbol("MESU26", datetime(2026, 9, 18)),
        ]

    def add_future_contract(self, symbol, fill_forward=True, resolution=None):
        _log("add_contract " + symbol.value + " fill_forward=" + str(fill_forward))

    def history(self, symbol, start, end, resolution):
        _log("history " + symbol.value + " " + start.date().isoformat() + " " + end.date().isoformat() + " " + str(resolution))
        if os.environ.get("QC_EMPTY") == "1":
            return []
        if symbol.value == "MESH26":
            class Frame:
                empty = False
                columns = ["open", "high", "low", "close"]
                def iterrows(self):
                    yield ((symbol.value, start), {"open": 5000.0, "high": 5000.25, "low": 4999.75, "close": 5000.0})
            return Frame()
        class Bar:
            pass
        bar = Bar()
        bar.Time = start
        bar.EndTime = start
        bar.Open = bar.High = bar.Low = bar.Close = 5000.0
        return [bar]
"""


def _blank() -> Path:
    path = Path("/tmp") / ("qc-cell-" + str(random.randrange(1_000_000_000)))
    path.mkdir()
    return path


def _run(script: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script)],
        cwd=script.parent,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


class CellTests(unittest.TestCase):
    def test_blank_directory_requests_nothing(self) -> None:
        blank = _blank()
        env = subprocess.os.environ.copy()
        env["PYTHONPATH"] = ""
        proc = _run(CELL, env)
        proc_cwd = subprocess.run(
            [sys.executable, str(CELL)],
            cwd=blank,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc_cwd.returncode, 0, proc_cwd.stderr)
        self.assertIn("history_requested=False", proc_cwd.stdout)
        self.assertIn("history_requests=0", proc_cwd.stdout)
        self.assertIn("net_usd=", proc_cwd.stdout)
        self.assertIn("qualified_trading_candidates=0", proc_cwd.stdout)
        self.assertNotIn("research.synthetic", proc_cwd.stderr)
        del proc

    def test_authorized_fake_book_stops_before_the_holdout(self) -> None:
        blank = _blank()
        log = blank / "calls.txt"
        log.write_text("")
        (blank / "AlgorithmImports.py").write_text(FAKE)
        cell = blank / "cell.py"
        cell.write_text(CELL.read_text().replace("AUTHORIZE_FREE_HISTORY = False", "AUTHORIZE_FREE_HISTORY = True", 1))
        env = subprocess.os.environ.copy()
        env["PYTHONPATH"] = str(blank)
        env["QC_CALL_LOG"] = str(log)
        proc = _run(cell, env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        text = log.read_text()
        self.assertIn("add_future MicroSP500EMini", text)
        self.assertIn("fill_forward=False", text)
        histories = [line for line in text.splitlines() if line.startswith("history ")]
        self.assertGreaterEqual(len(histories), 2)
        self.assertIn("history_requests={0}".format(len(histories)), proc.stdout)
        for line in histories:
            end = line.split()[3]
            self.assertLess(end, "2026-09-01")
            self.assertIn(" minute", line)
        self.assertNotIn("2026-09", text)
        self.assertNotIn("2026-10", text)
        self.assertNotIn("2026-11", text)

    def test_empty_history_does_not_change_resolution(self) -> None:
        blank = _blank()
        log = blank / "calls.txt"
        log.write_text("")
        (blank / "AlgorithmImports.py").write_text(FAKE)
        cell = blank / "cell.py"
        cell.write_text(CELL.read_text().replace("AUTHORIZE_FREE_HISTORY = False", "AUTHORIZE_FREE_HISTORY = True", 1))
        env = subprocess.os.environ.copy()
        env["PYTHONPATH"] = str(blank)
        env["QC_CALL_LOG"] = str(log)
        env["QC_EMPTY"] = "1"
        proc = _run(cell, env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("No paid fallback", proc.stdout)
        self.assertNotIn("tick", log.read_text())


if __name__ == "__main__":
    unittest.main()
