"""Analysis readiness: can a specific future analysis be trusted on this
dataset, right now?

This is the second question BUILD 4 must answer (the first is "what's
wrong with the data" -- `finding.py`/`rules/`). Readiness is deliberately
**analysis-specific**: the same dataset can be GOOD for PIPELINE_VALUE and
INSUFFICIENT for SOURCE_PERFORMANCE, because the two analyses depend on
different fields and are undermined by different defects. See
docs/data-quality/README.md#analysis-readiness for the full rationale and
worked examples.

No business conclusion is produced here (no win rates, no bottlenecks) --
only whether the *data* supports computing one later.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable, Optional

from revops_core.models import Deal, DealStatus

from .coverage import FieldCoverageReport
from .finding import DataQualityFinding
from .severity import Severity


class ReadinessStatus(str, Enum):
    GOOD = "GOOD"
    LIMITED = "LIMITED"
    INSUFFICIENT = "INSUFFICIENT"


class AnalysisFamily(str, Enum):
    PIPELINE_VALUE = "PIPELINE_VALUE"
    WIN_RATE = "WIN_RATE"
    SALES_CYCLE = "SALES_CYCLE"
    STAGE_AGING = "STAGE_AGING"
    ACTIVITY_STALENESS = "ACTIVITY_STALENESS"
    SOURCE_PERFORMANCE = "SOURCE_PERFORMANCE"
    OWNER_PERFORMANCE = "OWNER_PERFORMANCE"
    FORECASTING = "FORECASTING"


@dataclass(frozen=True)
class AnalysisReadiness:
    analysis: AnalysisFamily
    status: ReadinessStatus
    required_fields: tuple[str, ...]
    available_fields: tuple[str, ...]
    missing_fields: tuple[str, ...]
    relevant_quality_blockers: tuple[str, ...]
    """`rule_id`s of non-INFO findings relevant to this analysis that are
    currently present (whether or not they alone changed the status)."""
    reason: str
    coverage_ratio: Optional[float]
    """Deterministic population-rate average over this analysis's
    required+important fields (scoped per field, see `_FIELD_SCOPE`) --
    in [0, 1]. This is a coverage proxy, NOT a statistical confidence
    interval; nothing here is calculated from a distribution or a
    sample size."""


_ALL: Callable[[Deal], bool] = lambda d: True
_CLOSED: Callable[[Deal], bool] = lambda d: d.status in (DealStatus.WON, DealStatus.LOST)
_OPEN: Callable[[Deal], bool] = lambda d: d.status is DealStatus.OPEN


@dataclass(frozen=True)
class _FieldRequirement:
    field: str
    scope: Callable[[Deal], bool] = _ALL
    scope_label: str = "all deals"


@dataclass(frozen=True)
class _FamilySpec:
    required: tuple[_FieldRequirement, ...]
    important: tuple[_FieldRequirement, ...]
    relevant_rule_ids: tuple[str, ...]


INSUFFICIENT_POPULATION_RATE = 0.5
"""A required field populated below this rate makes the analysis
INSUFFICIENT -- most of the records needed simply don't have the value."""

LIMITED_POPULATION_RATE = 0.9
"""A required/important field populated below this rate (but at/above
`INSUFFICIENT_POPULATION_RATE`) makes the analysis LIMITED -- usable, but
materially thinner than the full dataset."""

FAMILY_SPECS: dict[AnalysisFamily, _FamilySpec] = {
    AnalysisFamily.PIPELINE_VALUE: _FamilySpec(
        required=(_FieldRequirement("amount"), _FieldRequirement("status")),
        important=(),
        relevant_rule_ids=("DQ009", "DQ001", "DQ016"),
    ),
    AnalysisFamily.WIN_RATE: _FamilySpec(
        required=(_FieldRequirement("status"),),
        important=(_FieldRequirement("closed_at", _CLOSED, "closed (WON/LOST) deals"),),
        relevant_rule_ids=("DQ011", "DQ012", "DQ001", "DQ016"),
    ),
    AnalysisFamily.SALES_CYCLE: _FamilySpec(
        required=(
            _FieldRequirement("created_at", _CLOSED, "closed (WON/LOST) deals"),
            _FieldRequirement("closed_at", _CLOSED, "closed (WON/LOST) deals"),
        ),
        important=(),
        relevant_rule_ids=("DQ003", "DQ011", "DQ001", "DQ016"),
    ),
    AnalysisFamily.STAGE_AGING: _FamilySpec(
        required=(_FieldRequirement("stage_entered_at", _OPEN, "OPEN deals"),),
        important=(),
        relevant_rule_ids=("DQ008",),
    ),
    AnalysisFamily.ACTIVITY_STALENESS: _FamilySpec(
        required=(_FieldRequirement("last_activity_at", _OPEN, "OPEN deals"),),
        important=(),
        relevant_rule_ids=("DQ007", "DQ013"),
    ),
    AnalysisFamily.SOURCE_PERFORMANCE: _FamilySpec(
        required=(_FieldRequirement("source"),),
        important=(),
        relevant_rule_ids=("DQ005",),
    ),
    AnalysisFamily.OWNER_PERFORMANCE: _FamilySpec(
        required=(_FieldRequirement("owner"),),
        important=(),
        relevant_rule_ids=("DQ006",),
    ),
    AnalysisFamily.FORECASTING: _FamilySpec(
        # Deliberately broader than PIPELINE_VALUE: forecasting extrapolates
        # from expected_close_date/probability/stage timing, so it needs
        # those P1/P2 fields on top of the P0 core -- see the BUILD 4 spec's
        # explicit requirement that forecasting demand stronger readiness.
        required=(
            _FieldRequirement("amount"),
            _FieldRequirement("status"),
            _FieldRequirement("stage"),
            _FieldRequirement("expected_close_date"),
        ),
        important=(
            _FieldRequirement("probability"),
            _FieldRequirement("stage_entered_at"),
            _FieldRequirement("closed_at", _CLOSED, "closed (WON/LOST) deals"),
        ),
        relevant_rule_ids=("DQ002", "DQ009", "DQ010", "DQ011", "DQ012", "DQ001", "DQ016"),
    ),
}


