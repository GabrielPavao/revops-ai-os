"""`MappingConfidence`: a deterministic, heuristic tier -- not a statistical
probability. It records *how* a source column was matched to a canonical
field, not a calibrated likelihood that the match is correct.
"""

from __future__ import annotations

from enum import Enum


class MappingConfidence(str, Enum):
    """Ordered EXACT > HIGH > MEDIUM > LOW > UNMAPPED.

    - EXACT: the raw header is character-for-character the canonical field
      name (e.g. header `"amount"` -> field `amount`).
    - HIGH: the header's normalized form (`normalization.normalize_token`)
      equals the canonical field name, or matches a documented alias
      exactly, after normalization (e.g. `"Deal Value"` -> `amount`).
    - MEDIUM: a conservative fuzzy match against the field name or one of
      its aliases (`difflib.SequenceMatcher` ratio >= 0.84). No alias/exact
      match exists, but the header is a close variant of one.
    - LOW: a weaker fuzzy match (ratio >= 0.68). Still surfaced, but should
      generally be confirmed rather than trusted automatically.
    - UNMAPPED: no candidate cleared even the LOW threshold.
    """

    EXACT = "EXACT"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    UNMAPPED = "UNMAPPED"


_RANK = {
    MappingConfidence.UNMAPPED: 0,
    MappingConfidence.LOW: 1,
    MappingConfidence.MEDIUM: 2,
    MappingConfidence.HIGH: 3,
    MappingConfidence.EXACT: 4,
}


def rank(confidence: MappingConfidence) -> int:
    """Total order for comparing/max-ing `MappingConfidence` values."""
    return _RANK[confidence]
