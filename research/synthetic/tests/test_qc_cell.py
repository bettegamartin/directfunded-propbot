"""The notebook cell matches the frozen rules and does not request the holdout."""

from __future__ import annotations

import random
import subprocess
import sys
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

from research.synthetic.book import COST_TICKS, HOLD_CAP, OrbHold, TrendBreak
from research.synthetic.minute_book import contract_for as minute_contract
from research.synthetic.minute_book import stop_fill as minute_stop
from research.synthetic.rth import ENTRY_DECISION_BAR, ROUND_TRIP_TICKS, LateMicro
from research.synthetic.types import Bar, StrategyView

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

class TradeBar:
    pass

class QuoteBar:
    pass

class SymbolRepresentation:
    @staticmethod
    def parse_future_symbol(ticker, year=None):
        _log("parse " + ticker)
        code = ticker[-3:]
        expiry = {
            "Z25": datetime(2025, 12, 19),
            "H26": datetime(2026, 3, 20),
            "M26": datetime(2026, 6, 18),
            "U26": datetime(2026, 9, 18),
        }[code]
        return Symbol(ticker, expiry)

class Market:
    CME = "CME"

class SymbolType:
    @staticmethod
    def create_future(ticker, market, expiry):
        _log("create_future " + ticker + " " + str(market) + " " + expiry.date().isoformat())
        return Symbol(ticker, expiry)


class Symbol:
    def __init__(self, value, expiry):
        self.value = value
        self.id = type("I", (), {"date": expiry})()

    @staticmethod
    def create_future(ticker, market, expiry):
        _log("create_future " + ticker + " " + str(market) + " " + expiry.date().isoformat())
        return Symbol(ticker, expiry)

class QuantBook:
    def __init__(self):
        self.future_chain_provider = self
        self.symbol = Symbol("MES", datetime(2026, 3, 20))
        self.history = _History(self)

    def set_time_zone(self, zone):
        _log("tz " + str(zone))

    def add_future(self, ticker):
        _log("add_future " + str(ticker))
        self.symbol = Symbol(str(ticker), datetime(2026, 3, 20))
        return self

    def get_future_contract_list(self, symbol, when):
        _log("chain " + when.date().isoformat())
        if os.environ.get("QC_EMPTY_CHAIN") == "1":
            return []
        if os.environ.get("QC_BAD_DAY") == "1":
            return [Symbol("MES18U26", datetime(2026, 9, 17))]
        if os.environ.get("QC_LEAN") == "1":
            if "NASDAQ" in str(symbol.value):
                return [Symbol("MNQ18U26", datetime(2026, 9, 18))]
            return [Symbol("MES18U26", datetime(2026, 9, 18))]
        if "NASDAQ" in str(symbol.value):
            return [
                Symbol("MNQH26", datetime(2026, 3, 20)),
                Symbol("MNQM26", datetime(2026, 6, 18)),
                Symbol("MNQU26", datetime(2026, 9, 18)),
            ]
        return [
            Symbol("MESZ25", datetime(2025, 12, 19)),
            Symbol("MESH26", datetime(2026, 3, 20)),
            Symbol("MESM26", datetime(2026, 6, 18)),
            Symbol("MESU26", datetime(2026, 9, 18)),
        ]

    def add_future_contract(self, symbol, fill_forward=True):
        _log("add_contract " + symbol.value + " fill_forward=" + str(fill_forward))

    def _history(self, symbol, start, end, resolution, typed):
        _log(
            "history "
            + symbol.value
            + " "
            + start.isoformat()
            + " "
            + end.isoformat()
            + " "
            + str(resolution)
            + " "
            + typed
        )
        if os.environ.get("QC_EMPTY") == "1":
            return []
        if os.environ.get("QC_LEAN") == "1":
            return _lean_day(start, end)
        if os.environ.get("QC_FRAME") == "1":
            class Frame:
                empty = False
                def iterrows(self):
                    yield (start, {"open": 5000.0, "high": 5000.25, "low": 4999.75, "close": 5000.0})
            return Frame()
        class Bar:
            pass
        bar = Bar()
        bar.time = start
        bar.end_time = start
        bar.open = bar.high = bar.low = bar.close = 5000.0
        bar.is_fill_forward = False
        return [bar]

