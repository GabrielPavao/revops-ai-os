"""BUILD 5 -- Deterministic Revenue Metrics Engine.

Transforms a validated CRDM `RevenueDataset` into reproducible B2B
revenue metrics. LLMs explain; this engine calculates. See
docs/metrics/README.md.

    from revops_core.metrics import calculate_metrics

    report = calculate_metrics(dataset, quality_report=dq_report, reference_date=date(2026, 6, 30))
    report.get("M005")             # MetricResult: win rate
    report.get("M014")             # BreakdownMetricResult: pipeline by owner
    report.status_counts()         # {AVAILABLE: n, LIMITED: n, INSUFFICIENT_DATA: n}
"""

from __future__ import annotations

from .comparison import compare_over_periods, with_comparison
from .engine import calculate_metrics
from .filters import Dimension
from .readiness_bridge import apply_readiness, readiness_status
from .registry import METRIC_REGISTRY, MetricDefinition, get_metric_definition
from .result import (
    METRICS_SCHEMA_VERSION,
    BreakdownMetricResult,
    MetricResult,
    MetricStatus,
    MetricsReport,
    SegmentValue,
    worse_status,
)
from .safe_math import decimal_mean, decimal_median, relative_delta, safe_div
from .sample_policy import DEFAULT_SAMPLE_POLICY, SamplePolicy, status_for_sample
from .timewindow import Period, last_n_days, previous_n_days

__all__ = [
    "calculate_metrics",
    "MetricsReport",
    "MetricResult",
    "BreakdownMetricResult",
    "SegmentValue",
    "MetricStatus",
    "worse_status",
    "METRICS_SCHEMA_VERSION",
    "METRIC_REGISTRY",
    "MetricDefinition",
    "get_metric_definition",
    "SamplePolicy",
    "DEFAULT_SAMPLE_POLICY",
    "status_for_sample",
    "Period",
    "last_n_days",
    "previous_n_days",
    "compare_over_periods",
    "with_comparison",
    "Dimension",
    "apply_readiness",
    "readiness_status",
    "safe_div",
    "decimal_mean",
    "decimal_median",
    "relative_delta",
]
