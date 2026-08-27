"""M005-M008 (win/loss rate and won deal size), M019-M021 (win rate by
owner/source/segment).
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
from ..safe_math import decimal_median, safe_div
from ..sample_policy import DEFAULT_SAMPLE_POLICY, SamplePolicy, status_for_sample
from ..timewindow import Period


def calculate_win_rate(
    deals: Sequence[Deal],
    *,
    period: Optional[Period] = None,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> MetricResult:
    """`WON / (WON + LOST)`. OPEN deals are never part of the denominator.
    `period=None` (the default) is the plain, all-time definition; a
    `period` filters by `closed_at` for period-vs-period comparisons."""
    defn = METRIC_REGISTRY["M005"]
    closed = filters.closed_deals(deals)
    closed = filters.within_period(closed, period, "closed_at") if period is not None else closed
    won = sum(1 for d in closed if d.status is DealStatus.WON)
    lost = sum(1 for d in closed if d.status is DealStatus.LOST)
    denominator = won + lost
    rate = safe_div(won, denominator)
    warnings: list[str] = []
    if denominator == 0:
        warnings.append("no WON or LOST deals available to compute a win rate")
    status = status_for_sample(denominator, sample_policy)
    status = apply_readiness(status, warnings, quality_report, (AnalysisFamily.WIN_RATE,))
    return MetricResult(
        metric_id=defn.metric_id, name=defn.name, status=status, unit=defn.unit,
        value=rate, numerator=won, denominator=denominator, sample_size=denominator, period=period,
        required_fields=defn.required_fields, warnings=tuple(warnings),
    )


def calculate_loss_rate(
    deals: Sequence[Deal],
    *,
    period: Optional[Period] = None,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> MetricResult:
    """`LOST / (WON + LOST)`."""
    defn = METRIC_REGISTRY["M006"]
    closed = filters.closed_deals(deals)
    closed = filters.within_period(closed, period, "closed_at") if period is not None else closed
    won = sum(1 for d in closed if d.status is DealStatus.WON)
    lost = sum(1 for d in closed if d.status is DealStatus.LOST)
    denominator = won + lost
    rate = safe_div(lost, denominator)
    warnings: list[str] = []
    if denominator == 0:
        warnings.append("no WON or LOST deals available to compute a loss rate")
    status = status_for_sample(denominator, sample_policy)
    status = apply_readiness(status, warnings, quality_report, (AnalysisFamily.WIN_RATE,))
    return MetricResult(
        metric_id=defn.metric_id, name=defn.name, status=status, unit=defn.unit,
        value=rate, numerator=lost, denominator=denominator, sample_size=denominator, period=period,
        required_fields=defn.required_fields, warnings=tuple(warnings),
    )


def calculate_average_won_deal_size(
    deals: Sequence[Deal],
    *,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> MetricResult:
    defn = METRIC_REGISTRY["M007"]
    won = filters.won_deals(deals)
    n = len(won)
    total = sum((d.amount for d in won), Decimal(0))
    avg = safe_div(total, n)
    warnings: list[str] = []
    if avg is None:
        warnings.append("no WON deals available to compute an average deal size")
    status = status_for_sample(n, sample_policy)
    status = apply_readiness(status, warnings, quality_report, (AnalysisFamily.WIN_RATE,))
    return MetricResult(
        metric_id=defn.metric_id, name=defn.name, status=status, unit=defn.unit,
        value=avg, numerator=total, denominator=n, sample_size=n,
        required_fields=defn.required_fields, warnings=tuple(warnings),
    )


def calculate_median_won_deal_size(
    deals: Sequence[Deal],
    *,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> MetricResult:
    defn = METRIC_REGISTRY["M008"]
    won = filters.won_deals(deals)
    amounts = [d.amount for d in won]
    n = len(amounts)
    median = decimal_median(amounts)
    warnings: list[str] = []
    if median is None:
        warnings.append("no WON deals available to compute a median deal size")
    status = status_for_sample(n, sample_policy)
    status = apply_readiness(status, warnings, quality_report, (AnalysisFamily.WIN_RATE,))
    return MetricResult(
        metric_id=defn.metric_id, name=defn.name, status=status, unit=defn.unit,
        value=median, sample_size=n, required_fields=defn.required_fields, warnings=tuple(warnings),
    )


def _win_rate_by_dimension(
    deals: Sequence[Deal],
    dimension: Dimension,
    metric_id: str,
    *,
    sample_policy: SamplePolicy,
    quality_report: Optional[DataQualityReport],
    families: tuple,
) -> BreakdownMetricResult:
    defn = METRIC_REGISTRY[metric_id]
    closed = filters.closed_deals(deals)
    total_closed = len(closed)
    missing = filters.missing_dimension_count(closed, dimension)
    groups = filters.group_by_dimension(closed, dimension)

    segments = []
    for key in sorted(groups):
        group = groups[key]
        won = sum(1 for d in group if d.status is DealStatus.WON)
        lost = sum(1 for d in group if d.status is DealStatus.LOST)
        denom = won + lost
        rate = safe_div(won, denom)
        seg_status = status_for_sample(denom, sample_policy)
        seg_warnings = () if denom > 0 else ("no closed deals for this segment",)
        segments.append(
            SegmentValue(
                key=key, value=rate, numerator=won, denominator=denom, sample_size=denom,
                status=seg_status, warnings=seg_warnings,
            )
        )

    warnings: list[str] = []
    if total_closed == 0:
        status = MetricStatus.INSUFFICIENT_DATA
        warnings.append("no closed (WON/LOST) deals available for this breakdown")
    else:
        coverage = 1 - (missing / total_closed)
        if coverage < INSUFFICIENT_POPULATION_RATE:
            status = MetricStatus.INSUFFICIENT_DATA
        elif coverage < LIMITED_POPULATION_RATE:
            status = MetricStatus.LIMITED
        else:
            status = MetricStatus.AVAILABLE
        if missing > 0:
            warnings.append(
                f"{missing} of {total_closed} closed deals are missing '{dimension.value}' "
                "and are excluded from this breakdown"
            )
    status = apply_readiness(status, warnings, quality_report, families)

    return BreakdownMetricResult(
        metric_id=defn.metric_id, name=defn.name, unit=defn.unit, dimension=dimension.value,
        status=status, segments=tuple(segments), total_sample_size=total_closed,
        required_fields=defn.required_fields, warnings=tuple(warnings),
        evidence={"missing_dimension_count": missing, "total_closed_deal_count": total_closed},
    )


def calculate_win_rate_by_owner(
    deals: Sequence[Deal],
    *,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> BreakdownMetricResult:
    return _win_rate_by_dimension(
        deals, Dimension.OWNER, "M019", sample_policy=sample_policy, quality_report=quality_report,
        families=(AnalysisFamily.WIN_RATE, AnalysisFamily.OWNER_PERFORMANCE),
    )


def calculate_win_rate_by_source(
    deals: Sequence[Deal],
    *,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> BreakdownMetricResult:
    return _win_rate_by_dimension(
        deals, Dimension.SOURCE, "M020", sample_policy=sample_policy, quality_report=quality_report,
        families=(AnalysisFamily.WIN_RATE, AnalysisFamily.SOURCE_PERFORMANCE),
    )


def calculate_win_rate_by_segment(
    deals: Sequence[Deal],
    *,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> BreakdownMetricResult:
    return _win_rate_by_dimension(
        deals, Dimension.SEGMENT, "M021", sample_policy=sample_policy, quality_report=quality_report,
        families=(AnalysisFamily.WIN_RATE,),
    )
