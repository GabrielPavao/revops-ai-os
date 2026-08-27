"""BUILD 5 public entry point.

    CSV -> CSVIngestor (BUILD 3) -> RevenueDataset (BUILD 2)
                                          |
                              validate_revenue_dataset (BUILD 4, optional)
                                          v
                                  DataQualityReport
                                          |
                                          v
                              calculate_metrics (BUILD 5)
                                          v
                                    MetricsReport
"""

from __future__ import annotations

from datetime import date
from typing import Optional

from revops_core.models import RevenueDataset
from revops_core.validation import DataQualityReport, resolve_reference_date

from .catalog import aging, breakdown, concentration, cycle_time, volume, win_loss
from .comparison import compare_over_periods
from .result import METRICS_SCHEMA_VERSION, MetricOutcome, MetricsReport
from .sample_policy import DEFAULT_SAMPLE_POLICY, SamplePolicy
from .timewindow import last_n_days, previous_n_days


def calculate_metrics(
    dataset: RevenueDataset,
    *,
    quality_report: Optional[DataQualityReport] = None,
    reference_date: Optional[date] = None,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    revenue_window_days: Optional[int] = None,
) -> MetricsReport:
    """Compute every registered BUILD 5 metric (M001-M024) over `dataset`.

    `reference_date` -- explicit and never `date.today()` -- is what "OPEN
    deal aging" and "last 30 days" are measured against. When omitted, it
    falls back to BUILD 4's own deterministic inference
    (`resolve_reference_date`): `dataset.metadata.reference_date` if set,
    else the latest backward-looking date observed anywhere in the
    dataset. `reference_date=None` (an empty dataset with no metadata
    date) degrades the reference-date-dependent metrics (M010, M011,
    M024) to `INSUFFICIENT_DATA` rather than guessing.

    `quality_report` (BUILD 4's `DataQualityReport`, optional) lets
    metrics fold in analysis readiness -- see `readiness_bridge.py`.
    BUILD 5 works standalone without it; readiness integration is
    additive, not a hard dependency.

    `revenue_window_days`, when given, computes M018 (Revenue Won) over
    the last `N` days (by `closed_at`) vs. the previous `N` days, with
    the comparison fields (`previous_value`, `delta_absolute`,
    `delta_relative`) populated. `None` (the default) computes M018 over
    all WON deals with no time filter.
    """
    deals = tuple(dataset.deals)
    if reference_date is not None:
        ref_inferred = False
    else:
        reference_date, ref_inferred = resolve_reference_date(dataset)

    kwargs = dict(sample_policy=sample_policy, quality_report=quality_report)

    metrics: dict[str, MetricOutcome] = {
        "M001": volume.calculate_open_pipeline_value(deals, **kwargs),
        "M002": volume.calculate_open_deal_count(deals, **kwargs),
        "M003": volume.calculate_average_open_deal_size(deals, **kwargs),
        "M004": volume.calculate_median_open_deal_size(deals, **kwargs),
        "M005": win_loss.calculate_win_rate(deals, **kwargs),
        "M006": win_loss.calculate_loss_rate(deals, **kwargs),
        "M007": win_loss.calculate_average_won_deal_size(deals, **kwargs),
        "M008": win_loss.calculate_median_won_deal_size(deals, **kwargs),
        "M009": cycle_time.calculate_sales_cycle(deals, **kwargs),
        "M010": aging.calculate_stage_aging(deals, reference_date, **kwargs),
        "M011": aging.calculate_activity_age(deals, reference_date, **kwargs),
        "M012": concentration.calculate_pipeline_concentration(deals, **kwargs),
        "M013": breakdown.calculate_pipeline_by_stage(deals, **kwargs),
        "M014": breakdown.calculate_pipeline_by_owner(deals, **kwargs),
        "M015": breakdown.calculate_pipeline_by_source(deals, **kwargs),
        "M016": breakdown.calculate_pipeline_by_segment(deals, **kwargs),
        "M017": volume.calculate_closed_deals(deals, **kwargs),
        "M019": win_loss.calculate_win_rate_by_owner(deals, **kwargs),
        "M020": win_loss.calculate_win_rate_by_source(deals, **kwargs),
        "M021": win_loss.calculate_win_rate_by_segment(deals, **kwargs),
        "M022": cycle_time.calculate_sales_cycle_by_owner(deals, **kwargs),
        "M023": cycle_time.calculate_sales_cycle_by_source(deals, **kwargs),
        "M024": aging.calculate_stage_aging_by_owner(deals, reference_date, **kwargs),
    }

    if revenue_window_days is not None and reference_date is not None:
        current = last_n_days(reference_date, revenue_window_days)
        previous = previous_n_days(reference_date, revenue_window_days)
        metrics["M018"] = compare_over_periods(volume.calculate_revenue_won, deals, current, previous, **kwargs)
    else:
        metrics["M018"] = volume.calculate_revenue_won(deals, **kwargs)

    return MetricsReport(
        schema_version=METRICS_SCHEMA_VERSION,
        dataset_id=dataset.metadata.dataset_id,
        record_count=len(deals),
        reference_date=reference_date,
        reference_date_inferred=ref_inferred,
        metrics=metrics,
    )
