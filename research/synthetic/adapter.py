"""Local bar-file contract. This module does not fetch market data.

A caller supplies text it already has. Rows after ``as_of`` are left out.
The result is completed bars only. A gap, a naive timestamp, a bad tick
conversion, or an expired contract is rejected instead of being repaired.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from io import StringIO
from zoneinfo import ZoneInfo

from research.synthetic.types import Bar, Session

COLUMNS = (
    "timestamp",
    "symbol",
    "open",
    "high",
    "low",
    "close",
    "tick_size",
    "contract_id",
    "roll_date",
    "timezone",
    "source",
    "retrieved_on",
)


@dataclass(frozen=True)
class LoadedBars:
    sessions: tuple[Session, ...]
    provenance: dict[str, object]


def load_bars(text: str, as_of: datetime) -> LoadedBars:
    """Read a local CSV. ``as_of`` must be timezone-aware. Later bars are dropped."""

    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of must carry a timezone offset")
    rows = list(csv.DictReader(StringIO(text)))
    if not rows:
        raise ValueError("bar file has no rows")
    missing = [name for name in COLUMNS if name not in rows[0]]
    if missing:
        raise ValueError("bar file is missing " + ", ".join(missing))
    parsed = [_parse_row(row, index) for index, row in enumerate(rows, start=1)]
    source = parsed[0]["source"]
    retrieved = parsed[0]["retrieved_on"]
    if any(item["source"] != source or item["retrieved_on"] != retrieved for item in parsed):
        raise ValueError("provenance must be the same on every row")
    kept = [item for item in parsed if item["timestamp"] <= as_of]
    if not kept:
        raise ValueError("no completed bar is at or before as_of")
    sessions = _sessions(kept)
    return LoadedBars(
        sessions=sessions,
        provenance={
            "source": source,
            "retrieved_on": retrieved,
            "as_of": as_of.isoformat(),
            "rows_read": len(parsed),
            "rows_kept": len(kept),
            "dropped_after_as_of": len(parsed) - len(kept),
        },
    )


def _parse_row(row: dict[str, str], index: int) -> dict[str, object]:
    source = (row.get("source") or "").strip()
    retrieved = (row.get("retrieved_on") or "").strip()
    if not source or not retrieved:
        raise ValueError(f"row {index} is missing provenance")
    if "://" in source:
        raise ValueError(f"row {index} source must be a local label, not a URL")
    stamp = _timestamp(row.get("timestamp") or "", row.get("timezone") or "", index)
    try:
        roll = datetime.strptime((row.get("roll_date") or "").strip(), "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError(f"row {index} has no roll date") from exc
    tick = _decimal(row.get("tick_size") or "", index, "tick_size")
    if tick <= 0:
        raise ValueError(f"row {index} tick size must be positive")
    prices = {
        name: _ticks(_decimal(row.get(name) or "", index, name), tick, index, name)
        for name in ("open", "high", "low", "close")
    }
    if prices["high"] < max(prices["open"], prices["close"]) or prices["low"] > min(prices["open"], prices["close"]):
        raise ValueError(f"row {index} is not a consistent OHLC bar")
    symbol = (row.get("symbol") or "").strip()
    contract = (row.get("contract_id") or "").strip()
    if not symbol or not contract:
        raise ValueError(f"row {index} is missing a symbol or contract id")
    session_date = stamp.date()
    if session_date >= roll:
        raise ValueError(f"row {index} is on or after the {contract} roll date")
    return {
        "timestamp": stamp,
        "session_date": session_date,
        "symbol": symbol,
        "contract_id": contract,
        "source": source,
        "retrieved_on": retrieved,
        **prices,
    }


def _timestamp(value: str, zone_name: str, index: int) -> datetime:
    text = value.strip()
    if not text or text.endswith("Z") is False and "+" not in text[10:] and "-" not in text[10:]:
        raise ValueError(f"row {index} timestamp needs an explicit offset")
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        stamp = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"row {index} timestamp is not readable") from exc
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError(f"row {index} timestamp is naive")
    try:
        zone = ZoneInfo(zone_name.strip())
    except Exception as exc:
        raise ValueError(f"row {index} timezone is not a named zone") from exc
    zoned = stamp.astimezone(zone)
    if zoned.utcoffset() != stamp.utcoffset() or zoned.date() != stamp.date():
        raise ValueError(f"row {index} offset does not match {zone_name} on that date")
    return zoned


def _decimal(value: str, index: int, name: str) -> Decimal:
    try:
        return Decimal(value.strip())
    except InvalidOperation as exc:
        raise ValueError(f"row {index} {name} is not a decimal") from exc


def _ticks(price: Decimal, tick: Decimal, index: int, name: str) -> int:
    count = price / tick
    if count != count.to_integral_value():
        raise ValueError(f"row {index} {name} is not a whole number of ticks")
    ticks = int(count)
    if ticks < 1:
        raise ValueError(f"row {index} {name} is below one tick")
    return ticks


def _sessions(rows: list[dict[str, object]]) -> tuple[Session, ...]:
    ordered = sorted(rows, key=lambda item: (item["timestamp"], str(item["symbol"])))
    previous: datetime | None = None
    for item in ordered:
        stamp = item["timestamp"]
        assert isinstance(stamp, datetime)
        if previous is not None and stamp < previous:
            raise ValueError("timestamps move backwards")
        previous = stamp
    by_session: dict[object, dict[str, list[dict[str, object]]]] = {}
    for item in ordered:
        by_session.setdefault(item["session_date"], {}).setdefault(str(item["symbol"]), []).append(item)
    symbols = tuple(sorted({str(item["symbol"]) for item in ordered}))
    sessions: list[Session] = []
    dates = sorted(by_session)
    for session_index, session_date in enumerate(dates):
        grouped = by_session[session_date]
        if tuple(sorted(grouped)) != symbols:
            raise ValueError(f"session {session_date} does not contain every symbol")
        counts = {len(bars) for bars in grouped.values()}
        if len(counts) != 1:
            raise ValueError(f"session {session_date} symbols do not share a bar count")
        built: dict[str, tuple[Bar, ...]] = {}
        for symbol in symbols:
            bars = []
            for bar_index, item in enumerate(grouped[symbol]):
                bar = Bar(
                    symbol,
                    session_date,  # type: ignore[arg-type]
                    session_index,
                    bar_index,
                    int(item["open"]),
                    int(item["high"]),
                    int(item["low"]),
                    int(item["close"]),
                )
                bar.check()
                bars.append(bar)
            built[symbol] = tuple(bars)
        sessions.append(Session(session_date, session_index, built))  # type: ignore[arg-type]
    return tuple(sessions)
