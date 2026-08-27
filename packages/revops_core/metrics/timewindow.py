"""A reusable, explicit date-range model for BUILD 5's metrics engine.

Every period here is built from a caller-supplied `reference_date` --
never from `date.today()`. This is what makes "last 30 days" reproducible:
the same dataset and the same `reference_date` always produce the exact
same `Period`, regardless of when the code actually runs.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Period:
    """An inclusive, closed date range with a human-readable label."""

    start: date
    end: date
    label: str

    def __post_init__(self) -> None:
        if self.start > self.end:
            raise ValueError(f"Period start {self.start} is after end {self.end}")

    def contains(self, value: date) -> bool:
        return self.start <= value <= self.end

    def to_dict(self) -> dict[str, str]:
        return {"start": self.start.isoformat(), "end": self.end.isoformat(), "label": self.label}


def last_n_days(reference_date: date, n: int, *, label: str | None = None) -> Period:
    """The `n`-day window ending on (and including) `reference_date`."""
    if n <= 0:
        raise ValueError("n must be positive")
    start = reference_date - timedelta(days=n - 1)
    return Period(start=start, end=reference_date, label=label or f"last_{n}_days")


def previous_n_days(reference_date: date, n: int, *, label: str | None = None) -> Period:
    """The `n`-day window immediately preceding `last_n_days(reference_date, n)`
    -- i.e. days `[reference_date - 2n + 1, reference_date - n]`, with no gap
    and no overlap against the "last n days" window."""
    if n <= 0:
        raise ValueError("n must be positive")
    end = reference_date - timedelta(days=n)
    start = end - timedelta(days=n - 1)
    return Period(start=start, end=end, label=label or f"previous_{n}_days")
