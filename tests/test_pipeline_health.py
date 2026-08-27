"""Tests for BUILD 6 -- Deterministic Pipeline Health Score.

Numbered test groups below correspond to the BUILD 6 spec's minimum test
list (PART 3/3, items 1-28). Item 29 ("full regression BUILDS 0-5") is not
a test function here -- it's satisfied by running the full suite
(`test_smoke.py`, `test_generate_demo_data.py`, `test_crdm_models.py`,
`test_ingestion.py`, `test_data_quality.py`, `test_metrics.py`, and this
file) together.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from revops_core.ingestion import CSVIngestor
from revops_core.metrics import calculate_metrics
from revops_core.models import Deal, DatasetMetadata, DealStatus, RevenueDataset
from revops_core.validation import validate_ingestion_result
from revops_core.scoring import (
    BaselineType,
    ConfidenceClassification,
    DimensionStatus,
    HealthClassification,
    HealthDimension,
    MIN_SCORE_COVERAGE,
    ORIGINAL_WEIGHTS,
    PipelineHealthStatus,
    SCORING_METHODOLOGY_VERSION,
    TREND_WINDOW_DAYS,
    calculate_pipeline_health,
    classify_confidence,
    classify_health,
    compute_overall_confidence,
    dimension_confidence,
    redistribute_weights,
    sample_size_factor,
    score_coverage,
)
from scripts.generate_demo_data import config as demo_config

REPO_ROOT_DATASETS = "examples/datasets"
REF = demo_config.ANALYSIS_DATE

P0_DEFAULTS = dict(
    stage="Qualification",
    amount=Decimal("80000"),
    status=DealStatus.OPEN,
    created_at=date(2026, 1, 1),
    expected_close_date=date(2026, 8, 1),
)


def _deal(deal_id: str, **overrides) -> Deal:
    kwargs = {**P0_DEFAULTS, "deal_id": deal_id, **overrides}
    return Deal(**kwargs)


def _dataset(deals: list[Deal], *, reference_date: date | None = REF) -> RevenueDataset:
    metadata = DatasetMetadata(dataset_id="test", reference_date=reference_date, record_count=len(deals))
    return RevenueDataset(deals=deals, metadata=metadata)


def _health(dataset: RevenueDataset, *, reference_date=REF, quality_report=None, pipeline_target=None):
    mr = calculate_metrics(dataset, quality_report=quality_report, reference_date=reference_date)
    return calculate_pipeline_health(
        dataset, mr, quality_report=quality_report, reference_date=reference_date, pipeline_target=pipeline_target
    )


def _demo(filename: str):
    result = CSVIngestor().ingest(f"{REPO_ROOT_DATASETS}/{filename}")
    dq = validate_ingestion_result(result)
    mr = calculate_metrics(result.dataset, quality_report=dq, reference_date=REF)
    health = calculate_pipeline_health(result.dataset, mr, quality_report=dq, reference_date=REF)
    return result, dq, mr, health


def _by_dim(health, dimension: HealthDimension):
    return next(d for d in health.dimensions if d.dimension == dimension.value)


# ---------------------------------------------------------------------
# 1. Health classification boundaries
# ---------------------------------------------------------------------


def test_health_classification_boundaries():
    assert classify_health(100.0) is HealthClassification.STRONG
    assert classify_health(85.0) is HealthClassification.STRONG
    assert classify_health(84.99) is HealthClassification.HEALTHY
    assert classify_health(70.0) is HealthClassification.HEALTHY
    assert classify_health(69.99) is HealthClassification.ATTENTION
    assert classify_health(50.0) is HealthClassification.ATTENTION
    assert classify_health(49.99) is HealthClassification.HIGH_RISK
    assert classify_health(30.0) is HealthClassification.HIGH_RISK
    assert classify_health(29.99) is HealthClassification.CRITICAL
    assert classify_health(0.0) is HealthClassification.CRITICAL


# ---------------------------------------------------------------------
# 2. Dimension weights total 100
# ---------------------------------------------------------------------


def test_dimension_weights_total_100():
    assert sum(ORIGINAL_WEIGHTS.values()) == Decimal("1.00")
    assert set(ORIGINAL_WEIGHTS) == set(HealthDimension)


# ---------------------------------------------------------------------
# 3. Dimension score bounds 0-100
# ---------------------------------------------------------------------


@pytest.mark.parametrize("filename", ["demo-b2b-healthy.csv", "demo-b2b-problematic.csv", "demo-b2b-poor-data.csv"])
def test_dimension_score_bounds(filename):
    _, _, _, health = _demo(filename)
    for d in health.dimensions:
        if d.status is DimensionStatus.SCORED:
            assert d.score is not None
            assert 0.0 <= d.score <= 100.0
            assert d.confidence is not None
            assert 0.0 <= d.confidence <= 100.0
        else:
            assert d.score is None
            assert d.confidence is None


# ---------------------------------------------------------------------
# 4. Dynamic weight redistribution
# ---------------------------------------------------------------------


def test_dynamic_weight_redistribution():
    scored = {d: True for d in HealthDimension}
    scored[HealthDimension.PIPELINE_SUFFICIENCY] = False
    allocations = redistribute_weights(scored)

    assert allocations[HealthDimension.PIPELINE_SUFFICIENCY].effective_weight == Decimal("0")
    total_scored = sum(a.effective_weight for d, a in allocations.items() if scored[d])
    assert total_scored == Decimal("1")

    # PROGRESSION_HEALTH (25%) should grow proportionally once 15% is removed
    expected_progression = Decimal("0.25") / Decimal("0.85")
    assert allocations[HealthDimension.PROGRESSION_HEALTH].effective_weight == expected_progression


def test_score_coverage_matches_scored_weight_sum():
    scored = {d: True for d in HealthDimension}
    scored[HealthDimension.CONCENTRATION_HEALTH] = False
    scored[HealthDimension.VELOCITY_HEALTH] = False
    coverage = score_coverage(scored)
    assert coverage == Decimal("1.00") - Decimal("0.10") - Decimal("0.10")


# ---------------------------------------------------------------------
# 5. NOT_SCORED does not become zero
# ---------------------------------------------------------------------


def test_not_scored_dimension_is_none_not_zero():
    _, _, _, health = _demo("demo-b2b-healthy.csv")
    sufficiency = _by_dim(health, HealthDimension.PIPELINE_SUFFICIENCY)
    assert sufficiency.status is DimensionStatus.NOT_SCORED
    assert sufficiency.score is None  # never 0.0
    assert sufficiency.effective_weight == 0.0


# ---------------------------------------------------------------------
# 6. Original vs. effective weight
# ---------------------------------------------------------------------


def test_original_vs_effective_weight_exposed():
    _, _, _, health = _demo("demo-b2b-healthy.csv")
    for d in health.dimensions:
        assert d.original_weight == float(ORIGINAL_WEIGHTS[HealthDimension(d.dimension)])
        if d.status is DimensionStatus.SCORED:
            assert d.effective_weight >= d.original_weight
        else:
            assert d.effective_weight == 0.0
    scored_weight_sum = sum(d.effective_weight for d in health.dimensions if d.status is DimensionStatus.SCORED)
    assert scored_weight_sum == pytest.approx(1.0, abs=1e-9)


# ---------------------------------------------------------------------
# 7. Minimum 60% score coverage (met)
# ---------------------------------------------------------------------


def test_score_coverage_at_or_above_minimum_produces_a_score():
    _, _, _, health = _demo("demo-b2b-healthy.csv")
    assert health.score_coverage >= float(MIN_SCORE_COVERAGE)
    assert health.status is PipelineHealthStatus.SCORED
    assert health.score is not None


# ---------------------------------------------------------------------
# 8. Insufficient score coverage
# ---------------------------------------------------------------------


def test_insufficient_score_coverage_returns_insufficient_data():
    dq_report = None
    from revops_core.validation import validate_revenue_dataset

    empty_dataset = _dataset([], reference_date=None)
    dq_report = validate_revenue_dataset(empty_dataset)
    health = _health(empty_dataset, reference_date=None, quality_report=dq_report)

    assert health.status is PipelineHealthStatus.INSUFFICIENT_DATA
    assert health.score is None
    assert health.classification is None
    assert health.score_coverage < float(MIN_SCORE_COVERAGE)
    assert health.insufficient_data_reason is not None
    assert "60%" in health.insufficient_data_reason
    # dimension-level detail must still be exposed even when no aggregate score exists
    assert len(health.dimensions) == len(HealthDimension)


# ---------------------------------------------------------------------
# 9. Progression scoring
# ---------------------------------------------------------------------


def test_progression_scoring_uses_period_comparison_when_trend_data_exists():
    _, _, _, health = _demo("demo-b2b-healthy.csv")
    progression = _by_dim(health, HealthDimension.PROGRESSION_HEALTH)
    assert progression.status is DimensionStatus.SCORED
    assert progression.baseline.type is BaselineType.PERIOD_COMPARISON
    assert "win_rate_delta_relative" in progression.inputs


def test_progression_heuristic_fallback_when_no_recent_activity():
    # Closed deals exist, but all far outside both 90-day comparison windows.
    old_closed = REF - timedelta(days=400)
    deals = [
        _deal("NC-w1", status=DealStatus.WON, created_at=old_closed - timedelta(days=30), closed_at=old_closed),
        _deal("NC-w2", status=DealStatus.WON, created_at=old_closed - timedelta(days=40), closed_at=old_closed),
        _deal("NC-l1", status=DealStatus.LOST, created_at=old_closed - timedelta(days=20), closed_at=old_closed),
        _deal("NC-open", status=DealStatus.OPEN),
    ]
    health = _health(_dataset(deals))
    progression = _by_dim(health, HealthDimension.PROGRESSION_HEALTH)
    assert progression.status is DimensionStatus.SCORED
    assert progression.baseline.type is BaselineType.HEURISTIC


# ---------------------------------------------------------------------
# 10. Aging scoring
# ---------------------------------------------------------------------


def test_aging_scoring_uses_internal_distribution_baseline():
    _, _, _, health = _demo("demo-b2b-healthy.csv")
    aging = _by_dim(health, HealthDimension.AGING_HEALTH)
    assert aging.status is DimensionStatus.SCORED
    assert aging.baseline.type is BaselineType.INTERNAL_DISTRIBUTION


def test_aging_not_scored_without_usable_open_deal_ages():
    deals = [_deal("NC-1", stage_entered_at=None, last_activity_at=None)]
    health = _health(_dataset(deals))
    aging = _by_dim(health, HealthDimension.AGING_HEALTH)
    assert aging.status is DimensionStatus.NOT_SCORED


# ---------------------------------------------------------------------
# 11 & 16. Close-date reliability + historical baseline behavior
# ---------------------------------------------------------------------


def test_close_date_reliability_uses_historical_baseline_when_m009_available():
    _, _, _, health = _demo("demo-b2b-healthy.csv")
    close_date = _by_dim(health, HealthDimension.CLOSE_DATE_RELIABILITY)
    assert close_date.status is DimensionStatus.SCORED
    assert close_date.baseline.type is BaselineType.HISTORICAL
    assert "historical_avg_cycle_days" in close_date.inputs


def test_close_date_reliability_heuristic_fallback_without_historical_cycle_evidence():
    # OPEN deals present, but no WON deals at all -> M009 has no evidence.
    deals = [
        _deal("NC-1", expected_close_date=REF + timedelta(days=30)),
        _deal("NC-2", expected_close_date=REF - timedelta(days=5)),  # overdue
        _deal("NC-lost", status=DealStatus.LOST, closed_at=REF - timedelta(days=10)),
    ]
    health = _health(_dataset(deals))
    close_date = _by_dim(health, HealthDimension.CLOSE_DATE_RELIABILITY)
    assert close_date.status is DimensionStatus.SCORED
    assert close_date.baseline.type is BaselineType.HEURISTIC
    assert close_date.score == pytest.approx(50.0)  # 1 of 2 OPEN deals overdue


# ---------------------------------------------------------------------
# 12. Pipeline sufficiency without target -> NOT_SCORED
# ---------------------------------------------------------------------


@pytest.mark.parametrize("filename", ["demo-b2b-healthy.csv", "demo-b2b-problematic.csv", "demo-b2b-poor-data.csv"])
def test_pipeline_sufficiency_not_scored_without_target(filename):
    _, _, _, health = _demo(filename)
    sufficiency = _by_dim(health, HealthDimension.PIPELINE_SUFFICIENCY)
    assert sufficiency.status is DimensionStatus.NOT_SCORED
    assert "target" in sufficiency.explanation.lower()


def test_pipeline_sufficiency_still_not_scored_when_target_provided():
    """Providing a target does not fabricate a coverage-ratio score in v1 --
    there is no internal historical baseline yet for interpreting it."""
    deals = [_deal("NC-1")]
    health = _health(_dataset(deals), pipeline_target=Decimal("500000"))
    sufficiency = _by_dim(health, HealthDimension.PIPELINE_SUFFICIENCY)
    assert sufficiency.status is DimensionStatus.NOT_SCORED
    assert sufficiency.evidence.get("coverage_ratio") is not None  # evidence retained even though NOT_SCORED


# ---------------------------------------------------------------------
# 13. Concentration scoring
# ---------------------------------------------------------------------


def test_concentration_scoring_when_enough_open_deals():
    deals = [_deal(f"NC-{i}", amount=Decimal(str(10000 * (i + 1)))) for i in range(10)]
    health = _health(_dataset(deals))
    concentration = _by_dim(health, HealthDimension.CONCENTRATION_HEALTH)
    assert concentration.status is DimensionStatus.SCORED
    assert concentration.baseline.type is BaselineType.HEURISTIC


def test_concentration_not_scored_with_too_few_open_deals():
    deals = [_deal(f"NC-{i}") for i in range(3)]
    health = _health(_dataset(deals))
    concentration = _by_dim(health, HealthDimension.CONCENTRATION_HEALTH)
    assert concentration.status is DimensionStatus.NOT_SCORED


# ---------------------------------------------------------------------
# 14. Velocity scoring
# ---------------------------------------------------------------------


def test_velocity_scoring_uses_period_comparison_when_available():
    _, _, _, health = _demo("demo-b2b-healthy.csv")
    velocity = _by_dim(health, HealthDimension.VELOCITY_HEALTH)
    assert velocity.status is DimensionStatus.SCORED
    assert velocity.baseline.type is BaselineType.PERIOD_COMPARISON


def test_velocity_not_scored_without_comparable_trend():
    old = REF - timedelta(days=400)
    deals = [
        _deal("NC-w1", status=DealStatus.WON, created_at=old - timedelta(days=30), closed_at=old),
        _deal("NC-open", status=DealStatus.OPEN),
    ]
    health = _health(_dataset(deals))
    velocity = _by_dim(health, HealthDimension.VELOCITY_HEALTH)
    assert velocity.status is DimensionStatus.NOT_SCORED


# ---------------------------------------------------------------------
# 15. Data reliability from BUILD 4
# ---------------------------------------------------------------------


def test_data_reliability_reuses_build4_score_verbatim():
    result, dq, _, health = _demo("demo-b2b-healthy.csv")
    reliability = _by_dim(health, HealthDimension.DATA_RELIABILITY)
    assert reliability.status is DimensionStatus.SCORED
    assert reliability.score == dq.overall_score
    assert reliability.baseline.type is BaselineType.INTERNAL_DISTRIBUTION


def test_data_reliability_not_scored_without_quality_report():
    deals = [_deal("NC-1")]
    health = _health(_dataset(deals), quality_report=None)
    reliability = _by_dim(health, HealthDimension.DATA_RELIABILITY)
    assert reliability.status is DimensionStatus.NOT_SCORED


# ---------------------------------------------------------------------
# 17 & 18. Heuristic fallback behavior + heuristic confidence penalty
# ---------------------------------------------------------------------


def test_heuristic_baseline_has_lower_confidence_ceiling_than_stronger_baselines():
    n = 50
    heuristic_conf = dimension_confidence(BaselineType.HEURISTIC, n)
    internal_dist_conf = dimension_confidence(BaselineType.INTERNAL_DISTRIBUTION, n)
    period_conf = dimension_confidence(BaselineType.PERIOD_COMPARISON, n)
    historical_conf = dimension_confidence(BaselineType.HISTORICAL, n)

    assert heuristic_conf < internal_dist_conf < period_conf < historical_conf
    assert dimension_confidence(BaselineType.UNAVAILABLE, n) == 0.0


def test_concentration_dimension_is_always_heuristic_when_scored():
    for filename in ("demo-b2b-healthy.csv", "demo-b2b-problematic.csv"):
        _, _, _, health = _demo(filename)
        concentration = _by_dim(health, HealthDimension.CONCENTRATION_HEALTH)
        if concentration.status is DimensionStatus.SCORED:
            assert concentration.baseline.type is BaselineType.HEURISTIC


# ---------------------------------------------------------------------
# 19. Confidence calculation
# ---------------------------------------------------------------------


def test_confidence_calculation_matches_manual_weighted_sum():
    result, dq, mr, health = _demo("demo-b2b-healthy.csv")
    components = health.confidence_components
    manual = (
        components["data_completeness"] * 0.25
        + components["data_validity"] * 0.20
        + components["sample_size"] * 0.20
        + components["historical_depth"] * 0.15
        + components["signal_strength"] * 0.15
        + components["mapping_confidence"] * 0.05
    )
    assert health.confidence_score == pytest.approx(round(manual, 2), abs=0.01)


# ---------------------------------------------------------------------
# 20. Confidence classification
# ---------------------------------------------------------------------


def test_confidence_classification_boundaries():
    assert classify_confidence(100.0) is ConfidenceClassification.HIGH
    assert classify_confidence(80.0) is ConfidenceClassification.HIGH
    assert classify_confidence(79.99) is ConfidenceClassification.MEDIUM
    assert classify_confidence(60.0) is ConfidenceClassification.MEDIUM
    assert classify_confidence(59.99) is ConfidenceClassification.LOW
    assert classify_confidence(0.0) is ConfidenceClassification.LOW


# ---------------------------------------------------------------------
# 21. Small-sample confidence behavior
# ---------------------------------------------------------------------


def test_small_sample_reduces_confidence():
    assert sample_size_factor(0) == 0.0
    assert sample_size_factor(1) < sample_size_factor(20) < sample_size_factor(50) < sample_size_factor(200)
    assert sample_size_factor(200) == 1.0
    assert dimension_confidence(BaselineType.HISTORICAL, 1) < dimension_confidence(BaselineType.HISTORICAL, 200)


# ---------------------------------------------------------------------
# 22. Missing-history confidence behavior
# ---------------------------------------------------------------------


def test_missing_history_reduces_confidence():
    deals = [_deal("NC-1", created_at=REF)]  # zero span
    breakdown_no_span = compute_overall_confidence(
        quality_report=None, deals=deals, reference_date=REF, dimension_confidences={}
    )
    assert breakdown_no_span.components["historical_depth"] == 0.0

    deals_full_span = [_deal("NC-2", created_at=REF - timedelta(days=400))]
    breakdown_full_span = compute_overall_confidence(
        quality_report=None, deals=deals_full_span, reference_date=REF, dimension_confidences={}
    )
    assert breakdown_full_span.components["historical_depth"] == 100.0

    breakdown_no_ref = compute_overall_confidence(
        quality_report=None, deals=deals, reference_date=None, dimension_confidences={}
    )
    assert breakdown_no_ref.components["historical_depth"] == 0.0


# ---------------------------------------------------------------------
# 23. Exact weighted score reconstruction
# ---------------------------------------------------------------------


@pytest.mark.parametrize("filename", ["demo-b2b-healthy.csv", "demo-b2b-problematic.csv", "demo-b2b-poor-data.csv"])
def test_score_reconstruction_matches_reported_score(filename):
    _, _, _, health = _demo(filename)
    if health.status is not PipelineHealthStatus.SCORED:
        pytest.skip("no aggregate score to reconstruct")
    reconstructed = health.reconstructed_score()
    assert reconstructed is not None
    assert float(reconstructed) == pytest.approx(health.score, abs=0.01)

    audit = health.explain()
    assert audit["reconstructed_score"] == pytest.approx(health.score, abs=0.01)
    assert audit["reported_score"] == health.score


# ---------------------------------------------------------------------
# 24. Methodology version
# ---------------------------------------------------------------------


def test_methodology_version():
    assert SCORING_METHODOLOGY_VERSION == "pipeline-health-v1.0"
    _, _, _, health = _demo("demo-b2b-healthy.csv")
    assert health.methodology_version == SCORING_METHODOLOGY_VERSION


# ---------------------------------------------------------------------
# 25. Deterministic repeatability
# ---------------------------------------------------------------------


@pytest.mark.parametrize("filename", ["demo-b2b-healthy.csv", "demo-b2b-problematic.csv", "demo-b2b-poor-data.csv"])
def test_deterministic_repeatability(filename):
    _, _, _, health_a = _demo(filename)
    _, _, _, health_b = _demo(filename)
    assert health_a.to_dict() == health_b.to_dict()


# ---------------------------------------------------------------------
# 26. Healthy demo dataset
# ---------------------------------------------------------------------


def test_healthy_demo_dataset():
    _, _, _, health = _demo("demo-b2b-healthy.csv")
    assert health.status is PipelineHealthStatus.SCORED
    assert health.classification in (HealthClassification.STRONG, HealthClassification.HEALTHY)
    assert health.score_coverage >= float(MIN_SCORE_COVERAGE)


# ---------------------------------------------------------------------
# 27. Problematic demo dataset
# ---------------------------------------------------------------------


def test_problematic_demo_dataset_scores_below_healthy():
    _, _, _, healthy = _demo("demo-b2b-healthy.csv")
    _, _, _, problematic = _demo("demo-b2b-problematic.csv")
    assert problematic.status is PipelineHealthStatus.SCORED
    assert problematic.score < healthy.score


# ---------------------------------------------------------------------
# 28. Poor-data demo dataset
# ---------------------------------------------------------------------


def test_poor_data_demo_dataset_has_materially_lower_coverage_and_confidence():
    _, _, _, healthy = _demo("demo-b2b-healthy.csv")
    _, _, _, poor = _demo("demo-b2b-poor-data.csv")
    assert poor.score_coverage < healthy.score_coverage
    if poor.status is PipelineHealthStatus.SCORED:
        assert poor.confidence_score < healthy.confidence_score
    else:
        assert poor.status is PipelineHealthStatus.INSUFFICIENT_DATA


# ---------------------------------------------------------------------
# Boundary: no business findings/recommendations produced
# ---------------------------------------------------------------------


def test_no_business_language_leaks_into_explanations():
    _, _, _, health = _demo("demo-b2b-problematic.csv")
    forbidden = ("bottleneck", "recommend", "should", "anomaly", "root cause")
    for d in health.dimensions:
        lowered = d.explanation.lower()
        for word in forbidden:
            assert word not in lowered, f"{d.dimension} explanation leaked business language: {d.explanation!r}"
