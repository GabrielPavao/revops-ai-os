"""M012 -- pipeline concentration: the share of open pipeline value held by
the top 1/3/5 largest OPEN deals.

Fewer than 5 (or 3, or 1) OPEN deals is handled explicitly, never by
inventing phantom deals to fill out a top-N: "top 5" simply becomes "top
N of however many OPEN deals exist," with a warning saying so.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional, Sequence

from revops_core.models import Deal
from revops_core.validation import AnalysisFamily, DataQualityReport

from .. import filters
from ..readiness_bridge import apply_readiness
from ..registry import METRIC_REGISTRY
from ..result import MetricResult, MetricStatus
from ..sample_policy import DEFAULT_SAMPLE_POLICY, SamplePolicy, status_for_sample

_TOP_N_VALUES = (1, 3, 5)


def calculate_pipeline_concentration(
    deals: Sequence[Deal],
    *,
    sample_policy: SamplePolicy = DEFAULT_SAMPLE_POLICY,
    quality_report: Optional[DataQualityReport] = None,
) -> MetricResult:
    defn = METRIC_REGISTRY["M012"]
    open_ = filters.open_deals(deals)
    n = len(open_)
    amounts = sorted((d.amount for d in open_), reverse=True)
    total = sum(amounts, Decimal(0))

    warnings: list[str] = []
    evidence: dict = {}
    for top_n in _TOP_N_VALUES:
        if n == 0 or total == 0:
            evidence[f"top_{top_n}_share"] = None
            evidence[f"top_{top_n}_deal_count"] = 0
            continue
        effective_n = min(top_n, n)
        share = float(sum(amounts[:effective_n], Decimal(0)) / total)
        evidence[f"top_{top_n}_share"] = share
        evidence[f"top_{top_n}_deal_count"] = effective_n
        if effective_n < top_n:
            warnings.append(
                f"only {n} OPEN deal(s) available; top-{top_n} concentration uses all {effective_n} of them"
            )

    if n == 0:
        warnings.append("no OPEN deals available to compute pipeline concentration")

    status = status_for_sample(n, sample_policy)
    status = apply_readiness(status, warnings, quality_report, (AnalysisFamily.PIPELINE_VALUE,))

    return MetricResult(
        metric_id=defn.metric_id, name=defn.name, status=status, unit=defn.unit,
        value=evidence["top_5_share"], sample_size=n, required_fields=defn.required_fields,
        warnings=tuple(warnings), evidence=evidence,
    )
