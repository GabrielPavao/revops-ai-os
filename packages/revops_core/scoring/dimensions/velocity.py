"""VELOCITY_HEALTH (10%) -- is revenue moving through the pipeline at a
similar (or better) clip than before?

v1 uses sales-cycle trend (shorter is better) and revenue-won trend
(higher is better), both recent-90-days-vs-previous-90-days. "Pipeline
generation trend" (new pipeline created per period) is deliberately not
implemented -- BUILD 5 has no such metric, and inventing one here would be
exactly the fabricated formula the BUILD 6 spec forbids.

Unlike `progression.py`, this dimension has **no heuristic fallback**: a
plain (non-trend) sales-cycle-in-days or revenue-won-in-currency number
has no natural 0-100 scale without inventing an external benchmark (a
target cycle length, a target revenue figure), so when neither trend is
computable the honest answer is NOT_SCORED, not a fabricated heuristic.
"""

from __future__ import annotations

from datetime import date
from typing import Optional, Sequence

from revops_core.metrics.catalog import cycle_time, volume
from revops_core.models import Deal
from revops_core.validation import DataQualityReport

from ..baseline import Baseline, BaselineType
from ..dimension import HealthDimension
from ..result import DimensionScore
from ..trend import TREND_WINDOW_DAYS, period_compare_with_kwarg, trend_score
from ._common import as_float, not_scored, scored

_DIMENSION = HealthDimension.VELOCITY_HEALTH.value


def score_velocity_health(
    deals: Sequence[Deal],
    reference_date: Optional[date],
    quality_report: Optional[DataQualityReport],
) -> DimensionScore:
    if reference_date is None:
        return not_scored(_DIMENSION, "no reference date available to compute recent-vs-previous velocity trends")

    cycle_trend = period_compare_with_kwarg(cycle_time.calculate_sales_cycle, deals, reference_date, quality_report=quality_report)
    revenue_trend = period_compare_with_kwarg(volume.calculate_revenue_won, deals, reference_date, quality_report=quality_report)

    components: list[tuple[float, int]] = []
    inputs: dict = {}
    evidence: dict = {}
    warnings: list[str] = []

    if cycle_trend.delta_relative is not None:
        s = trend_score(cycle_trend.delta_relative, favorable="decrease")
        n = cycle_trend.sample_size or 0
        components.append((s, n))
        inputs["sales_cycle_current_days"] = as_float(cycle_trend.value)
        inputs["sales_cycle_previous_days"] = as_float(cycle_trend.previous_value)
        inputs["sales_cycle_delta_relative"] = cycle_trend.delta_relative
        evidence["sales_cycle_trend_score"] = s
    else:
        warnings.append(
            f"sales-cycle period-comparison trend unavailable: thin or missing WON-deal sample in one of the "
            f"two {TREND_WINDOW_DAYS}-day windows"
        )

    if revenue_trend.delta_relative is not None:
        s = trend_score(revenue_trend.delta_relative, favorable="increase")
        n = revenue_trend.sample_size or 0
        components.append((s, n))
        inputs["revenue_won_current"] = as_float(revenue_trend.value)
        inputs["revenue_won_previous"] = as_float(revenue_trend.previous_value)
        inputs["revenue_won_delta_relative"] = revenue_trend.delta_relative
        evidence["revenue_won_trend_score"] = s
    else:
        warnings.append(
            f"revenue-won period-comparison trend unavailable: thin or missing WON-deal sample in one of the "
            f"two {TREND_WINDOW_DAYS}-day windows"
        )

    if not components:
        return not_scored(
            _DIMENSION,
            "no comparable recent-vs-previous sales-cycle or revenue-won trend could be computed, and no "
            "defensible heuristic exists for velocity without inventing a currency- or day-count benchmark",
        )

    score = sum(s for s, _ in components) / len(components)
    sample_size = sum(n for _, n in components)
    baseline = Baseline(
        type=BaselineType.PERIOD_COMPARISON,
        description=f"last {TREND_WINDOW_DAYS} days vs. previous {TREND_WINDOW_DAYS} days, by closed_at",
        evidence={"sub_signals": sorted(evidence)},
    )
    return scored(
        _DIMENSION,
        score,
        baseline,
        sample_size,
        inputs,
        f"Sales-cycle and revenue-won trend over the last {TREND_WINDOW_DAYS} days vs. the previous {TREND_WINDOW_DAYS} days.",
        evidence=evidence,
        warnings=tuple(warnings),
    )
