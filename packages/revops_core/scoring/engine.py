"""BUILD 6 public entry point.

    CSV -> CSVIngestor (BUILD 3) -> RevenueDataset (BUILD 2)
                                          |
                              validate_revenue_dataset (BUILD 4, optional)
                                          v
                                  DataQualityReport
                                          |
                              calculate_metrics (BUILD 5)
                                          v
                                    MetricsReport
                                          |
                              calculate_pipeline_health (BUILD 6)
                                          v
                              PipelineHealthResult

No LLM computes or adjusts any part of this score -- every dimension score,
weight, confidence figure, and the overall score are plain deterministic
functions of `RevenueDataset`/`DataQualityReport`/`MetricsReport`.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Optional

from revops_core.metrics import MetricsReport
from revops_core.models import RevenueDataset
from revops_core.validation import DataQualityReport

from .confidence import compute_overall_confidence
from .dimension import DIMENSION_ORDER, HealthDimension
from .dimensions import (
    score_aging_health,
    score_close_date_reliability,
    score_concentration_health,
    score_data_reliability,
    score_pipeline_sufficiency,
    score_progression_health,
    score_velocity_health,
)
from .result import (
    DimensionScore,
    DimensionStatus,
    PipelineHealthResult,
    PipelineHealthStatus,
    SCORING_METHODOLOGY_VERSION,
    classify_health,
)
from .weighting import MIN_SCORE_COVERAGE, redistribute_weights, score_coverage


def calculate_pipeline_health(
    dataset: RevenueDataset,
    metrics_report: MetricsReport,
    *,
    quality_report: Optional[DataQualityReport] = None,
    reference_date: Optional[date] = None,
    pipeline_target: Optional[Decimal] = None,
) -> PipelineHealthResult:
    """Compute the BUILD 6 Pipeline Health Score for `dataset`.

    `metrics_report` (BUILD 5's `MetricsReport`, from `calculate_metrics`)
    and `quality_report` (BUILD 4's `DataQualityReport`, optional but
    strongly recommended -- it drives `DATA_RELIABILITY` and materially
    improves confidence) must have been computed over the *same*
    `dataset`; this function does not re-derive or re-validate either.

    `reference_date` defaults to `metrics_report.reference_date` (BUILD 5's
    own resolution, per `validation.resolve_reference_date`) so the same
    "as of" date is used consistently end to end.

    `pipeline_target`, when supplied, is forwarded to `PIPELINE_SUFFICIENCY`
    as forward-compatible plumbing for a future build -- see
    `dimensions/sufficiency.py` for why it does not change v1's outcome.
    """
    deals = tuple(dataset.deals)
    if reference_date is None:
        reference_date = metrics_report.reference_date
        reference_date_inferred = metrics_report.reference_date_inferred
    else:
        reference_date_inferred = False

    raw_scores: dict[HealthDimension, DimensionScore] = {
        HealthDimension.PROGRESSION_HEALTH: score_progression_health(deals, reference_date, quality_report),
        HealthDimension.AGING_HEALTH: score_aging_health(deals, metrics_report, reference_date, quality_report),
        HealthDimension.CLOSE_DATE_RELIABILITY: score_close_date_reliability(deals, metrics_report, reference_date, quality_report),
        HealthDimension.PIPELINE_SUFFICIENCY: score_pipeline_sufficiency(metrics_report, pipeline_target),
        HealthDimension.CONCENTRATION_HEALTH: score_concentration_health(metrics_report),
        HealthDimension.VELOCITY_HEALTH: score_velocity_health(deals, reference_date, quality_report),
        HealthDimension.DATA_RELIABILITY: score_data_reliability(quality_report, len(deals)),
    }

    scored_flags = {d: raw_scores[d].status is DimensionStatus.SCORED for d in DIMENSION_ORDER}
    weights = redistribute_weights(scored_flags)
    coverage = score_coverage(scored_flags)

    dimensions = tuple(
        replace(
            raw_scores[d],
            original_weight=float(weights[d].original_weight),
            effective_weight=float(weights[d].effective_weight),
        )
        for d in DIMENSION_ORDER
    )

    warnings: list[str] = []
    for d in dimensions:
        warnings.extend(d.warnings)

    if coverage < MIN_SCORE_COVERAGE:
        reason = (
            f"only {float(coverage) * 100:.1f}% of original dimension weight could be scored; "
            f"the minimum required is {float(MIN_SCORE_COVERAGE) * 100:.0f}%"
        )
        return PipelineHealthResult(
            dataset_id=dataset.metadata.dataset_id,
            score=None,
            classification=None,
            status=PipelineHealthStatus.INSUFFICIENT_DATA,
            confidence_score=None,
            confidence_classification=None,
            confidence_components={},
            score_coverage=float(coverage),
            dimensions=dimensions,
            reference_date=reference_date,
            reference_date_inferred=reference_date_inferred,
            warnings=tuple(warnings) + (reason,),
            methodology_version=SCORING_METHODOLOGY_VERSION,
            insufficient_data_reason=reason,
        )

    total = Decimal("0")
    for d in dimensions:
        if d.status is DimensionStatus.SCORED and d.score is not None:
            total += Decimal(str(d.score)) * Decimal(str(d.effective_weight))
    score = float(max(Decimal("0"), min(Decimal("100"), total)))
    classification = classify_health(score)

    dimension_confidences = {
        d.dimension: (d.confidence or 0.0, Decimal(str(d.original_weight)), d.status is DimensionStatus.SCORED)
        for d in dimensions
    }
    confidence = compute_overall_confidence(
        quality_report=quality_report,
        deals=deals,
        reference_date=reference_date,
        dimension_confidences=dimension_confidences,
    )
    warnings.extend(confidence.warnings)

    return PipelineHealthResult(
        dataset_id=dataset.metadata.dataset_id,
        score=round(score, 2),
        classification=classification,
        status=PipelineHealthStatus.SCORED,
        confidence_score=confidence.overall,
        confidence_classification=confidence.classification.value,
        confidence_components=confidence.components,
        score_coverage=float(coverage),
        dimensions=dimensions,
        reference_date=reference_date,
        reference_date_inferred=reference_date_inferred,
        warnings=tuple(warnings),
        methodology_version=SCORING_METHODOLOGY_VERSION,
    )
