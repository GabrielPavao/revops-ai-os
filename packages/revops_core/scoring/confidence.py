"""Confidence: a deterministic, separate axis from the health score itself.

A bad health score can be reported with high confidence (plenty of clean,
historical evidence says pipeline really is unhealthy) and a good health
score can be reported with low confidence (the data barely supports the
number). See docs/scoring/README.md#confidence-model.

Two distinct confidence computations live here:

- `dimension_confidence(...)`: a per-dimension 0-100 figure, driven by
  *what kind* of evidence backed that one dimension's score
  (`baseline.BaselineType`) and *how much* of it there was (sample size).
  This is what `PipelineHealthResult.dimensions[i].confidence` reports.
- `compute_overall_confidence(...)`: the six-component, dataset-wide
  confidence score described by the BUILD 6 spec (Data Completeness 25%,
  Data Validity 20%, Sample Size 20%, Historical Depth 15%, Signal
  Strength 15%, Mapping Confidence 5%). This is what
  `PipelineHealthResult.confidence_score` reports.

Neither figure is ever fabricated to a false precision: every component
below is a plain, documented, reproducible formula over BUILD 4/5 outputs
already computed elsewhere in the pipeline -- never a re-derivation of
BUILD 4's own reasoning (`DATA_RELIABILITY` and the `data_completeness`/
`data_validity` components read BUILD 4's own dimension scores directly).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any, Mapping, Optional, Sequence

from revops_core.metrics.sample_policy import DEFAULT_SAMPLE_POLICY, SamplePolicy
from revops_core.models import Deal
from revops_core.validation import DataQualityReport, QualityDimension

from .baseline import BaselineType

# ---------------------------------------------------------------------------
# Per-dimension confidence
# ---------------------------------------------------------------------------

BASELINE_CONFIDENCE_CEILING: dict[BaselineType, float] = {
    BaselineType.HISTORICAL: 100.0,
    BaselineType.PERIOD_COMPARISON: 90.0,
    BaselineType.INTERNAL_DISTRIBUTION: 80.0,
    BaselineType.HEURISTIC: 60.0,
    BaselineType.UNAVAILABLE: 0.0,
}
"""The maximum confidence any dimension can reach given its baseline type.
Strictly descending with the preference order in `baseline.py`: a heuristic
fallback can never out-rank real historical evidence, no matter how large
its sample. This is the "confidence ceiling" the BUILD 6 spec requires."""

SAMPLE_SIZE_UPPER_TIER = 100
"""Sample sizes at/above this are treated as fully sufficient for
confidence purposes -- a plain, documented cutoff, not a statistical claim."""


def sample_size_factor(sample_size: Optional[int], policy: SamplePolicy = DEFAULT_SAMPLE_POLICY) -> float:
    """A deterministic [0, 1] multiplier for how much a sample size alone
    should temper confidence, reusing BUILD 5's own `SamplePolicy`
    thresholds rather than inventing new ones:

        0                                        -> 0.0
        (0, insufficient_below)                  -> linear 0.0  -> 0.3
        [insufficient_below, limited_below)      -> linear 0.3  -> 0.85
        [limited_below, SAMPLE_SIZE_UPPER_TIER)  -> linear 0.85 -> 1.0
        >= SAMPLE_SIZE_UPPER_TIER                -> 1.0
    """
    if sample_size is None or sample_size <= 0:
        return 0.0
    if sample_size < policy.insufficient_below:
        return round(0.3 * (sample_size / policy.insufficient_below), 4)
    if sample_size < policy.limited_below:
        span = policy.limited_below - policy.insufficient_below
        return round(0.3 + 0.55 * ((sample_size - policy.insufficient_below) / span), 4)
    if sample_size < SAMPLE_SIZE_UPPER_TIER:
        span = SAMPLE_SIZE_UPPER_TIER - policy.limited_below
        return round(0.85 + 0.15 * ((sample_size - policy.limited_below) / span), 4)
    return 1.0


def dimension_confidence(baseline_type: BaselineType, sample_size: Optional[int]) -> float:
    """One dimension's confidence: its baseline-type ceiling, tempered by
    how much data actually backed it. `UNAVAILABLE` is always 0 regardless
    of sample size -- there is no evidence to have any confidence in."""
    if baseline_type is BaselineType.UNAVAILABLE:
        return 0.0
    ceiling = BASELINE_CONFIDENCE_CEILING[baseline_type]
    return round(ceiling * sample_size_factor(sample_size), 2)


# ---------------------------------------------------------------------------
# Overall (dataset-wide) confidence
# ---------------------------------------------------------------------------


class ConfidenceClassification(str, Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


def classify_confidence(score: float) -> ConfidenceClassification:
    if score >= 80:
        return ConfidenceClassification.HIGH
    if score >= 60:
        return ConfidenceClassification.MEDIUM
    return ConfidenceClassification.LOW


CONFIDENCE_COMPONENT_WEIGHTS: dict[str, Decimal] = {
    "data_completeness": Decimal("0.25"),
    "data_validity": Decimal("0.20"),
    "sample_size": Decimal("0.20"),
    "historical_depth": Decimal("0.15"),
    "signal_strength": Decimal("0.15"),
    "mapping_confidence": Decimal("0.05"),
}
assert sum(CONFIDENCE_COMPONENT_WEIGHTS.values()) == Decimal("1.00")

HISTORICAL_DEPTH_FULL_CREDIT_DAYS = 180
"""Full Historical Depth credit requires the dataset to span at least this
many days of `created_at` history relative to `reference_date` -- twice
`scoring.trend.TREND_WINDOW_DAYS` (90), since every PERIOD_COMPARISON
dimension needs both a "recent" and a "previous" 90-day window to exist
inside the data. Below this span, trend-based dimensions are working from
a thinner comparison than ideal even when they technically produce a
number; Historical Depth is what surfaces that."""


@dataclass(frozen=True)
class ConfidenceBreakdown:
    overall: float
    classification: ConfidenceClassification
    components: Mapping[str, float]
    """Each component's own 0-100 score."""
    contributions: Mapping[str, float]
    """`component_score * component_weight` -- these sum to `overall`."""
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "overall": self.overall,
            "classification": self.classification.value,
            "components": dict(self.components),
            "contributions": dict(self.contributions),
            "warnings": list(self.warnings),
        }


