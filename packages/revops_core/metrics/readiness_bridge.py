"""Bridges BUILD 4's per-analysis readiness verdict into a BUILD 5
`MetricStatus`, without re-implementing any BUILD 4 logic.

BUILD 5 never re-derives "is this data good enough" from scratch -- that
question already has one authoritative answer, `AnalysisReadiness`
(`revops_core.validation.readiness`). A metric combines that verdict with
its own sample-size check (`sample_policy.py`) by taking the worse of the
two; it never overrides or duplicates BUILD 4's reasoning.

`quality_report` is always optional here: every metric function must work
standalone (sample-size-based status only) when no `DataQualityReport` is
supplied, since BUILD 4 integration is additive, not a hard dependency.
"""

from __future__ import annotations

from typing import Optional, Sequence

from revops_core.validation import AnalysisFamily, DataQualityReport, ReadinessStatus

from .result import MetricStatus, worse_status

_READINESS_TO_METRIC_STATUS: dict[ReadinessStatus, MetricStatus] = {
    ReadinessStatus.GOOD: MetricStatus.AVAILABLE,
    ReadinessStatus.LIMITED: MetricStatus.LIMITED,
    ReadinessStatus.INSUFFICIENT: MetricStatus.INSUFFICIENT_DATA,
}


def readiness_status(
    quality_report: Optional[DataQualityReport], family: AnalysisFamily
) -> Optional[tuple[MetricStatus, str]]:
    """`(status, explanatory warning)` derived from BUILD 4's readiness for
    `family`, or `None` when there is nothing to report (no report
    supplied, or BUILD 4 considers the data GOOD for this family)."""
    if quality_report is None:
        return None
    readiness = quality_report.readiness_for(family)
    if readiness.status is ReadinessStatus.GOOD:
        return None
    status = _READINESS_TO_METRIC_STATUS[readiness.status]
    return status, f"BUILD 4 readiness for {family.value} is {readiness.status.value}: {readiness.reason}"


def apply_readiness(
    status: MetricStatus,
    warnings: list[str],
    quality_report: Optional[DataQualityReport],
    families: Sequence[AnalysisFamily],
) -> MetricStatus:
    """Fold every family in `families` into `status`, appending a warning
    for each one that degrades it. `warnings` is mutated in place so
    callers can build up one warning list across sample-size and
    readiness checks before freezing it into a tuple."""
    for family in families:
        bridged = readiness_status(quality_report, family)
        if bridged is not None:
            bridged_status, warning = bridged
            status = worse_status(status, bridged_status)
            warnings.append(warning)
    return status
