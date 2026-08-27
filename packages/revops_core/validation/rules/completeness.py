"""COMPLETENESS rules: is data present where it should be?

DQ004 looks at the ingestion boundary (`IngestionResult`), because a P0
field is non-optional on `Deal` itself -- a `Deal` missing one cannot
exist, so "missing P0 field" can only ever be *observed* as a row that
never made it into the dataset. DQ005-DQ008 look at P1 fields on the
accepted dataset, where partial presence is normal and expected.
"""

from __future__ import annotations

import re

from revops_core.models import P0_FIELDS

from ..dimension import QualityDimension
from ..finding import DataQualityFinding
from ..rule import QualityRule, RuleContext, pct, severity_by_fraction
from ..severity import Severity

# A missing P1 field is expected to some degree in real CRM exports (it's
# why the CRDM has a P1 tier at all); severity only escalates once the gap
# is large enough to materially limit analyses that need the field.
MISSING_P1_THRESHOLDS = ((0.0, Severity.INFO), (0.10, Severity.WARNING), (0.30, Severity.ERROR))

# Losing rows entirely at the P0 boundary is more serious than an absent
# optional field -- data is not just incomplete, it never entered the dataset.
DQ004_THRESHOLDS = ((0.0, Severity.ERROR), (0.20, Severity.CRITICAL))

_P0_FIELD_PATTERNS = {f: re.compile(rf"\b{re.escape(f)}\b") for f in P0_FIELDS}


def _missing_field_finding(rule_id: str, field_name: str, ctx: RuleContext) -> list[DataQualityFinding]:
    total = ctx.record_count
    if total == 0:
        return []
    missing = [d for d in ctx.deals if getattr(d, field_name) is None]
    if not missing:
        return []
    fraction = len(missing) / total
    severity = severity_by_fraction(fraction, MISSING_P1_THRESHOLDS)
    if severity is None:
        return []
    return [
        DataQualityFinding(
            id=rule_id,
            rule_id=rule_id,
            dimension=QualityDimension.COMPLETENESS,
            severity=severity,
            field=field_name,
            message=f"{len(missing)} of {total} deal(s) ({pct(len(missing), total)}%) have no {field_name}.",
            affected_count=len(missing),
            affected_percentage=pct(len(missing), total),
        )
    ]


def evaluate_dq005(ctx: RuleContext) -> list[DataQualityFinding]:
    """DQ005 -- MISSING SOURCE: reports the missing-`source` rate."""
    return _missing_field_finding("DQ005", "source", ctx)


def evaluate_dq006(ctx: RuleContext) -> list[DataQualityFinding]:
    """DQ006 -- MISSING OWNER: reports the missing-`owner` rate."""
    return _missing_field_finding("DQ006", "owner", ctx)


def evaluate_dq007(ctx: RuleContext) -> list[DataQualityFinding]:
    """DQ007 -- MISSING LAST ACTIVITY: reports the missing-`last_activity_at` rate."""
    return _missing_field_finding("DQ007", "last_activity_at", ctx)


def evaluate_dq008(ctx: RuleContext) -> list[DataQualityFinding]:
    """DQ008 -- MISSING STAGE ENTERED DATE: reports the missing-`stage_entered_at` rate."""
    return _missing_field_finding("DQ008", "stage_entered_at", ctx)


def evaluate_dq004(ctx: RuleContext) -> list[DataQualityFinding]:
    """DQ004 -- MISSING P0 FIELD, observed at the ingestion/CRDM boundary.

    Not evaluable on `ctx.deals` alone (see module docstring); requires
    `ctx.ingestion_result`. Counts rows rejected because a P0 field's raw
    value was blank/unnormalizable (`RowIssue.field` is set directly) or
    because the assembled row failed whole-`Deal` CRDM validation for a
    reason naming a P0 field (`RowIssue.field` is `None` for that failure
    mode -- see `ingestion/csv_ingestor.py` -- so it is instead detected
    via a `\\bfield_name\\b` match against the validation message; a
    documented limitation, see docs/data-quality/README.md#limitations).
    """
    if ctx.ingestion_result is None:
        return []
    total_rows = ctx.ingestion_result.total_row_count
    if total_rows == 0:
        return []
    by_field: dict[str, int] = {}
    counted_rows: set[int] = set()
    for issue in ctx.ingestion_result.row_issues:
        if issue.severity != "error":
            continue
        matched_fields: list[str] = []
        if issue.field in P0_FIELDS:
            matched_fields = [issue.field]
        elif issue.field is None:
            matched_fields = [f for f, rx in _P0_FIELD_PATTERNS.items() if rx.search(issue.message)]
        if not matched_fields:
            continue
        counted_rows.add(issue.row_number)
        for f in matched_fields:
            by_field[f] = by_field.get(f, 0) + 1
    if not counted_rows:
        return []
    fraction = len(counted_rows) / total_rows
    severity = severity_by_fraction(fraction, DQ004_THRESHOLDS)
    if severity is None:
        return []
    return [
        DataQualityFinding(
            id="DQ004",
            rule_id="DQ004",
            dimension=QualityDimension.COMPLETENESS,
            severity=severity,
            field=None,
            message=(
                f"{len(counted_rows)} of {total_rows} source row(s) were rejected during ingestion "
                "due to a missing/invalid required (P0) field."
            ),
            affected_count=len(counted_rows),
            affected_percentage=pct(len(counted_rows), total_rows),
            evidence={"by_field": by_field},
        )
    ]


RULES = (
    QualityRule(
        rule_id="DQ004",
        dimension=QualityDimension.COMPLETENESS,
        purpose="Report rows lost at the ingestion boundary for a missing/invalid P0 field.",
        evaluate=evaluate_dq004,
    ),
    QualityRule(
        rule_id="DQ005",
        dimension=QualityDimension.COMPLETENESS,
        purpose="Report the missing-source rate.",
        evaluate=evaluate_dq005,
    ),
    QualityRule(
        rule_id="DQ006",
        dimension=QualityDimension.COMPLETENESS,
        purpose="Report the missing-owner rate.",
        evaluate=evaluate_dq006,
    ),
    QualityRule(
        rule_id="DQ007",
        dimension=QualityDimension.COMPLETENESS,
        purpose="Report the missing-last_activity_at rate.",
        evaluate=evaluate_dq007,
    ),
    QualityRule(
        rule_id="DQ008",
        dimension=QualityDimension.COMPLETENESS,
        purpose="Report the missing-stage_entered_at rate.",
        evaluate=evaluate_dq008,
    ),
)
