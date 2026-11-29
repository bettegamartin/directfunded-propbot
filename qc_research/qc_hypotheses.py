"""Predeclared opening, failure, gap, and midday hypotheses.

Importing this module does not construct QuantBook and does not request history.
These four definitions are not threshold edits of the frozen three.
"""
from qc_constants import COST_TICKS, HOLD_CAP, LAST_BAR, ROUND_TRIP_TICKS, SYN
from qc_session import _at, _half_hour, _last, _prior_close, _sign

def make_rules():
    """Four mechanisms. None of them is a threshold edit of the frozen three."""

    syn = SYN
    last_bar = LAST_BAR
    cost_ticks = COST_TICKS
    round_trip = ROUND_TRIP_TICKS
    hold_cap = HOLD_CAP

    def last(bars):
        return _last(bars)

    def at(bars, index):
        return _at(bars, index)

    def sign(value):
        return _sign(value)

    class OpenContinue:
        """Opening-imbalance continuation for the next two hours.

        The sign is the prior close to the first half-hour close, the same
        causal print late-m30 reads, but the trade is opened on the next bar
        and flattened after bar 4 closes. It does not wait for the last
        half-hour. One entry. The gap itself is not the fill.
        """

        name = "open-continue"

        def targets(self, history, view):
            bars = history.get(syn, ())
            current = last(bars)
            if current is None or current.bar_index >= last_bar:
                return {syn: 0}
            held = view.quantity.get(syn, 0)
            if held and current.bar_index < 4:
                return {syn: held}
            if held or current.bar_index != 0:
                return {syn: 0}
            drive = _half_hour(bars, current.session_index)
            if drive is None or abs(drive) < round_trip:
                return {syn: 0}
            return {syn: sign(drive)}

    class FailedBreak:
        """Fade a break of the prior session that closes back inside.

        trend-break follows a break and requires a compressed prior session.
        This fades the failure, does not require compression, and does not
        use the opening bar. One entry. The target is the prior close. The
        time stop is the frozen eight-bar cap.
        """

        name = "failed-break"

        def targets(self, history, view):
            bars = history.get(syn, ())
            current = last(bars)
            if current is None or current.bar_index >= last_bar:
                return {syn: 0}
            found = _failure(bars, current.session_index)
            held = view.quantity.get(syn, 0)
            if held:
                if current.bar_index < hold_cap and found is not None and not _reached(current, found):
                    return {syn: held}
                return {syn: 0}
            if found is None or current.bar_index != found[0]:
                return {syn: 0}
            return {syn: found[1]}

    def _failure(bars, session_index):
        prior = [bar for bar in bars if bar.session_index == session_index - 1]
        current = [bar for bar in bars if bar.session_index == session_index]
        if not prior or not current:
            return None
        hi = max(bar.high_ticks for bar in prior)
        lo = min(bar.low_ticks for bar in prior)
        prior_close = prior[-1].close_ticks
        broke_up = False
        broke_down = False
        for bar in current:
            if bar.bar_index == 0:
                continue
            if bar.high_ticks >= hi + cost_ticks:
                broke_up = True
            if bar.low_ticks <= lo - cost_ticks:
                broke_down = True
            if broke_up and bar.close_ticks <= hi:
                return bar.bar_index, -1, prior_close
            if broke_down and bar.close_ticks >= lo:
                return bar.bar_index, 1, prior_close
        return None

    def _reached(current, found):
        _index, direction, prior_close = found
        if direction < 0:
            return current.close_ticks <= prior_close
        return current.close_ticks >= prior_close

    class GapContinue:
        """One trade with an overnight gap that already clears the round-trip cost.

        The signal is the opening bar's open against the prior close. The fill
        is the next open, so the gap print itself is not profit. Flat after
        bar 4 closes, or sooner if the close has traveled one gap from the
        opening print. No re-entry. This is not a second entry after a stop.
        """

        name = "gap-continue"

        def targets(self, history, view):
            bars = history.get(syn, ())
            current = last(bars)
            if current is None or current.bar_index >= last_bar:
                return {syn: 0}
            found = _gap(bars, current.session_index)
            held = view.quantity.get(syn, 0)
            if held:
                if current.bar_index < 4 and found is not None and not _gap_done(bars, current, found):
                    return {syn: held}
                return {syn: 0}
            if found is None or current.bar_index != 0:
                return {syn: 0}
            return {syn: found[0]}

    def _gap(bars, session_index):
        current = [bar for bar in bars if bar.session_index == session_index]
        opening = at(current, 0)
        prior = _prior_close(bars, session_index)
        if opening is None or prior is None:
            return None
        gap = opening.open_ticks - prior
        if abs(gap) < round_trip:
            return None
        return sign(gap), abs(gap), opening.open_ticks

    def _gap_done(bars, current, found):
        direction, size, origin = found
        if current.bar_index == 0:
            return False
        if direction > 0:
            return current.close_ticks - origin >= size
        return origin - current.close_ticks >= size

    class MiddayPersist:
        """Enter only when the first four half-hours agree, then hold to the close.

        Each of those closes must clear the frozen 3-tick cost from the
        session open, and they must share a sign. One entry, at bar 4's open.
        orb-hold enters from an opening-range break. This waits for four
        completed half-hours and does not use the prior session.
        """

        name = "midday-persist"

        def targets(self, history, view):
            bars = history.get(syn, ())
            current = last(bars)
            if current is None or current.bar_index >= last_bar:
                return {syn: 0}
            held = view.quantity.get(syn, 0)
            if held:
                return {syn: held}
            if current.bar_index != 3:
                return {syn: 0}
            direction = _agreement(bars, current.session_index)
            if direction == 0:
                return {syn: 0}
            return {syn: direction}

    def _agreement(bars, session_index):
        current = [bar for bar in bars if bar.session_index == session_index]
        opening = at(current, 0)
        if opening is None:
            return 0
        signs = []
        for index in range(4):
            bar = at(current, index)
            if bar is None:
                return 0
            move = bar.close_ticks - opening.open_ticks
            if abs(move) < cost_ticks:
                return 0
            signs.append(sign(move))
        if len(set(signs)) != 1:
            return 0
        return signs[0]

    return (
        OpenContinue(),
        FailedBreak(),
        GapContinue(),
        MiddayPersist(),
    )


