"""Tests for BUILD 4 -- Data Quality & Validation Engine.

Numbered test groups below correspond to the BUILD 4 spec's minimum test
list (PART 3/3). Item 34 ("complete regression suite for BUILDS 0-3") is
not a test function here -- it's satisfied by running the full suite
(`test_smoke.py`, `test_generate_demo_data.py`, `test_crdm_models.py`,
`test_ingestion.py`, and this file) together.
"""

from __future__ import annotations

import csv
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from revops_core.ingestion import CSVIngestor
from revops_core.models import Deal, DatasetMetadata, DealStatus, RevenueDataset
from revops_core.validation import (
    ALL_RULES,
    AnalysisFamily,
    ReadinessStatus,
    RULES_BY_ID,
    Severity,
    QualityDimension,
    build_field_coverage,
    compute_score,
    dimension_scores,
    resolve_reference_date,
    validate_ingestion_result,
    validate_revenue_dataset,
)
from revops_core.validation.finding import DataQualityFinding

REPO_ROOT = Path(__file__).resolve().parents[1]
DATASETS_DIR = REPO_ROOT / "examples" / "datasets"

P0_DEFAULTS = dict(
    stage="Qualification",
    amount=Decimal("10000"),
    status=DealStatus.OPEN,
    created_at=date(2026, 1, 1),
    expected_close_date=date(2026, 3, 1),
)


def _deal(deal_id: str, **overrides) -> Deal:
    kwargs = {**P0_DEFAULTS, "deal_id": deal_id, **overrides}
    return Deal(**kwargs)


def _dataset(deals: list[Deal], *, reference_date: date | None = None) -> RevenueDataset:
    metadata = DatasetMetadata(dataset_id="test", reference_date=reference_date, record_count=len(deals))
    return RevenueDataset(deals=deals, metadata=metadata)


def _write_csv(path: Path, headers: list[str], rows: list[dict[str, str]]) -> Path:
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=headers)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return path


def _finding(report, rule_id: str) -> DataQualityFinding | None:
    return next((f for f in report.findings if f.rule_id == rule_id), None)


# ---------------------------------------------------------------------
# 1. Duplicate deal IDs (DQ001)
# ---------------------------------------------------------------------


def test_dq001_duplicate_deal_id_is_flagged():
    deals = [_deal("NC-1"), _deal("NC-1"), _deal("NC-2")]
    report = validate_revenue_dataset(_dataset(deals))
    finding = _finding(report, "DQ001")
    assert finding is not None
    assert finding.affected_count == 2
    assert finding.dimension is QualityDimension.UNIQUENESS
    assert "NC-1" in finding.evidence["duplicate_deal_ids"]


def test_dq001_absent_when_all_ids_unique():
    deals = [_deal("NC-1"), _deal("NC-2"), _deal("NC-3")]
    report = validate_revenue_dataset(_dataset(deals))
    assert _finding(report, "DQ001") is None


# ---------------------------------------------------------------------
# 2. Invalid expected close date (DQ002)
# ---------------------------------------------------------------------


def test_dq002_expected_close_before_created_is_flagged():
    deals = [
        _deal("NC-1", created_at=date(2026, 3, 1), expected_close_date=date(2026, 1, 1)),
        _deal("NC-2"),
    ]
    report = validate_revenue_dataset(_dataset(deals))
    finding = _finding(report, "DQ002")
    assert finding is not None
    assert finding.affected_count == 1
    assert finding.sample_deal_ids == ("NC-1",)
    assert finding.dimension is QualityDimension.CONSISTENCY


# ---------------------------------------------------------------------
# 3. closed_at before created_at (DQ003)
# ---------------------------------------------------------------------


def test_dq003_closed_before_created_is_flagged():
    deals = [
        _deal(
            "NC-1",
            status=DealStatus.WON,
            created_at=date(2026, 3, 1),
            closed_at=date(2026, 1, 1),
        ),
        _deal("NC-2", status=DealStatus.WON, closed_at=date(2026, 3, 15)),
    ]
    report = validate_revenue_dataset(_dataset(deals))
    finding = _finding(report, "DQ003")
    assert finding is not None
    assert finding.affected_count == 1
    assert finding.sample_deal_ids == ("NC-1",)


