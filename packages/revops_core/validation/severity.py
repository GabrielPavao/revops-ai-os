"""Controlled severity vocabulary for data-quality findings.

A closed set by design -- see `models.enums.DealStatus` for the same
philosophy applied to deal status. Free-form severity strings would let
every rule invent its own scale, making cross-rule scoring (`scoring.py`)
impossible to reason about.
"""

from __future__ import annotations

from enum import Enum


class Severity(str, Enum):
    """Ordered from least to most severe.

    INFO: observational only, does not affect any score (e.g. "a small,
        expected share of optional data is missing").
    WARNING: a real defect at a scale that limits, but does not block,
        analyses relying on the affected field(s).
    ERROR: a real defect materially undermining trust in the affected
        field(s) for analytical use.
    CRITICAL: a defect severe enough that analyses relying on the
        affected field(s) should not be attempted at all.
    """

    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


SEVERITY_ORDER: tuple[Severity, ...] = (Severity.INFO, Severity.WARNING, Severity.ERROR, Severity.CRITICAL)
"""Least to most severe. Use `SEVERITY_ORDER.index(s)` to compare severities."""


def max_severity(severities: "list[Severity] | tuple[Severity, ...]") -> "Severity | None":
    """The single most severe value in `severities`, or `None` if empty."""
    if not severities:
        return None
    return max(severities, key=SEVERITY_ORDER.index)
