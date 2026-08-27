"""Centralized safe arithmetic for the metrics engine.

Money stays `Decimal` end to end -- never `float` -- per BUILD 2's
financial-safe representation (`normalization/money.py`). Every division
here is guarded: a zero denominator returns `None` (the caller reports
`INSUFFICIENT_DATA`), it never raises and never silently substitutes 0.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional, Sequence, Union

Numeric = Union[Decimal, int, float]


def safe_div(numerator: Numeric, denominator: Numeric) -> Optional[Decimal]:
    """`numerator / denominator` as a `Decimal`, or `None` if the
    denominator is zero. Never raises `ZeroDivisionError`."""
    if denominator == 0:
        return None
    return Decimal(numerator) / Decimal(denominator)


def decimal_mean(values: Sequence[Decimal]) -> Optional[Decimal]:
    """Arithmetic mean of `values`, or `None` for an empty sequence (an
    average over zero records is undefined, not zero)."""
    if not values:
        return None
    return sum(values, Decimal(0)) / Decimal(len(values))


def decimal_median(values: Sequence[Decimal]) -> Optional[Decimal]:
    """Median of `values`, or `None` for an empty sequence. The even-count
    case averages the two middle values using `Decimal` division, so the
    result never picks up float error."""
    if not values:
        return None
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2 == 1:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / Decimal(2)


def relative_delta(current: Decimal, previous: Decimal) -> Optional[float]:
    """`(current - previous) / previous`, or `None` when `previous` is
    zero -- BUILD 5 never reports a fabricated infinite or misleading
    percentage for a zero-baseline comparison."""
    if previous == 0:
        return None
    return float((current - previous) / previous)