# ---------------------------------------------------------------------
# 4/5/6/7. Missing P1 field rates (DQ005-DQ008)
# ---------------------------------------------------------------------


@pytest.mark.parametrize("field,rule_id", [("source", "DQ005"), ("owner", "DQ006"), ("last_activity_at", "DQ007"), ("stage_entered_at", "DQ008")])
def test_missing_p1_field_rate_is_reported(field, rule_id):
    deals = [_deal(f"NC-{i}", **{field: None}) for i in range(4)] + [
        _deal(f"NC-{i}", **{field: "Ana" if field == "owner" else "Organic" if field == "source" else date(2026, 1, 15)})
        for i in range(4, 6)
    ]
    report = validate_revenue_dataset(_dataset(deals))
    finding = _finding(report, rule_id)
    assert finding is not None
    assert finding.affected_count == 4
    assert finding.field == field
    assert finding.dimension is QualityDimension.COMPLETENESS


def test_missing_p1_field_absent_when_fully_populated():
    deals = [_deal(f"NC-{i}", source="Organic") for i in range(5)]
    report = validate_revenue_dataset(_dataset(deals))
    assert _finding(report, "DQ005") is None


# ---------------------------------------------------------------------
# 8. Closed status without closed_at (DQ011)
# ---------------------------------------------------------------------


def test_dq011_closed_status_without_closed_at_is_flagged():
    deals = [
        _deal("NC-1", status=DealStatus.WON, closed_at=None),
        _deal("NC-2", status=DealStatus.LOST, closed_at=date(2026, 2, 1)),
    ]
    report = validate_revenue_dataset(_dataset(deals))
    finding = _finding(report, "DQ011")
    assert finding is not None
    assert finding.affected_count == 1
    assert finding.evidence["closed_population"] == 2


# ---------------------------------------------------------------------
# 9. Open deal with closed_at (DQ012)
# ---------------------------------------------------------------------


def test_dq012_open_deal_with_closed_at_is_flagged():
    deals = [
        _deal("NC-1", status=DealStatus.OPEN, closed_at=date(2026, 2, 1)),
        _deal("NC-2", status=DealStatus.OPEN, closed_at=None),
    ]
    report = validate_revenue_dataset(_dataset(deals))
    finding = _finding(report, "DQ012")
    assert finding is not None
    assert finding.affected_count == 1


# ---------------------------------------------------------------------
# 10. Future activity (DQ013)
# ---------------------------------------------------------------------


def test_dq013_future_last_activity_is_flagged():
    ref = date(2026, 6, 1)
    deals = [
        _deal("NC-1", last_activity_at=date(2026, 7, 1)),
        _deal("NC-2", last_activity_at=date(2026, 5, 1)),
    ]
    report = validate_revenue_dataset(_dataset(deals, reference_date=ref))
    finding = _finding(report, "DQ013")
    assert finding is not None
    assert finding.affected_count == 1
    assert report.reference_date == ref
    assert report.reference_date_inferred is False


# ---------------------------------------------------------------------
# 11. Future created date (DQ014)
# ---------------------------------------------------------------------


def test_dq014_future_created_at_is_flagged():
    ref = date(2026, 6, 1)
    deals = [
        _deal("NC-1", created_at=date(2026, 7, 1), expected_close_date=date(2026, 8, 1)),
        _deal("NC-2", created_at=date(2026, 5, 1)),
    ]
    report = validate_revenue_dataset(_dataset(deals, reference_date=ref))
    finding = _finding(report, "DQ014")
    assert finding is not None
    assert finding.affected_count == 1


def test_reference_date_inferred_when_metadata_absent():
    deals = [_deal("NC-1", last_activity_at=date(2026, 4, 1)), _deal("NC-2", last_activity_at=date(2026, 5, 1))]
    dataset = _dataset(deals)
    resolved, inferred = resolve_reference_date(dataset)
    assert inferred is True
    assert resolved == date(2026, 5, 1)  # latest observed backward-looking date, never expected_close_date


# ---------------------------------------------------------------------
# 12. Identifier uniqueness (DQ016)
# ---------------------------------------------------------------------


