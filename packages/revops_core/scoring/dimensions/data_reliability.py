"""DATA_RELIABILITY (5%) -- directly reuses BUILD 4's own overall Data
Quality Score.

Per the BUILD 6 spec, this dimension never recalculates data quality
independently -- it reads `DataQualityReport.overall_score` (already a
0-100 figure computed by `validation.scoring.compute_score`) and reports it
verbatim. Its baseline is classified INTERNAL_DISTRIBUTION rather than
HISTORICAL or HEURISTIC: BUILD 4's score is itself derived from this
dataset's own finding-prevalence percentages (a genuinely internal,
data-derived computation), not a comparison against a prior period or an
externally borrowed rule of thumb.
"""

from __future__ import annotations

from typing import Optional

from revops_core.validation import DataQualityReport

from ..baseline import Baseline, BaselineType
from ..dimension import HealthDimension
from ..result import DimensionScore
from ._common import not_scored, scored

_DIMENSION = HealthDimension.DATA_RELIABILITY.value


def score_data_reliability(quality_report: Optional[DataQualityReport], record_count: int) -> DimensionScore:
    if quality_report is None:
        return not_scored(_DIMENSION, "no BUILD 4 DataQualityReport supplied; data reliability cannot be assessed")

    score = quality_report.overall_score
    baseline = Baseline(
        type=BaselineType.INTERNAL_DISTRIBUTION,
        description=(
            "BUILD 4's own overall Data Quality Score, itself derived from this dataset's internal "
            "finding-prevalence distribution; reused verbatim, never recomputed here"
        ),
        evidence={"dq_overall_score": score},
    )
    return scored(
        _DIMENSION,
        score,
        baseline,
        record_count,
        {"dq_overall_score": score},
        "BUILD 4's overall Data Quality Score, reused directly as this dimension's score.",
    )
