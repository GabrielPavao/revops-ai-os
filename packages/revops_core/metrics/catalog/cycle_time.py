"""M009 (sales cycle), M022-M023 (sales cycle by owner/source).

Sales cycle is always `closed_at - created_at` for WON deals -- never
`expected_close_date`, which is a forward-looking forecast field, not an
observation of what actually happened.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional, Sequence

from revops_core.models import Deal, DealStatus
from revops_core.validation import AnalysisFamily, DataQualityReport
from revops_core.validation.readiness import INSUFFICIENT_POPULATION_RATE, LIMITED_POPULATION_RATE

from .. import filters
from ..filters import Dimension
from ..readiness_bridge import apply_readiness
from ..registry import METRIC_REGISTRY
from ..result import BreakdownMetricResult, MetricResult, MetricStatus, SegmentValue
from ..safe_math import decimal_mean, decimal_median
from ..sample_policy import DEFAULT_SAMPLE_POLICY, SamplePolicy, status_for_sample
from ..timewindow import Period


def _usable_won_cycles(deals: Sequence[Deal]) -> list[Deal]:
    return [d for d in deals if d.status is DealStatus.WON and d.created_at is not None and d.closed_at is not None]


def _cycle_days(deal: Deal) -> Decimal:
    return Decimal((deal.closed_at - deal.created_at).days)


def calculate_sales_cycle(
    deals: Sequence[Deal],
    *,
    period: Optional[Period] = None,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> MetricResult:
    defn = METRIC_REGISTRY["M009"]
    usable = _usable_won_cycles(deals)
    usable = filters.within_period(usable, period, "closed_at") if period is not None else usable
    cycles = [_cycle_days(d) for d in usable]
    n = len(cycles)
    avg = decimal_mean(cycles)
    median = decimal_median(cycles)
    warnings: list[str] = []
    if n == 0:
        warnings.append("no WON deals with a usable created_at/closed_at to compute a sales cycle")
    status = status_for_sample(n, sample_policy)
    status = apply_readiness(status, warnings, quality_report, (AnalysisFamily.SALES_CYCLE,))
    return MetricResult(
        metric_id=defn.metric_id, name=defn.name, status=status, unit=defn.unit,
        value=avg, sample_size=n, period=period, required_fields=defn.required_fields,
        warnings=tuple(warnings), evidence={"average_days": avg, "median_days": median},
    )


def _sales_cycle_by_dimension(
    deals: Sequence[Deal],
    dimension: Dimension,
    metric_id: str,
    *,
    sample_policy: SamplePolicy,
    quality_report: Optional[DataQualityReport],
    families: tuple,
) -> BreakdownMetricResult:
    defn = METRIC_REGISTRY[metric_id]
    usable = _usable_won_cycles(deals)
    total_usable = len(usable)
    missing = filters.missing_dimension_count(usable, dimension)
    groups = filters.group_by_dimension(usable, dimension)

    segments = []
    for key in sorted(groups):
        cycles = [_cycle_days(d) for d in groups[key]]
        n = len(cycles)
        avg = decimal_mean(cycles)
        median = decimal_median(cycles)
        seg_status = status_for_sample(n, sample_policy)
        segments.append(
            SegmentValue(
                key=key, value=avg, sample_size=n, status=seg_status,
                evidence={"average_days": avg, "median_days": median},
            )
        )

    warnings: list[str] = []
    if total_usable == 0:
        status = MetricStatus.INSUFFICIENT_DATA
        warnings.append("no WON deals with a usable created_at/closed_at available for this breakdown")
    else:
        coverage = 1 - (missing / total_usable)
        if coverage < INSUFFICIENT_POPULATION_RATE:
            status = MetricStatus.INSUFFICIENT_DATA
        elif coverage < LIMITED_POPULATION_RATE:
            status = MetricStatus.LIMITED
        else:
            status = MetricStatus.AVAILABLE
        if missing > 0:
            warnings.append(
                f"{missing} of {total_usable} usable WON deals are missing '{dimension.value}' "
                "and are excluded from this breakdown"
            )
    status = apply_readiness(status, warnings, quality_report, families)

    return BreakdownMetricResult(
        metric_id=defn.metric_id, name=defn.name, unit=defn.unit, dimension=dimension.value,
        status=status, segments=tuple(segments), total_sample_size=total_usable,
        required_fields=defn.required_fields, warnings=tuple(warnings),
        evidence={"missing_dimension_count": missing, "total_usable_deal_count": total_usable},
    )


def calculate_sales_cycle_by_owner(
    deals: Sequence[Deal],
    *,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> BreakdownMetricResult:
    return _sales_cycle_by_dimension(
        deals, Dimension.OWNER, "M022", sample_policy=sample_policy, quality_report=quality_report,
        families=(AnalysisFamily.SALES_CYCLE, AnalysisFamily.OWNER_PERFORMANCE),
    )


def calculate_sales_cycle_by_source(
    deals: Sequence[Deal],
    *,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> BreakdownMetricResult:
    return _sales_cycle_by_dimension(
        deals, Dimension.SOURCE, "M023", sample_policy=sample_policy, quality_report=quality_report,
        families=(AnalysisFamily.SALES_CYCLE, AnalysisFamily.SOURCE_PERFORMANCE),
    )
