"""PROGRESSION_HEALTH (25%) -- are deals actually advancing to closure?

v1 deliberately limits itself to win-rate trend and closed-deal-count
trend (both recent-90-days-vs-previous-90-days, via `scoring.trend`).
**True stage-to-stage conversion is never computed here**: the CRDM
(`models.Deal`) retains only a deal's *current* stage and
`stage_entered_at`, not a full stage-transition history, so "what fraction
of deals that entered Proposal ever reached Negotiation" cannot be
reconstructed from the data BUILD 1-5 produce. Inventing that number would
violate the BUILD 6 spec's explicit instruction not to fabricate
stage-transition history the CRDM does not contain.
"""

from __future__ import annotations

from datetime import date
from typing import Optional, Sequence

from revops_core.metrics.catalog import win_loss
from revops_core.models import Deal
from revops_core.validation import DataQualityReport

from ..baseline import Baseline, BaselineType
from ..dimension import HealthDimension
from ..result import DimensionScore
from ..trend import TREND_WINDOW_DAYS, closed_deal_count_trend, period_compare_with_kwarg, trend_score
from ._common import as_float, not_scored, scored

_DIMENSION = HealthDimension.PROGRESSION_HEALTH.value

_NO_STAGE_HISTORY_NOTE = (
    "stage-to-stage conversion was not used: the CRDM retains only a deal's current stage and "
    "stage_entered_at, not a full stage-transition history, so true conversion rates cannot be "
    "reconstructed from this data"
)


def score_progression_health(
    deals: Sequence[Deal],
    reference_date: Optional[date],
    quality_report: Optional[DataQualityReport],
) -> DimensionScore:
    if reference_date is None:
        return not_scored(_DIMENSION, "no reference date available to compute recent-vs-previous progression trends")

    win_rate_trend = period_compare_with_kwarg(win_loss.calculate_win_rate, deals, reference_date, quality_report=quality_report)
    closed_count_trend = closed_deal_count_trend(deals, reference_date, quality_report=quality_report)

    components: list[tuple[float, int]] = []
    inputs: dict = {}
    evidence: dict = {}
    warnings: list[str] = [_NO_STAGE_HISTORY_NOTE]

    if win_rate_trend.delta_relative is not None:
        s = trend_score(win_rate_trend.delta_relative, favorable="increase")
        n = win_rate_trend.denominator or 0
        components.append((s, n))
        inputs["win_rate_current"] = as_float(win_rate_trend.value)
        inputs["win_rate_previous"] = as_float(win_rate_trend.previous_value)
        inputs["win_rate_delta_relative"] = win_rate_trend.delta_relative
        evidence["win_rate_trend_score"] = s
    else:
        warnings.append(
            "win-rate period-comparison trend unavailable: thin or missing closed-deal sample in one of the "
            f"two {TREND_WINDOW_DAYS}-day windows"
        )

    if closed_count_trend.delta_relative is not None:
        s = trend_score(closed_count_trend.delta_relative, favorable="increase")
        n = int(closed_count_trend.value or 0)
        components.append((s, n))
        inputs["closed_deal_count_current"] = as_float(closed_count_trend.value)
        inputs["closed_deal_count_previous"] = as_float(closed_count_trend.previous_value)
        inputs["closed_deal_count_delta_relative"] = closed_count_trend.delta_relative
        evidence["closed_deal_count_trend_score"] = s
    else:
        warnings.append(
            "closed-deal-count period-comparison trend unavailable: thin or missing closed-deal sample in one of "
            f"the two {TREND_WINDOW_DAYS}-day windows"
        )

    if components:
        score = sum(s for s, _ in components) / len(components)
        sample_size = sum(n for _, n in components)
        baseline = Baseline(
            type=BaselineType.PERIOD_COMPARISON,
            description=f"last {TREND_WINDOW_DAYS} days vs. previous {TREND_WINDOW_DAYS} days, by closed_at",
            evidence={"sub_signals": sorted(evidence)},
        )
        return scored(
            _DIMENSION,
            score,
            baseline,
            sample_size,
            inputs,
            "Win-rate and closed-deal-count trend over the last "
            f"{TREND_WINDOW_DAYS} days vs. the previous {TREND_WINDOW_DAYS} days.",
            evidence=evidence,
            warnings=tuple(warnings),
        )

    # Neither trend was computable (too few closed deals in one of the windows).
    # Fall back to the plain all-time win rate as a heuristic level -- there is
    # no comparator, so this is HEURISTIC, not PERIOD_COMPARISON or HISTORICAL.
    plain_win_rate = win_loss.calculate_win_rate(deals, quality_report=quality_report)
    if plain_win_rate.value is not None:
        score = float(plain_win_rate.value) * 100.0
        baseline = Baseline(
            type=BaselineType.HEURISTIC,
            description="all-time win rate used directly as a 0-100 score; no recent-vs-previous comparison was possible",
            evidence={"win_rate": as_float(plain_win_rate.value)},
        )
        warnings.append("no period-comparison evidence available; falling back to a plain all-time win-rate heuristic")
        return scored(
            _DIMENSION,
            score,
            baseline,
            plain_win_rate.denominator,
            {"win_rate": as_float(plain_win_rate.value)},
            "No recent-vs-previous trend was computable; scored directly from the all-time win rate.",
            warnings=tuple(warnings),
        )

    return not_scored(
        _DIMENSION,
        "no WON/LOST deals available to compute a win rate or closed-deal trend, and " + _NO_STAGE_HISTORY_NOTE,
    )
