"""Deterministic 0-100 Data Quality Score.

## Formula

For every finding `f` with severity `s` and `affected_percentage` `p`
(0-100; a finding with no meaningful percentage -- e.g. a dataset-level
judgment -- is treated as `p = 100`, since it describes the whole
dataset, not a subset of records):

    penalty(f) = SEVERITY_WEIGHT[s] * (p / 100)

`SEVERITY_WEIGHT = {INFO: 0, WARNING: 3, ERROR: 8, CRITICAL: 20}`.

Penalties are summed **per severity tier**, then each tier's total is
capped before being subtracted from 100:

    SEVERITY_CAP = {WARNING: 20, ERROR: 45, CRITICAL: 70}

    score = 100 - min(raw_warning, 20) - min(raw_error, 45) - min(raw_critical, 70)
    score = clamp(score, 0, 100)

INFO findings never affect the score (weight 0) -- they are observational.

### Why this shape

- **Prevalence-scaled, not per-finding-flat**: a rule that finds one bad
  row out of 10,000 produces `p ~= 0.01`, so even a CRITICAL-severity
  finding barely moves the score. A single duplicated row can never
  collapse the score -- prevalence, not just severity, drives the
  penalty. This is what the BUILD 4 spec calls out explicitly.
- **Per-tier caps, not a global cap**: a dataset can have both a handful
  of CRITICAL structural problems *and* a broad completeness gap without
  double-penalizing past what a human would call "still somewhat usable
  data" -- but enough pervasive CRITICAL problems alone can still drive
  the score to 0 (cap 70) when combined with ERROR/WARNING penalties.
- **Severity ordering matters more than prevalence ordering**: the caps
  (20 < 45 < 70) mean a WARNING-only dataset can never score below 80,
  while a dataset dominated by CRITICAL findings can reach 0 -- structural
  integrity problems always outweigh optional-enrichment gaps, per the
  BUILD 4 spec's explicit requirement.

`dimension_scores()` applies the *identical* formula, independently, to
the subset of findings tagged with each `QualityDimension` -- a dimension
score is never a weighted share of the overall score, so "what does the
Uniqueness score mean" has one answer regardless of what else is wrong
with the dataset.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .dimension import QualityDimension
from .finding import DataQualityFinding
from .severity import Severity

SEVERITY_WEIGHT: dict[Severity, float] = {
    Severity.INFO: 0.0,
    Severity.WARNING: 3.0,
    Severity.ERROR: 8.0,
    Severity.CRITICAL: 20.0,
}

SEVERITY_CAP: dict[Severity, float] = {
    Severity.WARNING: 20.0,
    Severity.ERROR: 45.0,
    Severity.CRITICAL: 70.0,
}

_SCORED_TIERS = (Severity.WARNING, Severity.ERROR, Severity.CRITICAL)


@dataclass(frozen=True)
class ScoreBreakdown:
    score: float
    raw_penalty_by_severity: dict[Severity, float] = field(default_factory=dict)
    capped_penalty_by_severity: dict[Severity, float] = field(default_factory=dict)


def _finding_penalty(finding: DataQualityFinding) -> float:
    pct = finding.affected_percentage if finding.affected_percentage is not None else 100.0
    pct = max(0.0, min(100.0, pct))
    return SEVERITY_WEIGHT[finding.severity] * (pct / 100.0)


def compute_score(findings: "list[DataQualityFinding] | tuple[DataQualityFinding, ...]") -> ScoreBreakdown:
    """Deterministic score over exactly the findings passed in -- callers
    control scope (all findings for the overall score, one dimension's
    findings for a dimension score)."""
    raw: dict[Severity, float] = {tier: 0.0 for tier in _SCORED_TIERS}
    for f in findings:
        if f.severity not in raw:
            continue  # INFO: weight 0, intentionally excluded from the penalty ledger
        raw[f.severity] += _finding_penalty(f)
    capped = {tier: min(raw[tier], SEVERITY_CAP[tier]) for tier in _SCORED_TIERS}
    total_penalty = sum(capped.values())
    score = round(max(0.0, min(100.0, 100.0 - total_penalty)), 2)
    return ScoreBreakdown(score=score, raw_penalty_by_severity=raw, capped_penalty_by_severity=capped)


def dimension_scores(
    findings: "list[DataQualityFinding] | tuple[DataQualityFinding, ...]",
) -> dict[QualityDimension, float]:
    return {
        dim: compute_score([f for f in findings if f.dimension is dim]).score for dim in QualityDimension
    }
