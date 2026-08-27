"""M001-M004 (open pipeline volume), M017 (closed deal counts), M018
(revenue won within a period).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional, Sequence

from revops_core.models import Deal, DealStatus
from revops_core.validation import AnalysisFamily, DataQualityReport

from .. import filters
from ..readiness_bridge import apply_readiness
from ..registry import METRIC_REGISTRY
from ..result import MetricResult, MetricStatus
from ..safe_math import decimal_median, safe_div
from ..sample_policy import DEFAULT_SAMPLE_POLICY, SamplePolicy, status_for_sample
from ..timewindow import Period


def calculate_open_pipeline_value(
    deals: Sequence[Deal],
    *,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> MetricResult:
    defn = METRIC_REGISTRY["M001"]
    open_ = filters.open_deals(deals)
    n = len(open_)
    total = sum((d.amount for d in open_), Decimal(0))
    warnings: list[str] = []
    if n == 0:
        warnings.append("no OPEN deals in dataset; the total is a legitimate zero, not missing data")
    status = apply_readiness(MetricStatus.AVAILABLE, warnings, quality_report, (AnalysisFamily.PIPELINE_VALUE,))
    return MetricResult(
        metric_id=defn.metric_id, name=defn.name, status=status, unit=defn.unit,
        value=total, numerator=total, denominator=None, sample_size=n,
        required_fields=defn.required_fields, warnings=tuple(warnings),
    )


def calculate_open_deal_count(
    deals: Sequence[Deal],
    *,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> MetricResult:
    defn = METRIC_REGISTRY["M002"]
    open_ = filters.open_deals(deals)
    n = len(open_)
    warnings: list[str] = []
    if n == 0:
        warnings.append("no OPEN deals in dataset; the count is a legitimate zero, not missing data")
    status = apply_readiness(MetricStatus.AVAILABLE, warnings, quality_report, (AnalysisFamily.PIPELINE_VALUE,))
    return MetricResult(
        metric_id=defn.metric_id, name=defn.name, status=status, unit=defn.unit,
        value=n, sample_size=n, required_fields=defn.required_fields, warnings=tuple(warnings),
    )


def calculate_average_open_deal_size(
    deals: Sequence[Deal],
    *,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> MetricResult:
    defn = METRIC_REGISTRY["M003"]
    open_ = filters.open_deals(deals)
    n = len(open_)
    total = sum((d.amount for d in open_), Decimal(0))
    avg = safe_div(total, n)
    warnings: list[str] = []
    if avg is None:
        warnings.append("no OPEN deals available to compute an average deal size")
    status = status_for_sample(n, sample_policy)
    status = apply_readiness(status, warnings, quality_report, (AnalysisFamily.PIPELINE_VALUE,))
    return MetricResult(
        metric_id=defn.metric_id, name=defn.name, status=status, unit=defn.unit,
        value=avg, numerator=total, denominator=n, sample_size=n,
        required_fields=defn.required_fields, warnings=tuple(warnings),
    )


def calculate_median_open_deal_size(
    deals: Sequence[Deal],
    *,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> MetricResult:
    defn = METRIC_REGISTRY["M004"]
    open_ = filters.open_deals(deals)
    amounts = [d.amount for d in open_]
    n = len(amounts)
    median = decimal_median(amounts)
    warnings: list[str] = []
    if median is None:
        warnings.append("no OPEN deals available to compute a median deal size")
    status = status_for_sample(n, sample_policy)
    status = apply_readiness(status, warnings, quality_report, (AnalysisFamily.PIPELINE_VALUE,))
    return MetricResult(
        metric_id=defn.metric_id, name=defn.name, status=status, unit=defn.unit,
        value=median, sample_size=n, required_fields=defn.required_fields, warnings=tuple(warnings),
    )


def calculate_closed_deals(
    deals: Sequence[Deal],
    *,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> MetricResult:
    defn = METRIC_REGISTRY["M017"]
    closed = filters.closed_deals(deals)
    won = sum(1 for d in closed if d.status is DealStatus.WON)
    lost = sum(1 for d in closed if d.status is DealStatus.LOST)
    total = won + lost
    warnings: list[str] = []
    if total == 0:
        warnings.append("no closed (WON/LOST) deals in dataset; the counts are a legitimate zero, not missing data")
    status = apply_readiness(MetricStatus.AVAILABLE, warnings, quality_report, (AnalysisFamily.WIN_RATE,))
    return MetricResult(
        metric_id=defn.metric_id, name=defn.name, status=status, unit=defn.unit,
        value=total, sample_size=total, required_fields=defn.required_fields,
        warnings=tuple(warnings), evidence={"won": won, "lost": lost, "total_closed": total},
    )


def calculate_revenue_won(
    deals: Sequence[Deal],
    *,
    period: Optional[Period] = None,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> MetricResult:
    """Sum of `amount` for WON deals whose `closed_at` falls within
    `period` (or over all WON deals with a `closed_at`, when `period` is
    `None`). Never conflated with open pipeline value -- see M001."""
    defn = METRIC_REGISTRY["M018"]
    won = filters.won_deals(deals)
    won = tuple(d for d in won if d.closed_at is not None)
    won = filters.within_period(won, period, "closed_at")
    n = len(won)
    total = sum((d.amount for d in won), Decimal(0))
    warnings: list[str] = []
    if n == 0:
        window_desc = f"the {period.label} period" if period else "the dataset"
        warnings.append(f"no WON deals with a closed_at in {window_desc}; the total is a legitimate zero, not missing data")
    status = apply_readiness(MetricStatus.AVAILABLE, warnings, quality_report, (AnalysisFamily.WIN_RATE,))
    return MetricResult(
        metric_id=defn.metric_id, name=defn.name, status=status, unit=defn.unit,
        value=total, numerator=total, denominator=None, sample_size=n, period=period,
        required_fields=defn.required_fields, warnings=tuple(warnings),
    )
