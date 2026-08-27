"""BUILD 5 -- the `MetricResult` contract.

Every deterministic metric the engine produces (`catalog/`) returns one of
the two structures defined here, never a bare number. A bare number can't
say "how many records support this," "is this a real zero or missing
data," or "as of when" -- and a future Pipeline Doctor (BUILD 6+) must be
able to consume a metric's reliability and provenance without
recalculating it. See docs/metrics/README.md#metric-result-contract.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any, Mapping, Optional, Union

from .timewindow import Period

METRICS_SCHEMA_VERSION = "1.0"
"""Bump when `MetricResult`, `BreakdownMetricResult`, or `MetricsReport`'s
externally-visible shape changes -- mirrors `CRDM_SCHEMA_VERSION` and
`DQ_SCHEMA_VERSION`."""

Number = Union[Decimal, int]


class MetricStatus(str, Enum):
    """A closed set by design, mirroring `validation.ReadinessStatus`.

    AVAILABLE: computed from a sample the minimum-sample policy
        (`sample_policy.py`) considers reliable, with no relevant BUILD 4
        data-quality degradation.
    LIMITED: computed, but from a thin sample and/or over data BUILD 4
        flagged as materially incomplete for this analysis -- usable, but
        should not be treated as a stable, fully-trustworthy figure.
    INSUFFICIENT_DATA: cannot be responsibly computed at all (an empty
        population, a zero denominator, a missing reference date, or a
        BUILD 4 readiness of INSUFFICIENT for a field this metric needs).

    `value` is never a numeric zero standing in for one of these statuses
    -- a real zero (e.g. "0 OPEN deals" or "$0 won in this window") is
    reported as AVAILABLE with `value=0`; INSUFFICIENT_DATA always means
    "no defensible number," never "the number is zero."
    """

    AVAILABLE = "AVAILABLE"
    LIMITED = "LIMITED"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


_STATUS_SEVERITY: tuple[MetricStatus, ...] = (
    MetricStatus.AVAILABLE,
    MetricStatus.LIMITED,
    MetricStatus.INSUFFICIENT_DATA,
)


def worse_status(a: MetricStatus, b: MetricStatus) -> MetricStatus:
    """The more degraded of two statuses.

    Independent reasons to distrust a metric (a thin sample AND a BUILD 4
    readiness warning, say) must combine by taking the worse verdict,
    never by letting one reason silently overrule the other in the
    optimistic direction.
    """
    return a if _STATUS_SEVERITY.index(a) >= _STATUS_SEVERITY.index(b) else b


def _value_to_dict(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    return value


@dataclass(frozen=True)
class MetricResult:
    """One deterministic metric's result, with everything a caller needs
    to judge whether -- and how much -- to trust `value`.

    Field meanings not obvious from their name:

    - `numerator`/`denominator`: populated for anything computed as a
      ratio (a rate, an average, a share). `None` when the metric is not
      a ratio at all (e.g. a plain count).
    - `dimensions`: the filter/group-by context this result was computed
      under, e.g. `{"owner": "Ana"}` for a single-owner slice. Empty for
      an unfiltered, dataset-wide result.
    - `previous_value`/`comparison_period`/`delta_absolute`/
      `delta_relative`: populated only when this result was produced via
      `comparison.with_comparison` against a prior period. `delta_relative`
      is `None` whenever `previous_value` is `0` or unavailable -- BUILD 5
      never reports a fabricated infinite or misleading percentage.
    - `evidence`: extra structured detail specific to the metric (e.g. a
      per-stage aging breakdown for M010). Never required to interpret
      `value`/`status` -- always additive.
    """

    metric_id: str
    name: str
    status: MetricStatus
    unit: str
    value: Optional[Number] = None
    numerator: Optional[Number] = None
    denominator: Optional[Number] = None
    sample_size: Optional[int] = None
    period: Optional[Period] = None
    comparison_period: Optional[Period] = None
    previous_value: Optional[Number] = None
    delta_absolute: Optional[Number] = None
    delta_relative: Optional[float] = None
    dimensions: Mapping[str, str] = field(default_factory=dict)
    required_fields: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    evidence: Mapping[str, Any] = field(default_factory=dict)
    reference_date: Optional[date] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "metric_id": self.metric_id,
            "name": self.name,
            "status": self.status.value,
            "unit": self.unit,
            "value": _value_to_dict(self.value),
            "numerator": _value_to_dict(self.numerator),
            "denominator": _value_to_dict(self.denominator),
            "sample_size": self.sample_size,
            "period": self.period.to_dict() if self.period else None,
            "comparison_period": self.comparison_period.to_dict() if self.comparison_period else None,
            "previous_value": _value_to_dict(self.previous_value),
            "delta_absolute": _value_to_dict(self.delta_absolute),
            "delta_relative": self.delta_relative,
            "dimensions": dict(self.dimensions),
            "required_fields": list(self.required_fields),
            "warnings": list(self.warnings),
            "evidence": {k: _value_to_dict(v) for k, v in self.evidence.items()},
            "reference_date": self.reference_date.isoformat() if self.reference_date else None,
        }


@dataclass(frozen=True)
class SegmentValue:
    """One dimension value's slice of a `BreakdownMetricResult` (e.g. one
    owner's row inside "pipeline by owner")."""

    key: str
    value: Optional[Number]
    numerator: Optional[Number] = None
    denominator: Optional[Number] = None
    sample_size: Optional[int] = None
    share: Optional[float] = None
    """This segment's fraction of the breakdown's total, in [0, 1]. `None`
    when a share is not meaningful for this metric (or the total is 0)."""
    status: MetricStatus = MetricStatus.AVAILABLE
    warnings: tuple[str, ...] = ()
    evidence: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "value": _value_to_dict(self.value),
            "numerator": _value_to_dict(self.numerator),
            "denominator": _value_to_dict(self.denominator),
            "sample_size": self.sample_size,
            "share": self.share,
            "status": self.status.value,
            "warnings": list(self.warnings),
            "evidence": {k: _value_to_dict(v) for k, v in self.evidence.items()},
        }


