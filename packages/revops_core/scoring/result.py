"""The BUILD 6 result contract: `DimensionScore` and `PipelineHealthResult`.

Mirrors the shape of BUILD 4's `DataQualityReport` and BUILD 5's
`MetricsReport` -- one rich, typed, JSON-serializable object, never a bare
number and never only a narrative string. See
docs/scoring/README.md#score-result-contract.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any, Mapping, Optional

from .baseline import Baseline

SCORING_METHODOLOGY_VERSION = "pipeline-health-v1.0"
"""Bump whenever a dimension's formula, a weight, a baseline rule, or the
classification/confidence bands change in a way that would make two runs
of different code versions produce different numbers for the same input.
Mirrors `CRDM_SCHEMA_VERSION` / `DQ_SCHEMA_VERSION` / `METRICS_SCHEMA_VERSION`."""


class DimensionStatus(str, Enum):
    SCORED = "SCORED"
    NOT_SCORED = "NOT_SCORED"
    """Never a score of 0 -- see `weighting.py` for how its weight is
    redistributed instead of penalizing the overall score."""


class HealthClassification(str, Enum):
    """Classifications of RevOps AI OS's own internal scoring model --
    **not** an external industry benchmark. See
    docs/scoring/README.md#classification."""

    STRONG = "STRONG"
    HEALTHY = "HEALTHY"
    ATTENTION = "ATTENTION"
    HIGH_RISK = "HIGH_RISK"
    CRITICAL = "CRITICAL"


_CLASSIFICATION_BANDS: tuple[tuple[float, HealthClassification], ...] = (
    (85.0, HealthClassification.STRONG),
    (70.0, HealthClassification.HEALTHY),
    (50.0, HealthClassification.ATTENTION),
    (30.0, HealthClassification.HIGH_RISK),
    (0.0, HealthClassification.CRITICAL),
)
"""(lower_bound_inclusive, classification), checked highest-first:
85-100 STRONG, 70-84 HEALTHY, 50-69 ATTENTION, 30-49 HIGH_RISK, 0-29 CRITICAL."""


def classify_health(score: float) -> HealthClassification:
    for lower_bound, classification in _CLASSIFICATION_BANDS:
        if score >= lower_bound:
            return classification
    return HealthClassification.CRITICAL  # unreachable: 0.0 always matches above


class PipelineHealthStatus(str, Enum):
    SCORED = "SCORED"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


@dataclass(frozen=True)
class DimensionScore:
    dimension: str
    """`HealthDimension.value` -- kept as `str` here (rather than the enum
    itself) so this contract never forces a caller to import the enum just
    to read a result."""
    status: DimensionStatus
    score: Optional[float]
    """0-100, or `None` when `status is NOT_SCORED`."""
    original_weight: float
    """This dimension's fixed policy weight (0-1), before redistribution."""
    effective_weight: float
    """This dimension's weight (0-1) after dynamic redistribution --
    `0.0` when `NOT_SCORED`, otherwise `>= original_weight`."""
    confidence: Optional[float]
    """0-100, or `None` when `status is NOT_SCORED`."""
    baseline: Baseline
    inputs: Mapping[str, Any]
    """The raw metric/field values this score was computed from, e.g.
    `{"m005_win_rate": ..., "m005_delta_relative": ...}` -- enough for a
    caller to recompute the score by hand."""
    explanation: str
    """One-sentence, non-editorializing statement of what was measured and
    how -- never a business judgment ("bottleneck", "at risk"), which is
    BUILD 7's job."""
    evidence: Mapping[str, Any] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "dimension": self.dimension,
            "status": self.status.value,
            "score": self.score,
            "original_weight": self.original_weight,
            "effective_weight": self.effective_weight,
            "confidence": self.confidence,
            "baseline": self.baseline.to_dict(),
            "inputs": dict(self.inputs),
            "explanation": self.explanation,
            "evidence": dict(self.evidence),
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class PipelineHealthResult:
    dataset_id: Optional[str]
    score: Optional[float]
    """0-100, or `None` when `status is INSUFFICIENT_DATA`."""
    classification: Optional[HealthClassification]
    status: PipelineHealthStatus
    confidence_score: Optional[float]
    confidence_classification: Optional[str]
    confidence_components: Mapping[str, float]
    score_coverage: float
    """Fraction (0-1) of the original 100% weight schedule that was
    genuinely scored. Always populated, even when `status` is
    `INSUFFICIENT_DATA` -- that is exactly what explains why."""
    dimensions: tuple[DimensionScore, ...]
    reference_date: Optional[date]
    reference_date_inferred: bool
    warnings: tuple[str, ...]
    methodology_version: str
    insufficient_data_reason: Optional[str] = None

    def reconstructed_score(self) -> Optional[Decimal]:
        """Independently recompute `sum(dimension.score * dimension.effective_weight)`
        from `self.dimensions` alone, using `Decimal` precision. This is
        the explainability guarantee: `self.score` must always equal this
        value (within `Decimal` rounding), never a hidden adjustment. `None`
        when `status is INSUFFICIENT_DATA` (no overall score exists to
        reconstruct)."""
        if self.status is PipelineHealthStatus.INSUFFICIENT_DATA:
            return None
        total = Decimal("0")
        for d in self.dimensions:
            if d.status is DimensionStatus.SCORED and d.score is not None:
                total += Decimal(str(d.score)) * Decimal(str(d.effective_weight))
        return max(Decimal("0"), min(Decimal("100"), total))

    def explain(self) -> dict[str, Any]:
        """A programmatic audit trail proving `score ==
        sum(dimension score * effective weight)` -- see
        docs/scoring/README.md#explainability."""
        contributions = []
        for d in self.dimensions:
            contribution = (
                round(d.score * d.effective_weight, 4) if d.status is DimensionStatus.SCORED and d.score is not None else 0.0
            )
            contributions.append(
                {
                    "dimension": d.dimension,
                    "status": d.status.value,
                    "score": d.score,
                    "effective_weight": d.effective_weight,
                    "contribution": contribution,
                }
            )
        reconstructed = self.reconstructed_score()
        return {
            "formula": "score = sum(dimension.score * dimension.effective_weight) for SCORED dimensions",
            "contributions": contributions,
            "reconstructed_score": float(reconstructed) if reconstructed is not None else None,
            "reported_score": self.score,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset_id": self.dataset_id,
            "score": self.score,
            "classification": self.classification.value if self.classification else None,
            "status": self.status.value,
            "confidence_score": self.confidence_score,
            "confidence_classification": self.confidence_classification,
            "confidence_components": dict(self.confidence_components),
            "score_coverage": self.score_coverage,
            "dimensions": [d.to_dict() for d in self.dimensions],
            "reference_date": self.reference_date.isoformat() if self.reference_date else None,
            "reference_date_inferred": self.reference_date_inferred,
            "warnings": list(self.warnings),
            "methodology_version": self.methodology_version,
            "insufficient_data_reason": self.insufficient_data_reason,
        }
