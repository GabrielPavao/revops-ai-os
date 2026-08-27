"""AGING_HEALTH (20%) -- are OPEN deals dwelling in their stage or going
quiet for longer than this dataset's own norms suggest is typical?

No fixed day threshold (no ">30 days = bad") is ever used. Instead each
OPEN deal's stage aging is compared against *that same stage's own*
current median dwell time (reusing BUILD 5's M010 per-stage evidence,
never recomputed independently), and activity age is compared against the
dataset's own overall median activity age -- both INTERNAL_DISTRIBUTION
baselines, per the BUILD 6 spec's explicit instruction to prefer internal
statistical evidence over an arbitrary constant.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional, Sequence

from revops_core.metrics import MetricsReport, MetricStatus
from revops_core.metrics.safe_math import decimal_median
from revops_core.models import Deal, DealStatus
from revops_core.validation import DataQualityReport

from ..baseline import Baseline, BaselineType
from ..dimension import HealthDimension
from ..result import DimensionScore
from ._common import not_scored, scored

_DIMENSION = HealthDimension.AGING_HEALTH.value

OUTLIER_MULTIPLE = 2
"""A deal is an aging outlier when its age exceeds this multiple of the
dataset's own internal median for the same measure (per-stage for stage
aging, dataset-wide for activity age). A documented, internally-anchored
multiple -- not an externally borrowed day count."""


def _stage_aging_outlier_score(
    deals: Sequence[Deal], reference_date: date, m010
) -> Optional[tuple[float, int, dict]]:
    if m010.status is MetricStatus.INSUFFICIENT_DATA:
        return None
    by_stage = m010.evidence.get("by_stage") or {}
    if not by_stage:
        return None
    open_with_stage = [d for d in deals if d.status is DealStatus.OPEN and d.stage_entered_at is not None]
    total = 0
    outliers = 0
    for d in open_with_stage:
        stage_info = by_stage.get(d.stage)
        median = stage_info["median_days"] if stage_info else None
        if median is None or median <= 0:
            continue
        age = Decimal((reference_date - d.stage_entered_at).days)
        total += 1
        if age > OUTLIER_MULTIPLE * median:
            outliers += 1
    if total == 0:
        return None
    outlier_share = outliers / total
    score = 100.0 * (1 - outlier_share)
    return score, total, {"stage_aging_outlier_share": outlier_share, "stage_aging_outlier_count": outliers, "stage_aging_sample_size": total}


def _activity_age_outlier_score(
    deals: Sequence[Deal], reference_date: date, m011
) -> Optional[tuple[float, int, dict]]:
    if m011.status is MetricStatus.INSUFFICIENT_DATA:
        return None
    open_with_activity = [d for d in deals if d.status is DealStatus.OPEN and d.last_activity_at is not None]
    if not open_with_activity:
        return None
    ages = [Decimal((reference_date - d.last_activity_at).days) for d in open_with_activity]
    median = decimal_median(ages)
    if median is None or median <= 0:
        return None
    outliers = sum(1 for a in ages if a > OUTLIER_MULTIPLE * median)
    total = len(ages)
    outlier_share = outliers / total
    score = 100.0 * (1 - outlier_share)
    return score, total, {
        "activity_age_outlier_share": outlier_share,
        "activity_age_outlier_count": outliers,
        "activity_age_median_days": float(median),
        "activity_age_sample_size": total,
    }


def score_aging_health(
    deals: Sequence[Deal],
    metrics_report: MetricsReport,
    reference_date: Optional[date],
    quality_report: Optional[DataQualityReport],
) -> DimensionScore:
    if reference_date is None:
        return not_scored(_DIMENSION, "no reference date available to compute aging")

    m010 = metrics_report.get("M010")
    m011 = metrics_report.get("M011")

    components: list[tuple[float, int]] = []
    inputs: dict = {}
    evidence: dict = {}
    warnings: list[str] = []

    stage_result = _stage_aging_outlier_score(deals, reference_date, m010)
    if stage_result is not None:
        score, n, detail = stage_result
        components.append((score, n))
        evidence.update(detail)
        inputs["stage_aging_average_days"] = float(m010.value) if m010.value is not None else None
    else:
        warnings.append(f"stage-aging outlier signal unavailable ({m010.status.value}: {', '.join(m010.warnings) or 'no usable stage_entered_at'})")

    activity_result = _activity_age_outlier_score(deals, reference_date, m011)
    if activity_result is not None:
        score, n, detail = activity_result
        components.append((score, n))
        evidence.update(detail)
        inputs["activity_age_average_days"] = float(m011.value) if m011.value is not None else None
    else:
        warnings.append(f"activity-age outlier signal unavailable ({m011.status.value}: {', '.join(m011.warnings) or 'no usable last_activity_at'})")

    if not components:
        return not_scored(
            _DIMENSION,
            "no OPEN deals with a usable stage_entered_at or last_activity_at to assess aging against this "
            "dataset's own internal distribution",
        )

    score = sum(s for s, _ in components) / len(components)
    sample_size = sum(n for _, n in components)
    baseline = Baseline(
        type=BaselineType.INTERNAL_DISTRIBUTION,
        description=(
            "each OPEN deal's stage aging compared against its own stage's current median dwell time, and "
            "activity age compared against the dataset's own current median activity age "
            f"(outlier = more than {OUTLIER_MULTIPLE}x the internal median)"
        ),
        evidence=evidence,
    )
    return scored(
        _DIMENSION,
        score,
        baseline,
        sample_size,
        inputs,
        "Share of OPEN deals whose stage aging and/or activity age exceed this dataset's own current internal median for that measure.",
        evidence=evidence,
        warnings=tuple(warnings),
    )
