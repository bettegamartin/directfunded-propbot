"""Paste this file into one QuantConnect Research cell.

Leave AUTHORIZE_FREE_HISTORY false. The cell then uses the built-in synthetic
minutes and does not request history. Set it true only inside your own free
Research session when you want one MES minute request. Do not start live or
paper trading. Do not paste minute bars back into a public repository.

Phone or desktop browser: free organization, Algorithm Lab, Research, new
notebook, paste, run. No local install.
"""

from __future__ import annotations

AUTHORIZE_FREE_HISTORY = False
PRIMARY = "trend-break"
SYMBOL = "MES"


def synthetic_minutes():
    """Invented minutes for a local check. Not a market and not a year."""

    from datetime import date, datetime, timedelta
    from zoneinfo import ZoneInfo

    from research.synthetic.minute_book import MinuteBar, RTH_OPEN, contract_for, session_close

    zone = ZoneInfo("America/New_York")
    found = []
    for month in range(1, 13):
        session = date(2024, month, 15)
        if session.weekday() >= 5:
            session = date(2024, month, 16)
        moment = datetime.combine(session, RTH_OPEN, zone) + timedelta(minutes=1)
        close = datetime.combine(session, session_close(session), zone)
        contract = contract_for(session)
        while moment <= close:
            found.append(MinuteBar(contract, moment, 5000.0, 5000.25, 4999.75, 5000.0))
            moment += timedelta(minutes=1)
    return tuple(found)


def fetch_free_history(book: object):
    """One free minute request. Not called unless the owner authorizes it."""

    resolution = getattr(book, "minute_resolution", "minute")
    if resolution not in {"minute", "Minute"}:
        raise ValueError("the free tier path is minute or coarser, not tick or second")
    book.add_future(SYMBOL, resolution)
    return book.history(SYMBOL, resolution)


def run_cell(authorize: bool | None = None, book: object | None = None):
    from research.synthetic.minute_book import preflight, run_research

    allowed = AUTHORIZE_FREE_HISTORY if authorize is None else authorize
    if not allowed:
        minutes = synthetic_minutes()
        requested = False
    else:
        if book is None:
            raise RuntimeError("an authorized run needs the Research book")
        minutes = tuple(fetch_free_history(book))
        requested = True
    report = run_research(minutes, release_holdout=False, primary=PRIMARY)
    report["history_requested"] = requested
    report["preflight"] = preflight()
    report["qualified_trading_candidates"] = []
    return report


def main() -> int:
    report = run_cell(authorize=False)
    print(
        "unit=USD schema_1_1=false history_requested="
        f"{report['history_requested']} primary={report['primary']} "
        f"scored_sessions={report['scored_sessions']} payout={report['payout']}"
    )
    print("not a qualified strategy and not a data download")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
