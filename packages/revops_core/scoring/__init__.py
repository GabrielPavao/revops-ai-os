"""BUILD 6 -- Deterministic Pipeline Health Score.

Converts validated BUILD 4 data-quality signals and BUILD 5 revenue
metrics into structured health dimensions and an overall 0-100 Pipeline
Health Score. No LLM calculates or modifies any part of this score. See
docs/scoring/README.md.

    from revops_core.scoring import calculate_pipeline_health

    result = calculate_pipeline_health(dataset, metrics_report, quality_report=dq_report)
    result.score                 # 0-100, or None if INSUFFICIENT_DATA
    result.classification        # HealthClassification, or None
    result.confidence_score      # 0-100, independent of `score`
    result.dimensions            # tuple[DimensionScore, ...], one per HealthDimension
    result.explain()             # programmatic score-reconstruction audit
"""

from __future__ import annotations

from .baseline import BASELINE_PREFERENCE_ORDER, Baseline, BaselineType, UNAVAILABLE_BASELINE
from .confidence import (
    BASELINE_CONFIDENCE_CEILING,
    CONFIDENCE_COMPONENT_WEIGHTS,
    ConfidenceBreakdown,
    ConfidenceClassification,
    classify_confidence,
    compute_overall_confidence,
    dimension_confidence,
    sample_size_factor,
)
from .dimension import DIMENSION_ORDER, ORIGINAL_WEIGHTS, HealthDimension
from .engine import calculate_pipeline_health
from .result import (
    DimensionScore,
    DimensionStatus,
    HealthClassification,
    PipelineHealthResult,
    PipelineHealthStatus,
    SCORING_METHODOLOGY_VERSION,
    classify_health,
)
from .trend import TREND_WINDOW_DAYS
from .weighting import MIN_SCORE_COVERAGE, WeightAllocation, redistribute_weights, score_coverage

__all__ = [
    "calculate_pipeline_health",
    "PipelineHealthResult",
    "PipelineHealthStatus",
    "DimensionScore",
    "DimensionStatus",
    "HealthClassification",
    "classify_health",
    "SCORING_METHODOLOGY_VERSION",
    "HealthDimension",
    "ORIGINAL_WEIGHTS",
    "DIMENSION_ORDER",
    "Baseline",
    "BaselineType",
    "BASELINE_PREFERENCE_ORDER",
    "UNAVAILABLE_BASELINE",
    "ConfidenceBreakdown",
    "ConfidenceClassification",
    "classify_confidence",
    "compute_overall_confidence",
    "dimension_confidence",
    "sample_size_factor",
    "BASELINE_CONFIDENCE_CEILING",
    "CONFIDENCE_COMPONENT_WEIGHTS",
    "MIN_SCORE_COVERAGE",
    "WeightAllocation",
    "redistribute_weights",
    "score_coverage",
    "TREND_WINDOW_DAYS",
]
