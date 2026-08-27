"""The seven v1 Pipeline Health dimensions and their original weights.

Weights are fixed policy, not derived from data -- they express how much
each health dimension matters to the aggregate score *before* any dynamic
redistribution (`weighting.py`) happens because a dimension could not be
scored. `Decimal` throughout so the weighted sum in `engine.py` never picks
up float rounding error -- see docs/scoring/README.md#score-reconstruction.
"""

from __future__ import annotations

from decimal import Decimal
from enum import Enum


class HealthDimension(str, Enum):
    """A closed set by design -- BUILD 6 v1 scores exactly these seven.
    Adding an eighth dimension means adding one enum member plus one entry
    in `ORIGINAL_WEIGHTS` (kept in sync at import time by the assertion
    below), not restructuring the engine."""

    PROGRESSION_HEALTH = "PROGRESSION_HEALTH"
    AGING_HEALTH = "AGING_HEALTH"
    CLOSE_DATE_RELIABILITY = "CLOSE_DATE_RELIABILITY"
    PIPELINE_SUFFICIENCY = "PIPELINE_SUFFICIENCY"
    CONCENTRATION_HEALTH = "CONCENTRATION_HEALTH"
    VELOCITY_HEALTH = "VELOCITY_HEALTH"
    DATA_RELIABILITY = "DATA_RELIABILITY"


ORIGINAL_WEIGHTS: dict[HealthDimension, Decimal] = {
    HealthDimension.PROGRESSION_HEALTH: Decimal("0.25"),
    HealthDimension.AGING_HEALTH: Decimal("0.20"),
    HealthDimension.CLOSE_DATE_RELIABILITY: Decimal("0.15"),
    HealthDimension.PIPELINE_SUFFICIENCY: Decimal("0.15"),
    HealthDimension.CONCENTRATION_HEALTH: Decimal("0.10"),
    HealthDimension.VELOCITY_HEALTH: Decimal("0.10"),
    HealthDimension.DATA_RELIABILITY: Decimal("0.05"),
}

assert set(ORIGINAL_WEIGHTS) == set(HealthDimension), "every HealthDimension must have an original weight"
assert sum(ORIGINAL_WEIGHTS.values()) == Decimal("1.00"), "original weights must sum to 100%"

DIMENSION_ORDER: tuple[HealthDimension, ...] = tuple(HealthDimension)
"""Declaration order -- used wherever dimensions must be reported in a
stable, deterministic sequence (e.g. `PipelineHealthResult.dimensions`)."""
