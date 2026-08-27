"""`ConfirmedMapping`: the programmatic contract between "system suggests"
and "user confirms" (or changes) before ingestion runs.

This is deliberately a plain, serializable field->column dict wrapper --
no UI, no interactivity. A future frontend (out of scope for BUILD 3) is
expected to render `MappingSuggestionResult`, collect a human's edits as
`overrides`, and call `confirm_mapping`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping, Sequence

from .errors import MappingError
from .suggestion import MappingSuggestionResult


@dataclass(frozen=True)
class ConfirmedMapping:
    """The final, resolved canonical-field -> source-column mapping that
    ingestion will actually use. Only fields the caller wants populated
    are present -- a field absent here is deliberately left unmapped."""

    canonical_to_source: dict[str, str] = field(default_factory=dict)

    def source_for(self, canonical_field: str) -> str | None:
        return self.canonical_to_source.get(canonical_field)

    def mapped_fields(self) -> frozenset[str]:
        return frozenset(self.canonical_to_source)


def confirm_mapping(
    suggestion_result: MappingSuggestionResult,
    overrides: Mapping[str, str | None] | None = None,
    *,
    available_columns: Sequence[str] | None = None,
) -> ConfirmedMapping:
    """Turn suggestions into a `ConfirmedMapping`, applying user overrides.

    Starts from every *unambiguous* suggestion (a single confident
    candidate -- any confidence tier above UNMAPPED). `overrides` lets a
    caller confirm a specific field: map `field -> "Some Column"` to set
    or change it (this is how an ambiguous or unmapped field gets
    resolved), or map `field -> None` to force it to stay unmapped even if
    a suggestion existed.
    """
    mapping: dict[str, str] = {
        s.canonical_field: s.source_column for s in suggestion_result.suggestions if s.source_column
    }
    if overrides:
        for canonical_field, column in overrides.items():
            if column is None:
                mapping.pop(canonical_field, None)
                continue
            if available_columns is not None and column not in available_columns:
                raise MappingError(
                    f"override for '{canonical_field}' references unknown source column {column!r}"
                )
            mapping[canonical_field] = column
    return ConfirmedMapping(canonical_to_source=mapping)
