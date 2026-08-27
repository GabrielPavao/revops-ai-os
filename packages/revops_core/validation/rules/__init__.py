"""The rule registry: every DQ rule the engine runs, grouped by dimension
module for readability. `engine.py` iterates `ALL_RULES` and knows nothing
about any individual rule -- adding DQ017 means adding one `QualityRule`
entry here (and the `evaluate_*` function it points to), nothing else.
"""

from __future__ import annotations

from . import completeness, consistency, timeliness, uniqueness, validity
from ..rule import QualityRule

ALL_RULES: tuple[QualityRule, ...] = (
    *completeness.RULES,
    *validity.RULES,
    *consistency.RULES,
    *uniqueness.RULES,
    *timeliness.RULES,
)

RULES_BY_ID: dict[str, QualityRule] = {rule.rule_id: rule for rule in ALL_RULES}

__all__ = ["ALL_RULES", "RULES_BY_ID"]