def test_dq016_low_identifier_uniqueness_scales_with_duplicate_fraction():
    deals = [_deal("NC-DUP")] * 3 + [_deal(f"NC-{i}") for i in range(7)]
    report = validate_revenue_dataset(_dataset(deals))
    finding = _finding(report, "DQ016")
    assert finding is not None
    assert finding.evidence["unique_count"] == 8
    assert finding.evidence["total_count"] == 10
    assert finding.severity in (Severity.WARNING, Severity.ERROR)


# ---------------------------------------------------------------------
# 13. Structural upstream validation boundaries: negative amount / probability
# ---------------------------------------------------------------------


def test_dq009_negative_amount_is_a_build4_finding_not_a_structural_rejection():
    """`Deal.amount` has no non-negativity constraint (BUILD 2, deliberate)
    -- a negative amount is fully constructible and must be caught here."""
    deal = _deal("NC-1", amount=Decimal("-500"))
    assert deal.amount == Decimal("-500")  # constructible: not a CRDM structural error
    others = [_deal(f"NC-{i}") for i in range(2, 21)]  # keep prevalence low enough to stay at ERROR, not CRITICAL
    report = validate_revenue_dataset(_dataset([deal, *others]))
    finding = _finding(report, "DQ009")
    assert finding is not None
    assert finding.severity is Severity.ERROR
    assert finding.dimension is QualityDimension.VALIDITY


def test_dq010_invalid_probability_cannot_reach_the_dataset(tmp_path):
    """`Deal.probability` DOES carry a structural ge=0/le=1 constraint --
    an out-of-range value fails CRDM validation and the row is rejected
    during ingestion, never reaching `RevenueDataset.deals`. DQ010 exists
    to surface that upstream rejection, not to re-check an impossible
    post-condition."""
    headers = ["deal_id", "stage", "amount", "status", "created_at", "expected_close_date", "probability"]
    _write_csv(
        tmp_path / "bad_probability.csv",
        headers,
        [
            {
                "deal_id": "NC-1",
                "stage": "Qualification",
                "amount": "1000",
                "status": "OPEN",
                "created_at": "2026-01-01",
                "expected_close_date": "2026-02-01",
                "probability": "-0.2",  # no value in the column exceeds 1 -> detected as fraction scale; still out of range
            },
            {
                "deal_id": "NC-2",
                "stage": "Qualification",
                "amount": "2000",
                "status": "OPEN",
                "created_at": "2026-01-05",
                "expected_close_date": "2026-02-05",
                "probability": "0.5",
            },
        ],
    )
    result = CSVIngestor().ingest(tmp_path / "bad_probability.csv")
    assert result.rejected_row_count == 1
    assert all(d.deal_id != "NC-1" for d in result.dataset.deals)  # structurally impossible to keep it
    report = validate_ingestion_result(result)
    finding = _finding(report, "DQ010")
    assert finding is not None
    assert finding.severity is Severity.INFO  # never affects score -- it's upstream, not a BUILD 4 defect
    assert finding.affected_count == 1


# ---------------------------------------------------------------------
# DQ004 -- missing P0 field, observable only at the ingestion boundary
# ---------------------------------------------------------------------


def test_dq004_missing_p0_field_is_observed_via_ingestion_result_not_the_dataset(tmp_path):
    headers = ["deal_id", "stage", "amount", "status", "created_at", "expected_close_date"]
    _write_csv(
        tmp_path / "blank_deal_id.csv",
        headers,
        [
            {"deal_id": "", "stage": "Qualification", "amount": "1000", "status": "OPEN", "created_at": "2026-01-01", "expected_close_date": "2026-02-01"},
            {"deal_id": "NC-2", "stage": "Qualification", "amount": "2000", "status": "OPEN", "created_at": "2026-01-05", "expected_close_date": "2026-02-05"},
        ],
    )
    result = CSVIngestor().ingest(tmp_path / "blank_deal_id.csv")
    assert result.rejected_row_count == 1
    report_without_context = validate_revenue_dataset(result.dataset)
    assert _finding(report_without_context, "DQ004") is None  # invisible without ingestion context
    report = validate_ingestion_result(result)
    finding = _finding(report, "DQ004")
    assert finding is not None
    assert finding.affected_count == 1
    assert "deal_id" in finding.evidence["by_field"]


