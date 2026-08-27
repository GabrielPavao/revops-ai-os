"""The rule contract every DQ rule implements, and the shared context each
rule runs against.

Adding a new rule means writing one `evaluate(ctx) -> list[DataQualityFinding]`
function and one `QualityRule(...)` registration entry in `rules/__init__.py`
-- nothing in `engine.py` needs to change. See docs/data-quality/README.md#adding-a-rule.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Callable, Optional, Sequence

from revops_core.ingestion import IngestionResult
from revops_core.models import Deal, DatasetMetadata

from .dimension import QualityDimension
from .finding import DataQualityFinding
from .severity import Severity

MAX_SAMPLE_IDS = 20
"""Cap on `DataQualityFinding.sample_deal_ids` -- a finding reports *how
many* records are affected via `affected_count`; the sample is only for a
human to spot-check, not an exhaustive audit trail."""


def sample_ids(deal_ids: Sequence[str], limit: int = MAX_SAMPLE_IDS) -> tuple[str, ...]:
    return tuple(deal_ids[:limit])


def pct(count: int, total: int) -> Optional[float]:
    """`count` as a percentage of `total`, or `None` if `total` is 0
    (an empty dataset has no meaningful rate -- reporting `0.0` would
    falsely imply "checked and clean")."""
    if total <= 0:
        return None
    return round(100.0 * count / total, 4)


@dataclass(frozen=True)
class RuleContext:
    """Everything a rule may need, computed once by `engine.py` and shared
    across every rule so no two rules redundantly re-derive the same
    per-dataset facts (e.g. duplicate-id grouping)."""

    deals: tuple[Deal, ...]
    metadata: DatasetMetadata
    ingestion_result: Optional[IngestionResult]
    reference_date: Optional[date]
    reference_date_inferred: bool
    deals_by_id: dict[str, list[Deal]]
    """`deal_id` -> every `Deal` sharing that id (length > 1 means duplicated)."""

    @property
    def record_count(self) -> int:
        return len(self.deals)


RuleFn = Callable[[RuleContext], "list[DataQualityFinding]"]


def severity_by_fraction(
    fraction: float, thresholds: Sequence[tuple[float, Severity]]
) -> Optional[Severity]:
    """Pick a severity from a fraction in [0, 1] using an ascending table
    of `(minimum_fraction, severity)` pairs.

    Returns the severity of the highest threshold `fraction` meets or
    exceeds, or `None` if `fraction` is below every threshold (i.e. the
    condition is present but too rare to be worth reporting as a finding
    at all). `thresholds` must be sorted ascending by minimum_fraction --
    each rule module documents its own concrete cutoffs and the reasoning
    behind them.
    """
    chosen: Optional[Severity] = None
    for minimum, severity in thresholds:
        if fraction >= minimum:
            chosen = severity
    return chosen


@dataclass(frozen=True)
class QualityRule:
    rule_id: str
    dimension: QualityDimension
    purpose: str
    """One sentence: what this rule detects and why it matters."""
    evaluate: RuleFn
