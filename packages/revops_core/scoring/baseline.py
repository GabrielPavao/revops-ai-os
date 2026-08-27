"""What kind of evidence justified a dimension score.

BUILD 6's scoring philosophy prefers internal evidence over arbitrary
external benchmarks, in this order (docs/scoring/README.md#baseline-hierarchy):

    1. HISTORICAL           -- the company's own historical, all-time behavior
                                (e.g. actual average sales cycle across all WON deals)
    2. PERIOD_COMPARISON    -- a recent period vs. a comparable previous period
                                (e.g. win rate in the last 90 days vs. the 90 before that)
    3. INTERNAL_DISTRIBUTION -- the dataset's own current statistical spread
                                (e.g. a stage's own median dwell time as the yardstick
                                for what counts as an aging outlier in that same stage)
    4. HEURISTIC            -- a documented, non-external-benchmark rule of thumb,
                                used only when nothing above is available
    5. UNAVAILABLE          -- no defensible evidence exists; the dimension is NOT_SCORED

No dimension ever falls back to a fixed external industry benchmark (e.g.
"3x pipeline coverage is healthy", ">30 days aging is bad") -- if none of
1-4 apply, the honest answer is UNAVAILABLE, not a borrowed number.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping


class BaselineType(str, Enum):
    HISTORICAL = "HISTORICAL"
    PERIOD_COMPARISON = "PERIOD_COMPARISON"
    INTERNAL_DISTRIBUTION = "INTERNAL_DISTRIBUTION"
    HEURISTIC = "HEURISTIC"
    UNAVAILABLE = "UNAVAILABLE"


BASELINE_PREFERENCE_ORDER: tuple[BaselineType, ...] = (
    BaselineType.HISTORICAL,
    BaselineType.PERIOD_COMPARISON,
    BaselineType.INTERNAL_DISTRIBUTION,
    BaselineType.HEURISTIC,
    BaselineType.UNAVAILABLE,
)
"""Most-preferred first. A dimension scorer always tries baselines in this
order and only falls further down the list when the preceding evidence
genuinely does not exist -- never as a matter of convenience."""


@dataclass(frozen=True)
class Baseline:
    """What a dimension score is anchored to, plus enough structured
    evidence to audit the anchor itself (not just the resulting score)."""

    type: BaselineType
    description: str
    """Human-readable statement of what was compared to what, e.g. "current
    90-day win rate vs. the previous 90-day win rate"."""
    evidence: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"type": self.type.value, "description": self.description, "evidence": dict(self.evidence)}


UNAVAILABLE_BASELINE = Baseline(
    type=BaselineType.UNAVAILABLE,
    description="no defensible evidence available for this dimension",
)
