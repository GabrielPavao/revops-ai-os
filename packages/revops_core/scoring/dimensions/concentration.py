"""CONCENTRATION_HEALTH (10%) -- how much of open pipeline value sits in a
handful of deals?

There is no prior-period concentration snapshot to compare against
(concentration is a point-in-time property of currently-OPEN deals, not a
closed-deal outcome that accumulates over time the way win rate or revenue
does), so v1 cannot use a HISTORICAL or PERIOD_COMPARISON baseline here --
exactly the case the BUILD 6 spec anticipates with "if only current
distribution exists, use a documented heuristic with appropriately reduced
confidence."

The heuristic: compare the actual top-5 share (BUILD 5's M012) against the
share 5 deals would hold under a perfectly even split across all N OPEN
deals. This is self-referential to the dataset's own deal count -- never
an externally borrowed concentration benchmark (no "top 5 > 40% is bad").
"""

from __future__ import annotations

from revops_core.metrics import MetricsReport, MetricStatus

from ..baseline import Baseline, BaselineType
from ..dimension import HealthDimension
from ..result import DimensionScore
from ._common import not_scored, scored

_DIMENSION = HealthDimension.CONCENTRATION_HEALTH.value

MIN_OPEN_DEALS_FOR_CONCENTRATION = 5
"""At or below this many OPEN deals, the top-5 share is 100% by
construction (there aren't 5 deals to spread value across in the first
place) and is not a meaningful health signal."""


def score_concentration_health(metrics_report: MetricsReport) -> DimensionScore:
    m012 = metrics_report.get("M012")
    n = m012.sample_size

    if n is None or n <= MIN_OPEN_DEALS_FOR_CONCENTRATION or m012.status is MetricStatus.INSUFFICIENT_DATA:
        return not_scored(
            _DIMENSION,
            f"{MIN_OPEN_DEALS_FOR_CONCENTRATION} or fewer OPEN deals (or no open pipeline at all); top-5 "
            "concentration is not a meaningful measurement at this sample size",
            inputs={"open_deal_count": n},
        )

    top5_share = m012.evidence.get("top_5_share")
    if top5_share is None:
        return not_scored(_DIMENSION, "top-5 concentration share unavailable", inputs={"open_deal_count": n})

    uniform_top5_share = MIN_OPEN_DEALS_FOR_CONCENTRATION / n
    denominator = 1.0 - uniform_top5_share
    excess = max(0.0, top5_share - uniform_top5_share)
    normalized_excess = min(1.0, excess / denominator)
    score = 100.0 * (1 - normalized_excess)

    baseline = Baseline(
        type=BaselineType.HEURISTIC,
        description=(
            "actual top-5 share compared against the share 5 deals would hold under a perfectly even split "
            "across all currently-OPEN deals; no external concentration benchmark used"
        ),
        evidence={"uniform_top5_share": uniform_top5_share},
    )
    inputs = {"top_5_share": top5_share, "open_deal_count": n, "uniform_top5_share": uniform_top5_share}
    return scored(
        _DIMENSION,
        score,
        baseline,
        n,
        inputs,
        "Actual top-5 open-pipeline share vs. the share 5 deals would hold if open pipeline value were spread evenly across all OPEN deals.",
        evidence={"normalized_excess": normalized_excess},
    )