def test_dq004_does_not_fire_for_a_p2_field_structural_rejection(tmp_path):
    """A negative activity_count (P2) rejects the row via CRDM validation
    too, but must not be miscounted as a P0/DQ004 issue."""
    headers = ["deal_id", "stage", "amount", "status", "created_at", "expected_close_date", "activity_count"]
    _write_csv(
        tmp_path / "negative_count.csv",
        headers,
        [{"deal_id": "NC-1", "stage": "Qualification", "amount": "1000", "status": "OPEN", "created_at": "2026-01-01", "expected_close_date": "2026-02-01", "activity_count": "-1"}],
    )
    result = CSVIngestor().ingest(tmp_path / "negative_count.csv")
    assert result.rejected_row_count == 1
    report = validate_ingestion_result_or_empty(result)
    assert _finding(report, "DQ004") is None


def validate_ingestion_result_or_empty(result):
    # rejected_row_count==1 but accepted_row_count==0 here still yields an
    # (empty) dataset -- validate_ingestion_result only refuses a *dataset-level* failure.
    return validate_ingestion_result(result)


# ---------------------------------------------------------------------
# 14/15. Field coverage: mapped vs populated
# ---------------------------------------------------------------------


def test_field_coverage_reports_population_rate_on_a_bare_dataset():
    deals = [_deal("NC-1", owner="Ana"), _deal("NC-2", owner=None)]
    coverage = build_field_coverage(deals)
    owner = coverage.by_field()["owner"]
    assert owner.populated_count == 1
    assert owner.population_rate == 50.0
    assert owner.mapped is None  # unknown without a MappingCoverageReport -- never guessed


def test_field_coverage_distinguishes_mapped_from_populated(tmp_path):
    """A field can be mapped (a column existed) yet mostly unpopulated --
    the two facts must not collapse into one number."""
    headers = ["deal_id", "stage", "amount", "status", "created_at", "expected_close_date", "owner"]
    rows = [
        {"deal_id": f"NC-{i}", "stage": "Qualification", "amount": "1000", "status": "OPEN", "created_at": "2026-01-01", "expected_close_date": "2026-02-01", "owner": "" if i > 0 else "Ana"}
        for i in range(5)
    ]
    _write_csv(tmp_path / "sparse_owner.csv", headers, rows)
    result = CSVIngestor().ingest(tmp_path / "sparse_owner.csv")
    report = validate_ingestion_result(result)
    owner = report.field_coverage.by_field()["owner"]
    assert owner.mapped is True  # BUILD 3 found a column for it
    assert owner.population_rate == 20.0  # but only 1 of 5 rows actually has a value
    segment = report.field_coverage.by_field()["segment"]
    assert segment.mapped is False  # no column at all
    assert segment.population_rate == 0.0


# ---------------------------------------------------------------------
# 16/17. Deterministic overall + dimension scores
# ---------------------------------------------------------------------


def test_overall_score_is_deterministic_across_repeated_runs():
    deals = [_deal(f"NC-{i}") for i in range(20)] + [_deal("NC-DUP")] * 2
    dataset = _dataset(deals)
    scores = {validate_revenue_dataset(dataset).overall_score for _ in range(5)}
    assert len(scores) == 1


def test_dimension_scores_are_deterministic_and_isolated_to_their_own_findings():
    deals = [_deal(f"NC-{i}", source=None) for i in range(3)] + [_deal(f"NC-{i}", source="Organic") for i in range(3, 10)]
    report = validate_revenue_dataset(_dataset(deals))
    assert report.dimension_scores[QualityDimension.UNIQUENESS] == 100.0
    assert report.dimension_scores[QualityDimension.COMPLETENESS] < 100.0
    # Re-running produces byte-identical dimension scores.
    report2 = validate_revenue_dataset(_dataset(deals))
    assert report.dimension_scores == report2.dimension_scores


# ---------------------------------------------------------------------
# 18. Severity/prevalence penalties
# ---------------------------------------------------------------------


