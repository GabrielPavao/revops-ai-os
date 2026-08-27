"""M013-M016 -- open pipeline broken down by stage, owner, source, segment.

One shared implementation (`_pipeline_by_dimension`) parameterized by
`Dimension`, so a future dimension is one enum member plus one thin
wrapper here -- not a new breakdown engine.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional, Sequence

from revops_core.models import Deal
from revops_core.validation import AnalysisFamily, DataQualityReport
from revops_core.validation.readiness import INSUFFICIENT_POPULATION_RATE, LIMITED_POPULATION_RATE

from .. import filters
from ..filters import Dimension
from ..readiness_bridge import apply_readiness
from ..registry import METRIC_REGISTRY
from ..result import BreakdownMetricResult, MetricStatus, SegmentValue
from ..sample_policy import DEFAULT_SAMPLE_POLICY, SamplePolicy


def _pipeline_by_dimension(
    deals: Sequence[Deal],
    dimension: Dimension,
    metric_id: str,
    *,
    sample_policy: SamplePolicy,
    quality_report: Optional[DataQualityReport],
    families: tuple,
) -> BreakdownMetricResult:
    defn = METRIC_REGISTRY[metric_id]
    open_ = filters.open_deals(deals)
    n_total = len(open_)
    total_amount = sum((d.amount for d in open_), Decimal(0))
    missing = filters.missing_dimension_count(open_, dimension)
    groups = filters.group_by_dimension(open_, dimension)

    segments = []
    for key in sorted(groups):
        group = groups[key]
        amount = sum((d.amount for d in group), Decimal(0))
        count = len(group)
        share = float(amount / total_amount) if total_amount else None
        segments.append(
            SegmentValue(
                key=key, value=amount, numerator=amount,
                denominator=total_amount if total_amount else None,
                sample_size=count, share=share, status=MetricStatus.AVAILABLE,
                evidence={"deal_count": count},
            )
        )

    warnings: list[str] = []
    if n_total == 0:
        status = MetricStatus.INSUFFICIENT_DATA
        warnings.append("no OPEN deals available for this breakdown")
    else:
        coverage = 1 - (missing / n_total)
        if coverage < INSUFFICIENT_POPULATION_RATE:
            status = MetricStatus.INSUFFICIENT_DATA
        elif coverage < LIMITED_POPULATION_RATE:
            status = MetricStatus.LIMITED
        else:
            status = MetricStatus.AVAILABLE
        if missing > 0:
            warnings.append(
                f"{missing} of {n_total} OPEN deals are missing '{dimension.value}' "
                "and are excluded from this breakdown"
            )
    status = apply_readiness(status, warnings, quality_report, families)

    return BreakdownMetricResult(
        metric_id=defn.metric_id, name=defn.name, unit=defn.unit, dimension=dimension.value,
        status=status, segments=tuple(segments), total_sample_size=n_total,
        required_fields=defn.required_fields, warnings=tuple(warnings),
        evidence={
            "missing_dimension_count": missing,
            "total_open_deal_count": n_total,
            "total_open_pipeline_amount": total_amount,
        },
    )


def calculate_pipeline_by_stage(
    deals: Sequence[Deal],
    *,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> BreakdownMetricResult:
    return _pipeline_by_dimension(
        deals, Dimension.STAGE, "M013", sample_policy=sample_policy, quality_report=quality_report,
        families=(AnalysisFamily.PIPELINE_VALUE,),
    )


def calculate_pipeline_by_owner(
    deals: Sequence[Deal],
    *,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> BreakdownMetricResult:
    return _pipeline_by_dimension(
        deals, Dimension.OWNER, "M014", sample_policy=sample_policy, quality_report=quality_report,
        families=(AnalysisFamily.PIPELINE_VALUE, AnalysisFamily.OWNER_PERFORMANCE),
    )


def calculate_pipeline_by_source(
    deals: Sequence[Deal],
    *,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> BreakdownMetricResult:
    """"Clearly communicate missing-source coverage" (BUILD 5 spec):
    `evidence['missing_dimension_count']`/`total_open_deal_count'` and a
    warning report exactly how many OPEN deals had no `source`, and the
    breakdown's `status` degrades to LIMITED/INSUFFICIENT_DATA once that
    missingness is material -- see `_pipeline_by_dimension`."""
    return _pipeline_by_dimension(
        deals, Dimension.SOURCE, "M015", sample_policy=sample_policy, quality_report=quality_report,
        families=(AnalysisFamily.PIPELINE_VALUE, AnalysisFamily.SOURCE_PERFORMANCE),
    )


def calculate_pipeline_by_segment(
    deals: Sequence[Deal],
    *,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> BreakdownMetricResult:
    return _pipeline_by_dimension(
        deals, Dimension.SEGMENT, "M016", sample_policy=sample_policy, quality_report=quality_report,
        families=(AnalysisFamily.PIPELINE_VALUE,),
    )
