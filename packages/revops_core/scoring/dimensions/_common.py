"""Shared construction helpers for dimension scorers.

Every `dimensions/*.py` module builds its `DimensionScore` through `scored`
or `not_scored` so the NOT_SCORED-never-becomes-zero rule and the
baseline-driven confidence computation live in exactly one place. Weight
fields are placeholders here (`0.0`); `engine.py` fills in the real
`original_weight`/`effective_weight` after dynamic redistribution.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping, Optional

from ..baseline import Baseline, UNAVAILABLE_BASELINE
from ..confidence import dimension_confidence
from ..result import DimensionScore, DimensionStatus


def as_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    return value


def scored(
    dimension: str,
    score: float,
    baseline: Baseline,
    sample_size: Optional[int],
    inputs: Mapping[str, Any],
    explanation: str,
    *,
    evidence: Optional[Mapping[str, Any]] = None,
    warnings: tuple[str, ...] = (),
) -> DimensionScore:
    clamped = max(0.0, min(100.0, score))
    return DimensionScore(
        dimension=dimension,
        status=DimensionStatus.SCORED,
        score=round(clamped, 2),
        original_weight=0.0,
        effective_weight=0.0,
        confidence=dimension_confidence(baseline.type, sample_size),
        baseline=baseline,
        inputs=dict(inputs),
        explanation=explanation,
        evidence=dict(evidence) if evidence else {},
        warnings=warnings,
    )


def not_scored(
    dimension: str,
    reason: str,
    *,
    inputs: Optional[Mapping[str, Any]] = None,
    evidence: Optional[Mapping[str, Any]] = None,
) -> DimensionScore:
    return DimensionScore(
        dimension=dimension,
        status=DimensionStatus.NOT_SCORED,
        score=None,
        original_weight=0.0,
        effective_weight=0.0,
        confidence=None,
        baseline=UNAVAILABLE_BASELINE,
        inputs=dict(inputs) if inputs else {},
        explanation=reason,
        evidence=dict(evidence) if evidence else {},
        warnings=(reason,),
    )
