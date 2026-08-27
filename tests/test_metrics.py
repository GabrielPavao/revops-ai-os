"""Tests for BUILD 5 -- Deterministic Revenue Metrics Engine.

Numbered test groups below correspond to the BUILD 5 spec's minimum test
list (PART 3/3). Item 41 ("full regression suite BUILDS 0-4") is not a
test function here -- it's satisfied by running the full suite
(`test_smoke.py`, `test_generate_demo_data.py`, `test_crdm_models.py`,
`test_ingestion.py`, `test_data_quality.py`, and this file) together.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from revops_core.ingestion import CSVIngestor
from revops_core.models import Deal, DatasetMetadata, DealStatus, RevenueDataset
from revops_core.validation import validate_ingestion_result
from revops_core.metrics import (
    BreakdownMetricResult,
    Dimension,
    MetricResult,
    MetricStatus,
    Period,
    SamplePolicy,
    calculate_metrics,
    compare_over_periods,
    last_n_days,
    previous_n_days,
    status_for_sample,
    with_comparison,
)
from revops_core.metrics.catalog import volume, win_loss, cycle_time
from scripts.generate_demo_data import config as demo_config

REPO_ROOT_DATASETS = "examples/datasets"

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


def _demo_report(filename: str, *, revenue_window_days: int | None = None):
    result = CSVIngestor().ingest(f"{REPO_ROOT_DATASETS}/{filename}")
    dq = validate_ingestion_result(result)
    report = calculate_metrics(
        result.dataset,
        quality_report=dq,
        reference_date=demo_config.ANALYSIS_DATE,
        revenue_window_days=revenue_window_days,
    )
    return result, dq, report


# ---------------------------------------------------------------------
# 1. Open pipeline value (M001)
# ---------------------------------------------------------------------


def test_open_pipeline_value_sums_only_open_deals():
    deals = [
        _deal("NC-1", amount=Decimal("1000")),
        _deal("NC-2", amount=Decimal("2500")),
        _deal("NC-3", amount=Decimal("500"), status=DealStatus.WON, closed_at=date(2026, 2, 1)),
        _deal("NC-4", amount=Decimal("999"), status=DealStatus.LOST, closed_at=date(2026, 2, 1)),
    ]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M001")
    assert m.value == Decimal("3500")
    assert m.sample_size == 2
    assert m.status is MetricStatus.AVAILABLE


def test_open_pipeline_value_is_a_real_zero_not_missing_data_when_no_open_deals():
    deals = [_deal("NC-1", status=DealStatus.WON, closed_at=date(2026, 2, 1))]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M001")
    assert m.value == Decimal("0")
    assert m.status is MetricStatus.AVAILABLE  # a real zero, not INSUFFICIENT_DATA
    assert m.sample_size == 0


# ---------------------------------------------------------------------
# 2. Open deal count (M002)
# ---------------------------------------------------------------------


def test_open_deal_count():
    deals = [_deal(f"NC-{i}") for i in range(4)] + [_deal("NC-won", status=DealStatus.WON, closed_at=date(2026, 2, 1))]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M002")
    assert m.value == 4
    assert m.status is MetricStatus.AVAILABLE


# ---------------------------------------------------------------------
# 3. Average open deal size (M003)
# ---------------------------------------------------------------------


def test_average_open_deal_size():
    deals = [_deal("NC-1", amount=Decimal("1000")), _deal("NC-2", amount=Decimal("3000"))]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M003")
    assert m.value == Decimal("2000")
    assert m.numerator == Decimal("4000")
    assert m.denominator == 2


def test_average_open_deal_size_insufficient_when_no_open_deals():
    deals = [_deal("NC-1", status=DealStatus.WON, closed_at=date(2026, 2, 1))]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M003")
    assert m.value is None
    assert m.status is MetricStatus.INSUFFICIENT_DATA


# ---------------------------------------------------------------------
# 4. Median open deal size (M004)
# ---------------------------------------------------------------------


def test_median_open_deal_size_odd_and_even_counts():
    odd = [_deal(f"NC-{i}", amount=Decimal(v)) for i, v in enumerate([100, 300, 200])]
    m_odd = calculate_metrics(_dataset(odd), reference_date=date(2026, 6, 1)).get("M004")
    assert m_odd.value == Decimal("200")

    even = [_deal(f"NC-{i}", amount=Decimal(v)) for i, v in enumerate([100, 200, 300, 400])]
    m_even = calculate_metrics(_dataset(even), reference_date=date(2026, 6, 1)).get("M004")
    assert m_even.value == Decimal("250")


# ---------------------------------------------------------------------
# 5. Win rate numerator/denominator (M005)
# ---------------------------------------------------------------------


def test_win_rate_excludes_open_deals_from_denominator():
    deals = (
        [_deal(f"NC-w{i}", status=DealStatus.WON, closed_at=date(2026, 2, 1)) for i in range(3)]
        + [_deal(f"NC-l{i}", status=DealStatus.LOST, closed_at=date(2026, 2, 1)) for i in range(2)]
        + [_deal(f"NC-o{i}") for i in range(10)]  # OPEN -- must not enter the denominator
    )
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M005")
    assert m.numerator == 3
    assert m.denominator == 5
    assert m.value == Decimal("3") / Decimal("5")


# ---------------------------------------------------------------------
# 6. Loss rate (M006)
# ---------------------------------------------------------------------


def test_loss_rate():
    deals = [_deal(f"NC-w{i}", status=DealStatus.WON, closed_at=date(2026, 2, 1)) for i in range(1)] + [
        _deal(f"NC-l{i}", status=DealStatus.LOST, closed_at=date(2026, 2, 1)) for i in range(4)
    ]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M006")
    assert m.numerator == 4
    assert m.denominator == 5
    assert m.value == Decimal("4") / Decimal("5")


# ---------------------------------------------------------------------
# 7. Average won deal size (M007)
# ---------------------------------------------------------------------


def test_average_won_deal_size():
    deals = [
        _deal("NC-1", status=DealStatus.WON, amount=Decimal("1000"), closed_at=date(2026, 2, 1)),
        _deal("NC-2", status=DealStatus.WON, amount=Decimal("2000"), closed_at=date(2026, 2, 1)),
        _deal("NC-3", status=DealStatus.LOST, amount=Decimal("9999"), closed_at=date(2026, 2, 1)),
    ]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M007")
    assert m.value == Decimal("1500")
    assert m.denominator == 2


# ---------------------------------------------------------------------
# 8. Median won deal size (M008)
# ---------------------------------------------------------------------


def test_median_won_deal_size():
    deals = [
        _deal(f"NC-{i}", status=DealStatus.WON, amount=Decimal(v), closed_at=date(2026, 2, 1))
        for i, v in enumerate([100, 500, 300])
    ]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M008")
    assert m.value == Decimal("300")


# ---------------------------------------------------------------------
# 9. Sales cycle (M009) -- closed_at - created_at, never expected_close_date
# ---------------------------------------------------------------------


def test_sales_cycle_uses_closed_at_minus_created_at_not_expected_close_date():
    deals = [
        _deal(
            "NC-1", status=DealStatus.WON,
            created_at=date(2026, 1, 1), closed_at=date(2026, 1, 31),
            expected_close_date=date(2026, 12, 31),  # deliberately far off -- must be ignored
        ),
        _deal(
            "NC-2", status=DealStatus.WON,
            created_at=date(2026, 1, 1), closed_at=date(2026, 2, 20),
            expected_close_date=date(2026, 1, 5),
        ),
    ]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M009")
    assert m.sample_size == 2
    assert m.evidence["average_days"] == Decimal("40")  # (30 + 50) / 2
    assert m.evidence["median_days"] == Decimal("40")


def test_sales_cycle_excludes_deals_missing_created_at_or_closed_at():
    deals = [
        _deal("NC-1", status=DealStatus.WON, created_at=date(2026, 1, 1), closed_at=date(2026, 1, 11)),
        _deal("NC-2", status=DealStatus.WON, closed_at=None),
    ]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M009")
    assert m.sample_size == 1
    assert m.evidence["average_days"] == Decimal("10")


# ---------------------------------------------------------------------
# 10. Stage aging (M010)
# ---------------------------------------------------------------------


def test_stage_aging_average_median_sample_size_and_by_stage_breakdown():
    ref = date(2026, 6, 1)
    deals = [
        _deal("NC-1", stage="Proposal", stage_entered_at=date(2026, 5, 1)),  # 31 days
        _deal("NC-2", stage="Proposal", stage_entered_at=date(2026, 4, 1)),  # 61 days
        _deal("NC-3", stage="Demo", stage_entered_at=date(2026, 5, 20)),  # 12 days
    ]
    m = calculate_metrics(_dataset(deals), reference_date=ref).get("M010")
    assert m.sample_size == 3
    assert m.evidence["average_days"] == Decimal("104") / Decimal("3")
    assert m.evidence["by_stage"]["Proposal"]["sample_size"] == 2
    assert m.evidence["by_stage"]["Proposal"]["average_days"] == Decimal("46")
    assert m.evidence["by_stage"]["Demo"]["sample_size"] == 1
    assert m.reference_date == ref


# ---------------------------------------------------------------------
# 11. Activity age (M011)
# ---------------------------------------------------------------------


def test_activity_age_average_median_sample_size():
    ref = date(2026, 6, 1)
    deals = [
        _deal("NC-1", last_activity_at=date(2026, 5, 1)),  # 31 days
        _deal("NC-2", last_activity_at=date(2026, 3, 1)),  # 92 days
    ]
    m = calculate_metrics(_dataset(deals), reference_date=ref).get("M011")
    assert m.sample_size == 2
    assert m.evidence["average_days"] == Decimal("123") / Decimal("2")
    assert m.evidence["median_days"] == Decimal("123") / Decimal("2")


# ---------------------------------------------------------------------
# 12-14. Pipeline concentration (M012): top 1 / top 3 / top 5
# ---------------------------------------------------------------------


def test_top_1_concentration():
    deals = [_deal(f"NC-{i}", amount=Decimal(v)) for i, v in enumerate([500, 200, 100, 100, 100])]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M012")
    assert m.evidence["top_1_share"] == pytest.approx(500 / 1000)
    assert m.evidence["top_1_deal_count"] == 1


def test_top_3_concentration():
    deals = [_deal(f"NC-{i}", amount=Decimal(v)) for i, v in enumerate([500, 200, 100, 100, 100])]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M012")
    assert m.evidence["top_3_share"] == pytest.approx(800 / 1000)
    assert m.evidence["top_3_deal_count"] == 3


def test_top_5_concentration():
    deals = [_deal(f"NC-{i}", amount=Decimal(v)) for i, v in enumerate([500, 200, 100, 100, 100])]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M012")
    assert m.evidence["top_5_share"] == pytest.approx(1.0)
    assert m.value == pytest.approx(1.0)  # headline value is top-5 share


# ---------------------------------------------------------------------
# 15. Pipeline by stage (M013)
# ---------------------------------------------------------------------


def test_pipeline_by_stage():
    deals = [
        _deal("NC-1", stage="Demo", amount=Decimal("1000")),
        _deal("NC-2", stage="Demo", amount=Decimal("3000")),
        _deal("NC-3", stage="Proposal", amount=Decimal("2000")),
        _deal("NC-4", stage="Demo", amount=Decimal("500"), status=DealStatus.WON, closed_at=date(2026, 2, 1)),
    ]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M013")
    assert isinstance(m, BreakdownMetricResult)
    by_key = m.by_key()
    assert by_key["Demo"].value == Decimal("4000")
    assert by_key["Demo"].sample_size == 2
    assert by_key["Proposal"].value == Decimal("2000")
    assert by_key["Demo"].share == pytest.approx(4000 / 6000)
    assert m.total_sample_size == 3


# ---------------------------------------------------------------------
# 16. Pipeline by owner (M014)
# ---------------------------------------------------------------------


def test_pipeline_by_owner():
    deals = [
        _deal("NC-1", owner="Ana", amount=Decimal("1000")),
        _deal("NC-2", owner="Bruno", amount=Decimal("2000")),
        _deal("NC-3", owner="Ana", amount=Decimal("500")),
    ]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M014")
    by_key = m.by_key()
    assert by_key["Ana"].value == Decimal("1500")
    assert by_key["Bruno"].value == Decimal("2000")


# ---------------------------------------------------------------------
# 17. Pipeline by source (M015)
# ---------------------------------------------------------------------


def test_pipeline_by_source_communicates_missing_source_coverage():
    deals = [
        _deal("NC-1", source="Inbound", amount=Decimal("1000")),
        _deal("NC-2", source="Outbound", amount=Decimal("2000")),
        _deal("NC-3", source=None, amount=Decimal("500")),
    ]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M015")
    assert m.evidence["missing_dimension_count"] == 1
    assert m.evidence["total_open_deal_count"] == 3
    assert any("source" in w for w in m.warnings)
    assert "Inbound" in m.by_key() and "Outbound" in m.by_key()


# ---------------------------------------------------------------------
# 18. Pipeline by segment (M016)
# ---------------------------------------------------------------------


def test_pipeline_by_segment():
    deals = [
        _deal("NC-1", segment="SMB", amount=Decimal("1000")),
        _deal("NC-2", segment="Enterprise", amount=Decimal("5000")),
    ]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M016")
    by_key = m.by_key()
    assert by_key["SMB"].value == Decimal("1000")
    assert by_key["Enterprise"].value == Decimal("5000")


# ---------------------------------------------------------------------
# 19. Closed deal counts (M017)
# ---------------------------------------------------------------------


def test_closed_deal_counts():
    deals = (
        [_deal(f"NC-w{i}", status=DealStatus.WON, closed_at=date(2026, 2, 1)) for i in range(3)]
        + [_deal(f"NC-l{i}", status=DealStatus.LOST, closed_at=date(2026, 2, 1)) for i in range(2)]
        + [_deal("NC-open")]
    )
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M017")
    assert m.evidence == {"won": 3, "lost": 2, "total_closed": 5}
    assert m.value == 5


# ---------------------------------------------------------------------
# 20. Revenue won (M018)
# ---------------------------------------------------------------------


def test_revenue_won_sums_won_amount_within_window_not_open_pipeline():
    ref = date(2026, 6, 30)
    deals = [
        _deal("NC-1", status=DealStatus.WON, amount=Decimal("1000"), closed_at=date(2026, 6, 15)),
        _deal("NC-2", status=DealStatus.WON, amount=Decimal("2000"), closed_at=date(2026, 5, 1)),  # outside 30d window
        _deal("NC-3", amount=Decimal("99999")),  # OPEN -- must not be counted as revenue
    ]
    report = calculate_metrics(_dataset(deals), reference_date=ref, revenue_window_days=30)
    m = report.get("M018")
    assert m.value == Decimal("1000")
    assert m.period.start == date(2026, 6, 1)
    assert m.period.end == ref


# ---------------------------------------------------------------------
# 21. Win rate by owner (M019)
# ---------------------------------------------------------------------


def test_win_rate_by_owner_exposes_sample_size():
    deals = [
        _deal("NC-1", owner="Ana", status=DealStatus.WON, closed_at=date(2026, 2, 1)),
        _deal("NC-2", owner="Ana", status=DealStatus.LOST, closed_at=date(2026, 2, 1)),
        _deal("NC-3", owner="Bruno", status=DealStatus.WON, closed_at=date(2026, 2, 1)),
    ]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M019")
    by_key = m.by_key()
    assert by_key["Ana"].value == Decimal("1") / Decimal("2")
    assert by_key["Ana"].sample_size == 2
    assert by_key["Bruno"].value == Decimal("1")
    assert by_key["Bruno"].sample_size == 1


# ---------------------------------------------------------------------
# 22. Win rate by source (M020)
# ---------------------------------------------------------------------


def test_win_rate_by_source_exposes_coverage_and_sample_size():
    deals = [
        _deal("NC-1", source="Inbound", status=DealStatus.WON, closed_at=date(2026, 2, 1)),
        _deal("NC-2", source="Inbound", status=DealStatus.LOST, closed_at=date(2026, 2, 1)),
        _deal("NC-3", source=None, status=DealStatus.WON, closed_at=date(2026, 2, 1)),
    ]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M020")
    assert m.evidence["missing_dimension_count"] == 1
    assert m.evidence["total_closed_deal_count"] == 3
    assert m.by_key()["Inbound"].sample_size == 2


# ---------------------------------------------------------------------
# 23. Win rate by segment (M021)
# ---------------------------------------------------------------------


def test_win_rate_by_segment():
    deals = [
        _deal("NC-1", segment="SMB", status=DealStatus.WON, closed_at=date(2026, 2, 1)),
        _deal("NC-2", segment="SMB", status=DealStatus.LOST, closed_at=date(2026, 2, 1)),
        _deal("NC-3", segment="Enterprise", status=DealStatus.WON, closed_at=date(2026, 2, 1)),
    ]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M021")
    assert m.by_key()["SMB"].value == Decimal("1") / Decimal("2")
    assert m.by_key()["Enterprise"].value == Decimal("1")


# ---------------------------------------------------------------------
# 24. Sales cycle by owner (M022)
# ---------------------------------------------------------------------


def test_sales_cycle_by_owner():
    deals = [
        _deal("NC-1", owner="Ana", status=DealStatus.WON, created_at=date(2026, 1, 1), closed_at=date(2026, 1, 11)),
        _deal("NC-2", owner="Ana", status=DealStatus.WON, created_at=date(2026, 1, 1), closed_at=date(2026, 1, 21)),
        _deal("NC-3", owner="Bruno", status=DealStatus.WON, created_at=date(2026, 1, 1), closed_at=date(2026, 1, 6)),
    ]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M022")
    by_key = m.by_key()
    assert by_key["Ana"].value == Decimal("15")  # (10 + 20) / 2
    assert by_key["Bruno"].value == Decimal("5")


# ---------------------------------------------------------------------
# 25. Sales cycle by source (M023)
# ---------------------------------------------------------------------


def test_sales_cycle_by_source():
    deals = [
        _deal("NC-1", source="Outbound", status=DealStatus.WON, created_at=date(2026, 1, 1), closed_at=date(2026, 1, 11)),
        _deal("NC-2", source="Outbound", status=DealStatus.WON, created_at=date(2026, 1, 1), closed_at=date(2026, 1, 31)),
    ]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M023")
    assert m.by_key()["Outbound"].value == Decimal("20")  # (10 + 30) / 2


# ---------------------------------------------------------------------
# 26. Stage aging by owner (M024)
# ---------------------------------------------------------------------


def test_stage_aging_by_owner():
    ref = date(2026, 6, 1)
    deals = [
        _deal("NC-1", owner="Ana", stage_entered_at=date(2026, 5, 1)),  # 31
        _deal("NC-2", owner="Ana", stage_entered_at=date(2026, 4, 1)),  # 61
        _deal("NC-3", owner="Bruno", stage_entered_at=date(2026, 5, 25)),  # 7
    ]
    m = calculate_metrics(_dataset(deals), reference_date=ref).get("M024")
    by_key = m.by_key()
    assert by_key["Ana"].value == Decimal("46")  # (31 + 61) / 2
    assert by_key["Bruno"].value == Decimal("7")


# ---------------------------------------------------------------------
# 27. Zero denominator never crashes
# ---------------------------------------------------------------------


def test_zero_denominator_win_rate_is_insufficient_not_a_crash():
    deals = [_deal(f"NC-{i}") for i in range(5)]  # all OPEN, no closed deals at all
    report = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1))
    m = report.get("M005")
    assert m.denominator == 0
    assert m.value is None
    assert m.status is MetricStatus.INSUFFICIENT_DATA


def test_zero_denominator_average_open_deal_size_is_insufficient_not_a_crash():
    deals = [_deal("NC-1", status=DealStatus.WON, closed_at=date(2026, 2, 1))]  # no OPEN deals
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M003")
    assert m.value is None
    assert m.status is MetricStatus.INSUFFICIENT_DATA


# ---------------------------------------------------------------------
# 28. No closed deals -> sales cycle/win rate report INSUFFICIENT_DATA,
#     never a fabricated stable figure
# ---------------------------------------------------------------------


def test_no_closed_deals_gives_insufficient_data_not_a_fabricated_rate():
    deals = [_deal(f"NC-{i}") for i in range(8)]  # all OPEN
    report = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1))
    win_rate = report.get("M005")
    cycle = report.get("M009")
    assert win_rate.status is MetricStatus.INSUFFICIENT_DATA and win_rate.value is None
    assert cycle.status is MetricStatus.INSUFFICIENT_DATA and cycle.value is None
    assert cycle.sample_size == 0


# ---------------------------------------------------------------------
# 29. Fewer than 5 open deals -> concentration handled safely
# ---------------------------------------------------------------------


def test_concentration_handles_fewer_than_5_open_deals_safely():
    deals = [_deal(f"NC-{i}", amount=Decimal(v)) for i, v in enumerate([700, 200, 100])]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M012")
    assert m.evidence["top_5_deal_count"] == 3  # never invents 2 phantom deals
    assert m.evidence["top_5_share"] == pytest.approx(1.0)
    assert any("only 3 OPEN deal" in w for w in m.warnings)


# ---------------------------------------------------------------------
# 30. Missing source does not block open pipeline value, but degrades
#     source-based metrics when material
# ---------------------------------------------------------------------


def test_missing_source_does_not_block_pipeline_value_but_limits_source_breakdown():
    deals = [_deal(f"NC-{i}", source=None if i < 4 else "Inbound", amount=Decimal("1000")) for i in range(10)]
    report = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1))
    assert report.get("M001").status is MetricStatus.AVAILABLE
    assert report.get("M001").value == Decimal("10000")
    assert report.get("M015").status is not MetricStatus.AVAILABLE
    assert report.get("M015").evidence["missing_dimension_count"] == 4


# ---------------------------------------------------------------------
# 31. Missing stage_entered_at degrades stage aging but not win rate
# ---------------------------------------------------------------------


def test_missing_stage_entered_at_degrades_stage_aging_not_win_rate():
    open_deals = [_deal(f"NC-o{i}", stage_entered_at=None if i < 5 else date(2026, 5, 1)) for i in range(10)]
    closed_deals = [_deal(f"NC-w{i}", status=DealStatus.WON, closed_at=date(2026, 2, 1)) for i in range(40)]
    report = calculate_metrics(_dataset(open_deals + closed_deals), reference_date=date(2026, 6, 1))
    assert report.get("M010").status is not MetricStatus.AVAILABLE
    assert report.get("M005").status is MetricStatus.AVAILABLE  # unaffected by stage_entered_at missingness
    assert report.get("M005").value == Decimal("1")


# ---------------------------------------------------------------------
# 32. Explicit reference date -- never date.today()
# ---------------------------------------------------------------------


def test_reference_date_is_explicit_and_never_wall_clock():
    deals = [
        _deal("NC-1", created_at=date(2019, 1, 1), last_activity_at=date(2019, 6, 1)),
        _deal("NC-2", created_at=date(2019, 1, 1), last_activity_at=date(2019, 5, 1)),
    ]
    report = calculate_metrics(_dataset(deals))  # no reference_date passed -> falls back to inference
    assert report.reference_date == date(2019, 6, 1)  # latest observed date in the (2019) data, not real "today"
    assert report.reference_date_inferred is True

    m = calculate_metrics(_dataset(deals), reference_date=date(2019, 6, 1)).get("M011")
    assert m.evidence["average_days"] == Decimal("15.5")  # (0 + 31) / 2, computed against the supplied date


# ---------------------------------------------------------------------
# 33. Current vs previous period comparison
# ---------------------------------------------------------------------


def test_revenue_won_current_vs_previous_period_comparison():
    ref = date(2026, 6, 30)
    deals = [
        _deal("NC-1", status=DealStatus.WON, amount=Decimal("1000"), closed_at=date(2026, 6, 15)),  # last 30d
        _deal("NC-2", status=DealStatus.WON, amount=Decimal("400"), closed_at=date(2026, 5, 15)),  # previous 30d
    ]
    m = calculate_metrics(_dataset(deals), reference_date=ref, revenue_window_days=30).get("M018")
    assert m.value == Decimal("1000")
    assert m.previous_value == Decimal("400")
    assert m.delta_absolute == Decimal("600")
    assert m.delta_relative == pytest.approx(1.5)
    assert m.comparison_period.label == "previous_30_days"


def test_generic_compare_over_periods_helper_works_for_win_rate():
    ref = date(2026, 6, 30)
    deals = (
        [_deal(f"NC-recent-w{i}", status=DealStatus.WON, closed_at=date(2026, 6, 10)) for i in range(2)]
        + [_deal(f"NC-recent-l{i}", status=DealStatus.LOST, closed_at=date(2026, 6, 12)) for i in range(8)]
        + [_deal(f"NC-hist-w{i}", status=DealStatus.WON, closed_at=date(2026, 5, 15)) for i in range(8)]
        + [_deal(f"NC-hist-l{i}", status=DealStatus.LOST, closed_at=date(2026, 5, 16)) for i in range(2)]
    )
    current = last_n_days(ref, 30)
    previous = previous_n_days(ref, 30)
    m = compare_over_periods(win_loss.calculate_win_rate, tuple(deals), current, previous)
    assert m.value == Decimal("2") / Decimal("10")
    assert m.previous_value == Decimal("8") / Decimal("10")
    assert m.delta_relative < 0  # recent win rate is materially worse than historical


# ---------------------------------------------------------------------
# 34. Previous value zero handled safely (no fabricated infinity)
# ---------------------------------------------------------------------


def test_comparison_with_zero_previous_value_does_not_fabricate_infinity():
    ref = date(2026, 6, 30)
    deals = [_deal("NC-1", status=DealStatus.WON, amount=Decimal("500"), closed_at=date(2026, 6, 10))]
    m = calculate_metrics(_dataset(deals), reference_date=ref, revenue_window_days=30).get("M018")
    assert m.previous_value == Decimal("0")
    assert m.delta_absolute == Decimal("500")
    assert m.delta_relative is None  # never an invented infinity or misleading percentage
    assert any("undefined" in w for w in m.warnings)


# ---------------------------------------------------------------------
# 35. Minimum sample behavior
# ---------------------------------------------------------------------


def test_minimum_sample_policy_classification_is_deterministic():
    policy = SamplePolicy()
    assert status_for_sample(0, policy) is MetricStatus.INSUFFICIENT_DATA
    assert status_for_sample(1, policy) is MetricStatus.INSUFFICIENT_DATA
    assert status_for_sample(4, policy) is MetricStatus.INSUFFICIENT_DATA
    assert status_for_sample(5, policy) is MetricStatus.LIMITED
    assert status_for_sample(29, policy) is MetricStatus.LIMITED
    assert status_for_sample(30, policy) is MetricStatus.AVAILABLE
    assert status_for_sample(100, policy) is MetricStatus.AVAILABLE


def test_win_rate_from_1_closed_deal_is_not_treated_like_100():
    thin = [_deal("NC-1", status=DealStatus.WON, closed_at=date(2026, 2, 1))]
    thin_report = calculate_metrics(_dataset(thin), reference_date=date(2026, 6, 1)).get("M005")
    assert thin_report.value == Decimal("1")
    assert thin_report.status is MetricStatus.INSUFFICIENT_DATA  # a 100% rate from 1 deal is not trustworthy

    robust = [_deal(f"NC-w{i}", status=DealStatus.WON, closed_at=date(2026, 2, 1)) for i in range(60)] + [
        _deal(f"NC-l{i}", status=DealStatus.LOST, closed_at=date(2026, 2, 1)) for i in range(40)
    ]
    robust_report = calculate_metrics(_dataset(robust), reference_date=date(2026, 6, 1)).get("M005")
    assert robust_report.value == Decimal("60") / Decimal("100")
    assert robust_report.status is MetricStatus.AVAILABLE


def test_sample_policy_is_configurable():
    strict_policy = SamplePolicy(insufficient_below=1, limited_below=3)
    deals = [_deal(f"NC-{i}") for i in range(2)]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1), sample_policy=strict_policy).get("M003")
    assert m.status is MetricStatus.LIMITED  # 2 >= insufficient_below(1), < limited_below(3)


# ---------------------------------------------------------------------
# 36. Decimal/financial precision
# ---------------------------------------------------------------------


def test_money_metrics_stay_decimal_never_float():
    deals = [_deal(f"NC-{i}", amount=Decimal("33.34" if i == 0 else "33.33")) for i in range(3)]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M001")
    assert isinstance(m.value, Decimal)
    assert m.value == Decimal("100.00")  # exact -- a float sum would drift off 100.00


def test_average_open_deal_size_is_exact_decimal_division():
    deals = [_deal(f"NC-{i}", amount=Decimal("100.01")) for i in range(5)]
    m = calculate_metrics(_dataset(deals), reference_date=date(2026, 6, 1)).get("M003")
    assert isinstance(m.value, Decimal)
    assert m.value == Decimal("100.01")  # exact -- no float rounding drift


# ---------------------------------------------------------------------
# 37. Deterministic repeatability
# ---------------------------------------------------------------------


def test_calculate_metrics_is_deterministic_across_repeated_runs():
    deals = [_deal(f"NC-{i}", amount=Decimal(1000 * (i + 1)), owner="Ana" if i % 2 else "Bruno") for i in range(20)]
    deals += [_deal(f"NC-w{i}", status=DealStatus.WON, closed_at=date(2026, 2, 1)) for i in range(10)]
    dataset = _dataset(deals, reference_date=date(2026, 6, 1))
    reports = [calculate_metrics(dataset).to_dict() for _ in range(3)]
    assert reports[0] == reports[1] == reports[2]


# ---------------------------------------------------------------------
# 38. Healthy demo dataset
# ---------------------------------------------------------------------


def test_healthy_demo_dataset_has_no_insufficient_or_limited_metrics():
    _, _, report = _demo_report("demo-b2b-healthy.csv")
    counts = report.status_counts()
    assert counts[MetricStatus.INSUFFICIENT_DATA] == 0
    assert counts[MetricStatus.LIMITED] == 0
    assert report.get("M001").value > 0
    assert 0 < report.get("M005").value < 1


# ---------------------------------------------------------------------
# 39. Problematic demo dataset -- BUILD 1 planted properties are visible
#     as measurements only, never labeled as findings/anomalies here
# ---------------------------------------------------------------------


def test_problematic_demo_dataset_exposes_measurable_planted_properties():
    result, _, report = _demo_report("demo-b2b-problematic.csv")
    deals = tuple(result.dataset.deals)

    concentration = report.get("M012")
    assert 0.30 <= concentration.evidence["top_5_share"] <= 0.50  # golden truth target: 0.35-0.45

    proposal_aging = report.get("M010").evidence["by_stage"].get("Proposal")
    assert proposal_aging is not None and proposal_aging["sample_size"] > 0

    owner_breakdown = report.get("M019")
    assert set(owner_breakdown.by_key()) == set(demo_config.OWNERS)

    ref = demo_config.ANALYSIS_DATE
    recent = last_n_days(ref, 90)
    previous = previous_n_days(ref, 90)
    win_rate_comparison = compare_over_periods(win_loss.calculate_win_rate, deals, recent, previous)
    assert win_rate_comparison.previous_value > win_rate_comparison.value  # win rate deteriorated recently

    cycle_comparison = compare_over_periods(cycle_time.calculate_sales_cycle, deals, recent, previous)
    assert cycle_comparison.value > cycle_comparison.previous_value  # sales cycle lengthened recently


def test_problematic_dataset_metrics_never_mention_findings_or_recommendations():
    """BUILD 5 measures; it never labels a measurement a business anomaly
    or recommendation (that's BUILD 7+). A warning citing a BUILD 4 *data
    quality* finding (e.g. "a WARNING-level data-quality finding...") is
    fine -- that's DATA QUALITY INTEGRATION, not a business conclusion."""
    _, _, report = _demo_report("demo-b2b-problematic.csv")
    business_vocabulary = {"bottleneck", "anomaly", "deterioration", "recommend", "should investigate"}
    for outcome in report.metrics.values():
        for warning in outcome.warnings:
            lowered = warning.lower()
            assert not any(term in lowered for term in business_vocabulary)


# ---------------------------------------------------------------------
# 40. Poor-data demo dataset -- degraded availability, never fake zeroes
# ---------------------------------------------------------------------


def test_poor_data_demo_dataset_degrades_availability_without_fake_zeroes():
    _, _, report = _demo_report("demo-b2b-poor-data.csv")
    counts = report.status_counts()
    assert counts[MetricStatus.LIMITED] + counts[MetricStatus.INSUFFICIENT_DATA] > 0

    for outcome in report.metrics.values():
        if outcome.status is MetricStatus.INSUFFICIENT_DATA and isinstance(outcome, MetricResult):
            assert outcome.value is None  # never a fabricated 0 standing in for "can't compute this"

    stage_aging = report.get("M010")
    assert stage_aging.status is not MetricStatus.AVAILABLE
    assert stage_aging.value is not None  # degraded, but still a real computed figure from the usable subset
