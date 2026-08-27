"""The minimum-sample policy: a simple, deterministic, documented rule for
when a rate or averaged metric's sample is thin enough to distrust.

This is a coverage/reliability *heuristic*, not statistical significance
testing (no confidence intervals, no p-values, no hypothesis tests are
computed anywhere in BUILD 5) -- see docs/metrics/README.md#minimum-sample-policy.
A win rate computed from 1 closed deal and one computed from 100 must not
be presented with the same status.
"""

from __future__ import annotations

from dataclasses import dataclass

from .result import MetricStatus


@dataclass(frozen=True)
class SamplePolicy:
    insufficient_below: int = 5
    """Fewer than this many supporting records -> `INSUFFICIENT_DATA`.
    A sample this thin is not worth reporting as a stable figure at all."""

    limited_below: int = 30
    """Fewer than this many (but at/above `insufficient_below`) ->
    `LIMITED`. Usable, but should be presented as thin."""

    def __post_init__(self) -> None:
        if self.insufficient_below < 0:
            raise ValueError("insufficient_below must be >= 0")
        if self.limited_below < self.insufficient_below:
            raise ValueError("limited_below must be >= insufficient_below")


DEFAULT_SAMPLE_POLICY = SamplePolicy()


def status_for_sample(sample_size: int | None, policy: SamplePolicy = DEFAULT_SAMPLE_POLICY) -> MetricStatus:
    """Classify a sample size under `policy`. `None` or `0` is always
    `INSUFFICIENT_DATA` -- there is nothing to compute a rate/average from,
    which is a different situation from a rate/average that legitimately
    evaluates to zero."""
    if sample_size is None or sample_size <= 0:
        return MetricStatus.INSUFFICIENT_DATA
    if sample_size < policy.insufficient_below:
        return MetricStatus.INSUFFICIENT_DATA
    if sample_size < policy.limited_below:
        return MetricStatus.LIMITED
    return MetricStatus.AVAILABLE
