"""UNIQUENESS rules: does each record represent one real deal, exactly once?"""

from __future__ import annotations

from ..dimension import QualityDimension
from ..finding import DataQualityFinding
from ..rule import QualityRule, RuleContext, pct, sample_ids, severity_by_fraction
from ..severity import Severity

# Any duplication at all is worth reporting (it silently double-counts a
# deal in every downstream sum); severity only escalates once duplication
# is pervasive enough to suggest a systemic export/ingestion problem
# rather than a handful of re-exported rows.
DQ001_THRESHOLDS = ((0.0, Severity.WARNING), (0.05, Severity.ERROR), (0.20, Severity.CRITICAL))
DQ016_THRESHOLDS = ((0.0, Severity.INFO), (0.02, Severity.WARNING), (0.10, Severity.ERROR))


def evaluate_dq001(ctx: RuleContext) -> list[DataQualityFinding]:
    """DQ001 -- DUPLICATE DEAL ID: multiple records share the same
    non-empty `deal_id`. Lists the specific duplicated ids."""
    duplicate_groups = {did: deals for did, deals in ctx.deals_by_id.items() if len(deals) > 1}
    if not duplicate_groups:
        return []
    affected_count = sum(len(deals) for deals in duplicate_groups.values())
    fraction = affected_count / ctx.record_count if ctx.record_count else 0.0
    severity = severity_by_fraction(fraction, DQ001_THRESHOLDS)
    if severity is None:
        return []
    return [
        DataQualityFinding(
            id="DQ001",
            rule_id="DQ001",
            dimension=QualityDimension.UNIQUENESS,
            severity=severity,
            field="deal_id",
            message=(
                f"{len(duplicate_groups)} deal_id value(s) appear on more than one record "
                f"({affected_count} records total) -- downstream sums/counts will double-count these deals."
            ),
            affected_count=affected_count,
            affected_percentage=pct(affected_count, ctx.record_count),
            sample_deal_ids=sample_ids(sorted(duplicate_groups)),
            evidence={"duplicate_deal_ids": sorted(duplicate_groups), "group_sizes": {k: len(v) for k, v in duplicate_groups.items()}},
        )
    ]


def evaluate_dq016(ctx: RuleContext) -> list[DataQualityFinding]:
    """DQ016 -- LOW IDENTIFIER UNIQUENESS: an aggregate health read on
    `deal_id` uniqueness, distinct from DQ001's per-id listing -- this is
    "how healthy is identity in this dataset overall," not "which ids."
    """
    total = ctx.record_count
    if total == 0:
        return []
    unique_count = len(ctx.deals_by_id)
    duplicate_fraction = 1 - (unique_count / total)
    severity = severity_by_fraction(duplicate_fraction, DQ016_THRESHOLDS)
    if severity is None:
        return []
    uniqueness_rate = round(100.0 * unique_count / total, 4)
    return [
        DataQualityFinding(
            id="DQ016",
            rule_id="DQ016",
            dimension=QualityDimension.UNIQUENESS,
            severity=severity,
            field="deal_id",
            message=(
                f"deal_id uniqueness rate is {uniqueness_rate}% "
                f"({unique_count} unique ids across {total} records)."
            ),
            affected_count=total - unique_count,
            affected_percentage=round(duplicate_fraction * 100, 4),
            evidence={"unique_count": unique_count, "total_count": total, "uniqueness_rate": uniqueness_rate},
        )
    ]


RULES = (
    QualityRule(
        rule_id="DQ001",
        dimension=QualityDimension.UNIQUENESS,
        purpose="Flag specific deal_id values shared by more than one record.",
        evaluate=evaluate_dq001,
    ),
    QualityRule(
        rule_id="DQ016",
        dimension=QualityDimension.UNIQUENESS,
        purpose="Quantify overall deal_id uniqueness health as a single rate.",
        evaluate=evaluate_dq016,
    ),
)
