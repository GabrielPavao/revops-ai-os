"""VALIDITY rules: does a present value obey the constraints its own field implies?"""

from __future__ import annotations

import re

from ..dimension import QualityDimension
from ..finding import DataQualityFinding
from ..rule import QualityRule, RuleContext, pct, sample_ids, severity_by_fraction
from ..severity import Severity

# A negative amount corrupts every downstream sum it participates in --
# even one is a genuine correctness problem, not a stylistic quibble.
DQ009_THRESHOLDS = ((0.0, Severity.ERROR), (0.10, Severity.CRITICAL))

_PROBABILITY_MENTION_RE = re.compile(r"\bprobability\b", re.IGNORECASE)


def evaluate_dq009(ctx: RuleContext) -> list[DataQualityFinding]:
    """DQ009 -- NEGATIVE AMOUNT.

    Structurally representable at this layer: `Deal.amount` (a `Decimal`)
    carries no non-negativity constraint by design (see
    docs/data-model/README.md#amount-representation) precisely so this is
    a BUILD 4 finding, not a BUILD 2 rejection. See
    docs/data-quality/README.md#dq009-vs-dq010 for the contrast with
    DQ010, which *is* enforced upstream.
    """
    bad = [d for d in ctx.deals if d.amount < 0]
    if not bad:
        return []
    fraction = len(bad) / ctx.record_count if ctx.record_count else 0.0
    severity = severity_by_fraction(fraction, DQ009_THRESHOLDS)
    if severity is None:
        return []
    return [
        DataQualityFinding(
            id="DQ009",
            rule_id="DQ009",
            dimension=QualityDimension.VALIDITY,
            severity=severity,
            field="amount",
            message=f"{len(bad)} deal(s) have a negative amount.",
            affected_count=len(bad),
            affected_percentage=pct(len(bad), ctx.record_count),
            sample_deal_ids=sample_ids([d.deal_id for d in bad]),
        )
    ]


def evaluate_dq010(ctx: RuleContext) -> list[DataQualityFinding]:
    """DQ010 -- INVALID PROBABILITY.

    NOT representable at this layer: `Deal.probability` carries a
    structural `0 <= probability <= 1` constraint (Pydantic `Field(ge=0,
    le=1)`), so an out-of-range value can never exist on an accepted
    `Deal` -- it fails whole-record CRDM validation during ingestion and
    the row is rejected before reaching this engine (see
    docs/data-model/README.md#probability-representation and
    docs/ingestion/README.md#row-failures-vs-dataset-level-failure).

    This rule therefore never inspects `ctx.deals` for out-of-range
    values (there structurally cannot be any). When an `IngestionResult`
    is available, it surfaces -- as INFO only, never affecting score --
    how many rows were rejected upstream for this reason, so the
    boundary is visible rather than silent. Detected via a `\\bprobability\\b`
    match against the CRDM validation error message, since `RowIssue`
    does not carry a structured field name for whole-record validation
    failures (a documented limitation -- see
    docs/data-quality/README.md#limitations).
    """
    if ctx.ingestion_result is None:
        return []
    rejected = [
        issue
        for issue in ctx.ingestion_result.row_issues
        if issue.severity == "error" and issue.field is None and _PROBABILITY_MENTION_RE.search(issue.message)
    ]
    if not rejected:
        return []
    total_rows = ctx.ingestion_result.total_row_count
    return [
        DataQualityFinding(
            id="DQ010",
            rule_id="DQ010",
            dimension=QualityDimension.VALIDITY,
            severity=Severity.INFO,
            field="probability",
            message=(
                f"{len(rejected)} row(s) were rejected during ingestion for an out-of-range "
                "probability -- enforced structurally upstream by the CRDM, not by this engine."
            ),
            affected_count=len(rejected),
            affected_percentage=pct(len(rejected), total_rows) if total_rows else None,
            evidence={"row_numbers": [i.row_number for i in rejected][:20]},
        )
    ]


RULES = (
    QualityRule(
        rule_id="DQ009",
        dimension=QualityDimension.VALIDITY,
        purpose="Flag negative amounts (structurally representable in the CRDM by design).",
        evaluate=evaluate_dq009,
    ),
    QualityRule(
        rule_id="DQ010",
        dimension=QualityDimension.VALIDITY,
        purpose="Document/surface upstream (CRDM-structural) rejection of out-of-range probability.",
        evaluate=evaluate_dq010,
    ),
)
