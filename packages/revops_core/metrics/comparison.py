"""Generic current-period vs. previous-period comparison.

This is the one comparison mechanism in BUILD 5, reused by every period-
aware metric (`calculate_revenue_won`, `calculate_win_rate`,
`calculate_sales_cycle`, ...) rather than each metric growing its own
bespoke "vs last period" logic. A future Pipeline Doctor (BUILD 6+) that
wants "did win rate deteriorate recently" calls this the same way BUILD 5
itself does -- it never needs to recompute the underlying metric.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Callable, TypeVar

from .result import MetricResult
from .safe_math import relative_delta
from .timewindow import Period

_MetricFn = TypeVar("_MetricFn", bound=Callable[..., MetricResult])


def with_comparison(current: MetricResult, previous: MetricResult) -> MetricResult:
    """Attach `previous`'s value onto `current` as its comparison
    baseline: `comparison_period`, `previous_value`, `delta_absolute`, and
    `delta_relative`.

    Safe by construction: if either value is unavailable (`None`), only a
    warning is added -- no delta is fabricated. If `previous.value == 0`,
    `delta_absolute` is still reported (it's well-defined: `current - 0`)
    but `delta_relative` stays `None`, since "percent change from zero" has
    no finite, non-misleading answer.
    """
    if current.metric_id != previous.metric_id:
        raise ValueError(
            f"cannot compare different metrics: {current.metric_id!r} vs {previous.metric_id!r}"
        )

    warnings = list(current.warnings)
    delta_absolute = None
    delta_relative = None

    if current.value is not None and previous.value is not None:
        delta_absolute = current.value - previous.value
        delta_relative = relative_delta(current.value, previous.value)
        if previous.value == 0 and delta_relative is None:
            warnings.append("relative delta is undefined when the previous-period value is zero")
    else:
        warnings.append("comparison unavailable: current or previous period value is missing")

    return replace(
        current,
        comparison_period=previous.period,
        previous_value=previous.value,
        delta_absolute=delta_absolute,
        delta_relative=delta_relative,
        warnings=tuple(warnings),
    )


def compare_over_periods(
    compute_fn: _MetricFn,
    deals,
    current_period: Period,
    previous_period: Period,
    **kwargs,
) -> MetricResult:
    """Run `compute_fn` (any of this package's `period=`-aware metric
    functions) once over `current_period` and once over `previous_period`,
    and return the current result with the comparison attached."""
    current = compute_fn(deals, period=current_period, **kwargs)
    previous = compute_fn(deals, period=previous_period, **kwargs)
    return with_comparison(current, previous)
