"""`IngestionResult`: the full, structured outcome of a CSV ingestion run.

Deliberately not a bare `list[Deal]` -- see docs/ingestion/README.md#ingestion-result.
A caller needs to know what succeeded, what didn't and why, what mapping
was actually used, and what's missing for later analysis, all in one
place.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from revops_core.mapping import ConfirmedMapping, MappingCoverageReport, MappingSuggestionResult
from revops_core.models import RevenueDataset

from .row_issue import RowIssue


@dataclass(frozen=True)
class SourceMetadata:
    file_name: Optional[str]
    row_count: int
    column_count: int
    headers: tuple[str, ...]


@dataclass(frozen=True)
class IngestionResult:
    dataset: Optional[RevenueDataset]
    """`None` only when `dataset_level_error` is set -- a dataset-level
    failure means no rows were processed at all."""
    accepted_row_count: int
    rejected_row_count: int
    total_row_count: int
    row_issues: tuple[RowIssue, ...]
    mapping: Optional[ConfirmedMapping]
    mapping_suggestions: MappingSuggestionResult
    coverage: Optional[MappingCoverageReport]
    source: SourceMetadata
    fields_unavailable_for_analysis: tuple[str, ...]
    dataset_level_error: Optional[str]
    """Set when ingestion could not proceed at all -- e.g. a required P0
    field has no confirmed mapping, or the source file itself is
    unusable (duplicate headers). When set, no rows were processed:
    `accepted_row_count`/`rejected_row_count` are both 0."""

    @property
    def success(self) -> bool:
        return self.dataset_level_error is None

    @property
    def errors(self) -> tuple[RowIssue, ...]:
        return tuple(issue for issue in self.row_issues if issue.severity == "error")

    @property
    def warnings(self) -> tuple[RowIssue, ...]:
        return tuple(issue for issue in self.row_issues if issue.severity == "warning")