def test_score_penalty_scales_with_prevalence_not_flat_per_finding():
    """A single duplicate pair in a large dataset must not collapse the
    score -- the BUILD 4 spec's explicit "avoid catastrophic collapse"
    requirement."""
    small_finding = DataQualityFinding(
        id="DQ001", rule_id="DQ001", dimension=QualityDimension.UNIQUENESS, severity=Severity.CRITICAL,
        field="deal_id", message="x", affected_count=2, affected_percentage=0.2,
    )
    large_finding = DataQualityFinding(
        id="DQ001", rule_id="DQ001", dimension=QualityDimension.UNIQUENESS, severity=Severity.CRITICAL,
        field="deal_id", message="x", affected_count=200, affected_percentage=90.0,
    )
    small_score = compute_score([small_finding]).score
    large_score = compute_score([large_finding]).score
    assert small_score > 99.0  # negligible prevalence -> negligible penalty
    assert large_score < small_score


def test_severity_ordering_determines_maximum_possible_penalty():
    warning_only = compute_score(
        [DataQualityFinding(id="x", rule_id="x", dimension=QualityDimension.VALIDITY, severity=Severity.WARNING, field=None, message="x", affected_count=1, affected_percentage=100.0)]
    ).score
    critical_only = compute_score(
        [DataQualityFinding(id="x", rule_id="x", dimension=QualityDimension.VALIDITY, severity=Severity.CRITICAL, field=None, message="x", affected_count=1, affected_percentage=100.0)]
    ).score
    assert warning_only >= 80.0  # WARNING tier is capped at 20 penalty
    assert critical_only < warning_only


def test_info_findings_never_affect_score():
    info_only = compute_score(
        [DataQualityFinding(id="x", rule_id="x", dimension=QualityDimension.VALIDITY, severity=Severity.INFO, field=None, message="x", affected_count=1000, affected_percentage=100.0)]
    ).score
    assert info_only == 100.0


# ---------------------------------------------------------------------
# 19. Clean dataset scores materially higher than poor dataset
# ---------------------------------------------------------------------


def test_healthy_dataset_scores_materially_higher_than_poor_data_dataset():
    healthy = validate_ingestion_result(CSVIngestor().ingest(DATASETS_DIR / "demo-b2b-healthy.csv"))
    poor = validate_ingestion_result(CSVIngestor().ingest(DATASETS_DIR / "demo-b2b-poor-data.csv"))
    assert healthy.overall_score == 100.0
    assert poor.overall_score < healthy.overall_score - 5


# ---------------------------------------------------------------------
# 20-27. Analysis readiness, one per family
# ---------------------------------------------------------------------


def test_readiness_pipeline_value_good_on_clean_data():
    report = validate_revenue_dataset(_dataset([_deal(f"NC-{i}") for i in range(10)]))
    r = report.readiness_for(AnalysisFamily.PIPELINE_VALUE)
    assert r.status is ReadinessStatus.GOOD
    assert set(r.required_fields) == {"amount", "status"}


def test_readiness_win_rate_limited_when_closed_deals_lack_closed_at():
    deals = [_deal(f"NC-{i}", status=DealStatus.WON, closed_at=None) for i in range(6)] + [
        _deal(f"NC-c{i}", status=DealStatus.WON, closed_at=date(2026, 2, 1)) for i in range(4)
    ]
    report = validate_revenue_dataset(_dataset(deals))
    r = report.readiness_for(AnalysisFamily.WIN_RATE)
    assert r.status is not ReadinessStatus.GOOD
    assert "DQ011" in r.relevant_quality_blockers


def test_readiness_sales_cycle_insufficient_with_no_closed_deals():
    report = validate_revenue_dataset(_dataset([_deal(f"NC-{i}") for i in range(5)]))  # all OPEN
    r = report.readiness_for(AnalysisFamily.SALES_CYCLE)
    assert r.status is ReadinessStatus.INSUFFICIENT
    assert "closed" in r.reason


