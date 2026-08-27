"""TIMELINESS rules: are dates plausible relative to the dataset's own
"as of" reference point?

All three rules require a `reference_date` (see `engine.resolve_reference_date`
for how it is obtained/inferred when `DatasetMetadata.reference_date` is
absent). None of them fire without one -- there is no wall-clock fallback,
since "today" would make the report non-deterministic across time.
"""

from __future__ import annotations

from ..dimension import QualityDimension
from ..finding import DataQualityFinding
from ..rule import QualityRule, RuleContext, pct, sample_ids, severity_by_fraction
from ..severity import Severity

FUTURE_DATE_THRESHOLDS = ((0.0, Severity.WARNING), (0.10, Severity.ERROR))

# Dataset (not deal) freshness -- how old is this export relative to its
# own reference date. Deal-level activity staleness is a future business
# analysis (ACTIVITY_STALENESS readiness / a later detection build), not
# a data-quality defect -- see docs/data-quality/README.md#dq015-scope.
STALE_DATASET_THRESHOLDS_DAYS = ((8, Severity.INFO), (31, Severity.WARNING), (91, Severity.ERROR))


def evaluate_dq013(ctx: RuleContext) -> list[DataQualityFinding]:
    """DQ013 -- FUTURE ACTIVITY: `last_activity_at` after the dataset's
    reference date."""
    if ctx.reference_date is None or ctx.record_count == 0:
        return []
    bad = [d for d in ctx.deals if d.last_activity_at is not None and d.last_activity_at > ctx.reference_date]
    if not bad:
        return []
    fraction = len(bad) / ctx.record_count
    severity = severity_by_fraction(fraction, FUTURE_DATE_THRESHOLDS)
    if severity is None:
        return []
    return [
        DataQualityFinding(
            id="DQ013",
            rule_id="DQ013",
            dimension=QualityDimension.TIMELINESS,
            severity=severity,
            field="last_activity_at",
            message=f"{len(bad)} deal(s) have last_activity_at after the reference date ({ctx.reference_date}).",
            affected_count=len(bad),
            affected_percentage=pct(len(bad), ctx.record_count),
            sample_deal_ids=sample_ids([d.deal_id for d in bad]),
            evidence={"reference_date": ctx.reference_date.isoformat(), "reference_date_inferred": ctx.reference_date_inferred},
        )
    ]


def evaluate_dq014(ctx: RuleContext) -> list[DataQualityFinding]:
    """DQ014 -- FUTURE CREATED DATE: `created_at` after the dataset's
    reference date."""
    if ctx.reference_date is None or ctx.record_count == 0:
        return []
    bad = [d for d in ctx.deals if d.created_at > ctx.reference_date]
    if not bad:
        return []
    fraction = len(bad) / ctx.record_count
    severity = severity_by_fraction(fraction, FUTURE_DATE_THRESHOLDS)
    if severity is None:
        return []
    return [
        DataQualityFinding(
            id="DQ014",
            rule_id="DQ014",
            dimension=QualityDimension.TIMELINESS,
            severity=severity,
            field="created_at",
            message=f"{len(bad)} deal(s) have created_at after the reference date ({ctx.reference_date}).",
            affected_count=len(bad),
            affected_percentage=pct(len(bad), ctx.record_count),
            sample_deal_ids=sample_ids([d.deal_id for d in bad]),
            evidence={"reference_date": ctx.reference_date.isoformat(), "reference_date_inferred": ctx.reference_date_inferred},
        )
    ]


def evaluate_dq015(ctx: RuleContext) -> list[DataQualityFinding]:
    """DQ015 -- STALE DATASET: how old the dataset *export itself* is
    relative to its reference date, using `DatasetMetadata.loaded_at` /
    `generated_at`. Distinct from deal-level staleness (a business
    analysis, not a data-quality defect -- see module docstring).

    Only evaluable when both a reference date and at least one of
    `loaded_at`/`generated_at` are present; otherwise reports (as INFO,
    no score impact) that dataset freshness could not be judged, rather
    than silently saying nothing.
    """
    if ctx.reference_date is None:
        return []
    timestamp = ctx.metadata.loaded_at or ctx.metadata.generated_at
    if timestamp is None:
        return [
            DataQualityFinding(
                id="DQ015",
                rule_id="DQ015",
                dimension=QualityDimension.TIMELINESS,
                severity=Severity.INFO,
                field=None,
                message="Dataset freshness could not be evaluated: no loaded_at/generated_at metadata was provided.",
                affected_count=0,
                affected_percentage=None,
            )
        ]
    age_days = (ctx.reference_date - timestamp.date()).days
    if age_days < STALE_DATASET_THRESHOLDS_DAYS[0][0]:
        return []
    severity = Severity.INFO
    for minimum, sev in STALE_DATASET_THRESHOLDS_DAYS:
        if age_days >= minimum:
            severity = sev
    return [
        DataQualityFinding(
            id="DQ015",
            rule_id="DQ015",
            dimension=QualityDimension.TIMELINESS,
            severity=severity,
            field=None,
            message=f"Dataset export is {age_days} day(s) old relative to its reference date ({ctx.reference_date}).",
            affected_count=1,
            affected_percentage=100.0,
            evidence={"age_days": age_days, "timestamp_used": timestamp.isoformat()},
        )
    ]


RULES = (
    QualityRule(
        rule_id="DQ013",
        dimension=QualityDimension.TIMELINESS,
        purpose="Flag last_activity_at after the dataset reference date.",
        evaluate=evaluate_dq013,
    ),
    QualityRule(
        rule_id="DQ014",
        dimension=QualityDimension.TIMELINESS,
        purpose="Flag created_at after the dataset reference date.",
        evaluate=evaluate_dq014,
    ),
    QualityRule(
        rule_id="DQ015",
        dimension=QualityDimension.TIMELINESS,
        purpose="Judge dataset (not deal) freshness from loaded_at/generated_at metadata.",
        evaluate=evaluate_dq015,
    ),
)
