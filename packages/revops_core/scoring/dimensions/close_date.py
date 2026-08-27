"""CLOSE_DATE_RELIABILITY (15%) -- how feasible are the current expected
close dates on OPEN deals, given the company's own actual closing behavior?

This never predicts whether any specific deal *will* close -- it only
scores how reliable the current set of expectations looks, from two
measurable facts:

1. **Overdue share**: OPEN deals whose `expected_close_date` has already
   passed `reference_date` -- a plain, objective fact, not a heuristic.
2. **Feasibility vs. historical cycle time**: an OPEN deal whose implied
   cycle (`expected_close_date - created_at`) is far shorter than the
   company's own historical average sales cycle (BUILD 5's M009, computed
   from actual WON deals) is expecting to close unrealistically fast by
   its own company's standards -- a HISTORICAL baseline, not an external
   "deals take N days" assumption.

When M009 has no usable historical evidence, this dimension still scores
from the overdue share alone (a HEURISTIC baseline, since no historical
comparator backs it) rather than going unscored entirely.
"""

from __future__ import annotations

from datetime import date
from typing import Optional, Sequence

from revops_core.metrics import MetricsReport, MetricStatus
from revops_core.models import Deal, DealStatus
from revops_core.validation import DataQualityReport

from ..baseline import Baseline, BaselineType
from ..dimension import HealthDimension
from ..result import DimensionScore
from ._common import as_float, not_scored, scored

_DIMENSION = HealthDimension.CLOSE_DATE_RELIABILITY.value

INFEASIBLE_CYCLE_FRACTION = 0.5
"""An OPEN deal's implied cycle (expected_close_date - created_at) shorter
than this fraction of the company's own historical average sales cycle
(M009) is flagged as an infeasible expectation."""


def score_close_date_reliability(
    deals: Sequence[Deal],
    metrics_report: MetricsReport,
    reference_date: Optional[date],
    quality_report: Optional[DataQualityReport],
) -> DimensionScore:
    if reference_date is None:
        return not_scored(_DIMENSION, "no reference date available to assess close-date reliability")

    open_deals = [d for d in deals if d.status is DealStatus.OPEN]
    if not open_deals:
        return not_scored(_DIMENSION, "no OPEN deals to assess close-date reliability")

    overdue = [d for d in open_deals if d.expected_close_date < reference_date]
    overdue_share = len(overdue) / len(open_deals)

    inputs: dict = {"overdue_share": overdue_share, "open_deal_count": len(open_deals)}
    evidence: dict = {"overdue_count": len(overdue)}
    warnings: list[str] = []

    m009 = metrics_report.get("M009")
    if m009.status is not MetricStatus.INSUFFICIENT_DATA and m009.value is not None and m009.value > 0:
        historical_avg_cycle = float(m009.value)
        infeasible = [
            d for d in open_deals
            if (d.expected_close_date - d.created_at).days < historical_avg_cycle * INFEASIBLE_CYCLE_FRACTION
        ]
        infeasible_share = len(infeasible) / len(open_deals)
        penalty = 0.5 * overdue_share + 0.5 * infeasible_share
        baseline = Baseline(
            type=BaselineType.HISTORICAL,
            description=(
                "each OPEN deal's implied cycle (expected_close_date - created_at) compared against the "
                "company's own historical average sales cycle (M009, from actual WON deals)"
            ),
            evidence={"historical_avg_cycle_days": historical_avg_cycle},
        )
        inputs["infeasible_share"] = infeasible_share
        inputs["historical_avg_cycle_days"] = historical_avg_cycle
        evidence["infeasible_count"] = len(infeasible)
        sample_size = len(open_deals)
    else:
        penalty = overdue_share
        baseline = Baseline(
            type=BaselineType.HEURISTIC,
            description="scored from the overdue-expected-close-date share alone; no historical sales-cycle evidence (M009) was available",
            evidence={},
        )
        warnings.append("no historical sales-cycle evidence (M009) available; scored from overdue share alone")
        sample_size = len(open_deals)

    score = 100.0 * (1 - penalty)
    return scored(
        _DIMENSION,
        score,
        baseline,
        sample_size,
        inputs,
        "Share of OPEN deals that are overdue and/or whose expected close date implies an unrealistically short cycle relative to this company's own historical average.",
        evidence=evidence,
        warnings=tuple(warnings),
    )
