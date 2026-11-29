"""Fill sequencing for the offline walker.

Stops are tested before favorable targets. A bar that opens through a stop
fills at the open, then adverse slippage is applied. These functions do not
submit orders anywhere.
"""

from __future__ import annotations

from research.synthetic.types import Bar


def slipped(raw_ticks: int, order_quantity: int, slippage_ticks: int) -> int:
    """Buy higher and sell lower. ``order_quantity`` is the order being filled."""

    if slippage_ticks < 0:
        raise ValueError("slippage cannot be negative")
    if order_quantity > 0:
        return raw_ticks + slippage_ticks
    if order_quantity < 0:
        return raw_ticks - slippage_ticks
    return raw_ticks


def resolve_intrabar_exit(
    quantity: int,
    bar: Bar,
    stop_ticks: int,
    target_ticks: int | None,
    slippage_ticks: int,
) -> int | None:
    """Return an exit fill, or ``None`` when neither stop nor target is hit.

    The adverse stop is decided before ``target_ticks``. Both prices are
    active orders, not signals. ``quantity`` is the open position.
    """

    if quantity == 0:
        return None
    if quantity > 0:
        stop_hit = bar.low_ticks <= stop_ticks or bar.open_ticks <= stop_ticks
        if stop_hit:
            raw = bar.open_ticks if bar.open_ticks <= stop_ticks else stop_ticks
            return slipped(raw, -1, slippage_ticks)
        if target_ticks is not None and bar.high_ticks >= target_ticks:
            raw = bar.open_ticks if bar.open_ticks >= target_ticks else target_ticks
            return slipped(raw, -1, slippage_ticks)
        return None
    stop_hit = bar.high_ticks >= stop_ticks or bar.open_ticks >= stop_ticks
    if stop_hit:
        raw = bar.open_ticks if bar.open_ticks >= stop_ticks else stop_ticks
        return slipped(raw, 1, slippage_ticks)
    if target_ticks is not None and bar.low_ticks <= target_ticks:
        raw = bar.open_ticks if bar.open_ticks <= target_ticks else target_ticks
        return slipped(raw, 1, slippage_ticks)
    return None


def clip_quantities(
    desired: dict[str, int],
    *,
    per_symbol: int,
    total: int,
) -> dict[str, int]:
    """Clip to the invented contract caps. Symbol name breaks ties."""

    if per_symbol < 0 or total < 0:
        raise ValueError("caps cannot be negative")
    clipped = {
        symbol: max(-per_symbol, min(per_symbol, quantity))
        for symbol, quantity in desired.items()
    }
    while sum(abs(quantity) for quantity in clipped.values()) > total:
        symbol = max(clipped, key=lambda name: (abs(clipped[name]), name))
        if clipped[symbol] == 0:
            break
        clipped[symbol] -= 1 if clipped[symbol] > 0 else -1
    return clipped