def _lean_day(start, end):
    from datetime import timedelta
    class Bar:
        pass
    bars = []
    day = start.date()
    while day < end.date():
        if day.weekday() < 5:
            cursor = datetime(day.year, day.month, day.day, 9, 31)
            stop = datetime(day.year, day.month, day.day, 17, 0)
            while cursor <= stop:
                bar = Bar()
                bar.end_time = cursor
                bar.open = bar.high = bar.low = bar.close = 5000.0
                bar.bid = type("Q", (), {"close": 4999.75})()
                bar.ask = type("Q", (), {"close": 5000.25})()
                bar.is_fill_forward = False
                bars.append(bar)
                cursor += timedelta(minutes=1)
        day += timedelta(days=1)
    return bars

class _History:
    def __init__(self, book):
        self.book = book

    def __getitem__(self, kind):
        name = getattr(kind, "__name__", "TradeBar")
        def run(symbol, start, end, resolution):
            return self.book._history(symbol, start, end, resolution, name)
        return run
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


def _load():
    namespace = {"__name__": "qc_cell_under_test"}
    exec(CELL.read_text(), namespace)
    return namespace


class CellTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ns = _load()

    def test_blank_directory_requests_nothing(self) -> None:
        blank = _blank()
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
        self.assertIn("history_requested=False", proc.stdout)
        self.assertIn("history_requests=0", proc.stdout)
        self.assertIn("cloud_runtime_verified=False", proc.stdout)
        self.assertIn("rule=trend-break", proc.stdout)
        self.assertIn("data_status=no_trades", proc.stdout)
        self.assertIn("net_usd=1.50", proc.stdout)
        self.assertIn("cost2x_net_usd=-2.00", proc.stdout)
        self.assertIn("qualified_trading_candidates=0", proc.stdout)
        self.assertIn("bars_exported=0", proc.stdout)
        self.assertNotIn("symbol=MNQ", proc.stdout)
        self.assertNotIn("research.synthetic", proc.stderr)

    def test_authorized_requests_stop_at_the_holdout_midnight(self) -> None:
        text, output = self._authorized(False, False)
        self.assertIn("add_future MicroSP500EMini", text)
        self.assertIn("fill_forward=False", text)
        self.assertIn("TradeBar", text)
        histories = [line for line in text.splitlines() if line.startswith("history ")]
        self.assertGreaterEqual(len(histories), 2)
        self.assertIn("history_requests={0}".format(len(histories)), output)
        trade_lines = []
        for line in histories:
            parts = line.split()
            start, end, resolution, typed = parts[2], parts[3], parts[4], parts[5]
            self.assertIn(typed, ("TradeBar", "QuoteBar"))
            if typed == "TradeBar":
                trade_lines.append(line)
            self.assertIn("T00:00:00", start)
            self.assertIn("T00:00:00", end)
            self.assertLess(start, "2026-09-01")
            self.assertLessEqual(end[:10], "2026-09-01")
            self.assertEqual(resolution, "minute")
        self.assertGreaterEqual(len(trade_lines), 2)
        self.assertNotIn("tick", text.lower().split("history")[-1])
        self.assertNotIn("symbol=MNQ", output)

    def test_empty_history_fails_closed(self) -> None:
        text, output = self._authorized(True, False)
        self.assertIn("No paid fallback", output)
        self.assertIn("fail_closed=True", output)
        self.assertIn("data_status=request_failed", output)
        self.assertNotIn("data_status=no_trades", output)
        self.assertNotIn(" tick", text)

    def test_constants_and_stops_match_the_reference(self) -> None:
        self.assertEqual(self.ns["ROUND_TRIP_TICKS"], ROUND_TRIP_TICKS)
        self.assertEqual(self.ns["COST_TICKS"], COST_TICKS)
        self.assertEqual(self.ns["HOLD_CAP"], HOLD_CAP)
        self.assertEqual(self.ns["ENTRY_DECISION_BAR"], ENTRY_DECISION_BAR)
        self.assertEqual(self.ns["contract_for"](date(2024, 3, 1), "MES"), minute_contract(date(2024, 3, 1)))
        self.assertEqual(self.ns["contract_for"](date(2024, 3, 8), "MES"), minute_contract(date(2024, 3, 8)))
        self.assertEqual(self.ns["stop_fill"](4999.0, 4997.5, 4999.5, 1, 4998.0), minute_stop(4999.0, 4997.5, 4999.5, 1, 4998.0))
        naive = datetime(2024, 1, 16, 9, 31)
        local = self.ns["as_new_york"](naive)
        self.assertEqual(local.hour, 9)
        self.assertEqual(local.minute, 31)
        self.assertEqual(local.utcoffset(), timedelta(hours=-5))

    def test_frame_time_is_the_bar_end(self) -> None:
        class Frame:
            empty = False

            def iterrows(self):
                yield (datetime(2024, 1, 16, 9, 31), {"open": 5000.0, "high": 5000.25, "low": 4999.75, "close": 5000.0})

        bars = self.ns["bars_from_history"](Frame(), "MESH24")
        self.assertEqual(bars[0]["end"].hour, 9)
        self.assertEqual(bars[0]["end"].minute, 31)

        class Typed:
            time = datetime(2024, 1, 16, 9, 30)
            end_time = datetime(2024, 1, 16, 9, 31)
            open = 5000.0
            high = 5000.25
            low = 4999.75
            close = 5000.0

        typed = self.ns["bars_from_history"]([Typed()], "MESH24")
        self.assertEqual(typed[0]["end"].minute, 31)

        class StartOnly:
            time = datetime(2024, 1, 16, 9, 30)
            open = 5000.0
            high = 5000.25
            low = 4999.75
            close = 5000.0

        self.assertEqual(self.ns["bars_from_history"]([StartOnly()], "MESH24"), [])

    def test_rules_match_on_nonflat_sessions(self) -> None:
        bars = _break_history()
        view = StrategyView({self.ns["SYN"]: 0}, {self.ns["SYN"]: 0})
        cell_view = self.ns["View"]({self.ns["SYN"]: 0}, {self.ns["SYN"]: 0})
        pairs = (
            (self.ns["TrendBreak"]("trend-break"), TrendBreak("trend-break")),
            (self.ns["LateMicro"]("late-m30"), LateMicro("late-m30")),
            (self.ns["OrbHold"]("orb-hold"), OrbHold("orb-hold")),
        )
        for cell_rule, reference in pairs:
            for end in range(1, len(bars) + 1):
                history = {"SYN-M": tuple(bars[:end])}
                self.assertEqual(cell_rule.targets(history, cell_view), reference.targets(history, view))
        self.assertEqual(TrendBreak("trend-break").targets({"SYN-M": tuple(bars)}, view)["SYN-M"], 1)
        later = tuple(bars) + (_tick(5, 2, 20100, 20104, 20090, 20100),)
        self.assertEqual(TrendBreak("trend-break").targets({"SYN-M": later}, view)["SYN-M"], 0)
        self.assertEqual(self.ns["TrendBreak"]("trend-break").targets({"SYN-M": later}, cell_view)["SYN-M"], 0)
        opening = _tick(0, 0, 90, 100, 90, 95)
        trigger = _tick(0, 1, 95, 104, 95, 104)
        orb_bars = {"SYN-M": (opening, trigger)}
        held = StrategyView({"SYN-M": 1}, {"SYN-M": 7})
        capped = StrategyView({"SYN-M": 1}, {"SYN-M": 8})
        self.assertEqual(OrbHold("orb-hold").targets(orb_bars, held)["SYN-M"], 1)
        self.assertEqual(OrbHold("orb-hold").targets(orb_bars, capped)["SYN-M"], 0)
        self.assertEqual(
            self.ns["OrbHold"]("orb-hold").targets(orb_bars, self.ns["View"]({"SYN-M": 1}, {"SYN-M": 8}))["SYN-M"],
            0,
        )

    def test_late_signal_uses_the_prior_close(self) -> None:
        bars = []
        for index in range(13):
            bars.append(_tick(0, index, 20000, 20002, 19998, 20000))
        bars.append(_tick(1, 0, 100, 20000, 100, 20000))
        for index in range(1, 12):
            bars.append(_tick(1, index, 20000, 20002, 19998, 20000))
        view = StrategyView({}, {})
        cell_view = self.ns["View"]({}, {})
        self.assertEqual(LateMicro("late-m30").targets({"SYN-M": tuple(bars)}, view)["SYN-M"], 0)
        self.assertEqual(self.ns["LateMicro"]("late-m30").targets({"SYN-M": tuple(bars)}, cell_view)["SYN-M"], 0)

    def test_pending_exit_and_flip_use_the_next_open(self) -> None:
        kept = {date(2024, 1, 16): _priced_day(date(2024, 1, 16), "MESH24")}
        dates = (date(2024, 1, 16),)
        spec = self.ns["SPECS"]["MES"]
        exited = self.ns["walk"](kept, dates, _ExitSoon(), spec, 1)
        self.assertAlmostEqual(exited["gross_usd"], 10.0)
        self.assertEqual(exited["round_trips"], 1)
        flipped = self.ns["walk"](kept, dates, _Flip(), spec, 1)
        self.assertEqual(flipped["round_trips"], 2)
        self.assertAlmostEqual(flipped["costs_usd"], 7.0)

    def test_gap_across_sessions_is_not_profit(self) -> None:
        first = _flat_day(date(2024, 1, 16), "MESH24", 5000.0)
        second = _flat_day(date(2024, 1, 17), "MESM24", 4800.0)
        kept = {date(2024, 1, 16): first, date(2024, 1, 17): second}
        result = self.ns["walk"](kept, (date(2024, 1, 16), date(2024, 1, 17)), self.ns["LateMicro"]("late-m30"), self.ns["SPECS"]["MES"], 1)
        self.assertEqual(result["round_trips"], 0)
        self.assertAlmostEqual(result["gross_usd"], 0.0)
        carried = self.ns["walk"](kept, (date(2024, 1, 16), date(2024, 1, 17)), _AlwaysLong(), self.ns["SPECS"]["MES"], 1)
        self.assertAlmostEqual(carried["gross_usd"], 0.0)

    def test_incomplete_duplicate_and_holiday_sessions_are_rejected(self) -> None:
        spec = self.ns["SPECS"]["MES"]
        full = _flat_day(date(2024, 1, 16), "MESH24", 5000.0)
        missing = full[:10] + full[11:]
        kept, rejected = self.ns["prepare_sessions"](missing, spec)
        self.assertEqual(kept, {})
        self.assertTrue(rejected)
        duplicate = full[:1] + full
        kept, rejected = self.ns["prepare_sessions"](duplicate, spec)
        self.assertEqual(kept, {})
        holiday = _flat_day(date(2026, 1, 1), self.ns["contract_for"](date(2026, 1, 1), "MES"), 5000.0)
        kept, rejected = self.ns["prepare_sessions"](holiday, spec)
        self.assertEqual(kept, {})
        self.assertEqual(rejected, [])
        early = _until(date(2025, 12, 24), self.ns["contract_for"](date(2025, 12, 24), "MES"), 13, 0)
        kept, rejected = self.ns["prepare_sessions"](early, spec)
        self.assertIn(date(2025, 12, 24), kept)
        self.assertEqual(rejected, [])

    def test_mnq_uses_its_own_tick_value_and_is_not_the_default(self) -> None:
        kept = {date(2024, 1, 16): self.ns["synthetic_minutes"]()[:390], date(2024, 1, 17): self.ns["synthetic_minutes"]()[390:]}
        # The smoke path is two sessions. Re-slice from the builder by date instead.
        minutes = self.ns["synthetic_minutes"]()
        groups = {}
        for bar in minutes:
            groups.setdefault(bar["end"].date(), []).append(bar)
        result = self.ns["walk"](groups, tuple(sorted(groups)), self.ns["LateMicro"]("late-m30"), self.ns["SPECS"]["MNQ"], 1)
        self.assertAlmostEqual(result["gross_usd"], 2.0)
        self.assertAlmostEqual(result["net_usd"], 2.0 - 2 * (0.50 + 0.50))
        text, output = self._authorized(False, True)
        self.assertIn("symbol=MNQ", output)
        self.assertIn("tick_dollars=0.5", output)
        self.assertIn("add_future MicroNASDAQ100EMini", text)

    def test_iterable_and_mixed_frame_keep_trades_and_quotes(self) -> None:
        class Bag:
            def __iter__(self):
                yield _typed_bar(datetime(2026, 8, 17, 9, 31))
                yield _typed_bar(datetime(2026, 8, 17, 9, 31))

        minutes, info = self.ns["read_history"](Bag(), "/mes u26")
        self.assertEqual(len(minutes), 1)
        self.assertEqual(minutes[0]["contract"], "MESU26")
        self.assertEqual(info["duplicate_rows"], 1)
        self.assertEqual(minutes[0]["end"].minute, 31)

        class Frame:
            empty = False
            columns = ["open", "high", "low", "close", "volume", "bidclose", "askclose"]

            def iterrows(self):
                yield (
                    ("MESU26", datetime(2026, 8, 17, 9, 31)),
                    {"open": 5000.0, "high": 5000.25, "low": 4999.75, "close": 5000.0, "volume": 1, "bidclose": 4999.75, "askclose": 5000.25},
                )
                yield (
                    ("MESU26", datetime(2026, 8, 17, 9, 32)),
                    {"open": float("nan"), "high": 5000.0, "low": 4999.75, "close": 5000.0, "volume": 1, "bidclose": float("nan"), "askclose": 5000.25},
                )

        mixed, mixed_info = self.ns["read_history"](Frame(), "MESU26")
        priced = [row for row in mixed if row.get("open") is not None]
        self.assertEqual(len(priced), 1)
        self.assertEqual(priced[0]["bid"], 4999.75)
        self.assertEqual(priced[0]["ask"], 5000.25)
        self.assertEqual(mixed_info["missing_trade_rows"], 1)
        self.assertGreaterEqual(mixed_info["quote_rows"], 1)
        self.assertIn("mixed", mixed_info["kinds"])

    def test_quote_spread_replaces_slippage_and_keeps_the_fixed_net(self) -> None:
        minutes = self.ns["synthetic_minutes"]()
        for bar in minutes:
            bar["bid"] = bar["close"] - 0.125
            bar["ask"] = bar["close"] + 0.125
        groups = {}
        for bar in minutes:
            groups.setdefault(bar["end"].date(), []).append(bar)
        dates = tuple(sorted(groups))
        spec = self.ns["SPECS"]["MES"]
        rule = self.ns["LateMicro"]("late-m30")
        base = self.ns["walk"](groups, dates, rule, spec, 1)
        quoted = self.ns["walk"](groups, dates, rule, spec, 1, quote=True)
        self.assertAlmostEqual(base["gross_usd"], 5.0)
        self.assertAlmostEqual(base["net_usd"], 1.5)
        self.assertAlmostEqual(quoted["gross_usd"], base["gross_usd"])
        self.assertGreater(quoted["net_usd"], base["net_usd"])
        self.assertGreater(quoted["quote_fills"], 0)
        self.assertAlmostEqual(quoted["costs_usd"] + quoted["net_usd"], quoted["gross_usd"])

    def test_smoke_window_stays_inside_august(self) -> None:
        text, output = self._authorized(False, False, full=False)
        self.assertIn("request_mode=smoke", output)
        self.assertNotIn("2025-12-01", text)
        self.assertNotIn("2026-09-", text)
        self.assertNotIn("2026-10-", text)
        self.assertNotIn("2026-11-", text)
        histories = [line for line in text.splitlines() if "TradeBar" in line and line.startswith("history ")]
        self.assertTrue(histories)
        for line in histories:
            start = line.split()[2]
            end = line.split()[3]
            self.assertGreaterEqual(start[:10], "2026-08-17")
            self.assertLessEqual(end[:10], "2026-08-22")

    def test_empty_chain_uses_the_month_code_not_a_guessed_expiry(self) -> None:
        self.assertIsNone(self.ns["_create_future_symbol"]({}, "MESM26", None))
        text, output = self._authorized(False, False, full=False, empty_chain=True)
        self.assertIn("parse MESZ25", text)
        self.assertIn("parse MESU26", text)
        self.assertNotIn("create_future", text)
        self.assertIn("add_contract MESU26", text)
        self.assertNotIn("2026-09-01T", text)
        self.assertIn("aug31=outside_this_request", output)

    def test_conflicting_bars_are_not_kept(self) -> None:
        from datetime import datetime
        from zoneinfo import ZoneInfo

        end = datetime(2024, 1, 16, 9, 31, tzinfo=ZoneInfo("America/New_York"))
        first = self.ns["_minute"]("MESH24", end, 5000.0, 5000.25, 4999.75, 5000.0)
        second = self.ns["_minute"]("MESH24", end, 5000.0, 5000.25, 4999.75, 5001.0)
        rows, info = self.ns["read_history"]([_bar_from(first), _bar_from(second)], "MESH24")
        self.assertGreaterEqual(info.get("conflicts", 0), 1)
        kept, rejected = self.ns["prepare_sessions"](rows, self.ns["SPECS"]["MES"])
        self.assertEqual(kept, {})
        self.assertTrue(any(item.endswith(":conflict") for item in rejected))

    def test_a_missing_weekday_is_not_the_prior_close(self) -> None:
        minutes = self.ns["synthetic_minutes"]()
        groups = {}
        for bar in minutes:
            groups.setdefault(bar["end"].date(), []).append(bar)
        dates = tuple(sorted(groups))
        spec = self.ns["SPECS"]["MES"]
        rule = self.ns["LateMicro"]("late-m30")
        bridged = self.ns["walk"](groups, dates, rule, spec, 1, index_of={dates[0]: 0, dates[1]: 2})
        adjacent = self.ns["walk"](groups, dates, rule, spec, 1)
        self.assertEqual(bridged["round_trips"], 0)
        self.assertEqual(adjacent["round_trips"], 1)

    def test_day_qualified_smoke_keeps_five_cash_sessions(self) -> None:
        source = CELL.read_text()
        self.assertIn("AUTHORIZE_FREE_HISTORY = False", source)
        self.assertIn("COMPARE_MNQ = False", source)
        self.assertIn('REQUEST_MODE = "smoke"', source)
        text, output = self._authorized(False, True, full=False, lean=True)
        self.assertIn("history_requested=True", output)
        self.assertIn("request_mode=smoke", output)
        self.assertIn("MES18U26:2026-09-18", output)
        self.assertIn("MNQ18U26:2026-09-18", output)
        self.assertIn("trade_rows=2250", output)
        self.assertIn("quote_rows=2250", output)
        self.assertEqual(output.count("kept_sessions=5"), 2)
        self.assertEqual(output.count("filtered_contract=0"), 2)
        self.assertEqual(output.count("symbol=MES"), 5)
        self.assertEqual(output.count("symbol=MNQ"), 5)
        self.assertEqual(output.count("rule=trend-break"), 2)
        self.assertEqual(output.count("rule=late-m30"), 2)
        self.assertEqual(output.count("rule=orb-hold"), 2)
        self.assertIn("expected=5 kept=5 missing=0", output)
        self.assertIn("fail_closed=False", output)
        self.assertNotIn("2026-09-01T", text)
        histories = [line for line in text.splitlines() if line.startswith("history ")]
        self.assertEqual(len(histories), 2)
        for line in histories:
            self.assertIn("18U26", line)
            self.assertLessEqual(line.split()[3][:10], "2026-08-22")

    def test_a_wrong_expiry_day_is_refused_before_history(self) -> None:
        text, output = self._authorized(False, False, full=False, bad_day=True)
        self.assertIn("expiry_mismatch", output)
        self.assertNotIn("history ", text)
        self.assertIn("fail_closed=True", output)

    def test_canonical_identity_shares_the_actual_expiry(self) -> None:
        parsed, reason = self.ns["parse_contract"]("MES18U26", "MES")
        compact, _ignored = self.ns["parse_contract"]("MESU26", "MES")
        long_year, _year_reason = self.ns["parse_contract"]("MES18U2026", "MES")
        self.assertIsNone(reason)
        self.assertEqual(parsed["canonical"], "MESU26")
        self.assertEqual(parsed["day"], 18)
        self.assertEqual(compact["day"], None)
        self.assertEqual(compact["canonical"], parsed["canonical"])
        self.assertEqual(long_year["canonical"], "MESU26")
        self.assertEqual(self.ns["parse_contract"]("MES1U26", "MES")[0], None)
        self.assertEqual(self.ns["parse_contract"]("MES018U26", "MES")[0], None)
        self.assertEqual(self.ns["parse_contract"]("MNQ18U26", "MES")[1], "wrong_root")
        listings = (
            {"canonical": "MESM26", "raw": "MES18M26", "expiry": date(2026, 6, 18), "root": "MES"},
            {"canonical": "MESU26", "raw": "MES18U26", "expiry": date(2026, 9, 18), "root": "MES"},
        )
        june10 = date(2026, 6, 10)
        june11 = date(2026, 6, 11)
        self.assertEqual((listings[0]["expiry"] - june10).days, 8)
        self.assertEqual((date(2026, 6, 19) - june11).days, 8)
        spec = self.ns["SPECS"]["MES"]
        kept_june, _rejected = self.ns["prepare_sessions"](
            _until(june10, "MES18M26", 17, 0), spec, listings
        )
        self.assertEqual(len(kept_june[june10]), 390)
        self.assertEqual(kept_june[june10][0]["contract"], "MESM26")
        self.assertEqual(kept_june[june10][0]["raw_symbol"], "MES18M26")
        dropped, rejected = self.ns["prepare_sessions"](
            _until(june11, "MES18M26", 17, 0), spec, listings
        )
        self.assertEqual(dropped, {})
        self.assertEqual(rejected, [])
        rolled, _roll_rejected = self.ns["prepare_sessions"](
            _until(june11, "MES18U26", 17, 0), spec, listings
        )
        self.assertIn(june11, rolled)
        self.assertEqual(rolled[june11][0]["contract"], "MESU26")
        august = date(2026, 8, 17)
        u26 = ({"canonical": "MESU26", "raw": "MES18U26", "expiry": date(2026, 9, 18), "root": "MES"},)
        notes = {}
        kept_wrong, _none = self.ns["prepare_sessions"](
            _flat_day(august, "MES19U26", 5000.0), spec, u26, notes
        )
        self.assertEqual(kept_wrong, {})
        self.assertEqual(notes["reasons"].get("wrong_day"), 390)
        clash = list(_flat_day(august, "MES18U26", 5000.0))
        clash.append(dict(clash[0], close=5001.0, conflict=True))
        conflict_notes = {}
        conflict_kept, conflict_rejected = self.ns["prepare_sessions"](clash, spec, u26, conflict_notes)
        self.assertEqual(conflict_kept, {})
        self.assertTrue(any(item.endswith(":conflict") for item in conflict_rejected))
        short = _until(august, "MES18U26", 15, 59)
        short_notes = {}
        short_kept, short_rejected = self.ns["prepare_sessions"](short, spec, u26, short_notes)
        self.assertEqual(short_kept, {})
        self.assertTrue(any(item.endswith(":incomplete") for item in short_rejected))
        self.assertEqual(short_notes["reasons"].get("incomplete"), 1)
        day_one = _flat_day(august, "MES18U26", 5000.0)
        day_two = _flat_day(date(2026, 8, 18), "MES18U26", 5100.0)
        qualified, _qualified_rejected = self.ns["prepare_sessions"](day_one + day_two, spec, u26)
        compact_minutes = _flat_day(august, "MESU26", 5000.0) + _flat_day(date(2026, 8, 18), "MESU26", 5100.0)
        compact_kept, _compact_rejected = self.ns["prepare_sessions"](compact_minutes, spec, u26)
        rule = self.ns["LateMicro"]("late-m30")
        dates = tuple(sorted(qualified))
        from research.synthetic.minute_account import shadow

        self.assertEqual(qualified[august][0]["contract"], compact_kept[august][0]["contract"])
        qualified_walk = self.ns["walk"](qualified, dates, rule, spec, 1)
        compact_walk = self.ns["walk"](compact_kept, dates, rule, spec, 1)
        self.assertEqual(qualified_walk["round_trips"], compact_walk["round_trips"])
        self.assertAlmostEqual(shadow(qualified, dates, rule, spec)["net_usd"], qualified_walk["net_usd"])
        rolled_days = self.ns["prepare_sessions"](
            _flat_day(june10, "MES18M26", 5000.0) + _flat_day(june11, "MES18U26", 5100.0),
            spec,
            listings,
        )[0]
        rolled_dates = (june10, june11)
        split = self.ns["walk"](rolled_days, rolled_dates, rule, spec, 1)
        apart = self.ns["walk"]({june11: rolled_days[june11]}, (june11,), rule, spec, 1)
        first = self.ns["walk"]({june10: rolled_days[june10]}, (june10,), rule, spec, 1)
        self.assertAlmostEqual(split["gross_usd"], first["gross_usd"] + apart["gross_usd"])

    def test_expansion_plan_does_not_treat_commodities_as_equities(self) -> None:
        from research.synthetic.expansion_plan import EXPLORATORY_COMBINATIONS, plan

        locked = plan()
        self.assertEqual(locked["primary"], ("MES", "trend-break"))
        self.assertEqual(locked["combinations"], 18)
        self.assertEqual(EXPLORATORY_COMBINATIONS, 18)
        self.assertEqual(locked["symbols"]["MYM"]["market"], "CBOT")
        self.assertEqual(locked["symbols"]["MGC"]["market"], "COMEX")
        self.assertEqual(locked["symbols"]["MCL"]["market"], "NYMEX")
        self.assertNotEqual(locked["symbols"]["MGC"]["session"], locked["symbols"]["MES"]["session"])
        self.assertIn("not requested", locked["note"].lower() + locked["holdout"])

    def _authorized(
        self,
        empty: bool,
        compare: bool,
        full: bool = True,
        empty_chain: bool = False,
        lean: bool = False,
        bad_day: bool = False,
    ) -> tuple[str, str]:
        blank = _blank()
        log = blank / "calls.txt"
        log.write_text("")
        (blank / "AlgorithmImports.py").write_text(FAKE)
        cell = blank / "cell.py"
        text = CELL.read_text().replace("AUTHORIZE_FREE_HISTORY = False", "AUTHORIZE_FREE_HISTORY = True", 1)
        if full:
            text = text.replace('REQUEST_MODE = "smoke"', 'REQUEST_MODE = "full"', 1)
        if compare:
            text = text.replace("COMPARE_MNQ = False", "COMPARE_MNQ = True", 1)
        cell.write_text(text)
        env = subprocess.os.environ.copy()
        env["PYTHONPATH"] = str(blank)
        env["QC_CALL_LOG"] = str(log)
        if empty:
            env["QC_EMPTY"] = "1"
        if empty_chain:
            env["QC_EMPTY_CHAIN"] = "1"
        if lean:
            env["QC_LEAN"] = "1"
        if bad_day:
            env["QC_BAD_DAY"] = "1"
        proc = _run(cell, env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return log.read_text(), proc.stdout


def _bar_from(minute):
    class Bar:
        pass

    bar = Bar()
    bar.end_time = minute["end"]
    bar.open = minute["open"]
    bar.high = minute["high"]
    bar.low = minute["low"]
    bar.close = minute["close"]
    bar.is_fill_forward = False
    return bar


def _typed_bar(moment: datetime):
    class Bar:
        pass

    bar = Bar()
    bar.time = moment
    bar.end_time = moment
    bar.open = 5000.0
    bar.high = 5000.25
    bar.low = 4999.75
    bar.close = 5000.0
    bar.is_fill_forward = False
    return bar


def _tick(session_index: int, bar_index: int, open_ticks: int, high: int, low: int, close: int) -> Bar:
    return Bar("SYN-M", date(2024, 1, 2), session_index, bar_index, open_ticks, high, low, close)


def _break_history() -> tuple[Bar, ...]:
    bars = []
    for session in range(4):
        for index in range(13):
            bars.append(_tick(session, index, 20000, 20020, 20000, 20010))
    for index in range(13):
        bars.append(_tick(4, index, 20000, 20002, 20000, 20001))
    bars.append(_tick(5, 0, 20000, 20002, 20000, 20001))
    bars.append(_tick(5, 1, 20000, 20104, 20000, 20104))
    return tuple(bars)


def _flat_day(session: date, contract: str, price: float) -> tuple[dict[str, object], ...]:
    return _until(session, contract, 16, 0, price)


def _until(session: date, contract: str, hour: int, minute: int, price: float = 5000.0) -> tuple[dict[str, object], ...]:
    from zoneinfo import ZoneInfo

    zone = ZoneInfo("America/New_York")
    cursor = datetime(session.year, session.month, session.day, 9, 31, tzinfo=zone)
    close = datetime(session.year, session.month, session.day, hour, minute, tzinfo=zone)
    found = []
    while cursor <= close:
        found.append({
            "contract": contract,
            "end": cursor,
            "open": price,
            "high": price + 0.25,
            "low": price - 0.25,
            "close": price,
        })
        cursor += timedelta(minutes=1)
    return tuple(found)


def _priced_day(session: date, contract: str) -> tuple[dict[str, object], ...]:
    minutes = list(_flat_day(session, contract, 5000.0))
    start = 30
    minutes[start]["open"] = 5000.0
    end = 60
    minutes[end]["open"] = 5002.0
    minutes[-1]["close"] = 5000.0
    minutes[-1]["high"] = 5000.25
    return tuple(minutes)


class _ExitSoon:
    name = "exit-soon"

    def targets(self, history, view):
        del view
        last = history["SYN-M"][-1]
        if last.bar_index == 0:
            return {"SYN-M": 1}
        return {"SYN-M": 0}


class _Flip:
    name = "flip"

    def targets(self, history, view):
        del view
        last = history["SYN-M"][-1]
        if last.bar_index == 0:
            return {"SYN-M": 1}
        if last.bar_index == 1:
            return {"SYN-M": -1}
        return {"SYN-M": 0}


class _AlwaysLong:
    name = "always"

    def targets(self, history, view):
        del history, view
        return {"SYN-M": 1}


if __name__ == "__main__":
    unittest.main()