def test_readiness_stage_aging_limited_by_missing_stage_entered_at():
    deals = [_deal(f"NC-{i}", stage_entered_at=None) for i in range(8)] + [_deal(f"NC-{i}", stage_entered_at=date(2026, 1, 10)) for i in range(8, 10)]
    report = validate_revenue_dataset(_dataset(deals))
    r = report.readiness_for(AnalysisFamily.STAGE_AGING)
    assert r.status in (ReadinessStatus.LIMITED, ReadinessStatus.INSUFFICIENT)


def test_readiness_activity_staleness_good_when_populated():
    deals = [_deal(f"NC-{i}", last_activity_at=date(2026, 5, 1)) for i in range(10)]
    report = validate_revenue_dataset(_dataset(deals))
    r = report.readiness_for(AnalysisFamily.ACTIVITY_STALENESS)
    assert r.status is ReadinessStatus.GOOD


def test_readiness_source_performance_insufficient_when_source_never_mapped():
    deals = [_deal(f"NC-{i}") for i in range(5)]  # source always None (never set)
    report = validate_revenue_dataset(_dataset(deals))
    r = report.readiness_for(AnalysisFamily.SOURCE_PERFORMANCE)
    assert r.status is ReadinessStatus.INSUFFICIENT


def test_readiness_owner_performance_insufficient_when_owner_never_mapped():
    deals = [_deal(f"NC-{i}") for i in range(5)]
    report = validate_revenue_dataset(_dataset(deals))
    r = report.readiness_for(AnalysisFamily.OWNER_PERFORMANCE)
    assert r.status is ReadinessStatus.INSUFFICIENT


def test_readiness_forecasting_requires_more_than_pipeline_value():
    """FORECASTING must not be easier to satisfy than PIPELINE_VALUE."""
    deals = [_deal(f"NC-{i}") for i in range(10)]  # probability/stage_entered_at never populated
    report = validate_revenue_dataset(_dataset(deals))
    pipeline = report.readiness_for(AnalysisFamily.PIPELINE_VALUE)
    forecasting = report.readiness_for(AnalysisFamily.FORECASTING)
    assert pipeline.status is ReadinessStatus.GOOD
    assert forecasting.status is not ReadinessStatus.GOOD


# ---------------------------------------------------------------------
# 28. Missing source affects SOURCE_PERFORMANCE but not PIPELINE_VALUE
# ---------------------------------------------------------------------


def test_missing_source_limits_source_performance_but_not_pipeline_value():
    deals = [_deal(f"NC-{i}", source=None) for i in range(10)]
    report = validate_revenue_dataset(_dataset(deals))
    assert report.readiness_for(AnalysisFamily.PIPELINE_VALUE).status is ReadinessStatus.GOOD
    assert report.readiness_for(AnalysisFamily.SOURCE_PERFORMANCE).status is not ReadinessStatus.GOOD


# ---------------------------------------------------------------------
# 29. Missing stage_entered_at affects STAGE_AGING (and only it)
# ---------------------------------------------------------------------


def test_missing_stage_entered_at_affects_stage_aging_only():
    deals = [_deal(f"NC-{i}", stage_entered_at=None) for i in range(10)]
    report = validate_revenue_dataset(_dataset(deals))
    assert report.readiness_for(AnalysisFamily.STAGE_AGING).status is not ReadinessStatus.GOOD
    assert report.readiness_for(AnalysisFamily.PIPELINE_VALUE).status is ReadinessStatus.GOOD
    assert report.readiness_for(AnalysisFamily.WIN_RATE).status is ReadinessStatus.GOOD


# ---------------------------------------------------------------------
# 30. Poor-data dataset produces LIMITED/INSUFFICIENT results
# ---------------------------------------------------------------------


def test_poor_data_dataset_produces_limited_or_insufficient_readiness():
    report = validate_ingestion_result(CSVIngestor().ingest(DATASETS_DIR / "demo-b2b-poor-data.csv"))
    degraded = {r.analysis for r in report.analysis_readiness if r.status is not ReadinessStatus.GOOD}
    assert AnalysisFamily.SOURCE_PERFORMANCE in degraded
    assert AnalysisFamily.STAGE_AGING in degraded
    assert AnalysisFamily.ACTIVITY_STALENESS in degraded


# ---------------------------------------------------------------------
# 31. Healthy dataset: no fabricated critical/error findings
# ---------------------------------------------------------------------


