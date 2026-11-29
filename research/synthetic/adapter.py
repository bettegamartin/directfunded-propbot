"""Local bar-file contract. This module does not fetch market data.

The caller supplies text it already has, plus a synthetic session calendar and
the instrument metadata. Timestamps are checked in file order before any
sort. A session id comes from that calendar, not from the calendar date of a
bar. A partial session is dropped. It is not closed early. A roll is kept as
separate segments so a price jump is not profit. Unsupported roll cuts are
rejected.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from io import StringIO
from zoneinfo import ZoneInfo

from research.synthetic.types import Bar, Instrument, Session

COLUMNS = (
    "timestamp",
    "timestamp_kind",
    "symbol",
    "open",
    "high",
    "low",
    "close",
    "tick_size",
    "tick_value",
    "contract_id",
    "session_id",
    "interval_seconds",
    "timezone",
    "source",
    "retrieved_on",
)


@dataclass(frozen=True)
class SessionWindow:
    """One synthetic exchange session. Times are UTC."""

    session_id: str
    session_date: date
    start_utc: datetime
    end_utc: datetime
    interval_seconds: int
    timestamp_kind: str
    kind: str

    def __post_init__(self) -> None:
        if self.timestamp_kind not in {"start", "end"}:
            raise ValueError("timestamp_kind must be start or end")
        if self.kind not in {"regular", "overnight", "early_close", "holiday"}:
            raise ValueError("unknown session kind")
        if self.start_utc.tzinfo is None or self.end_utc.tzinfo is None:
            raise ValueError("session window must be UTC")
        if self.end_utc <= self.start_utc:
            raise ValueError("session window must have a positive length")
        if self.interval_seconds < 1:
            raise ValueError("bar interval must be positive")


@dataclass(frozen=True)
class ContractSpec:
    """Immutable contract terms. ``roll_utc`` is the last allowed bar end."""

    symbol: str
    contract_id: str
    tick_size: Decimal
    tick_value: int
    roll_utc: datetime | None = None

    def __post_init__(self) -> None:
        if not self.tick_size.is_finite() or self.tick_size <= 0:
            raise ValueError("tick size must be a positive finite decimal")
        if self.tick_value < 1:
            raise ValueError("tick value must be a positive integer")
        if self.roll_utc is not None and self.roll_utc.tzinfo is None:
            raise ValueError("roll instant must be UTC")


@dataclass(frozen=True)
class ContractSegment:
    contract_id: str
    symbol: str
    tick_size: str
    tick_value: int
    sessions: tuple[Session, ...]


@dataclass(frozen=True)
class LoadedBars:
    """``panel`` is set only when the file is one unrolled contract per symbol.

    A roll leaves ``panel`` empty. Callers use ``segments`` and must not join
    the prices into one series.
    """

    panel: tuple[Session, ...]
    segments: tuple[ContractSegment, ...]
    instruments: tuple[Instrument, ...]
    provenance: dict[str, object]

    @property
    def sessions(self) -> tuple[Session, ...]:
        if self.provenance.get("rolled"):
            raise ValueError("a rolled file has separate segments and is not one price series")
        return self.panel


def load_bars(
    text: str,
    as_of: datetime,
    calendar: tuple[SessionWindow, ...],
    contracts: tuple[ContractSpec, ...],
) -> LoadedBars:
    """Read a local CSV. ``as_of`` is the decision time. Later bars stay out."""

    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of must carry a timezone offset")
    as_of_utc = as_of.astimezone(timezone.utc)
    if not calendar or not contracts:
        raise ValueError("a calendar and contract specs are required")
    windows = {item.session_id: item for item in calendar}
    if len(windows) != len(calendar):
        raise ValueError("session ids must be unique")
    specs = {(item.symbol, item.contract_id): item for item in contracts}
    if len(specs) != len(contracts):
        raise ValueError("contract specs must be unique")
    rows = list(csv.DictReader(StringIO(text)))
    if not rows:
        raise ValueError("bar file has no rows")
    missing = [name for name in COLUMNS if name not in rows[0]]
    if missing:
        raise ValueError("bar file is missing " + ", ".join(missing))
    parsed = [_parse_row(row, index, windows, specs) for index, row in enumerate(rows, start=1)]
    _reject_disorder(parsed)
    source = parsed[0]["source"]
    retrieved = parsed[0]["retrieved_on"]
    if any(item["source"] != source or item["retrieved_on"] != retrieved for item in parsed):
        raise ValueError("provenance must be the same on every row")
    complete = [item for item in parsed if item["bar_end_utc"] <= as_of_utc]
    if len(complete) != len(parsed) and not complete:
        raise ValueError("no completed bar is at or before as_of")
    segments, panel, dropped = _segments(complete, calendar, specs, as_of_utc)
    instruments = tuple(
        Instrument(
            segment.symbol,
            float(segment.tick_size),
            segment.tick_value,
            "USD",
            segment.contract_id,
            "Synthetic contract metadata from the local fixture. Not a listed instrument.",
        )
        for segment in segments
    )
    return LoadedBars(
        panel=panel,
        segments=segments,
        instruments=instruments,
        provenance={
            "source": source,
            "retrieved_on": retrieved,
            "as_of": as_of.isoformat(),
            "rows_read": len(parsed),
            "rows_kept": sum(len(bars) for session in panel for bars in session.bars.values())
            if panel
            else sum(len(session.bars[segment.symbol]) for segment in segments for session in segment.sessions),
            "dropped_after_as_of": len(parsed) - len(complete),
            "dropped_partial_sessions": dropped,
            "rolled": not panel and bool(segments),
            "stitched": False,
        },
    )


def _parse_row(
    row: dict[str, str],
    index: int,
    windows: dict[str, SessionWindow],
    specs: dict[tuple[str, str], ContractSpec],
) -> dict[str, object]:
    source = (row.get("source") or "").strip()
    retrieved = (row.get("retrieved_on") or "").strip()
    if not source or not retrieved:
        raise ValueError(f"row {index} is missing provenance")
    if "://" in source:
        raise ValueError(f"row {index} source must be a local label, not a URL")
    kind = (row.get("timestamp_kind") or "").strip()
    if kind not in {"start", "end"}:
        raise ValueError(f"row {index} must declare timestamp_kind start or end")
    stamp = _timestamp(row.get("timestamp") or "", row.get("timezone") or "", index)
    symbol = (row.get("symbol") or "").strip()
    contract = (row.get("contract_id") or "").strip()
    session_id = (row.get("session_id") or "").strip()
    if not symbol or not contract or not session_id:
        raise ValueError(f"row {index} is missing symbol, contract, or session id")
    window = windows.get(session_id)
    if window is None:
        raise ValueError(f"row {index} session {session_id} is not in the calendar")
    if window.kind == "holiday":
        raise ValueError(f"row {index} falls on holiday session {session_id}")
    if kind != window.timestamp_kind:
        raise ValueError(f"row {index} timestamp_kind does not match session {session_id}")
    try:
        interval = int((row.get("interval_seconds") or "").strip())
    except ValueError as exc:
        raise ValueError(f"row {index} interval is not an integer") from exc
    if interval != window.interval_seconds:
        raise ValueError(f"row {index} interval does not match session {session_id}")
    spec = specs.get((symbol, contract))
    if spec is None:
        raise ValueError(f"row {index} contract {contract} is not in the instrument spec")
    tick = _decimal(row.get("tick_size") or "", index, "tick_size")
    if tick != spec.tick_size:
        raise ValueError(f"row {index} tick size does not match contract {contract}")
    try:
        tick_value = int((row.get("tick_value") or "").strip())
    except ValueError as exc:
        raise ValueError(f"row {index} tick value is not an integer") from exc
    if tick_value != spec.tick_value:
        raise ValueError(f"row {index} tick value does not match contract {contract}")
    prices = {
        name: _ticks(_decimal(row.get(name) or "", index, name), tick, index, name)
        for name in ("open", "high", "low", "close")
    }
    if prices["high"] < max(prices["open"], prices["close"]) or prices["low"] > min(prices["open"], prices["close"]):
        raise ValueError(f"row {index} is not a consistent OHLC bar")
    step = timedelta(seconds=interval)
    if kind == "end":
        bar_end = stamp
        bar_start = stamp - step
    else:
        bar_start = stamp
        bar_end = stamp + step
    if bar_start < window.start_utc or bar_end > window.end_utc:
        raise ValueError(f"row {index} is outside session {session_id}")
    if not _on_grid(window, bar_end):
        raise ValueError(f"row {index} is not on the session grid")
    return {
        "timestamp": stamp,
        "bar_end_utc": bar_end.astimezone(timezone.utc),
        "session_id": session_id,
        "symbol": symbol,
        "contract_id": contract,
        "tick_size": format(tick, "f"),
        "tick_value": tick_value,
        "source": source,
        "retrieved_on": retrieved,
        **prices,
    }


def _reject_disorder(rows: list[dict[str, object]]) -> None:
    """Use file order. Sorting first would hide a backward row."""

    last: dict[tuple[str, str], datetime] = {}
    seen: set[tuple[str, str, datetime]] = set()
    for item in rows:
        identity = (str(item["symbol"]), str(item["contract_id"]), item["bar_end_utc"])
        if identity in seen:
            raise ValueError(f"duplicate bar for {identity[0]} {identity[1]}")
        seen.add(identity)  # type: ignore[arg-type]
        key = (identity[0], identity[1])
        stamp = item["bar_end_utc"]
        assert isinstance(stamp, datetime)
        previous = last.get(key)
        if previous is not None and stamp <= previous:
            raise ValueError(f"input disorder for {key[0]} {key[1]}")
        last[key] = stamp


def _segments(
    rows: list[dict[str, object]],
    calendar: tuple[SessionWindow, ...],
    specs: dict[tuple[str, str], ContractSpec],
    as_of_utc: datetime,
) -> tuple[tuple[ContractSegment, ...], tuple[Session, ...], int]:
    _reject_misaligned(rows)
    by_contract: dict[tuple[str, str], list[dict[str, object]]] = {}
    for item in rows:
        by_contract.setdefault((str(item["symbol"]), str(item["contract_id"])), []).append(item)
    present = set(by_contract)
    if present - set(specs):
        raise ValueError("file contains a contract that is not in the spec")
    _reject_bad_rolls(by_contract, specs)
    symbols = tuple(sorted({symbol for symbol, _contract in present}))
    built: list[ContractSegment] = []
    per_symbol: dict[str, tuple[Session, ...]] = {}
    dropped = 0
    rolled = False
    for symbol in symbols:
        contract_ids = [contract for sym, contract in specs if sym == symbol and (sym, contract) in present]
        ordered = _roll_order(symbol, contract_ids, by_contract, specs)
        if len(ordered) > 1:
            rolled = True
        symbol_sessions: list[Session] = []
        for contract_id in ordered:
            spec = specs[(symbol, contract_id)]
            sessions, omitted = _windows_for(
                by_contract[(symbol, contract_id)],
                calendar,
                as_of_utc,
                symbol,
                require_all=len(ordered) == 1,
            )
            dropped += omitted
            if not sessions:
                raise ValueError(f"{contract_id} has no completed session")
            built.append(
                ContractSegment(contract_id, symbol, format(spec.tick_size, "f"), spec.tick_value, sessions)
            )
            symbol_sessions.extend(sessions)
        per_symbol[symbol] = tuple(symbol_sessions)
    if not built:
        raise ValueError("no completed session remains")
    panel = () if rolled else _merge_panel(per_symbol)
    return tuple(built), panel, dropped


def _reject_misaligned(rows: list[dict[str, object]]) -> None:
    """Equal bar counts do not make two clocks the same clock."""

    symbols = {str(item["symbol"]) for item in rows}
    if len(symbols) < 2:
        return
    grouped: dict[str, dict[str, set[datetime]]] = {}
    for item in rows:
        stamp = item["bar_end_utc"]
        assert isinstance(stamp, datetime)
        grouped.setdefault(str(item["session_id"]), {}).setdefault(str(item["symbol"]), set()).add(stamp)
    for session_id, by_symbol in grouped.items():
        if set(by_symbol) != symbols:
            raise ValueError(f"session {session_id} does not contain every symbol")
        clocks = list(by_symbol.values())
        if any(clock != clocks[0] for clock in clocks[1:]):
            raise ValueError(f"session {session_id} timestamps are not aligned across symbols")


def _merge_panel(per_symbol: dict[str, tuple[Session, ...]]) -> tuple[Session, ...]:
    lengths = {len(sessions) for sessions in per_symbol.values()}
    if lengths != {next(iter(lengths))} or not lengths:
        raise ValueError("symbols do not share the completed sessions")
    count = next(iter(lengths))
    merged: list[Session] = []
    for index in range(count):
        bars: dict[str, tuple[Bar, ...]] = {}
        session_date = None
        for symbol, sessions in per_symbol.items():
            session = sessions[index]
            if session_date is None:
                session_date = session.session_date
            elif session.session_date != session_date:
                raise ValueError("symbols do not share a session date")
            bars[symbol] = session.bars[symbol]
        assert session_date is not None
        merged.append(Session(session_date, index, bars))
    return tuple(merged)


def _reject_bad_rolls(
    by_contract: dict[tuple[str, str], list[dict[str, object]]],
    specs: dict[tuple[str, str], ContractSpec],
) -> None:
    symbols = {symbol for symbol, _contract in by_contract}
    for symbol in symbols:
        ids = [contract for sym, contract in by_contract if sym == symbol]
        if len(ids) == 1:
            continue
        if len(ids) > 2:
            raise ValueError("unsupported roll semantics")
        ordered = _roll_order(symbol, ids, by_contract, specs)
        first, second = ordered
        boundary = specs[(symbol, first)].roll_utc
        if boundary is None or specs[(symbol, second)].roll_utc is not None:
            raise ValueError("unsupported roll semantics")
        boundary_utc = boundary.astimezone(timezone.utc)
        first_ends = [item["bar_end_utc"] for item in by_contract[(symbol, first)]]
        second_ends = [item["bar_end_utc"] for item in by_contract[(symbol, second)]]
        if any(item > boundary_utc for item in first_ends) or any(item <= boundary_utc for item in second_ends):
            raise ValueError("unsupported roll semantics")
        if set(first_ends) & set(second_ends):
            raise ValueError("unsupported roll semantics")


def _roll_order(
    symbol: str,
    contract_ids: list[str],
    by_contract: dict[tuple[str, str], list[dict[str, object]]],
    specs: dict[tuple[str, str], ContractSpec],
) -> tuple[str, ...]:
    def first_end(contract_id: str) -> datetime:
        ends = by_contract[(symbol, contract_id)]
        stamp = ends[0]["bar_end_utc"]
        assert isinstance(stamp, datetime)
        return stamp

    ordered = tuple(sorted(contract_ids, key=first_end))
    if len(ordered) == 2 and specs[(symbol, ordered[0])].roll_utc is None:
        raise ValueError("unsupported roll semantics")
    return ordered


def _windows_for(
    rows: list[dict[str, object]],
    calendar: tuple[SessionWindow, ...],
    as_of_utc: datetime,
    symbol: str,
    require_all: bool,
) -> tuple[tuple[Session, ...], int]:
    grouped: dict[str, list[dict[str, object]]] = {}
    for item in rows:
        grouped.setdefault(str(item["session_id"]), []).append(item)
    sessions: list[Session] = []
    dropped = 0
    index = 0
    for window in calendar:
        if window.kind == "holiday":
            if window.session_id in grouped:
                raise ValueError(f"holiday session {window.session_id} contains a bar")
            continue
        expected = _expected(window)
        have = grouped.get(window.session_id, [])
        if as_of_utc < window.end_utc.astimezone(timezone.utc):
            if have:
                dropped += 1
            continue
        if not have:
            if require_all and window.end_utc.astimezone(timezone.utc) <= as_of_utc:
                raise ValueError(f"missing session {window.session_id}")
            continue
        ends = [item["bar_end_utc"] for item in have]
        if len(ends) != len(set(ends)):
            raise ValueError(f"duplicate bar inside session {window.session_id}")
        if set(ends) != set(expected):
            raise ValueError(f"session {window.session_id} is missing an interior bar or has an extra bar")
        ordered = sorted(have, key=lambda item: item["bar_end_utc"])  # type: ignore[arg-type, return-value]
        bars = []
        for bar_index, item in enumerate(ordered):
            bar = Bar(
                symbol,
                window.session_date,
                index,
                bar_index,
                int(item["open"]),
                int(item["high"]),
                int(item["low"]),
                int(item["close"]),
            )
            bar.check()
            bars.append(bar)
        sessions.append(Session(window.session_date, index, {symbol: tuple(bars)}))
        index += 1
    return tuple(sessions), dropped


def _expected(window: SessionWindow) -> tuple[datetime, ...]:
    step = timedelta(seconds=window.interval_seconds)
    if window.timestamp_kind == "end":
        cursor = window.start_utc + step
        out = []
        while cursor <= window.end_utc:
            out.append(cursor.astimezone(timezone.utc))
            cursor += step
        return tuple(out)
    cursor = window.start_utc
    out = []
    while cursor + step <= window.end_utc:
        out.append((cursor + step).astimezone(timezone.utc))
        cursor += step
    return tuple(out)


def _on_grid(window: SessionWindow, bar_end: datetime) -> bool:
    return bar_end.astimezone(timezone.utc) in set(_expected(window))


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
    if zoned.utcoffset() != stamp.utcoffset():
        raise ValueError(f"row {index} offset does not match {zone_name} on that date")
    return zoned.astimezone(timezone.utc)


def _decimal(value: str, index: int, name: str) -> Decimal:
    try:
        number = Decimal(value.strip())
    except InvalidOperation as exc:
        raise ValueError(f"row {index} {name} is not a decimal") from exc
    if not number.is_finite():
        raise ValueError(f"row {index} {name} is not finite")
    return number


def _ticks(price: Decimal, tick: Decimal, index: int, name: str) -> int:
    count = price / tick
    if count != count.to_integral_value():
        raise ValueError(f"row {index} {name} is not a whole number of ticks")
    ticks = int(count)
    if ticks < 1:
        raise ValueError(f"row {index} {name} is below one tick")
    return ticks
