"""CONSISTENCY rules: do two or more fields on the same record agree?

Every rule here evaluates the dataset's records as given (no deduplication
by `deal_id`) -- a duplicated record with a bad date is two bad records,
not one; DQ001/DQ016 (uniqueness) separately flag the duplication itself.
"""

from __future__ import annotations

from revops_core.models import DealStatus

from ..dimension import QualityDimension
from ..finding import DataQualityFinding
from ..rule import QualityRule, RuleContext, pct, sample_ids, severity_by_fraction
from ..severity import Severity

# A date-order contradiction is unambiguous and never expected; any
# occurrence is already a real correctness problem. Severity escalates
# once it stops looking like a handful of stray records.
DATE_ORDER_THRESHOLDS = ((0.0, Severity.WARNING), (0.05, Severity.ERROR), (0.20, Severity.CRITICAL))

# A closed record with no closed_at (or vice versa) blocks cycle-time and
# closed-date-based analyses outright for the affected records.
CLOSED_WITHOUT_DATE_THRESHOLDS = ((0.0, Severity.ERROR), (0.20, Severity.CRITICAL))
OPEN_WITH_DATE_THRESHOLDS = ((0.0, Severity.WARNING), (0.10, Severity.ERROR))


def evaluate_dq002(ctx: RuleContext) -> list[DataQualityFinding]:
    """DQ002 -- INVALID CLOSE DATE: `expected_close_date` earlier than
    `created_at`. Both are P0 (always present), so every accepted deal is
    evaluable."""
    bad = [d for d in ctx.deals if d.expected_close_date < d.created_at]
    if not bad:
        return []
    fraction = len(bad) / ctx.record_count if ctx.record_count else 0.0
    severity = severity_by_fraction(fraction, DATE_ORDER_THRESHOLDS)
    if severity is None:
        return []
    return [
        DataQualityFinding(
            id="DQ002",
            rule_id="DQ002",
            dimension=QualityDimension.CONSISTENCY,
            severity=severity,
            field="expected_close_date",
            message=f"{len(bad)} deal(s) have expected_close_date earlier than created_at.",
            affected_count=len(bad),
            affected_percentage=pct(len(bad), ctx.record_count),
            sample_deal_ids=sample_ids([d.deal_id for d in bad]),
        )
    ]


def evaluate_dq003(ctx: RuleContext) -> list[DataQualityFinding]:
    """DQ003 -- CLOSED BEFORE CREATED: `closed_at` earlier than
    `created_at`. Only evaluable where `closed_at` is present."""
    bad = [d for d in ctx.deals if d.closed_at is not None and d.closed_at < d.created_at]
    if not bad:
        return []
    fraction = len(bad) / ctx.record_count if ctx.record_count else 0.0
    severity = severity_by_fraction(fraction, DATE_ORDER_THRESHOLDS)
    if severity is None:
        return []
    return [
        DataQualityFinding(
            id="DQ003",
            rule_id="DQ003",
            dimension=QualityDimension.CONSISTENCY,
            severity=severity,
            field="closed_at",
            message=f"{len(bad)} deal(s) have closed_at earlier than created_at.",
            affected_count=len(bad),
            affected_percentage=pct(len(bad), ctx.record_count),
            sample_deal_ids=sample_ids([d.deal_id for d in bad]),
        )
    ]


def evaluate_dq011(ctx: RuleContext) -> list[DataQualityFinding]:
    """DQ011 -- CLOSED STATUS WITHOUT CLOSED_AT: a WON or LOST record with
    no `closed_at` -- blocks sales-cycle and closed-date-based win-rate
    analyses for that record."""
    closed = [d for d in ctx.deals if d.status in (DealStatus.WON, DealStatus.LOST)]
    bad = [d for d in closed if d.closed_at is None]
    if not bad:
        return []
    fraction = len(bad) / len(closed) if closed else 0.0
    severity = severity_by_fraction(fraction, CLOSED_WITHOUT_DATE_THRESHOLDS)
    if severity is None:
        return []
    return [
        DataQualityFinding(
            id="DQ011",
            rule_id="DQ011",
            dimension=QualityDimension.CONSISTENCY,
            severity=severity,
            field="closed_at",
            message=f"{len(bad)} of {len(closed)} WON/LOST deal(s) have no closed_at.",
            affected_count=len(bad),
            affected_percentage=pct(len(bad), len(closed)),
            sample_deal_ids=sample_ids([d.deal_id for d in bad]),
            evidence={"closed_population": len(closed)},
        )
    ]


def evaluate_dq012(ctx: RuleContext) -> list[DataQualityFinding]:
    """DQ012 -- OPEN DEAL WITH CLOSED_AT: an OPEN record unexpectedly
    carrying a `closed_at` value."""
    open_deals = [d for d in ctx.deals if d.status is DealStatus.OPEN]
    bad = [d for d in open_deals if d.closed_at is not None]
    if not bad:
        return []
    fraction = len(bad) / len(open_deals) if open_deals else 0.0
    severity = severity_by_fraction(fraction, OPEN_WITH_DATE_THRESHOLDS)
    if severity is None:
        return []
    return [
        DataQualityFinding(
            id="DQ012",
            rule_id="DQ012",
            dimension=QualityDimension.CONSISTENCY,
            severity=severity,
            field="closed_at",
            message=f"{len(bad)} of {len(open_deals)} OPEN deal(s) unexpectedly have a closed_at value.",
            affected_count=len(bad),
            affected_percentage=pct(len(bad), len(open_deals)),
            sample_deal_ids=sample_ids([d.deal_id for d in bad]),
            evidence={"open_population": len(open_deals)},
        )
    ]


RULES = (
    QualityRule(
        rule_id="DQ002",
        dimension=QualityDimension.CONSISTENCY,
        purpose="Flag expected_close_date earlier than created_at.",
        evaluate=evaluate_dq002,
    ),
    QualityRule(
        rule_id="DQ003",
        dimension=QualityDimension.CONSISTENCY,
        purpose="Flag closed_at earlier than created_at.",
        evaluate=evaluate_dq003,
    ),
    QualityRule(
        rule_id="DQ011",
        dimension=QualityDimension.CONSISTENCY,
        purpose="Flag WON/LOST records missing closed_at.",
        evaluate=evaluate_dq011,
    ),
    QualityRule(
        rule_id="DQ012",
        dimension=QualityDimension.CONSISTENCY,
        purpose="Flag OPEN records that unexpectedly carry closed_at.",
        evaluate=evaluate_dq012,
    ),
)
