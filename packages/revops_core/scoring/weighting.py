"""Dynamic weight redistribution.

A dimension that cannot be scored (`DimensionStatus.NOT_SCORED`) is never
assigned a score of zero -- that would silently punish the overall score
for a data gap rather than honestly excluding it. Instead its
`original_weight` is redistributed proportionally across the dimensions
that *were* scored, so the remaining weights still sum to 100%. See
docs/scoring/README.md#dynamic-weighting.

Example: PIPELINE_SUFFICIENCY (original 15%) is NOT_SCORED. The other six
dimensions' original weights sum to 85%; each keeps
`original_weight / 0.85` as its `effective_weight`, and those six now sum
to exactly 100%.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Mapping

from .dimension import DIMENSION_ORDER, ORIGINAL_WEIGHTS, HealthDimension

MIN_SCORE_COVERAGE = Decimal("0.60")
"""If less than this fraction of the *original* weight schedule can be
genuinely scored, the aggregate Pipeline Health Score is not produced at
all (`PipelineHealthStatus.INSUFFICIENT_DATA`) -- see
docs/scoring/README.md#minimum-score-coverage."""


@dataclass(frozen=True)
class WeightAllocation:
    original_weight: Decimal
    effective_weight: Decimal


def score_coverage(scored: Mapping[HealthDimension, bool]) -> Decimal:
    """Fraction (0-1) of the original 100% weight schedule that was
    genuinely scored."""
    return sum((ORIGINAL_WEIGHTS[d] for d in DIMENSION_ORDER if scored.get(d, False)), Decimal("0"))


def redistribute_weights(scored: Mapping[HealthDimension, bool]) -> dict[HealthDimension, WeightAllocation]:
    """`original_weight` never changes; `effective_weight` is `0` for any
    NOT_SCORED dimension and `original_weight / total_scored_weight` for
    every scored one, so the scored dimensions' effective weights always
    sum to exactly 1 (unless nothing was scored at all, in which case they
    are all 0 and the caller is expected to have already hit the
    `MIN_SCORE_COVERAGE` gate)."""
    total_scored_weight = score_coverage(scored)
    allocations: dict[HealthDimension, WeightAllocation] = {}
    for d in DIMENSION_ORDER:
        original = ORIGINAL_WEIGHTS[d]
        if scored.get(d, False) and total_scored_weight > 0:
            effective = original / total_scored_weight
        else:
            effective = Decimal("0")
        allocations[d] = WeightAllocation(original_weight=original, effective_weight=effective)
    return allocations
