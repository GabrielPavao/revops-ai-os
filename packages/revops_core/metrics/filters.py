"""Reusable deal selection, grouping, and period filtering.

`Dimension` is deliberately a small closed set (the four BUILD 5 asks
for) rather than a generic "group by any attribute" facility -- adding a
future dimension means adding one enum member and wiring it into
`dimension_value`, not building an OLAP layer.
"""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Optional, Sequence

from revops_core.models import Deal, DealStatus

from .timewindow import Period


class Dimension(str, Enum):
    OWNER = "owner"
    SOURCE = "source"
    SEGMENT = "segment"
    STAGE = "stage"


def dimension_value(deal: Deal, dimension: Dimension) -> Optional[str]:
    return getattr(deal, dimension.value)


def open_deals(deals: Sequence[Deal]) -> tuple[Deal, ...]:
    return tuple(d for d in deals if d.status is DealStatus.OPEN)


def won_deals(deals: Sequence[Deal]) -> tuple[Deal, ...]:
    return tuple(d for d in deals if d.status is DealStatus.WON)


def lost_deals(deals: Sequence[Deal]) -> tuple[Deal, ...]:
    return tuple(d for d in deals if d.status is DealStatus.LOST)


def closed_deals(deals: Sequence[Deal]) -> tuple[Deal, ...]:
    return tuple(d for d in deals if d.status in (DealStatus.WON, DealStatus.LOST))


def within_period(deals: Sequence[Deal], period: Optional[Period], date_field: str) -> tuple[Deal, ...]:
    """Deals whose `date_field` falls inside `period`. `period=None` means
    "no time filter" -- every deal (with any value for `date_field`, incl.
    `None`) passes through unfiltered."""
    if period is None:
        return tuple(deals)
    result = []
    for deal in deals:
        value: Optional[date] = getattr(deal, date_field)
        if value is not None and period.contains(value):
            result.append(deal)
    return tuple(result)


def group_by_dimension(deals: Sequence[Deal], dimension: Dimension) -> dict[str, list[Deal]]:
    """Deals grouped by `dimension`'s value. Deals missing that dimension
    are excluded from every group -- see `missing_dimension_count` to
    account for them instead of silently dropping them from a report."""
    groups: dict[str, list[Deal]] = {}
    for deal in deals:
        key = dimension_value(deal, dimension)
        if key is None:
            continue
        groups.setdefault(key, []).append(deal)
    return groups


def missing_dimension_count(deals: Sequence[Deal], dimension: Dimension) -> int:
    return sum(1 for d in deals if dimension_value(d, dimension) is None)