def test_healthy_dataset_has_no_error_or_critical_findings():
    report = validate_ingestion_result(CSVIngestor().ingest(DATASETS_DIR / "demo-b2b-healthy.csv"))
    assert not report.findings_by_severity(Severity.ERROR)
    assert not report.findings_by_severity(Severity.CRITICAL)
    assert all(r.status is ReadinessStatus.GOOD for r in report.analysis_readiness)


# ---------------------------------------------------------------------
# 32. Problematic dataset exposes planted DATA QUALITY defects
# ---------------------------------------------------------------------


def test_problematic_dataset_exposes_planted_data_quality_defects():
    report = validate_ingestion_result(CSVIngestor().ingest(DATASETS_DIR / "demo-b2b-problematic.csv"))
    dq001 = _finding(report, "DQ001")
    dq002 = _finding(report, "DQ002")
    assert dq001 is not None and dq001.affected_count == 6  # 3 planted duplicate ids -> 6 records
    assert dq002 is not None and dq002.affected_count == 4  # 4 planted invalid dates


# ---------------------------------------------------------------------
# 33. Problematic business anomalies are NOT mislabeled as DQ findings
# ---------------------------------------------------------------------


def test_problematic_business_anomalies_are_not_reported_as_dq_findings():
    """Proposal bottleneck, owner bottleneck, pipeline concentration,
    stale deals, sales-cycle deterioration, and win-rate deterioration are
    BUILD 1 *business* anomalies -- BUILD 4 has no rule for any of them."""
    report = validate_ingestion_result(CSVIngestor().ingest(DATASETS_DIR / "demo-b2b-problematic.csv"))
    rule_ids = {f.rule_id for f in report.findings}
    assert rule_ids <= set(RULES_BY_ID)
    business_vocabulary = {"bottleneck", "concentration", "win rate", "win_rate", "cycle deterioration", "outbound"}
    for finding in report.findings:
        lowered = finding.message.lower()
        assert not any(term in lowered for term in business_vocabulary)


# ---------------------------------------------------------------------
# Rule registry contract (supports design-review item G: adding a rule
# never touches the engine)
# ---------------------------------------------------------------------


def test_every_rule_id_is_unique_and_matches_its_own_dq_number():
    ids = [rule.rule_id for rule in ALL_RULES]
    assert len(ids) == len(set(ids))
    assert set(ids) == {f"DQ{i:03d}" for i in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16)}


# ---------------------------------------------------------------------
# DQ015 -- dataset (not deal) freshness
# ---------------------------------------------------------------------


def test_dq015_not_evaluable_without_freshness_metadata():
    report = validate_revenue_dataset(_dataset([_deal("NC-1")], reference_date=date(2026, 6, 1)))
    finding = _finding(report, "DQ015")
    assert finding is not None
    assert finding.severity is Severity.INFO
    assert finding.affected_count == 0


def test_dq015_flags_a_stale_dataset_export():
    metadata = DatasetMetadata(
        dataset_id="test", reference_date=date(2026, 6, 1), loaded_at=datetime(2026, 2, 1), record_count=1
    )
    dataset = RevenueDataset(deals=[_deal("NC-1")], metadata=metadata)
    report = validate_revenue_dataset(dataset)
    finding = _finding(report, "DQ015")
    assert finding is not None
    assert finding.severity is Severity.ERROR
    assert finding.evidence["age_days"] == 120


# ---------------------------------------------------------------------
# validate_ingestion_result refuses a dataset-level ingestion failure
# ---------------------------------------------------------------------


def test_validate_ingestion_result_raises_on_dataset_level_failure(tmp_path):
    headers = ["deal_id", "stage", "status", "created_at", "expected_close_date"]  # no amount column
    _write_csv(tmp_path / "no_amount.csv", headers, [{"deal_id": "NC-1", "stage": "Qualification", "status": "OPEN", "created_at": "2026-01-01", "expected_close_date": "2026-02-01"}])
    result = CSVIngestor().ingest(tmp_path / "no_amount.csv")
    assert result.dataset is None
    with pytest.raises(ValueError):
        validate_ingestion_result(result)
