"""PIPELINE_SUFFICIENCY (15%) -- does open pipeline cover a revenue target?

**Always NOT_SCORED in v1.** No `Deal`, `DatasetMetadata`, or any other
BUILD 0-5 structure carries a revenue target, and the BUILD 6 spec is
explicit: do not invent one, and do not substitute open pipeline size
(M001) as a fake sufficiency signal -- a pipeline value alone says nothing
about whether it is *enough* without something to measure it against.

`pipeline_target` exists as a parameter so a future build can supply one
without an engine signature change, but even when supplied this dimension
stays NOT_SCORED: v1 has no internal historical baseline for "what
coverage ratio is healthy" (that requires historical target-vs-outcome
data no dataset here has ever recorded), and inventing a coverage-ratio
threshold (e.g. a "3x pipeline coverage" rule of thumb) would itself be
exactly the external benchmark this project's scoring philosophy forbids.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from revops_core.metrics import MetricsReport

from ..dimension import HealthDimension
from ..result import DimensionScore
from ._common import as_float, not_scored

_DIMENSION = HealthDimension.PIPELINE_SUFFICIENCY.value


def score_pipeline_sufficiency(
    metrics_report: MetricsReport,
    pipeline_target: Optional[Decimal] = None,
) -> DimensionScore:
    if pipeline_target is None:
        return not_scored(
            _DIMENSION,
            "no revenue target exists in the current data model; pipeline sufficiency cannot be scored without "
            "inventing one (this dimension accepts a `pipeline_target` input reserved for a future build once "
            "target data becomes available)",
        )

    m001 = metrics_report.get("M001")
    open_value = as_float(m001.value)
    coverage_ratio = (open_value / float(pipeline_target)) if open_value is not None and pipeline_target > 0 else None
    return not_scored(
        _DIMENSION,
        "a pipeline_target was provided, but v1 has no internal historical baseline for interpreting a coverage "
        "ratio (that requires historical target-vs-outcome data this dataset does not have); scoring against an "
        "invented coverage-ratio threshold would violate the no-external-benchmark policy",
        inputs={"pipeline_target": float(pipeline_target)},
        evidence={"open_pipeline_value": open_value, "coverage_ratio": coverage_ratio},
    )
