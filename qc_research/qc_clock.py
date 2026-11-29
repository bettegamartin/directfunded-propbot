"""Cash-session clock, contract identity, and the eight-day roll.

Importing this module does not construct QuantBook and does not request history.
"""
from datetime import date, datetime, time, timedelta

from qc_constants import CLOSED, EARLY_CLOSE

def _minute(contract, end, open_price, high, low, close):
    return {
        "contract": _code(contract),
        "end": as_new_york(end),
        "open": float(open_price),
        "high": float(high),
        "low": float(low),
        "close": float(close),
    }


def as_new_york(moment):
    """A naive stamp is the New York clock, which is the algorithm time zone. It is not UTC."""

    zone = _zone()
    if moment.tzinfo is None:
        return moment.replace(tzinfo=zone)
    return moment.astimezone(zone)


def _zone():
    from zoneinfo import ZoneInfo

    return ZoneInfo("America/New_York")


def in_rth(moment, session):
    from datetime import datetime, time

    local = as_new_york(moment)
    if local.date() != session:
        return False
    stamp = local.timetz().replace(tzinfo=None)
    return time(9, 30) < stamp <= session_close(session)


def session_close(session):
    from datetime import time

    return EARLY_CLOSE.get(session, time(16, 0))


def expected_ends(session):
    from datetime import datetime, timedelta

    zone = _zone()
    cursor = datetime(session.year, session.month, session.day, 9, 31, tzinfo=zone)
    close = datetime(
        session.year,
        session.month,
        session.day,
        session_close(session).hour,
        session_close(session).minute,
        tzinfo=zone,
    )
    found = []
    while cursor <= close:
        found.append(cursor)
        cursor += timedelta(minutes=1)
    return found


def _count(notes, reason):
    notes["reasons"][reason] = notes["reasons"].get(reason, 0) + 1


def parse_contract(text, root):
    """Read a compact or day-qualified future code. Anything else is unknown.

    MESU26 and MES18U26 are both month U of 2026. The day, when present, is
    exactly two digits. The year is exactly two digits or exactly four.
    The month letter for these index contracts is H, M, U, or Z.
    """

    raw = _code(text)
    if not raw.startswith(root):
        if _known_root(raw) is not None:
            return None, "wrong_root"
        return None, "unknown"
    rest = raw[len(root):]
    if not rest:
        return None, "unknown"
    index = 0
    day = None
    if rest[0].isdigit():
        if len(rest) < 2 or not rest[1].isdigit():
            return None, "unknown"
        day = int(rest[:2])
        if day < 1 or day > 31:
            return None, "unknown"
        index = 2
    if index >= len(rest) or rest[index] not in "HMUZ":
        return None, "unknown"
    month = rest[index]
    year_text = rest[index + 1:]
    if len(year_text) == 2 and year_text.isdigit():
        year = 2000 + int(year_text)
    elif len(year_text) == 4 and year_text.isdigit() and 2000 <= int(year_text) <= 2099:
        year = int(year_text)
    else:
        return None, "unknown"
    return {
        "root": root,
        "month": month,
        "month_number": {"H": 3, "M": 6, "U": 9, "Z": 12}[month],
        "year": year,
        "day": day,
        "canonical": "{0}{1}{2:02d}".format(root, month, year % 100),
        "raw": raw,
    }, None


def _known_root(text):
    raw = _code(text)
    for root in ("MES", "MNQ", "M2K", "MYM", "MGC", "MCL"):
        if raw.startswith(root):
            return root
    return None


def _matches_expiry(parsed, expiry):
    if parsed["month_number"] != expiry.month or parsed["year"] != expiry.year:
        return False
    if parsed["day"] is not None and parsed["day"] != expiry.day:
        return False
    return True


def _active_listing(session, root, listings):
    eligible = [
        item for item in listings
        if item["root"] == root and (item["expiry"] - session).days >= 8
    ]
    if not eligible:
        return None
    return min(eligible, key=lambda item: item["expiry"])


def _accept_bar(bar, session, root, listings):
    parsed, reason = parse_contract(bar.get("contract", ""), root)
    if parsed is None:
        return None, reason
    if listings is None:
        if parsed["day"] is not None:
            return None, "unknown"
        expected, _ignored = parse_contract(contract_for(session, root), root)
        if parsed["canonical"] != expected["canonical"]:
            return None, _calendar_reason(parsed, expected)
        stamped = dict(bar)
        stamped["raw_symbol"] = bar["contract"]
        stamped["contract"] = parsed["canonical"]
        return stamped, None
    listing = _active_listing(session, root, listings)
    if listing is None:
        return None, "wrong_roll"
    if parsed["canonical"] != listing["canonical"]:
        return None, _listing_reason(parsed, listing)
    if not _matches_expiry(parsed, listing["expiry"]):
        return None, "wrong_day"
    stamped = dict(bar)
    stamped["raw_symbol"] = bar["contract"]
    stamped["contract"] = parsed["canonical"]
    stamped["expiry"] = listing["expiry"].isoformat()
    return stamped, None


def _calendar_reason(parsed, expected):
    if parsed["month"] != expected["month"]:
        return "wrong_month"
    if parsed["year"] != expected["year"]:
        return "wrong_year"
    return "wrong_roll"


def _listing_reason(parsed, listing):
    month = {"H": 3, "M": 6, "U": 9, "Z": 12}[parsed["month"]]
    if month != listing["expiry"].month:
        return "wrong_month"
    if parsed["year"] != listing["expiry"].year:
        return "wrong_year"
    return "wrong_roll"


def contract_for(session, root):
    for expiry in _expiries(session.year) + _expiries(session.year + 1):
        if (expiry - session).days >= 8:
            month_code = {3: "H", 6: "M", 9: "U", 12: "Z"}[expiry.month]
            return "{0}{1}{2:02d}".format(root, month_code, expiry.year % 100)
    raise RuntimeError("no contract expiry follows this session")


def _expiries(year):
    from datetime import date

    found = []
    for month in (3, 6, 9, 12):
        fridays = [day for day in range(1, 22) if date(year, month, day).weekday() == 4]
        found.append(date(year, month, fridays[2]))
    return tuple(found)


def _valid_price(bar, tick):
    prices = (bar["open"], bar["high"], bar["low"], bar["close"])
    if any(price <= 0 for price in prices):
        return False
    if bar["high"] + 1e-9 < max(bar["open"], bar["close"]):
        return False
    if bar["low"] - 1e-9 > min(bar["open"], bar["close"]):
        return False
    for price in prices:
        if abs(price / tick - round(price / tick)) > 1e-6:
            return False
    return True


def _code(text):
    return str(text).replace("/", "").replace(" ", "").upper()


def _date(text):
    from datetime import date

    year, month, day = text.split("-")
    return date(int(year), int(month), int(day))


def _midnight(day):
    from datetime import datetime

    return datetime(day.year, day.month, day.day, tzinfo=_zone())

