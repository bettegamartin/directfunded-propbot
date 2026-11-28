"""Pre-registered session rules. Constants were not fit to a result.

The economic ideas, used only as hypotheses:

- Gao, Han, Li, and Zhou (2018), Journal of Financial Economics 129(2),
  394-414, report that the first half-hour predicts the last half-hour in ETFs.
- Holmberg, Lönnbark, and Lundström (2013), Finance Research Letters 10(1),
  27-33, study an opening-range breakout on crude oil. Their test used no costs.
- A cross-instrument lead is a stand-in for a lead-lag hypothesis. The futures
  papers named in the runbook were not given a fitted coefficient.

SYN-A and SYN-B are not those markets. A null-world loss is a falsification,
not a failed project.
"""

from __future__ import annotations

from research.synthetic.spec import PRIMARY_SYMBOL, SECOND_SYMBOL
from research.synthetic.types import Bar, StrategyView

# About two round trips of the published tick-value-5 cost (14 currency units).
# Reused, not searched again.
COST_FILTER_TICKS = 6
LAST_BUCKET = 5
OPEN_BUCKET = 0
FIRST_BUCKET = 1
PRIOR_SESSIONS = 5


def session_strategies() -> tuple:
    return (
        _Flat("no-trade"),
        LateFollow("late-follow"),
        LateMomentum("late-momentum"),
        GapReversal("gap-reversal"),
        CompressionBreak("compression-break"),
        LeadLag("lead-lag"),
    )


class _Flat:
    def __init__(self, name: str) -> None:
        self.name = name

    def targets(self, history: object, view: StrategyView) -> dict[str, int]:
        del history, view
        return {}


class LateFollow:
    """Known-mechanism control: last bucket takes the completed first-bucket sign."""

    def __init__(self, name: str) -> None:
        self.name = name

    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        del view
        out = {}
        for symbol in (PRIMARY_SYMBOL, SECOND_SYMBOL):
            out[symbol] = _last_bucket_sign(history.get(symbol, ()), 0)
        return out


