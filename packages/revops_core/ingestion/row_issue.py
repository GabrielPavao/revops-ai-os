"""`RowIssue`: one problem encountered while turning a single source row
into a `Deal`, always attributable to a row number so nothing is silently
dropped without a trace.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional

Severity = Literal["error", "warning"]


@dataclass(frozen=True)
class RowIssue:
    row_number: int
    """1-based index among data rows (the header line is not counted --
    row 1 is the first record)."""
    severity: Severity
    """"error": the row could not become a valid `Deal` and was excluded
    from the dataset. "warning": the row was still accepted, but one
    mapped field couldn't be normalized and was left absent (`None`)
    instead of being guessed."""
    message: str
    field: Optional[str] = None
    raw_value: Optional[str] = None