def _population_rate(deals: tuple[Deal, ...], req: _FieldRequirement) -> Optional[float]:
    subset = [d for d in deals if req.scope(d)]
    if not subset:
        return None
    populated = sum(1 for d in subset if getattr(d, req.field) is not None)
    return populated / len(subset)


def _is_unmapped(req: _FieldRequirement, coverage: FieldCoverageReport) -> bool:
    population = coverage.by_field().get(req.field)
    return population is not None and population.mapped is False


def assess_family(
    family: AnalysisFamily,
    deals: tuple[Deal, ...],
    findings: "tuple[DataQualityFinding, ...] | list[DataQualityFinding]",
    coverage: FieldCoverageReport,
) -> AnalysisReadiness:
    spec = FAMILY_SPECS[family]
    all_reqs = spec.required + spec.important
    required_field_names = tuple(dict.fromkeys(r.field for r in spec.required))
    all_field_names = tuple(dict.fromkeys(r.field for r in all_reqs))

    relevant_findings = tuple(
        f for f in findings if f.rule_id in spec.relevant_rule_ids and f.severity is not Severity.INFO
    )
    max_relevant_severity = max(
        (f.severity for f in relevant_findings),
        key=lambda s: (Severity.INFO, Severity.WARNING, Severity.ERROR, Severity.CRITICAL).index(s),
        default=None,
    )

    rates: dict[str, Optional[float]] = {}
    for req in all_reqs:
        rates[req.field] = _population_rate(deals, req)

    status = ReadinessStatus.GOOD
    reasons: list[str] = []

    for req in spec.required:
        if _is_unmapped(req, coverage):
            status = ReadinessStatus.INSUFFICIENT
            reasons.append(f"required field '{req.field}' has no source column mapped at all")
            continue
        rate = rates[req.field]
        if rate is None:
            status = ReadinessStatus.INSUFFICIENT
            reasons.append(f"no records among {req.scope_label} to evaluate '{req.field}'")
        elif rate < INSUFFICIENT_POPULATION_RATE:
            status = ReadinessStatus.INSUFFICIENT
            reasons.append(f"'{req.field}' is populated for only {round(rate * 100, 1)}% of {req.scope_label}")
        elif rate < LIMITED_POPULATION_RATE and status is not ReadinessStatus.INSUFFICIENT:
            status = ReadinessStatus.LIMITED
            reasons.append(f"'{req.field}' is populated for only {round(rate * 100, 1)}% of {req.scope_label}")

    if status is not ReadinessStatus.INSUFFICIENT:
        for req in spec.important:
            rate = rates[req.field]
            if rate is not None and rate < LIMITED_POPULATION_RATE:
                status = ReadinessStatus.LIMITED
                reasons.append(f"'{req.field}' is populated for only {round(rate * 100, 1)}% of {req.scope_label}")

    if max_relevant_severity is Severity.CRITICAL:
        status = ReadinessStatus.INSUFFICIENT
        reasons.append("a CRITICAL data-quality finding affects a field this analysis depends on")
    elif max_relevant_severity is Severity.ERROR and status is not ReadinessStatus.INSUFFICIENT:
        status = ReadinessStatus.LIMITED
        reasons.append("an ERROR-level data-quality finding affects a field this analysis depends on")
    elif max_relevant_severity is Severity.WARNING and status is ReadinessStatus.GOOD:
        status = ReadinessStatus.LIMITED
        reasons.append("a WARNING-level data-quality finding affects a field this analysis depends on")

    available_fields = tuple(f for f in all_field_names if (rates.get(f) or 0.0) >= LIMITED_POPULATION_RATE)
    missing_fields = tuple(f for f in all_field_names if f not in available_fields)

    valid_rates = [r for r in rates.values() if r is not None]
    coverage_ratio = round(sum(valid_rates) / len(valid_rates), 4) if valid_rates else None

    reason = "; ".join(reasons) if reasons else "all required fields are well populated and no relevant defects were found"

    return AnalysisReadiness(
        analysis=family,
        status=status,
        required_fields=required_field_names,
        available_fields=available_fields,
        missing_fields=missing_fields,
        relevant_quality_blockers=tuple(dict.fromkeys(f.rule_id for f in relevant_findings)),
        reason=reason,
        coverage_ratio=coverage_ratio,
    )


def assess_all(
    deals: tuple[Deal, ...],
    findings: "tuple[DataQualityFinding, ...] | list[DataQualityFinding]",
    coverage: FieldCoverageReport,
) -> tuple[AnalysisReadiness, ...]:
    return tuple(assess_family(family, deals, findings, coverage) for family in AnalysisFamily)