class LateMomentum:
    """First bucket to last bucket, only if the move clears a volatility floor."""

    def __init__(self, name: str) -> None:
        self.name = name

    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        del view
        out = {}
        for symbol in (PRIMARY_SYMBOL, SECOND_SYMBOL):
            bars = history.get(symbol, ())
            floor = max(COST_FILTER_TICKS, _prior_range(bars) // 4)
            out[symbol] = _last_bucket_sign(bars, floor)
        return out


class GapReversal:
    """Fade an overnight gap only after the open bucket has started to fill it."""

    def __init__(self, name: str) -> None:
        self.name = name

    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        del view
        bars = history.get(PRIMARY_SYMBOL, ())
        last = _last(bars)
        if last is None or last.bar_index >= LAST_BUCKET:
            return {PRIMARY_SYMBOL: 0}
        current = [bar for bar in bars if bar.session_index == last.session_index]
        opening = _at(current, OPEN_BUCKET)
        if opening is None:
            return {PRIMARY_SYMBOL: 0}
        prior = _prior_close(bars, last.session_index)
        if prior is None:
            return {PRIMARY_SYMBOL: 0}
        gap = opening.open_ticks - prior
        if abs(gap) < COST_FILTER_TICKS:
            return {PRIMARY_SYMBOL: 0}
        if _sign(opening.close_ticks - opening.open_ticks) != -_sign(gap):
            return {PRIMARY_SYMBOL: 0}
        return {PRIMARY_SYMBOL: -_sign(gap)}


class CompressionBreak:
    """Break the prior session only after a tight range and a wide enough open."""

    def __init__(self, name: str) -> None:
        self.name = name

    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        del view
        bars = history.get(PRIMARY_SYMBOL, ())
        last = _last(bars)
        if last is None or last.bar_index >= LAST_BUCKET:
            return {PRIMARY_SYMBOL: 0}
        current = [bar for bar in bars if bar.session_index == last.session_index]
        opening = _at(current, OPEN_BUCKET)
        if opening is None or opening.high_ticks - opening.low_ticks < COST_FILTER_TICKS:
            return {PRIMARY_SYMBOL: 0}
        prior_bars = [bar for bar in bars if bar.session_index == last.session_index - 1]
        if not prior_bars:
            return {PRIMARY_SYMBOL: 0}
        prior_high = max(bar.high_ticks for bar in prior_bars)
        prior_low = min(bar.low_ticks for bar in prior_bars)
        trailing = _mean_prior_ranges(bars, last.session_index)
        if trailing <= 0 or (prior_high - prior_low) > trailing / 2:
            return {PRIMARY_SYMBOL: 0}
        if opening.close_ticks > prior_high:
            return {PRIMARY_SYMBOL: 1}
        if opening.close_ticks < prior_low:
            return {PRIMARY_SYMBOL: -1}
        return {PRIMARY_SYMBOL: 0}


class LeadLag:
    """SYN-A's last bucket follows SYN-B's completed first bucket. No same-bar lead."""

    def __init__(self, name: str) -> None:
        self.name = name

    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        del view
        leader = history.get(SECOND_SYMBOL, ())
        last = _last(leader)
        if last is None or last.bar_index != LAST_BUCKET - 1:
            return {PRIMARY_SYMBOL: 0, SECOND_SYMBOL: 0}
        current = [bar for bar in leader if bar.session_index == last.session_index]
        move = _first_move(current)
        if move is None or abs(move) < COST_FILTER_TICKS:
            return {PRIMARY_SYMBOL: 0, SECOND_SYMBOL: 0}
        return {PRIMARY_SYMBOL: _sign(move), SECOND_SYMBOL: 0}


def research_gate(rows: list[dict[str, object]]) -> dict[str, object]:
    """Eval-only labels. A null loss is expected. It does not end the work.

    Worth a later free-data test only when the matching world has positive net
    trading pnl at base cost, the null world does not, and the contrast world
    is weaker. That is not a real-market promotion.
    """

    index = {(row["configuration_id"], row["scenario_name"]): row for row in rows if row["cost"] == 1}
    checks = (
        ("late-follow", "strong", "inverted", "Known-mechanism control for a planted first-to-last effect."),
        ("late-momentum", "strong", "inverted", "Same mechanism with a pre-registered volatility floor."),
        ("gap-reversal", "gap-revert", "strong", "Gap fill is the matching world. Strong trend is the contrast."),
        ("lead-lag", "lead", "null", "Cross-instrument lead was withheld from the development grid."),
        ("compression-break", None, None, "No compression factor was planted, so this world cannot identify it."),
    )
    judged = []
    for name, matching, contrast, note in checks:
        null = index.get((name, "null"))
        match = index.get((name, matching)) if matching else None
        other = index.get((name, contrast)) if contrast else None
        null_pnl = _pnl(null)
        match_pnl = _pnl(match)
        other_pnl = _pnl(other)
        if matching is None:
            status = "not_identified"
        elif match_pnl > 0 and null_pnl <= 0 and other_pnl < match_pnl:
            status = "worth_later_data_test"
        else:
            status = "not_yet"
        judged.append(
            {
                "configuration_id": name,
                "status": status,
                "matching_world": matching,
                "null_net_trading_pnl": null_pnl,
                "matching_net_trading_pnl": match_pnl,
                "contrast_net_trading_pnl": other_pnl,
                "note": note,
            }
        )
    worth = [row["configuration_id"] for row in judged if row["status"] == "worth_later_data_test"]
    return {
        "qualified_as_real_strategy": False,
        "worth_later_data_test": worth,
        "rows": judged,
        "note": (
            "A null-world loss falsifies an unconditional edge. It is the expected "
            "result under no planted effect, not a reason to stop. Nothing here is "
            "a market edge or a reason to buy an account."
        ),
    }


def _pnl(row: dict[str, object] | None) -> float:
    if row is None:
        return 0.0
    return float(row["mean_net_trading_pnl"])


def _last_bucket_sign(bars: tuple[Bar, ...] | list[Bar], minimum: int) -> int:
    last = _last(bars)
    if last is None or last.bar_index != LAST_BUCKET - 1:
        return 0
    current = [bar for bar in bars if bar.session_index == last.session_index]
    move = _first_move(current)
    if move is None or abs(move) < minimum:
        return 0
    return _sign(move)


def _first_move(bars: list[Bar]) -> int | None:
    opening = _at(bars, OPEN_BUCKET)
    first = _at(bars, FIRST_BUCKET)
    if opening is None or first is None:
        return None
    return first.close_ticks - opening.open_ticks


def _prior_range(bars: list[Bar] | tuple[Bar, ...]) -> int:
    last = _last(bars)
    if last is None:
        return 0
    prior = [bar for bar in bars if bar.session_index == last.session_index - 1]
    if not prior:
        return 0
    return max(bar.high_ticks for bar in prior) - min(bar.low_ticks for bar in prior)


def _mean_prior_ranges(bars: list[Bar], session_index: int) -> float:
    widths = []
    for offset in range(1, PRIOR_SESSIONS + 1):
        chunk = [bar for bar in bars if bar.session_index == session_index - offset]
        if not chunk:
            continue
        widths.append(max(bar.high_ticks for bar in chunk) - min(bar.low_ticks for bar in chunk))
    if not widths:
        return 0.0
    return sum(widths) / len(widths)


def _prior_close(bars: list[Bar], session_index: int) -> int | None:
    prior = [bar for bar in bars if bar.session_index == session_index - 1]
    if not prior:
        return None
    return prior[-1].close_ticks


def _at(bars: list[Bar], bar_index: int) -> Bar | None:
    for bar in bars:
        if bar.bar_index == bar_index:
            return bar
    return None


def _last(bars: list[Bar] | tuple[Bar, ...]) -> Bar | None:
    if not bars:
        return None
    return bars[-1]


def _sign(value: int) -> int:
    if value > 0:
        return 1
    if value < 0:
        return -1
    return 0