@dataclass(frozen=True)
class BreakdownMetricResult:
    """A metric computed once per distinct value of one dimension (owner,
    source, segment, stage), e.g. M013-M016, M019-M021, M024.

    `status` describes the breakdown as a whole (population size, missing-
    dimension coverage, relevant BUILD 4 readiness); each `SegmentValue`
    additionally carries its own `status` so a segment with a thin sample
    (e.g. one owner with 2 closed deals) can be flagged without degrading
    every other segment's result.
    """

    metric_id: str
    name: str
    unit: str
    dimension: str
    status: MetricStatus
    segments: tuple[SegmentValue, ...]
    total_sample_size: int
    period: Optional[Period] = None
    required_fields: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    evidence: Mapping[str, Any] = field(default_factory=dict)
    reference_date: Optional[date] = None

    def by_key(self) -> dict[str, SegmentValue]:
        return {s.key: s for s in self.segments}

    def to_dict(self) -> dict[str, Any]:
        return {
            "metric_id": self.metric_id,
            "name": self.name,
            "unit": self.unit,
            "dimension": self.dimension,
            "status": self.status.value,
            "segments": [s.to_dict() for s in self.segments],
            "total_sample_size": self.total_sample_size,
            "period": self.period.to_dict() if self.period else None,
            "required_fields": list(self.required_fields),
            "warnings": list(self.warnings),
            "evidence": {k: _value_to_dict(v) for k, v in self.evidence.items()},
            "reference_date": self.reference_date.isoformat() if self.reference_date else None,
        }


MetricOutcome = Union[MetricResult, BreakdownMetricResult]


@dataclass(frozen=True)
class MetricsReport:
    """The full output of `engine.calculate_metrics` -- one `MetricResult`
    or `BreakdownMetricResult` per registered metric ID, keyed by
    `metric_id`. Mirrors the shape of BUILD 4's `DataQualityReport`."""

    schema_version: str
    dataset_id: Optional[str]
    record_count: int
    reference_date: Optional[date]
    reference_date_inferred: bool
    metrics: Mapping[str, MetricOutcome]

    def get(self, metric_id: str) -> MetricOutcome:
        return self.metrics[metric_id]

    def status_counts(self) -> dict[MetricStatus, int]:
        counts: dict[MetricStatus, int] = {s: 0 for s in MetricStatus}
        for outcome in self.metrics.values():
            counts[outcome.status] += 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "dataset_id": self.dataset_id,
            "record_count": self.record_count,
            "reference_date": self.reference_date.isoformat() if self.reference_date else None,
            "reference_date_inferred": self.reference_date_inferred,
            "metrics": {metric_id: outcome.to_dict() for metric_id, outcome in self.metrics.items()},
        }
