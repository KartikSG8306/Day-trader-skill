"""Shared causal intraday signal rules for replay and paper monitoring."""

from __future__ import annotations

from typing import Any


def opening_range_signal(bars: list[dict[str, Any]], index: int, opening_bars: int = 3) -> dict[str, float] | None:
    """Return an ORB long signal at index using bars through index only.

    Entry is deferred to the following bar by callers. This function never
    reads a future row, which lets replay and polling callers share a rule.
    """
    if opening_bars < 1 or index < opening_bars or index >= len(bars):
        return None
    opening = bars[:opening_bars]
    high = max(float(bar["high"]) for bar in opening)
    low = min(float(bar["low"]) for bar in opening)
    close = float(bars[index]["close"])
    if close > high:
        return {"entry_reference": close, "stop_reference": low,
                "signal_index": index, "fill_index": index + 1}
    return None
