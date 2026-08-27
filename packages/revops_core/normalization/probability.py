"""Deterministic probability scale normalization.

The CRDM's canonical `probability` is a 0-1 fraction (see
docs/data-model/README.md#probability-representation). Source systems vary
(0-1 vs 0-100), and BUILD 3 refuses to guess per-value which one a given
`"50"` means -- see `detect_probability_scale` for the documented,
dataset-wide rule `NormalizationConfig.probability_scale="auto"` uses.
"""

from __future__ import annotations

from typing import Iterable, Literal

from .errors import NormalizationError

ResolvedScale = Literal["fraction", "percent"]


def detect_probability_scale(raw_values: Iterable[object]) -> ResolvedScale:
    """Inspect every non-blank raw value and decide the column's scale.

    A canonical 0-1 fraction can never exceed 1, so a single value greater
    than 1 anywhere in the column is an unambiguous, deterministic signal
    that the whole column is on a 0-100 percent scale. This is evaluated
    once per column (not per row), so a single column's values are never
    treated inconsistently.
    """
    for value in raw_values:
        if value is None:
            continue
        text = str(value).strip()
        if not text:
            continue
        try:
            number = float(text)
        except ValueError:
            continue
        if number > 1:
            return "percent"
    return "fraction"


def normalize_probability(raw: str, scale: ResolvedScale) -> float:
    """Parse a non-blank probability string into a 0-1 fraction.

    Range validation ([0, 1]) is deliberately left to `Deal` -- one source
    of truth for that boundary, see docs/data-model/README.md.
    """
    text = raw.strip()
    try:
        number = float(text)
    except ValueError as exc:
        raise NormalizationError(f"probability value {raw!r} is not numeric") from exc
    return number / 100 if scale == "percent" else number
