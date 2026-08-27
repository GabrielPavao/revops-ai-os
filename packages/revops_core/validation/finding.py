"""`DataQualityFinding`: one observation produced by one DQ rule.

BUILD 4's core principle -- bad data becomes a finding, never a silent
repair -- lives here: a finding always states what was observed and how
much of the dataset it affects, never mutates the underlying `Deal`s.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from .dimension import QualityDimension
from .severity import Severity


@dataclass(frozen=True)
class DataQualityFinding:
    id: str
    """Unique within one `DataQualityReport`. Today every rule produces at
    most one finding per run, so `id == rule_id`; the field is kept
    distinct from `rule_id` so a future rule that reports one finding per
    affected field/segment can still be reported without a schema change."""

    rule_id: str
    """Stable rule identifier, e.g. `"DQ001"`. See
    docs/data-quality/README.md#rule-reference for the authoritative list."""

    dimension: QualityDimension
    severity: Severity
    field: Optional[str]
    """The single canonical `Deal` field this finding is about, or `None`
    for a finding spanning multiple fields (e.g. DQ004)."""

    message: str
    """Human-readable summary, safe to surface directly to a non-engineer."""

    affected_count: int
    """How many records (or, for DQ004, source rows) triggered this finding."""

    affected_percentage: Optional[float]
    """`affected_count` as a percentage [0, 100] of the relevant population
    for this rule (usually `record_count`, sometimes a subset -- see the
    rule's own docstring). `None` only for a finding that is not a rate
    over records at all (e.g. a dataset-freshness judgment)."""

    sample_deal_ids: tuple[str, ...] = ()
    """A capped, deterministic sample (first N encountered) of affected
    `deal_id`s -- never the full list for a large dataset. See
    `rule.MAX_SAMPLE_IDS`."""

    evidence: dict[str, Any] = field(default_factory=dict)
    """Extra structured context specific to the rule (thresholds used, a
    per-field breakdown, etc.) -- never required to interpret `message`."""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "rule_id": self.rule_id,
            "dimension": self.dimension.value,
            "severity": self.severity.value,
            "field": self.field,
            "message": self.message,
            "affected_count": self.affected_count,
            "affected_percentage": self.affected_percentage,
            "sample_deal_ids": list(self.sample_deal_ids),
            "evidence": self.evidence,
        }