def _completeness_and_validity(
    quality_report: Optional[DataQualityReport], deals: Sequence[Deal], warnings: list[str]
) -> tuple[float, float]:
    if quality_report is not None:
        return (
            quality_report.dimension_scores.get(QualityDimension.COMPLETENESS, 0.0),
            quality_report.dimension_scores.get(QualityDimension.VALIDITY, 0.0),
        )
    warnings.append(
        "no BUILD 4 DataQualityReport supplied; data_completeness/data_validity approximated "
        "from raw P0+P1 field population rather than BUILD 4's own dimension scores"
    )
    from revops_core.models import P0_FIELDS, P1_FIELDS

    fields = tuple(P0_FIELDS) + tuple(P1_FIELDS)
    total = len(deals)
    if total == 0 or not fields:
        return 0.0, 0.0
    rate = sum(1 for f in fields for d in deals if getattr(d, f) is not None) / (len(fields) * total)
    approx = round(rate * 100.0, 2)
    return approx, approx


def _historical_depth(deals: Sequence[Deal], reference_date: Optional[date], warnings: list[str]) -> float:
    if reference_date is None:
        warnings.append("no reference date available; historical_depth treated as 0")
        return 0.0
    created_dates = [d.created_at for d in deals if d.created_at is not None]
    if not created_dates:
        warnings.append("no created_at values available; historical_depth treated as 0")
        return 0.0
    span_days = (reference_date - min(created_dates)).days
    if span_days <= 0:
        return 0.0
    if span_days >= HISTORICAL_DEPTH_FULL_CREDIT_DAYS:
        return 100.0
    return round(100.0 * span_days / HISTORICAL_DEPTH_FULL_CREDIT_DAYS, 2)


def _signal_strength(dimension_confidences: Mapping[str, tuple[float, Decimal, bool]], warnings: list[str]) -> float:
    """Weighted average confidence across dimensions that were actually
    SCORED, weighted by each dimension's *original* weight (a failure of
    signal in a heavily-weighted dimension should pull this down harder
    than the same failure in a lightly-weighted one)."""
    scored = {k: v for k, v in dimension_confidences.items() if v[2]}
    if not scored:
        warnings.append("no dimension could be scored; signal_strength treated as 0")
        return 0.0
    total_weight = sum(w for _, w, _ in scored.values())
    if total_weight == 0:
        return 0.0
    weighted = sum(conf * float(w) for conf, w, _ in scored.values())
    return round(weighted / float(total_weight), 2)


def _mapping_confidence(quality_report: Optional[DataQualityReport], warnings: list[str]) -> float:
    from revops_core.models import P0_FIELDS, P1_FIELDS

    if quality_report is None:
        warnings.append("no BUILD 4 DataQualityReport supplied; mapping_confidence treated as 0")
        return 0.0
    coverage = quality_report.field_coverage
    fields = tuple(P0_FIELDS) + tuple(P1_FIELDS)
    by_field = coverage.by_field()
    if coverage.mapping_coverage is not None:
        mapped = [by_field[f].mapped for f in fields if f in by_field]
        known = [m for m in mapped if m is not None]
        if not known:
            return 0.0
        return round(100.0 * sum(1 for m in known if m) / len(known), 2)
    warnings.append(
        "no BUILD 3 mapping coverage available; mapping_confidence approximated from field "
        "population rate, not true source-column mapping information"
    )
    rates = [by_field[f].population_rate for f in fields if f in by_field and by_field[f].population_rate is not None]
    if not rates:
        return 0.0
    return round(sum(rates) / len(rates), 2)


def compute_overall_confidence(
    *,
    quality_report: Optional[DataQualityReport],
    deals: Sequence[Deal],
    reference_date: Optional[date],
    dimension_confidences: Mapping[str, tuple[float, Decimal, bool]],
) -> ConfidenceBreakdown:
    """`dimension_confidences`: `{dimension_name: (confidence, original_weight, was_scored)}`
    for every `HealthDimension`, used only for the Signal Strength component."""
    warnings: list[str] = []
    data_completeness, data_validity = _completeness_and_validity(quality_report, deals, warnings)
    sample_size_score = round(100.0 * sample_size_factor(len(deals)), 2)
    historical_depth = _historical_depth(deals, reference_date, warnings)
    signal_strength = _signal_strength(dimension_confidences, warnings)
    mapping_confidence = _mapping_confidence(quality_report, warnings)

    components: dict[str, float] = {
        "data_completeness": data_completeness,
        "data_validity": data_validity,
        "sample_size": sample_size_score,
        "historical_depth": historical_depth,
        "signal_strength": signal_strength,
        "mapping_confidence": mapping_confidence,
    }
    contributions = {k: round(v * float(CONFIDENCE_COMPONENT_WEIGHTS[k]), 4) for k, v in components.items()}
    overall = round(sum(contributions.values()), 2)
    overall = max(0.0, min(100.0, overall))
    return ConfidenceBreakdown(
        overall=overall,
        classification=classify_confidence(overall),
        components=components,
        contributions=contributions,
        warnings=tuple(warnings),
    )
