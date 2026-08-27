"""Shared recent-vs-previous trend machinery, reused by PROGRESSION_HEALTH
and VELOCITY_HEALTH.

This does not reimplement comparison logic: it is a thin wrapper around
BUILD 5's own `metrics.comparison.compare_over_periods` / `with_comparison`
and `metrics.timewindow.last_n_days` / `previous_n_days` -- exactly the
mechanism BUILD 5's own docs anticipate a future Pipeline Doctor using
("calls this the same way BUILD 5 itself does"). BUILD 6 never
recalculates a metric a different way than BUILD 5 already defines it.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from typing import Optional, Sequence

from revops_core.metrics import (
    MetricResult,
    Period,
    compare_over_periods,
    last_n_days,
    previous_n_days,
    with_comparison,
)
from revops_core.metrics import filters as metric_filters
from revops_core.metrics.catalog import volume
from revops_core.models import Deal
from revops_core.validation import DataQualityReport

TREND_WINDOW_DAYS = 90
"""Recent-vs-previous comparison window for every PERIOD_COMPARISON-based
dimension. A quarter-length window is long enough to gather a meaningful
closed-deal sample for a typical B2B sales cycle while still being
"recent" -- chosen independently of any one demo dataset's own generation
parameters."""

MAX_TREND_MAGNITUDE = 0.5
"""A relative delta is capped at +/-50% before being mapped to a score --
one abnormally large swing (e.g. a previous period with a handful of
deals) must not single-handedly saturate a dimension score at 0 or 100."""


def trend_periods(reference_date: date) -> tuple[Period, Period]:
    current = last_n_days(reference_date, TREND_WINDOW_DAYS)
    previous = previous_n_days(reference_date, TREND_WINDOW_DAYS)
    return current, previous


def trend_score(delta_relative: Optional[float], *, favorable: str = "increase") -> Optional[float]:
    """Map a `MetricResult.delta_relative` to a 0-100 score:

        delta_relative == 0            -> 50 (flat, neutral)
        delta_relative >= +50% (favorable) -> 100
        delta_relative <= -50% (favorable) -> 0

    `favorable="decrease"` inverts the sign for metrics where a smaller
    number is the healthier direction (e.g. sales cycle length). Returns
    `None` when `delta_relative` itself is `None` -- there is nothing to
    score, the caller must fall back to a different baseline."""
    if delta_relative is None:
        return None
    capped = max(-MAX_TREND_MAGNITUDE, min(MAX_TREND_MAGNITUDE, delta_relative))
    if favorable == "decrease":
        capped = -capped
    return round(50.0 + capped * 100.0, 2)


def period_compare_with_kwarg(
    compute_fn,
    deals: Sequence[Deal],
    reference_date: date,
    *,
    quality_report: Optional[DataQualityReport],
) -> MetricResult:
    """For metric functions that accept a `period=` keyword directly
    (`win_loss.calculate_win_rate`, `cycle_time.calculate_sales_cycle`,
    `volume.calculate_revenue_won`)."""
    current, previous = trend_periods(reference_date)
    return compare_over_periods(compute_fn, deals, current, previous, quality_report=quality_report)


def closed_deal_count_trend(
    deals: Sequence[Deal], reference_date: date, *, quality_report: Optional[DataQualityReport]
) -> MetricResult:
    """`volume.calculate_closed_deals` has no `period=` kwarg (it counts an
    exact, fully-enumerated population, not a rate), so the period split
    happens here via `filters.within_period` on `closed_at` -- the same
    filtering `compare_over_periods` would have applied internally -- and
    the two results are combined with `with_comparison` exactly as BUILD 5
    combines any other pair of period results."""
    current_period, previous_period = trend_periods(reference_date)
    current_deals = metric_filters.within_period(deals, current_period, "closed_at")
    previous_deals = metric_filters.within_period(deals, previous_period, "closed_at")
    current_result = volume.calculate_closed_deals(current_deals, quality_report=quality_report)
    current_result = replace(current_result, period=current_period)
    previous_result = volume.calculate_closed_deals(previous_deals, quality_report=quality_report)
    previous_result = replace(previous_result, period=previous_period)
    return with_comparison(current_result, previous_result)
