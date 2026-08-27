"""The five data-quality dimensions BUILD 4 scores.

Every DQ rule (`rules/`) declares exactly one `QualityDimension`, so
dimension scores (`scoring.dimension_scores`) are a strict partition of
findings, never an overlapping or ad-hoc grouping.
"""

from __future__ import annotations

from enum import Enum


class QualityDimension(str, Enum):
    """See docs/data-quality/README.md#quality-dimensions for the full
    rationale and the rule-to-dimension mapping table.

    COMPLETENESS: is data present where it should be? (P0 boundary
        losses, missing P1 analytical fields.)
    VALIDITY: does a present value obey the constraints its own field
        implies? (a negative amount, an out-of-range probability.)
    CONSISTENCY: do two or more fields on the same record agree with
        each other? (a WON deal with no `closed_at`, `closed_at` before
        `created_at`.)
    UNIQUENESS: does each record represent one real deal, exactly once?
    TIMELINESS: are dates plausible relative to the dataset's own "as of"
        reference point?
    """

    COMPLETENESS = "COMPLETENESS"
    VALIDITY = "VALIDITY"
    CONSISTENCY = "CONSISTENCY"
    UNIQUENESS = "UNIQUENESS"
    TIMELINESS = "TIMELINESS"
