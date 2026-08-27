"""M010 (stage aging), M011 (activity age), M024 (stage aging by owner).

Both aging metrics measure OPEN deals only, relative to an explicit
`reference_date` -- never `date.today()`. Old activity/stage dwell time is
reported as a plain, deterministic measurement here; whether it constitutes
a business anomaly is a BUILD 7+ decision, not BUILD 5's.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional, Sequence

from revops_core.models import Deal
from revops_core.validation import AnalysisFamily, DataQualityReport
from revops_core.validation.readiness import INSUFFICIENT_POPULATION_RATE, LIMITED_POPULATION_RATE

from .. import filters
from ..filters import Dimension
from ..readiness_bridge import apply_readiness
from ..registry import METRIC_REGISTRY
from ..result import BreakdownMetricResult, MetricResult, MetricStatus, SegmentValue
from ..safe_math import decimal_mean, decimal_median
from ..sample_policy import DEFAULT_SAMPLE_POLICY, SamplePolicy, status_for_sample


def _age_days(reference_date: date, value: Optional[date]) -> Optional[Decimal]:
    if value is None:
        return None
    return Decimal((reference_date - value).days)


def _no_reference_date_result(metric_id: str, required_fields: tuple, unit: str, name: str) -> MetricResult:
    return MetricResult(
        metric_id=metric_id, name=name, status=MetricStatus.INSUFFICIENT_DATA, unit=unit,
        sample_size=0, required_fields=required_fields,
        warnings=("no reference date available to compute this metric",),
    )


def calculate_stage_aging(
    deals: Sequence[Deal],
    reference_date: Optional[date],
    *,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> MetricResult:
    defn = METRIC_REGISTRY["M010"]
    if reference_date is None:
        return _no_reference_date_result(defn.metric_id, defn.required_fields, defn.unit, defn.name)

    open_ = filters.open_deals(deals)
    ages = [age for d in open_ if (age := _age_days(reference_date, d.stage_entered_at)) is not None]
    n = len(ages)
    avg = decimal_mean(ages)
    median = decimal_median(ages)
    warnings: list[str] = []
    if n == 0:
        warnings.append("no OPEN deals with a usable stage_entered_at to compute stage aging")
    elif n < len(open_):
        warnings.append(f"{len(open_) - n} of {len(open_)} OPEN deals lack stage_entered_at and are excluded")
    status = status_for_sample(n, sample_policy)
    status = apply_readiness(status, warnings, quality_report, (AnalysisFamily.STAGE_AGING,))

    by_stage: dict[str, dict] = {}
    for stage, stage_deals in filters.group_by_dimension(open_, Dimension.STAGE).items():
        stage_ages = [age for d in stage_deals if (age := _age_days(reference_date, d.stage_entered_at)) is not None]
        by_stage[stage] = {
            "average_days": decimal_mean(stage_ages),
            "median_days": decimal_median(stage_ages),
            "sample_size": len(stage_ages),
        }

    return MetricResult(
        metric_id=defn.metric_id, name=defn.name, status=status, unit=defn.unit,
        value=avg, sample_size=n, required_fields=defn.required_fields, warnings=tuple(warnings),
        evidence={"average_days": avg, "median_days": median, "by_stage": by_stage},
        reference_date=reference_date,
    )


def calculate_activity_age(
    deals: Sequence[Deal],
    reference_date: Optional[date],
    *,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> MetricResult:
    defn = METRIC_REGISTRY["M011"]
    if reference_date is None:
        return _no_reference_date_result(defn.metric_id, defn.required_fields, defn.unit, defn.name)

    open_ = filters.open_deals(deals)
    ages = [age for d in open_ if (age := _age_days(reference_date, d.last_activity_at)) is not None]
    n = len(ages)
    avg = decimal_mean(ages)
    median = decimal_median(ages)
    warnings: list[str] = []
    if n == 0:
        warnings.append("no OPEN deals with a usable last_activity_at to compute activity age")
    elif n < len(open_):
        warnings.append(f"{len(open_) - n} of {len(open_)} OPEN deals lack last_activity_at and are excluded")
    status = status_for_sample(n, sample_policy)
    status = apply_readiness(status, warnings, quality_report, (AnalysisFamily.ACTIVITY_STALENESS,))

    return MetricResult(
        metric_id=defn.metric_id, name=defn.name, status=status, unit=defn.unit,
        value=avg, sample_size=n, required_fields=defn.required_fields, warnings=tuple(warnings),
        evidence={"average_days": avg, "median_days": median}, reference_date=reference_date,
    )


def calculate_stage_aging_by_owner(
    deals: Sequence[Deal],
    reference_date: Optional[date],
    *,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> BreakdownMetricResult:
    defn = METRIC_REGISTRY["M024"]
    families = (AnalysisFamily.STAGE_AGING, AnalysisFamily.OWNER_PERFORMANCE)

    if reference_date is None:
        return BreakdownMetricResult(
            metric_id=defn.metric_id, name=defn.name, unit=defn.unit, dimension=Dimension.OWNER.value,
            status=MetricStatus.INSUFFICIENT_DATA, segments=(), total_sample_size=0,
            required_fields=defn.required_fields,
            warnings=("no reference date available to compute this metric",),
        )

    open_ = filters.open_deals(deals)
    usable = [d for d in open_ if d.stage_entered_at is not None]
    total_usable = len(usable)
    missing = filters.missing_dimension_count(usable, Dimension.OWNER)
    groups = filters.group_by_dimension(usable, Dimension.OWNER)

    segments = []
    for key in sorted(groups):
        ages = [_age_days(reference_date, d.stage_entered_at) for d in groups[key]]
        n = len(ages)
        avg = decimal_mean(ages)
        median = decimal_median(ages)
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
        warnings.append("no OPEN deals with a usable stage_entered_at available for this breakdown")
    else:
        coverage = 1 - (missing / total_usable)
        if coverage < INSUFFICIENT_POPULATION_RATE:
            status = MetricStatus.INSUFFICIENT_DATA
        elif coverage < LIMITED_POPULATION_RATE:
            status = MetricStatus.LIMITED
        else:
            status = MetricStatus.AVAILABLE
        if missing > 0:
            warnings.append(f"{missing} of {total_usable} usable OPEN deals are missing 'owner' and are excluded from this breakdown")
    status = apply_readiness(status, warnings, quality_report, families)

    return BreakdownMetricResult(
        metric_id=defn.metric_id, name=defn.name, unit=defn.unit, dimension=Dimension.OWNER.value,
        status=status, segments=tuple(segments), total_sample_size=total_usable,
        required_fields=defn.required_fields, warnings=tuple(warnings),
        evidence={"missing_dimension_count": missing, "total_usable_deal_count": total_usable},
        reference_date=reference_date,
    )
